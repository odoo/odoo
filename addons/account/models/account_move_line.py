import logging
import re
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from datetime import date

from lxml.builder import E

from odoo import _, api, fields, models
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.models import Query
from odoo.tools import SQL, OrderedSet, float_compare, frozendict, groupby

from odoo.addons.account.models.account_move import MAX_HASH_VERSION
from odoo.addons.account.tools import MoveLineNameField
from odoo.addons.account.tools.move_line_name import DEFAULT_CODE_MARKER, PRODUCT_LABEL_SEPARATOR
from odoo.addons.web.controllers.utils import clean_action

_logger = logging.getLogger(__name__)
_ignore_tax_lock_date = object()


class AccountMoveLine(models.Model):
    _name = 'account.move.line'
    _inherit = [
        "analytic.mixin",
        "mail.track.mixin",
        "res.currency.rate.consolidation.mixin",
        "product.catalog.line.mixin",
    ]
    _description = "Journal Item"
    _explanation = "An individual line item within an account.move. Used to detail specific debits, credits, taxes, and products on invoices and journal entries."
    _order = "date desc, move_name desc, id"
    _check_company_auto = True
    _rec_names_search = ('name', 'move_id', 'product_id')

    # ==============================================================================================
    #                                          JOURNAL ENTRY
    # ==============================================================================================

    # === Parent fields === #
    move_id = fields.Many2one(
        comodel_name='account.move',
        string='Journal Entry',
        required=True,
        readonly=True,
        index=True,
        bypass_search_access=True,
        ondelete="cascade",
        check_company=True,
    )
    journal_id = fields.Many2one(
        related='move_id.journal_id', store=True, precompute=True,
        index=True,
        copy=False,
    )

    journal_group_id = fields.Many2one(
        string='Ledger',
        comodel_name='account.journal.group',
        related='journal_id.journal_group_id',
        store=False,
    )

    company_id = fields.Many2one(
        related='move_id.company_id', store=True, readonly=True, precompute=True,
        index=True,
    )
    company_currency_id = fields.Many2one(
        string='Company Currency',
        related='move_id.company_currency_id', readonly=True, store=True, precompute=True,
    )
    move_name = fields.Char(
        string='Number',
        related='move_id.name', store=True,
        index='btree',
    )
    parent_state = fields.Selection(related='move_id.state', store=True)
    date = fields.Date(
        related='move_id.date', store=True,
        copy=False,
        aggregator='min',
    )
    invoice_date = fields.Date(
        related='move_id.invoice_date', store=True,
        copy=False,
        aggregator='min',
    )
    ref = fields.Char(
        related='move_id.ref', store=True,
        copy=False,
        index='trigram',
    )
    is_storno = fields.Boolean(
        string="Company Storno Accounting",
        compute='_compute_is_storno', store=True, readonly=False, precompute=True,
        copy=False,
        help="Utility field to express whether the journal item is subject to storno accounting",
    )
    sequence = fields.Integer(compute='_compute_sequence', store=True, readonly=False, precompute=True)
    move_type = fields.Selection(related='move_id.move_type')
    fiscal_position_id = fields.Many2one(related='move_id.fiscal_position_id')

    # === Accountable fields === #
    account_id = fields.Many2one(
        comodel_name='account.account',
        string='Account',
        compute='_compute_account_id', store=True, readonly=False, precompute=True,
        inverse='_inverse_account_id',
        index=False,  # covered by _account_id_date_idx
        bypass_search_access=True,
        ondelete="restrict",
        domain="[('account_type', '!=', 'off_balance')]",
        check_company=True,
        tracking=True,
    )
    account_name = fields.Char(related='account_id.name') # Used for easy configuration of consolidation in the reports
    account_code = fields.Char(related='account_id.code') # Used for easy configuration of consolidation in the reports
    # TODO: move the search method on the `account_id` field when it's possible to add a search on a stored field
    search_account_id = fields.Many2one('account.account', search='_search_account_id', store=False)
    name = MoveLineNameField(
        string='Description',
        compute='_compute_name', store=True, readonly=False, precompute=True,
        tracking=True,
    )
    label = fields.Text(
        string="Label",
        compute="_compute_label", inverse="_inverse_label",
        compute_sql="_compute_sql_label", compute_sudo=False,
    )
    debit = fields.Monetary(
        string='Debit',
        compute='_compute_debit_credit', inverse='_inverse_debit', store=True, precompute=True,
        currency_field='company_currency_id',
    )
    credit = fields.Monetary(
        string='Credit',
        compute='_compute_debit_credit', inverse='_inverse_credit', store=True, precompute=True,
        currency_field='company_currency_id',
    )
    balance = fields.Monetary(
        string='Balance',
        compute='_compute_balance', store=True, readonly=False, precompute=True,
        currency_field='company_currency_id',
        tracking=True,
    )
    consolidation_debit = fields.Monetary(
        string="Converted debit",
        compute='_compute_consolidation_rate',
        compute_sql='_compute_sql_debit_converted',
        compute_sudo=True,
        currency_field='consolidation_currency_id',
    )
    consolidation_credit = fields.Monetary(
        string="Converted credit",
        compute='_compute_consolidation_rate',
        compute_sql='_compute_sql_credit_converted',
        compute_sudo=True,
        currency_field='consolidation_currency_id',
    )
    consolidation_balance = fields.Monetary(
        string="Converted balance",
        compute='_compute_consolidation_rate',
        compute_sql='_compute_sql_balance_converted',
        compute_sudo=True,
        currency_field='consolidation_currency_id',
    )
    cumulated_balance = fields.Monetary(
        string='Cumulated Balance',
        compute='_compute_cumulated_balance',
        currency_field='company_currency_id',
        exportable=False,
        help="Cumulated balance for the account.")
    currency_rate = fields.Float(
        compute='_compute_currency_rate',
        help="Currency rate from company currency to document currency.",
    )
    amount_currency = fields.Monetary(
        string='Amount in Currency',
        compute='_compute_amount_currency', inverse='_inverse_amount_currency', store=True, readonly=False, precompute=True,
        help="The amount expressed in an optional other currency if it is a multi-currency entry.")
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        string='Currency',
        compute='_compute_currency_id', store=True, readonly=False, precompute=True,
        required=True,
    )
    is_same_currency = fields.Boolean(compute='_compute_same_currency')
    partner_id = fields.Many2one(
        comodel_name='res.partner',
        string='Partner',
        compute='_compute_partner_id', inverse='_inverse_partner_id', store=True, readonly=False, precompute=True,
        ondelete='restrict',
    )
    is_imported = fields.Boolean()  # Technical field indicating if the line was captured automatically by import/ocr etc

    # === Origin fields === #
    reconcile_model_id = fields.Many2one(
        comodel_name='account.reconcile.model',
        string="Reconciliation Model",
        copy=False,
        readonly=True,
        check_company=True,
    )
    payment_id = fields.Many2one(
        comodel_name='account.payment',
        string="Originator Payment",
        related='move_id.origin_payment_id', store=True,
        bypass_search_access=True,
        index='btree_not_null',
        help="The payment that created this entry")
    statement_line_id = fields.Many2one(
        comodel_name='account.bank.statement.line',
        string="Originator Bank Transaction",
        related='move_id.statement_line_id', store=True,
        bypass_search_access=True,
        index='btree_not_null',
        help="The bank transaction that created this entry")
    statement_id = fields.Many2one(
        related='statement_line_id.statement_id', store=True,
        bypass_search_access=True,
        index='btree_not_null',
        copy=False,
        help="The bank statement used for bank reconciliation")
    commercial_partner_country = fields.Many2one(
        string="Commercial Partner Country",
        related="move_id.commercial_partner_id.country_id",
    )

    # === Tax fields === #
    tax_ids = fields.Many2many(
        comodel_name='account.tax',
        relation='account_move_line_account_tax_rel',
        column1='account_move_line_id',
        column2='account_tax_id',
        string="Taxes",
        compute='_compute_tax_ids', store=True, readonly=False, precompute=True,
        context={'active_test': False, 'hide_original_tax_ids': True},
        check_company=True,
        tracking=True,
    )
    group_tax_id = fields.Many2one(
        comodel_name='account.tax',
        string="Originator Group of Taxes",
        index='btree_not_null',
        check_company=True,
    )
    tax_line_id = fields.Many2one(
        comodel_name='account.tax',
        string='Originator Tax',
        related='tax_repartition_line_id.tax_id', store=True, precompute=True,
        ondelete='restrict',
        index='btree_not_null',
        help="Indicates that this journal item is a tax line")
    tax_group_id = fields.Many2one(  # used in the widget tax-group-custom-field
        string='Originator tax group',
        related='tax_line_id.tax_group_id', store=True, precompute=True,
    )
    tax_base_amount = fields.Monetary(
        string="Base Amount",
        readonly=True,
        currency_field='company_currency_id',
    )
    tax_repartition_line_id = fields.Many2one(
        comodel_name='account.tax.repartition.line',
        string="Originator Tax Distribution Line",
        ondelete='restrict',
        index='btree_not_null',
        readonly=True,
        check_company=True,
        help="Tax distribution line that caused the creation of this move line, if any")
    tax_tag_ids = fields.Many2many(
        string="Tags",
        comodel_name='account.account.tag',
        ondelete='restrict',
        context={'active_test': False},
        tracking=True,
        help="Tags assigned to this line by the tax creating it, if any. It determines its impact on financial reports.",
    )
    # Technical field holding custom data for the taxes computation engine.
    extra_tax_data = fields.Json()
    document_tax_mode = fields.Selection(related='move_id.document_tax_mode')

    # === Reconciliation fields === #
    amount_residual = fields.Monetary(
        string='Residual Amount',
        compute='_compute_amount_residual', store=True,
        currency_field='company_currency_id',
        help="The residual amount on a journal item expressed in the company currency.",
    )
    amount_residual_currency = fields.Monetary(
        string='Residual Amount in Currency',
        compute='_compute_amount_residual', store=True,
        help="The residual amount on a journal item expressed in its currency (possibly not the "
             "company currency).",
    )
    reconciled = fields.Boolean(compute='_compute_amount_residual', store=True)
    full_reconcile_id = fields.Many2one(
        comodel_name='account.full.reconcile',
        string="Matching",
        copy=False,
        index='btree_not_null',
        readonly=True,
    )
    matched_debit_ids = fields.One2many(
        comodel_name='account.partial.reconcile', inverse_name='credit_move_id',
        string='Matched Debits',
        readonly=True,
        help='Debit journal items that are matched with this journal item.',
    )
    matched_credit_ids = fields.One2many(
        comodel_name='account.partial.reconcile', inverse_name='debit_move_id',
        string='Matched Credits',
        readonly=True,
        help='Credit journal items that are matched with this journal item.',
    )
    reconciled_lines_ids = fields.Many2many(
        comodel_name='account.move.line',
        compute='_compute_reconciled_lines_ids', inverse='_inverse_reconciled_lines_ids',
    )
    # Technical field that filters the reconciled_lines_ids to remove the exchange diff line.
    reconciled_lines_excluding_exchange_diff_ids = fields.Many2many(
        comodel_name='account.move.line',
        compute='_compute_reconciled_lines_excluding_exchange_diff_ids',
    )
    # Used to set the recon_limit in the context to enable the residual_at_date computations.
    open_on = fields.Date(
        string="Unreconciled On",
        store=False,
        search='_search_open_on_date',
        help="Limit the date for the Residual (at date) fields.",
    )
    residual_at_date = fields.Monetary(
        string='Residual (at date)',
        compute='_compute_residual_at_date',
        compute_sql='_compute_sql_residual_at_date', compute_sudo=True,
        currency_field='company_currency_id',
        help="The residual amount (at date) on a journal item expressed in the company currency.",
    )
    residual_currency_at_date = fields.Monetary(
        string='Residual in currency (at date)',
        compute='_compute_residual_at_date',
        compute_sql='_compute_sql_residual_currency_at_date', compute_sudo=True,
        help="The residual amount (at date) on a journal item expressed in its currency.",
    )

    # Those fields are here only to be used in the Bankrec widget JS for performance purpose
    first_reconciled_lines_id = fields.Many2one(
        comodel_name='account.move.line',
        compute='_compute_reconciled_lines_ids',
    )
    count_reconciled_lines = fields.Integer(compute='_compute_reconciled_lines_ids')
    first_reconciled_lines_excluding_exchange_diff_id = fields.Many2one(
        comodel_name='account.move.line',
        compute='_compute_reconciled_lines_excluding_exchange_diff_ids',
    )
    count_reconciled_lines_excluding_exchange_diff = fields.Integer(compute='_compute_reconciled_lines_excluding_exchange_diff_ids')
    exchange_move_ids = fields.Many2many(
        comodel_name='account.move',
        compute='_compute_exchange_move',
    )

    matching_number = fields.Char(
        string="Matching #",
        copy=False,
        index='btree',
        help="Matching number for this line, 'P' if it is only partially reconcile, or the name of "
             "the full reconcile if it exists.",
    )  # can also start with `I` for imports: see `_reconcile_marked`
    is_account_reconcile = fields.Boolean(
        related='account_id.reconcile',
    )

    # === Related fields ===
    account_type = fields.Selection(
        related='account_id.account_type',
        string="Internal Type",
    )
    account_internal_group = fields.Selection(related='account_id.internal_group')
    account_root_id = fields.Many2one(
        related='account_id.root_id',
        string="Account Root",
        depends_context='company',
    )
    product_category_id = fields.Many2one(related='product_id.product_tmpl_id.categ_id')

    # ==============================================================================================
    #                                          INVOICE
    # ==============================================================================================

    display_type = fields.Selection(
        selection=[
            ('product', 'Product'),
            ('cogs', 'Cost of Goods Sold'),
            ('tax', 'Tax'),
            ('discount', "Discount"),
            ('rounding', "Rounding"),
            ('payment_term', 'Payment Term'),
            ('line_section', 'Section'),
            ('line_subsection', 'Subsection'),
            ('line_note', 'Note'),
            ('epd', 'Early Payment Discount'),
            ('non_deductible_product_total', 'Non Deductible Products Total'),
            ('non_deductible_product', 'Non Deductible Products'),
            ('non_deductible_tax', 'Non Deductible Tax'),
        ],
        compute='_compute_display_type', store=True, readonly=False, precompute=True,
        required=True,
    )
    # section related fields
    collapse_composition = fields.Boolean(
        string="Hide Composition",
        help="If checked, the lines below this section will not be displayed in reports and portal.",
    )
    collapse_prices = fields.Boolean(
        string="Hide Prices",
        help="If checked, the prices of the lines below this section will not be displayed in reports and portal.",
    )
    parent_id = fields.Many2one(
        'account.move.line',
        string="Parent Section Line",
        compute='_compute_parent_id',
        compute_sudo=True,
    )
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Product',
        inverse='_inverse_product_id',
        ondelete='restrict',
        check_company=True,
        index=True,
    )
    allowed_uom_ids = fields.Many2many('uom.uom', compute='_compute_allowed_uom_ids')
    product_uom_id = fields.Many2one(
        comodel_name='uom.uom',
        string='Unit',
        domain="[('id', 'in', allowed_uom_ids)] if allowed_uom_ids else []",
        compute='_compute_product_uom_id', store=True, readonly=False, precompute=True,
        ondelete="restrict",
    )
    quantity = fields.Float(
        string='Quantity',
        compute='_compute_quantity', store=True, readonly=False, precompute=True,
        digits='Product Unit',
        help="The optional quantity expressed by this line, eg: number of product sold. "
             "The quantity is not a legal requirement but is very useful for some reports.",
    )
    cogs_origin_id = fields.Many2one(  # technical field used to keep track in the originating line of the anglo-saxon lines
        comodel_name="account.move.line",
        copy=False,
        index="btree_not_null",
    )
    date_maturity = fields.Date(
        string='Due Date',
        index=True,
        tracking=True,
        help="This field is used for payable and receivable journal entries. "
             "You can put the limit date for the payment of this line.",
    )

    # === Price fields === #
    price_unit = fields.Float(
        string='Unit Price',
        compute='_compute_price_unit', store=True, readonly=False, precompute=True,
        min_display_digits='Product Price',
    )
    price_subtotal = fields.Monetary(
        string='Subtotal',
        compute='_compute_totals', store=True,
        currency_field='currency_id',
    )
    price_total = fields.Monetary(
        string='Total',
        compute='_compute_totals', store=True,
        currency_field='currency_id',
    )
    discount = fields.Float(
        string='Discount (%)',
        min_display_digits='Discount',
        default=0.0,
    )
    tax_calculation_rounding_method = fields.Selection(
        related='company_id.tax_calculation_rounding_method',
        string='Tax calculation rounding method', readonly=True)
    deductible_percentage = fields.Float(
        string="Professional Expense Deductibility Percentage",
        default=1.0,
        help="The share of this expense used for business purposes. VAT is only deductible on this portion; "
             "the rest is treated as a private expense. Use this for mixed-use costs (e.g. a home office, "
             "a car used partly for personal trips)."
    )

    # === Invoice sync fields === #
    term_key = fields.Json(compute='_compute_term_key', exportable=False)
    epd_key = fields.Json(compute='_compute_epd_key', exportable=False)
    epd_needed = fields.Json(compute='_compute_epd_needed', exportable=False)
    epd_dirty = fields.Boolean(compute='_compute_epd_needed')
    discount_allocation_key = fields.Json(compute='_compute_discount_allocation_key', exportable=False)
    discount_allocation_needed = fields.Json(compute='_compute_discount_allocation_needed', exportable=False)
    discount_allocation_dirty = fields.Boolean(compute='_compute_discount_allocation_needed')

    # === Analytic fields === #
    analytic_line_ids = fields.One2many(
        comodel_name='account.analytic.line', inverse_name='move_line_id',
        string='Analytic lines',
    )
    analytic_distribution = fields.Json(
        inverse="_inverse_analytic_distribution",
    ) # add the inverse function used to trigger the creation/update of the analytic lines accordingly (field originally defined in the analytic mixin)
    has_invalid_analytics = fields.Boolean(compute='_compute_has_invalid_analytics')

    # === Early Pay fields === #
    discount_date = fields.Date(
        string='Discount Date',
        store=True,
        help='Last date at which the discounted amount must be paid in order for the Early Payment Discount to be granted',
        readonly=True
    )
    # Discounted amount to pay when the early payment discount is applied
    discount_amount_currency = fields.Monetary(
        string='Discount amount in Currency',
        store=True,
        currency_field='currency_id',
    )
    # Discounted balance when the early payment discount is applied
    discount_balance = fields.Monetary(
        string='Discount Balance',
        store=True,
        currency_field='company_currency_id',
    )

    # === Payment Fields === #
    # payment_date is the closest date to the date the aml was created between discount_date and date_maturity.
    payment_date = fields.Date(
        string='Next Payment Date',
        compute='_compute_payment_date',
        compute_sql='_compute_sql_payment_date',
        compute_sudo=True,
        search='_search_payment_date',
    )

    # === Misc Information === #
    is_refund = fields.Boolean(compute='_compute_is_refund')

    no_followup = fields.Boolean(
        string="No Reminder",
        compute='_compute_no_followup',
        inverse='_inverse_no_followup',
        store=True,
        readonly=False,
        help="Exclude this journal item from Reminder reports.",
    )

    _check_credit_debit = models.Constraint(
        "CHECK(display_type IN ('line_section', 'line_subsection', 'line_note') OR credit * debit=0)",
        'Wrong credit or debit value in accounting entry!',
    )
    _check_amount_currency_balance_sign = models.Constraint(
        "CHECK(\n                display_type IN ('line_section', 'line_subsection', 'line_note')\n                OR (\n                    (balance <= 0 AND amount_currency <= 0)\n                    OR\n                    (balance >= 0 AND amount_currency >= 0)\n                )\n            )",
        'The amount expressed in the secondary currency must be positive when account is debited and negative when account is credited. If the currency is the same as the one from the company, this amount must strictly be equal to the balance.',
    )
    _check_accountable_required_fields = models.Constraint(
        "CHECK(display_type IN ('line_section', 'line_subsection', 'line_note') OR account_id IS NOT NULL)",
        'Missing required account on accountable line.',
    )
    _check_non_accountable_fields_null = models.Constraint(
        "CHECK(display_type NOT IN ('line_section', 'line_subsection', 'line_note') OR (amount_currency = 0 AND debit = 0 AND credit = 0 AND account_id IS NULL))",
        'Forbidden balance or account on non-accountable line',
    )

    # change index on partner_id to a multi-column index on (partner_id, ref), the new index will behave in the
    # same way when we search on partner_id, with the addition of being optimal when having a query that will
    # search on partner_id and ref at the same time (which is the case when we open the bank reconciliation widget)
    _partner_id_ref_idx = models.Index("(partner_id, ref)")
    _date_name_id_idx = models.Index("(date desc, move_name desc, id)")
    # Match exactly how the ORM converts domains to ensure the query planner uses it
    _unreconciled_index = models.Index("(account_id, partner_id) WHERE reconciled IS NOT TRUE")
    _journal_id_neg_amnt_residual_idx = models.Index("(journal_id) WHERE amount_residual < 0")
    # covers the standard index on account_id
    _account_id_date_idx = models.Index("(account_id, date)")

    @api.model
    def get_views(self, views, options=None):
        res = super().get_views(views, options)
        if res['views'].get('list') and self.env['ir.ui.view'].sudo().browse(res['views']['list']['id']).name == "account.move.line.payment.list":
            if toolbar := res['views']['list'].get('toolbar'):
                # We dont want any additionnal action in the "account.move.line.payment.list" view toolbar
                toolbar['action'] = []
        return res

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'search':
            target_filter = arch.xpath("//filter[@name='no_st_line_id']")
            if target_filter and (journal_groups := self.env['account.journal.group'].search([])):
                filter_group = E.filter(string=_("Ledger"))
                target_filter[0].addnext(E.separator())
                target_filter[0].addnext(filter_group)
                target_filter[0].addnext(E.separator())
                filter_group.append(E.filter(
                    string=_("Local Gaap"),
                    name='local_gaap',
                    domain="[('journal_id.journal_group_id', '=', False)]",
                ))
                for group in journal_groups:
                    filter_group.append(E.filter(
                        string=group.name,
                        name=f'journal_group_{group.id}',
                        domain=f"[('journal_id', 'in', {group.included_journal_ids.ids})]",
                    ))
        return arch, view

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(), offset=0, limit=None, order=None):
        res = super().formatted_read_group(domain, groupby, aggregates, having, offset, limit, order)
        for data in res:
            if 'journal_group_id' in data:
                if not data.get('journal_group_id'):
                    data['journal_group_id'] = (0, _("Local Gaap"))
        return res

    # -------------------------------------------------------------------------
    # COMPUTE METHODS
    # -------------------------------------------------------------------------

    @api.depends('move_id')
    def _compute_display_type(self):
        account_cache = self._fields['account_id']._get_cache(self.env)
        tax_line_cache = self._fields['tax_line_id']._get_cache(self.env)

        for line in self.filtered(lambda l: not l.display_type):
            # avoid cyclic dependencies with _compute_account_id
            account_set = line.id in account_cache
            tax_set = line.id in tax_line_cache
            line.display_type = (
                'tax' if tax_set and line.tax_line_id else
                'payment_term' if account_set and line.account_id.account_type in ['asset_receivable', 'liability_payable'] else
                'product'
            ) if line.move_id.is_invoice() else 'product'

    # Do not depend on `move_id.partner_id`, the inverse is taking care of that
    def _compute_partner_id(self):
        for line in self:
            line.partner_id = line.move_id.partner_id.commercial_partner_id

    @api.depends('move_id.currency_id')
    def _compute_currency_id(self):
        for line in self:
            if line.display_type == 'cogs':
                line.currency_id = line.company_currency_id
            elif line.move_id.is_invoice(include_receipts=True):
                line.currency_id = line.move_id.currency_id
            else:
                line.currency_id = line.currency_id or line.company_id.currency_id

    @api.depends('product_id', 'move_id.ref', 'move_id.payment_reference')
    def _compute_name(self):
        def get_name(line):
            values = []
            if lang := line.move_id._get_lang():
                product = line.product_id.with_context(lang=lang)
            else:
                product = line.product_id
            if not product:
                return False

            if line.journal_id.type == 'sale' and product.description_sale:
                values.append(product.description_sale)
            elif line.journal_id.type == 'purchase' and product.description_purchase:
                values.append(product.description_purchase)
            return '\n'.join(values) if values else False

        term_by_move = (self.move_id.line_ids | self).filtered(lambda l: l.display_type == 'payment_term').sorted(lambda l: l.date_maturity or date.max).grouped('move_id')
        for line in self.filtered(lambda l: l.move_id.inalterable_hash is False):
            if line.display_type == 'payment_term':
                term_lines = term_by_move.get(line.move_id, self.env['account.move.line'])
                n_terms = len(line.move_id.invoice_payment_term_id.line_ids)
                if line.move_id.payment_reference and line.move_id.ref and line.move_id.payment_reference != line.move_id.ref:
                    name = f'{line.move_id.ref} - {line.move_id.payment_reference}'
                elif line.move_id.payment_reference:
                    name = line.move_id.payment_reference
                elif line.move_id.is_purchase_document(include_receipts=True) and line.move_id.ref:
                    name = line.move_id.ref
                else:
                    name = False

                if n_terms > 1:
                    index = term_lines._ids.index(line.id) if line in term_lines else len(term_lines)

                    name = _('%(name)s installment #%(number)s', name=name if name else '', number=index + 1).lstrip()
                if name:
                    line.name = name
            if not line.product_id or line.display_type in ('line_section', 'line_subsection', 'line_note'):
                continue

            if not line.name or not line._origin or line._origin.name == get_name(line._origin) or line.product_id and line.product_id != line._origin.product_id:
                line.name = get_name(line)

    @api.depends_context("display_default_code")
    @api.depends("product_id", "name")
    def _compute_label(self):
        for line in self:
            if not line.product_id:
                line.label = line.name
                continue

            product_name = line._get_stored_product_label() or line._get_product_display_name()
            if not line.name:
                line.label = product_name
            elif line.name.splitlines()[0] == product_name:
                # If description already holds the product name, use it as label
                line.label = line.name
            else:
                line.label = product_name + "\n" + line.name

    def _inverse_label(self):
        for line in self:
            if line.product_id and line.label:
                # The label starts with the product name, unless it was edited as plain text. The
                # stored product label is still the one of the previous product if the product is
                # written along with the label: the current product name is accepted as well.
                first_line, _sep, description = line.label.partition("\n")
                if first_line in (line._get_stored_product_label(), line._get_product_display_name()):
                    line.name = description
                else:
                    line.name = line.label
            else:
                line.name = line.label

    def _get_product_display_name(self):
        self.ensure_one()
        return self.product_id.with_context(
            lang=self.move_id._get_lang(),
            display_default_code=self.env.context.get("display_default_code", True),
        ).display_name

    def _get_stored_product_label(self):
        """Return the product label stored with the line, displayed instead of the current name of
        its product, or None if it hasn't any. Like the product name, it holds the internal reference
        of the product unless `display_default_code` is False in the context.
        """
        self.ensure_one()
        line = self._origin
        if not line or line.product_id != self.product_id:
            return None
        if not (product_label := self._fields['name'].get_product_label(line)):
            return None
        default_code, _marker, product_name = product_label.rpartition(DEFAULT_CODE_MARKER)
        if self.env.context.get("display_default_code", True):
            return default_code + product_name
        return product_name

    def _compute_sql_label(self, table):
        """SQL counterpart of `_compute_label`, for the queries displaying the label of the lines.

        The lines without stored product label were created before it was stored: their product
        name is approximated by the internal reference and the name of the product template, in the
        language of the user, or by the first line of their description if it holds the name of a
        variant of the product.
        """
        display_default_code = self.env.context.get('display_default_code', True)
        column = table.name
        description = self._fields['name'].description_to_sql(column)

        # Lines with a stored product label, see `_get_stored_product_label`.
        stored_label = SQL("split_part(%s, %s, 1)", column, PRODUCT_LABEL_SEPARATOR)
        if display_default_code:
            stored_label = SQL("replace(%s, %s, '')", stored_label, DEFAULT_CODE_MARKER)
        else:
            # Without marker, strpos() is 0 and the whole product label is kept.
            stored_label = SQL("substr(%s, strpos(%s, %s) + 1)", stored_label, stored_label, DEFAULT_CODE_MARKER)

        # Lines without stored product label. A subquery rather than joins, so that the label only
        # needs the alias of the lines.
        product_name = SQL("(%s)", self.env['product.template'].sudo()._field_to_sql('label_product_template', 'name'))
        if display_default_code:
            default_code = self.env['product.product'].sudo()._field_to_sql('label_product', 'default_code')
            product_name = SQL("COALESCE('[' || NULLIF(%s, '') || '] ', '') || %s", default_code, product_name)
        approximated_label = SQL(
            """(
                SELECT CASE WHEN starts_with(%(first_line)s, %(product_name)s || ' (') THEN %(first_line)s ELSE %(product_name)s END
                  FROM product_product AS label_product
                  JOIN product_template AS label_product_template ON label_product_template.id = label_product.product_tmpl_id
                 WHERE label_product.id = %(product_id)s
            )""",
            first_line=SQL("split_part(%s, %s, 1)", description, "\n"),
            product_name=product_name,
            product_id=table.product_id,
        )

        return SQL(
            """CASE WHEN %(product_id)s IS NULL
            THEN %(column)s
            ELSE (
                SELECT CASE WHEN split_part(description, '\n', 1) = product_label THEN description
                            ELSE CONCAT_WS('\n', product_label, description)
                        END
                  FROM (
                         SELECT CASE WHEN strpos(%(column)s, %(separator)s) > 0
                                     THEN %(stored_label)s
                                     ELSE %(approximated_label)s
                                 END AS product_label,
                                %(description)s AS description
                       ) AS label_parts
                 )
            END""",
            product_id=table.product_id,
            column=column,
            separator=PRODUCT_LABEL_SEPARATOR,
            stored_label=stored_label,
            approximated_label=approximated_label,
            description=description,
        )

    def _compute_account_id(self):
        term_lines = self.filtered(lambda line: line.display_type == 'payment_term')
        if term_lines:
            moves = term_lines.move_id
            self.env.cr.execute("""
                WITH previous AS (
                    SELECT DISTINCT ON (line.move_id)
                           'account.move' AS model,
                           line.move_id AS id,
                           NULL AS account_type,
                           line.account_id AS account_id
                      FROM account_move_line line
                     WHERE line.move_id = ANY(%(move_ids)s)
                       AND line.display_type = 'payment_term'
                       AND line.id != ANY(%(current_ids)s)
                ),
                fallback AS (
                    SELECT DISTINCT ON (account_companies.res_company_id, account.account_type)
                           'res.company' AS model,
                           account_companies.res_company_id AS id,
                           account.account_type AS account_type,
                           account.id AS account_id
                      FROM account_account account
                      JOIN account_account_res_company_rel account_companies
                           ON account_companies.account_account_id = account.id
                     WHERE account_companies.res_company_id = ANY(%(company_ids)s)
                       AND account.account_type IN ('asset_receivable', 'liability_payable')
                       AND account.active IS TRUE
                )
                SELECT * FROM previous
                UNION ALL
                SELECT * FROM fallback
            """, {
                'company_ids': moves.company_id.ids,
                'move_ids': moves.ids,
                'partners': [f'res.partner,{pid}' for pid in moves.commercial_partner_id.ids],
                'current_ids': term_lines.ids
            })
            accounts = {
                (model, id, account_type): account_id
                for model, id, account_type, account_id in self.env.cr.fetchall()
            }
            for line in term_lines:
                account_type = 'asset_receivable' if line.move_id.is_sale_document(include_receipts=True) else 'liability_payable'
                move = line.move_id
                account_id = (
                    accounts.get(('account.move', move.id, None))
                    or move.with_company(move.company_id).commercial_partner_id['property_account_receivable_id' if account_type == 'asset_receivable' else 'property_account_payable_id'].id
                    or move.with_company(move.company_id).company_id.partner_id['property_account_receivable_id' if account_type == 'asset_receivable' else 'property_account_payable_id'].id
                    or accounts.get(('res.company', move.company_id.id, account_type))
                )
                if line.move_id.fiscal_position_id:
                    account_id = line.move_id.fiscal_position_id.map_account(self.env['account.account'].browse(account_id))
                line.account_id = account_id

        product_lines = self.filtered(lambda line: line.display_type == 'product' and line.move_id.is_invoice(True))
        for line in product_lines:
            if line.product_id:
                fiscal_position = line.move_id.fiscal_position_id
                accounts = line.with_company(line.company_id).product_id\
                    .product_tmpl_id.get_product_accounts(fiscal_pos=fiscal_position)
                if line.move_id.is_sale_document(include_receipts=True):
                    line.account_id = accounts['income'] or line.account_id
                elif line.move_id.is_purchase_document(include_receipts=True):
                    line.account_id = accounts['expense'] or line.account_id
                    if accounts['stock_valuation'] and line._use_inventory_valuation():
                        line.account_id = accounts['stock_valuation']
        for line in self:
            if not line.account_id and line.display_type not in ('line_section', 'line_subsection', 'line_note'):
                previous_two_accounts = line.move_id.line_ids.filtered(
                    lambda l: l.account_id and l.display_type == line.display_type
                )[-2:].account_id
                if len(previous_two_accounts) == 1 and len(line.move_id.line_ids) > 2:
                    line.account_id = previous_two_accounts
                else:
                    base_account = line.move_id.journal_id.default_account_id
                    line.account_id = line.move_id.fiscal_position_id.map_account(base_account)

    @api.model
    def _search_account_id(self, operator, value):
        """
        Search method that can be a drop-in replacement for searching on `account_id`.
        Resolves the domain and inlines the resulting ids to yield better final queries
        and avoids joining on the `account.account` model.
        This should be a net positive on average, under the assertion that the cardinality of
        `account.account` doesn't grow too large. (e.g. <10k rows)
        """
        if (
            operator in ('in', 'not in', 'any', 'not any')
            and not isinstance(value, (tuple, list, OrderedSet))
        ):
            if operator in ('any', 'not any'):
                operator = {'any': 'in', 'not any': 'not in'}[operator]

            if isinstance(value, (Query, SQL)):
                query_value = value.select() if isinstance(value, Query) else value
                value = [row[0] for row in self.env.execute_query(query_value)]
            else:  # isinstance(value, Domain) is True
                # sudo reason: ignore ir.rules, `account_id` is with `bypass_search_access=True`
                value = self.env['account.account'].sudo()._search(value).get_result_ids()

        return [('account_id', operator, value)]

    @api.depends('move_id.is_storno', 'display_type', 'price_unit', 'quantity')
    def _compute_is_storno(self):
        for line in self:
            if not line.company_id.account_storno:
                continue
            line.is_storno = (line.is_storno or line.move_id.is_storno) and line.move_type not in ('in_invoice', 'out_invoice')

            # For invoice lines, we want to set is_storno based on the sign of the line if the entire move is not storno (not refund)
            # This allows setting is_storno to true or false depending on quantity and price_unit
            if not line.move_id.is_storno and line.move_id.is_invoice(True) and line.display_type == 'product' and line.quantity * line.price_unit:
                line.is_storno = line.quantity * line.price_unit < 0

    @api.depends('move_id')
    def _compute_balance(self):
        for line in self:
            if line.display_type in ('line_section', 'line_subsection', 'line_note'):
                line.balance = False
            elif not line.move_id.is_invoice(include_receipts=True):
                # Only act as a default value when none of balance/debit/credit is specified
                # balance is always the written field because of `_sanitize_vals`.
                # Virtual record holds just the differences coming from the onchange
                # so we need to recover balance of stored lines to calculate correctly the
                # new line balance.
                active_line_ids = [lid for lid in self.env.context.get('line_ids', []) if isinstance(lid, int)]
                existing_lines = self.env['account.move.line'].browse(active_line_ids)
                outdated_lines = line.move_id.line_ids._origin
                new_lines = line.move_id.line_ids - line
                line.balance = -sum((existing_lines - outdated_lines + new_lines).mapped('balance'))
            else:
                line.balance = 0

    @api.depends('balance')
    def _compute_debit_credit(self):
        for line in self:
            if not line.is_storno:
                line.debit = line.balance if line.balance > 0.0 else 0.0
                line.credit = -line.balance if line.balance < 0.0 else 0.0
            else:
                line.debit = line.balance if line.balance < 0.0 else 0.0
                line.credit = -line.balance if line.balance > 0.0 else 0.0

    @api.depends('currency_id', 'company_id', 'move_id.invoice_currency_rate', 'move_id.date')
    def _compute_currency_rate(self):
        for line in self:
            if line.display_type == 'cogs':
                line.currency_rate = 1.0
            elif line.move_id.is_invoice(include_receipts=True):
                line.currency_rate = line.move_id.invoice_currency_rate or 1.0
            elif line.currency_id:
                line.currency_rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=line.company_currency_id,
                    to_currency=line.currency_id,
                    company=line.company_id,
                    date=line.move_id.invoice_date or line.move_id.date or fields.Date.context_today(line),
                )
            else:
                line.currency_rate = 1

    @api.depends('currency_id', 'company_currency_id')
    def _compute_same_currency(self):
        for record in self:
            record.is_same_currency = record.currency_id == record.company_currency_id

    @api.depends('currency_rate', 'balance')
    def _compute_amount_currency(self):
        for line in self:
            if line.amount_currency is False:
                line.amount_currency = line.currency_id.round(line.balance * line.currency_rate)
            if line.currency_id == line.company_id.currency_id and not line.move_id.is_invoice(True):
                line.amount_currency = line.balance

    def _compute_sql_consolidation_rate(self, table):
        currency_translation = self.env.context.get('currency_translation', 'current')
        if len(self.env.companies.currency_id) == 1:
            return SQL("1")

        date_from = self.env.context.get('date_from')
        date_to = self.env.context.get('date_to')
        rates, current = self.env['res.currency']._get_parsed_rates(
            self.env.companies - self.env.company, date_from, date_to, current_date=self.env.context.get('cta_date_to'),
        )

        raw_rates_alias = table._make_alias(f'raw_{currency_translation}')
        raw_rates_table = SQL("(SELECT %s::jsonb AS current)", current)
        table._query.add_join(kind='JOIN', alias=raw_rates_alias, table=raw_rates_table, condition=SQL("TRUE"))
        current_rate = SQL("(%s->>(%s::text))::numeric", raw_rates_alias.current, table.company_id)
        if currency_translation != 'cta':
            return SQL("COALESCE(%s, 1)", current_rate)

        cta_alias = table._make_alias(currency_translation)
        cta_table = SQL(
            """(
                SELECT period.company_id,
                       period.date_from + rate.index::int - 1 AS date,
                       rate.value AS historical,
                       period.average,
                       period.retained
                  FROM jsonb_to_recordset(%s::jsonb) AS period(company_id int, date_from date, average numeric, retained numeric, historical numeric[]),
                       unnest(period.historical) WITH ORDINALITY AS rate(value, index)
            )""",
            rates,
        )
        cta_condition = SQL("%s = %s AND %s = %s", cta_alias.company_id, table.company_id, cta_alias.date, table.date)
        table._query.add_join(kind='LEFT JOIN', alias=cta_alias, table=cta_table, condition=cta_condition)
        return SQL(
            """COALESCE(CASE
                   WHEN %(account_type)s = 'equity' THEN %(historical)s
                   WHEN %(account_type)s = 'equity_retained' THEN %(retained)s
                   WHEN %(account_type)s LIKE ANY (ARRAY['income%%', 'expense%%', 'equity_unaffected']) THEN %(average)s
               END, %(current)s, 1)""",
            account_type=table.account_id.account_type,
            historical=cta_alias.historical,
            retained=cta_alias.retained,
            average=cta_alias.average,
            current=current_rate,
        )

    def _compute_sql_debit_converted(self, table):
        return SQL("(%s * %s)", table.consolidation_rate, table.debit)

    def _compute_sql_credit_converted(self, table):
        return SQL("(%s * %s)", table.consolidation_rate, table.credit)

    def _compute_sql_balance_converted(self, table):
        return SQL("(%s * %s)", table.consolidation_rate, table.balance)

    @api.depends_context('allowed_company_ids', 'currency_translation', 'date_from', 'date_to', 'cta_date_to')
    def _compute_consolidation_rate(self):
        line2rate = {}
        if len(self.env.companies.currency_id) > 1:
            query = self._search([('id', 'in', self.ids)])
            line2rate = {aml_id: values for aml_id, *values in self.env.execute_query(query.select(
                query.table.id,
                query.table.consolidation_rate,
                query.table.consolidation_debit,
                query.table.consolidation_credit,
                query.table.consolidation_balance,
            ))}
        for aml in self:
            (
                aml.consolidation_rate,
                aml.consolidation_debit,
                aml.consolidation_credit,
                aml.consolidation_balance,
            ) = line2rate.get(aml._origin.id, (1, aml.debit, aml.credit, aml.balance))

    @api.depends_context('order_cumulated_balance', 'domain_cumulated_balance')
    def _compute_cumulated_balance(self):
        """ Compute the cumulated balance for each line in a list view.

        This is limited to:
        - only the view with the specific ordering of `date desc, move_name desc, id`
        - a domain containing an account, and a few more conditions
        - an account not shared by multiples companies with different currencies

        We put those limits in place for the sake of simplicity, and because such computation is pretty heavy,
        as it can require to sum every move lines of an account.

        If the field is in the view and one of those conditions is not met, the cumulated balance will not be computed
        and will be displayed as 0. This is expected and a limitation since parsing domains, consolidating and reordering
        are making this too complex and expensive to compute.
        """
        def _get_domain_information(domain):
            allowed_display_types = {'line_section', 'line_subsection', 'line_note'}
            display_types = set(self.env['account.move.line']._fields['display_type']._selection)
            account_id = None
            parent_state_domain = []
            for domain_element in domain:
                if isinstance(domain_element, (list, tuple)):
                    field, operator, value = domain_element
                    # If a single account_id is specified
                    if (not account_id or account_id == value) and field == 'account_id' and operator == '=':
                        account_id = value
                        continue
                    # If a single account_id is specified in a list/tuple
                    if isinstance(value, (list, tuple)) and len(value) == 1 and (not account_id or account_id == value[0]) and field == 'account_id' and operator == 'in':
                        account_id = value[0]
                        continue
                    # If a parent_state filter is specified
                    if field == 'parent_state':
                        parent_state_domain.append(domain_element)
                        continue
                    # Ignore date and display_type filters as they do not impact the cumulated balance
                    if (
                        (
                            field == 'date'
                            and operator in ('>=', '<=', '=', '>', '<')
                        ) or (
                            field == 'display_type'
                            and isinstance(value, (set, list, tuple))
                            and (
                                (
                                    operator == 'not in'
                                    and len(set(value) - allowed_display_types) == 0
                                ) or (
                                    operator == 'in'
                                    and len(set(value) - (display_types - allowed_display_types)) == 0
                                )
                            )
                        )
                    ):
                        continue
                # Ignore AND operators
                elif domain_element == '&':
                    continue
                # If anything else than the above is found, we invalidate the domain and dont calculate the cumulated balance.
                # some valid condition might be ignored, but there's no way to easily handle it here as the domain can be modified by the user.
                # And if the user filter the records to display too much, the cumulated balance will be wrong.
                return None, []
            return account_id, parent_state_domain

        order = self.env.context.get('order_cumulated_balance')
        domain = Domain(self.env.context.get('domain_cumulated_balance') or []).optimize_full(self)
        account_id, parent_state_domain = _get_domain_information(domain)
        if order != 'date desc, move_name desc, id' or not account_id or not self:
            # Using a different order invalidates the cumulated balance as it means we are not summing by date, which
            # means the cumulated balances of different fiscal years would be mixed together.
            self.cumulated_balance = 0
            return

        account = self.env['account.account'].browse(account_id)
        if len(set(account.company_ids.mapped('currency_id'))) != 1:
            # If the account is shared between multiple companies with different currencies,
            # the balance won't make sense as we would be consolidating amounts in different currencies.
            # This is a problem since the amounts would need to be converted and we dont know the conversion rate to use.
            # As using the latest one available could be wrong for older entries.
            self.cumulated_balance = 0
            return

        minimum_record = self.sorted(order)[-1]
        fy_dates = None
        if not account.include_initial_balance:
            fy_dates = account.company_ids[0].compute_fiscalyear_dates(minimum_record.date)

        initial_balance = self._read_group(
            domain=[
                ('account_id', '=', account_id),
                *parent_state_domain,
                *([('move_id.date', '>=', fy_dates['date_from'])] if fy_dates else []),
                '|',
                ('date', '<', minimum_record.date),
                '&',
                ('date', '=', minimum_record.date),
                '|',
                ('move_name', '<', minimum_record.move_name),
                '&',
                ('move_name', '=', minimum_record.move_name),
                ('id', '>', minimum_record.id),
            ],
            aggregates=['balance:sum'],
        )[0][0] or 0.0

        for record in reversed(self):
            if fy_dates and record.date > fy_dates['date_to']:
                initial_balance = 0.0
                fy_dates = account.company_ids[0].compute_fiscalyear_dates(record.date)

            initial_balance += record.balance
            record.cumulated_balance = initial_balance

    def _search_open_on_date(self, operator, value):
        return []

    def _join_partial_summary_query(self, table):
        recon_limit = self.env.context.get('recon_limit')
        assert recon_limit
        partial_summary_alias = table._make_alias('partial_summary')
        table._query.add_join(
            kind='LEFT JOIN LATERAL',
            alias=partial_summary_alias,
            table=SQL("""(
                SELECT COALESCE(-SUM(partial.amount), 0) as amount_to_date,
                       COALESCE(ROUND(-SUM(partial.debit_amount_currency), curr.decimal_places), 0) AS amount_currency_to_date
                  FROM account_partial_reconcile partial
                  JOIN res_currency curr ON curr.id = partial.debit_currency_id
                 WHERE partial.debit_move_id = %(base_line_id)s
                   AND partial.max_date <= %(recon_limit)s
              GROUP BY curr.id
             UNION ALL
                SELECT COALESCE(SUM(partial.amount), 0) as amount_to_date,
                       COALESCE(ROUND(SUM(partial.credit_amount_currency), curr.decimal_places), 0) AS amount_currency_to_date
                  FROM account_partial_reconcile partial
                  JOIN res_currency curr ON curr.id = partial.credit_currency_id
                 WHERE partial.credit_move_id = %(base_line_id)s
                   AND partial.max_date <= %(recon_limit)s
              GROUP BY curr.id
                )""",
                recon_limit=recon_limit,
                base_line_id=table.id,
            ),
            condition=SQL("TRUE"),
        )
        return partial_summary_alias

    @api.depends_context('recon_limit')
    def _compute_sql_residual_at_date(self, table):
        if not self.env.context.get('recon_limit'):
            return table.amount_residual
        partial_summary_alias = self._join_partial_summary_query(table)
        return SQL(
            "(%(balance_field)s + COALESCE(%(partial_summary_amount_field)s, 0.0))",
            balance_field=table.balance,
            partial_summary_amount_field=partial_summary_alias.amount_to_date,
        )

    @api.depends_context('recon_limit')
    def _compute_sql_residual_currency_at_date(self, table):
        if not self.env.context.get('recon_limit'):
            return table.amount_residual_currency
        partial_summary_alias = self._join_partial_summary_query(table)
        return SQL(
            "%(balance_field)s + COALESCE(%(partial_summary_amount_field)s, 0.0)",
            balance_field=table.amount_currency,
            partial_summary_amount_field=partial_summary_alias.amount_currency_to_date,
        )

    @api.depends_context('recon_limit')
    def _compute_residual_at_date(self):
        query = self._search([('id', 'in', self.ids)])
        residuals_at_date = {
            line_id: (residual_at_date, residual_currency_at_date)
            for line_id, residual_at_date, residual_currency_at_date in self.env.execute_query(query.select(
                query.table.id,
                query.table.residual_at_date,
                query.table.residual_currency_at_date,
            ))
        }
        for aml in self:
            residual_at_date, residual_currency_at_date = residuals_at_date.get(aml.id, (0.0, 0.0))
            aml.residual_at_date = residual_at_date
            aml.residual_currency_at_date = residual_currency_at_date

    @api.depends('debit', 'credit', 'amount_currency', 'account_id', 'currency_id', 'company_id',
                 'matched_debit_ids', 'matched_credit_ids')
    def _compute_amount_residual(self):
        """ Computes the residual amount of a move line from a reconcilable account in the company currency and the line's currency.
            This amount will be 0 for fully reconciled lines, the original line amount
            for unreconciled lines, and something in-between for partially reconciled lines.
        """
        # Run the residual amount computation on all lines stored in the db. By
        # using _origin, new records (with a NewId) are excluded and the
        # computation works automagically for virtual onchange records as well.
        stored_lines = self._origin

        if stored_lines:
            self.env['account.partial.reconcile'].flush_model()
            self.env['res.currency'].flush_model(['decimal_places'])

            aml_ids = tuple(stored_lines.ids)
            self.env.cr.execute('''
                SELECT
                    part.debit_move_id AS line_id,
                    'debit' AS flag,
                    COALESCE(SUM(part.amount), 0.0) AS amount,
                    ROUND(SUM(part.debit_amount_currency), curr.decimal_places) AS amount_currency
                FROM account_partial_reconcile part
                JOIN res_currency curr ON curr.id = part.debit_currency_id
                WHERE part.debit_move_id IN %s
                GROUP BY part.debit_move_id, curr.decimal_places
                UNION ALL
                SELECT
                    part.credit_move_id AS line_id,
                    'credit' AS flag,
                    COALESCE(SUM(part.amount), 0.0) AS amount,
                    ROUND(SUM(part.credit_amount_currency), curr.decimal_places) AS amount_currency
                FROM account_partial_reconcile part
                JOIN res_currency curr ON curr.id = part.credit_currency_id
                WHERE part.credit_move_id IN %s
                GROUP BY part.credit_move_id, curr.decimal_places
            ''', [aml_ids, aml_ids])
            amounts_map = {
                (line_id, flag): (amount, amount_currency)
                for line_id, flag, amount, amount_currency in self.env.cr.fetchall()
            }
        else:
            amounts_map = {}

        for line in self:
            # Since this part could be call on 'new' records, 'company_currency_id'/'currency_id' could be not set.
            comp_curr = line.company_currency_id or self.env.company.currency_id
            foreign_curr = line.currency_id or comp_curr

            # Retrieve the amounts in both foreign/company currencies. If the record is 'new', the amounts_map is empty.
            debit_amount, debit_amount_currency = amounts_map.get((line._origin.id, 'debit'), (0.0, 0.0))
            credit_amount, credit_amount_currency = amounts_map.get((line._origin.id, 'credit'), (0.0, 0.0))

            # Subtract the values from the account.partial.reconcile to compute the residual amounts.
            line.amount_residual = comp_curr.round(line.balance - debit_amount + credit_amount)
            line.amount_residual_currency = foreign_curr.round(line.amount_currency - debit_amount_currency + credit_amount_currency)
            line.reconciled = (
                comp_curr.is_zero(line.amount_residual)
                and foreign_curr.is_zero(line.amount_residual_currency)
            )

    @api.depends('product_id', 'product_id.uom_id', 'product_id.uom_ids', 'product_id.extra_uom_ids')
    def _compute_allowed_uom_ids(self):
        for line in self:
            line.allowed_uom_ids = line.product_id._get_available_uoms()

    @api.depends('product_id')
    def _compute_product_uom_id(self):
        for line in self.filtered(lambda l: l.parent_state == 'draft'):
            # vendor bills should have the product purchase UOM
            if line.move_id.is_purchase_document():
                seller_ids = line.product_id.seller_ids._get_filtered_supplier(line.company_id, line.product_id, {'partner_id': line.partner_id})
                line.product_uom_id = seller_ids[:1].uom_id or line.product_id.uom_id
            else:
                line.product_uom_id = line.product_id.uom_id

    @api.depends('display_type')
    def _compute_quantity(self):
        for line in self:
            if line.display_type == 'product':
                line.quantity = line.quantity if line.quantity else 1
            else:
                line.quantity = False

    @api.depends('display_type')
    def _compute_sequence(self):
        seq_map = {
            'tax': 10000,
            'rounding': 11000,
            'payment_term': 12000,
        }
        for line in self:
            line.sequence = seq_map.get(line.display_type, 100)

    @api.depends('quantity', 'discount', 'price_unit', 'tax_ids', 'currency_id', 'document_tax_mode', 'extra_tax_data')
    def _compute_totals(self):
        """ Compute 'price_subtotal' / 'price_total' outside of `_sync_tax_lines` because those values must be visible for the
        user on the UI with draft moves and the dynamic lines are synchronized only when saving the record.
        """
        AccountTax = self.env['account.tax']
        for line in self:
            # TODO remove the need of cogs lines to have a price_subtotal/price_total
            if line.display_type not in ('product', 'cogs', 'non_deductible_product', 'non_deductible_product_total') or not line.move_id:
                line.price_total = line.price_subtotal = False
                continue

            company = line.company_id or self.env.company
            base_line = line.move_id._prepare_product_base_line_for_taxes_computation(line)
            AccountTax._add_tax_details_in_base_line(base_line, company)
            AccountTax._round_base_lines_tax_details([base_line], company)
            line.price_subtotal = base_line['tax_details']['total_excluded_currency']
            line.price_total = base_line['tax_details']['total_included_currency']

    @api.depends('product_id', 'product_uom_id')
    def _compute_price_unit(self):
        for line in self:
            if not line.product_id or line.display_type in ('line_section', 'line_subsection', 'line_note') or line.is_imported:
                continue
            if line.move_id.is_sale_document(include_receipts=True):
                document_type = 'sale'
            elif line.move_id.is_purchase_document(include_receipts=True):
                document_type = 'purchase'
            else:
                document_type = 'other'
            line.price_unit = line.product_id._get_tax_included_unit_price(
                line.move_id.company_id,
                line.move_id.currency_id,
                line.move_id.date,
                document_type,
                fiscal_position=line.move_id.fiscal_position_id,
                product_uom=line.product_uom_id,
                document_tax_mode=line.document_tax_mode,
            )

    @api.depends('product_id')
    def _compute_tax_ids(self):
        for line in self:
            if line.display_type in ('line_section', 'line_subsection', 'line_note', 'payment_term', 'cogs') or line.is_imported:
                continue
            # /!\ Don't remove existing taxes if there is no explicit taxes set on the account.
            account_taxes = line.account_id.sudo().tax_ids
            if line.product_id or (line.display_type != 'discount' and (account_taxes or not line.tax_ids)):
                line.tax_ids = line._get_computed_taxes()

    def _get_computed_taxes(self):
        self.ensure_one()

        if self.company_id.vat_disabled and self.move_id.is_sale_document(include_receipts=True):
            return self._get_default_taxes_on_vat_disabled()

        company_domain = self.env['account.tax']._check_company_domain(self.move_id.company_id)
        all_account_taxes = self.account_id.sudo().tax_ids
        if self.move_id.is_sale_document(include_receipts=True):
            # Out invoice.
            filtered_taxes_id = self.product_id.sudo().taxes_id.filtered_domain(company_domain)
            account_taxes = all_account_taxes.filtered(lambda tax: tax.type_tax_use == 'sale')
            tax_ids = filtered_taxes_id or account_taxes

            if not tax_ids and not self.product_id and self.env.context.get('from_invoice_tab') and not self.move_id.quick_edit_mode:
                tax_ids = self.company_id.account_sale_tax_id

        elif self.move_id.is_purchase_document(include_receipts=True):
            # In invoice.
            filtered_supplier_taxes_id = self.product_id.sudo().supplier_taxes_id.filtered_domain(company_domain)
            account_taxes = all_account_taxes.filtered(lambda tax: tax.type_tax_use == 'purchase')
            tax_ids = filtered_supplier_taxes_id or account_taxes
            # Default company purchase tax is intentionally omitted; the predictive billing system handles vendor bill tax suggestion.

        elif self.env.context.get('account_default_taxes'):
            tax_ids = all_account_taxes

        else:
            tax_ids = False if self.env.context.get('skip_computed_taxes') or self.move_id.is_entry() else all_account_taxes

        if self.company_id and tax_ids:
            tax_ids = tax_ids._filter_taxes_by_company(self.company_id)

        if tax_ids and self.move_id.fiscal_position_id:
            tax_ids = self.move_id.fiscal_position_id.map_tax(tax_ids)

        return tax_ids.with_env(self.env) if tax_ids else tax_ids

    def _get_default_taxes_on_vat_disabled(self):
        """
        Return the taxes that will be applied on invoices if company is not subject to VAT.
        Can be overridden by localisations to set taxes as per their requirements.
        """
        self.ensure_one()
        return self.company_id.account_sale_tax_id

    @api.depends('account_id', 'company_id')
    def _compute_discount_allocation_key(self):
        for line in self:
            if line.display_type == 'discount':
                line.discount_allocation_key = frozendict({
                    'account_id': line.account_id.id,
                    'move_id': line.move_id.id,
                    'currency_rate': line.currency_rate,
                })
            else:
                line.discount_allocation_key = False

    @api.depends(
        'account_id', 'company_id', 'currency_rate',
        'move_id.line_ids.account_id',
        'move_id.line_ids.discount',
        'move_id.line_ids.quantity',
        'move_id.line_ids.price_unit',
        'move_id.line_ids.tax_ids',
        'move_id.line_ids.analytic_distribution',
    )
    def _compute_discount_allocation_needed(self):
        def _get_discount_before_rounding(line):
            base_line = line.move_id._prepare_product_base_line_for_taxes_computation(line)
            base_line['discount'] = 0.0
            self.env['account.tax']._add_tax_details_in_base_line(base_line, line.company_id)
            price_subtotal = base_line['tax_details']['raw_total_excluded_currency']
            return line.move_id.direction_sign * price_subtotal * line.discount / 100

        # Round the cumulated discount per account, to avoid summing rounding errors.
        line2discounted_amount = {}
        cumulated_discounts = defaultdict(float)
        for line in self.move_id.line_ids:
            if not (
                line.display_type == 'product'
                and line.discount
                and (discount_allocation_account := line.move_id._get_discount_allocation_account())
                and line.account_id != discount_allocation_account
            ):
                continue
            group_key = (line.move_id, line.account_id)
            previous_amount_currency = line.currency_id.round(cumulated_discounts[group_key])
            cumulated_discounts[group_key] += _get_discount_before_rounding(line)
            cumulated_amount_currency = line.currency_id.round(cumulated_discounts[group_key])
            amount_currency = cumulated_amount_currency - previous_amount_currency
            amount = (
                line.company_currency_id.round(cumulated_amount_currency / line.currency_rate)
                - line.company_currency_id.round(previous_amount_currency / line.currency_rate)
            )
            if amount_currency or amount:
                line2discounted_amount[line] = [
                    (line.account_id, amount_currency, amount),
                    (discount_allocation_account, -amount_currency, -amount),
                ]

        distribution_totals = defaultdict(lambda: defaultdict(float))
        for line, discounted_amounts in line2discounted_amount.items():
            for account, _amount_currency, amount in discounted_amounts:
                for analytic_account_id, percentage in (line.analytic_distribution or {}).items():
                    weighted_amount = amount * percentage / 100
                    distribution_totals[frozendict({
                        'move_id': line.move_id.id,
                        'account_id': account.id,
                        'currency_rate': line.currency_rate,
                    })][analytic_account_id] += weighted_amount

        for line in self:
            line.discount_allocation_dirty = True
            if line not in line2discounted_amount:
                line.discount_allocation_needed = False
                continue

            discount_allocation_needed = {}
            for account, amount_currency, amount in line2discounted_amount[line]:
                key = frozendict({
                    'move_id': line.move_id.id,
                    'account_id': account.id,
                    'currency_rate': line.currency_rate,
                })
                dist = distribution_totals[key]
                total = sum(dist.values()) or 1  # avoid division by zero
                key_needed = frozendict({
                    'move_id': line.move_id._origin.id,
                    'account_id': account._origin.id,
                    'currency_rate': line.currency_rate,
                }) if not line.move_id.id else key
                discount_allocation_needed[key_needed] = frozendict({
                    'display_type': 'discount',
                    'name': _("Discount"),
                    'amount_currency': amount_currency,
                    'balance': amount,
                    'analytic_distribution': {
                        account_id: 100 * value / total
                        for account_id, value in dist.items()
                    }
                })
            line.discount_allocation_needed = list(discount_allocation_needed.items())

    @api.depends('tax_ids', 'account_id', 'company_id')
    def _compute_epd_key(self):
        for line in self:
            pay_term = line.move_id.invoice_payment_term_id
            if line.display_type == 'epd' and pay_term.early_discount and pay_term.early_pay_discount_computation == 'mixed':
                line.epd_key = frozendict({
                    'account_id': line.account_id.id,
                    'analytic_distribution': line.analytic_distribution,
                    'tax_ids': [Command.set(line.tax_ids.ids)],
                    'tax_tag_ids': [Command.set(line.tax_tag_ids.ids)],
                    'move_id': line.move_id.id,
                })
            else:
                line.epd_key = False

    @api.depends('move_id.needed_terms', 'account_id', 'analytic_distribution', 'tax_ids', 'tax_tag_ids', 'company_id', 'price_subtotal')
    def _compute_epd_needed(self):
        AccountTax = self.env['account.tax']
        self.epd_dirty = True
        self.epd_needed = False

        candidate_invoice_lines = self.filtered(lambda l: (
            l.move_id.invoice_payment_term_id.early_discount
            and l.display_type == 'product'
            and l.tax_ids
            and l.move_id.invoice_payment_term_id.early_pay_discount_computation == 'mixed'
        ))

        def grouping_function(base_line, tax_data):
            return {
                'account_id': base_line['account_id']._origin.id,
                'analytic_distribution': base_line['analytic_distribution'],
                'tax_ids': [Command.set([tax_data['tax'].id for tax_data in base_line['tax_details']['taxes_data']])],
            }

        def dispatch_exclude_function(base_line, tax_data):
            return not tax_data['tax']._can_be_discounted()

        result_per_invoice_line = {}
        for move in candidate_invoice_lines.move_id:
            company = move.company_id or self.env.company
            currency = move.currency_id or company.currency_id
            discount_percentage = move.invoice_payment_term_id.discount_percentage
            discount_percentage_name = f"{discount_percentage}%"
            percentage = discount_percentage / 100
            sign = move.direction_sign

            # Get the amounts for each invoice line.
            invoice_lines = move.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
            base_lines = [
                {
                    **move._prepare_product_base_line_for_taxes_computation(line),
                    '_invoice_line': line,
                }
                for line in invoice_lines
            ]
            AccountTax._add_tax_details_in_base_lines(base_lines, company)
            AccountTax._round_base_lines_tax_details(base_lines, company)

            # store the invoice line record
            for base_line in base_lines:
                base_line['_invoice_line'] = base_line['record']

            # Fixed taxes have to be excluded.
            base_lines = AccountTax._dispatch_taxes_into_new_base_lines(base_lines, company, dispatch_exclude_function)

            # Compute the total untaxed amount.
            base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(base_lines, grouping_function)
            values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
            for grouping_key, values in values_per_grouping_key.items():
                if not grouping_key:
                    continue

                # Compute the early payment discount total.
                epd_amount_currency = currency.round(sign * values['total_excluded_currency'] * percentage)
                epd_balance = company.currency_id.round(sign * values['total_excluded'] * percentage)

                # Distribute it on aggregated base_lines.
                grouping_key_line = frozendict({
                    'move_id': move._origin.id,
                    **grouping_key,
                    'display_type': 'epd',
                })
                grouping_key_counterpart = frozendict({
                    'move_id': move._origin.id,
                    'account_id': grouping_key['account_id'],
                    'analytic_distribution': grouping_key['analytic_distribution'],
                    'display_type': 'epd',
                })
                aggregated_base_lines = [
                    base_line
                    for base_line, _taxes_data in values['base_line_x_taxes_data']
                ]
                for base_line in aggregated_base_lines:
                    invoice_line = base_line['_invoice_line']
                    result_per_invoice_line[invoice_line._origin or invoice_line] = {
                        grouping_key_line: {
                            'name': _("Early Payment Discount (%s)", discount_percentage_name),
                            'amount_currency': 0.0,
                            'balance': 0.0,
                        },
                        grouping_key_counterpart: {
                            'name': _("Early Payment Discount (%s)", discount_percentage_name),
                            'amount_currency': 0.0,
                            'balance': 0.0,
                            'tax_ids': [Command.clear()],
                        },
                    }

                target_factors = [
                    {
                        'factor': base_line['tax_details']['raw_total_excluded_currency'],
                        'base_line': base_line,
                    }
                    for base_line in aggregated_base_lines
                ]
                amounts_to_distribute = AccountTax._distribute_delta_amount_smoothly(
                    precision_digits=currency.decimal_places,
                    delta_amount=epd_amount_currency,
                    target_factors=target_factors,
                )
                for target_factor, amount_to_distribute in zip(target_factors, amounts_to_distribute):
                    invoice_line = target_factor['base_line']['_invoice_line']
                    epd_needed = result_per_invoice_line[invoice_line._origin or invoice_line]
                    epd_needed[grouping_key_line]['amount_currency'] -= amount_to_distribute
                    epd_needed[grouping_key_counterpart]['amount_currency'] += amount_to_distribute

                amounts_to_distribute = AccountTax._distribute_delta_amount_smoothly(
                    precision_digits=company.currency_id.decimal_places,
                    delta_amount=epd_balance,
                    target_factors=target_factors,
                )
                for target_factor, amount_to_distribute in zip(target_factors, amounts_to_distribute):
                    invoice_line = target_factor['base_line']['_invoice_line']
                    epd_needed = result_per_invoice_line[invoice_line._origin or invoice_line]
                    epd_needed[grouping_key_line]['balance'] -= amount_to_distribute
                    epd_needed[grouping_key_counterpart]['balance'] += amount_to_distribute

        for invoice_line in candidate_invoice_lines:
            epd_needed = result_per_invoice_line[invoice_line._origin or invoice_line]
            invoice_line.epd_needed = list(epd_needed.items())

    @api.depends('move_id.move_type', 'balance', 'tax_repartition_line_id', 'tax_ids')
    def _compute_is_refund(self):
        for line in self:
            is_refund = False
            if line.move_id.is_refund():
                is_refund = True
            elif line.move_id.move_type == 'entry':
                if line.tax_repartition_line_id:
                    is_refund = line.tax_repartition_line_id.document_type == 'refund'
                else:
                    # If we have both purchase and sale taxes on a line (which can happen in bank rec).
                    # We choose invoice by default
                    tax_type = line.tax_ids.mapped('type_tax_use')
                    if 'sale' in tax_type and 'purchase' in tax_type:
                        is_refund = line.credit == 0
                    else:
                        tax_type = line.tax_ids[:1].type_tax_use
                        if (tax_type == 'sale' and line.credit == 0) or (tax_type == 'purchase' and line.debit == 0):
                            is_refund = True

                    if line.tax_ids and line.move_id.reversed_entry_id:
                        is_refund = not is_refund
            line.is_refund = is_refund

    @api.depends('date_maturity')
    def _compute_term_key(self):
        for line in self:
            if line.display_type == 'payment_term':
                line.term_key = frozendict({
                    'move_id': line.move_id._origin.id,
                    'date_maturity': fields.Date.to_date(line.date_maturity),
                    'discount_date': line.discount_date,
                })
            else:
                line.term_key = False

    @api.depends('account_id', 'partner_id', 'product_id')
    def _compute_analytic_distribution(self):
        cache = {}
        for line in self:
            if line.display_type == 'product' or not line.move_id.is_invoice(include_receipts=True):
                related_distribution = line._related_analytic_distribution()
                root_plans = self.env['account.analytic.account'].browse(
                    list({int(account_id) for ids in related_distribution for account_id in ids.split(',') if account_id.strip()})
                ).exists().root_plan_id

                arguments = frozendict(line._get_analytic_distribution_arguments(root_plans))
                if arguments not in cache:
                    cache[arguments] = self.env['account.analytic.distribution.model']._get_distribution(arguments)
                line.analytic_distribution = related_distribution | cache[arguments] or line.analytic_distribution

    def _get_analytic_distribution_arguments(self, root_plans):
        """
        Get arguments to determine analytic distribution.
        This function aims to be overridden by partner submodules
        :param root_plans: account.analytic.plan recordset
        :return: dict
        """
        arguments = {
            "product_id": self.product_id.id,
            "product_categ_id": self.product_id.categ_id.id,
            "partner_id": self.partner_id.id,
            "partner_category_id": self.partner_id.category_id.ids,
            "account_prefix": self.account_id.code,
            "company_id": self.company_id.id,
            "related_root_plan_ids": root_plans,
        }
        return arguments

    @api.depends('discount_date', 'date_maturity')
    def _compute_payment_date(self):
        for line in self:
            line.payment_date = line.discount_date if line.discount_date and date.today() <= line.discount_date else line.date_maturity

    @api.depends('matched_debit_ids', 'matched_credit_ids')
    def _compute_exchange_move(self):
        for line in self:
            line.exchange_move_ids = (line.matched_debit_ids | line.matched_credit_ids).exchange_move_id

    def _compute_sql_payment_date(self, table):
        return SQL("""
            CASE
                WHEN %(discount_date)s IS NOT NULL AND %(today)s <= %(discount_date)s THEN %(discount_date)s
                ELSE %(date_maturity)s
            END""",
            today=fields.Date.context_today(self),
            discount_date=table.discount_date,
            date_maturity=table.date_maturity,
        )

    @api.depends('matched_debit_ids', 'matched_credit_ids')
    def _compute_reconciled_lines_ids(self):
        accessible_lines = set((self.matched_debit_ids.debit_move_id + self.matched_credit_ids.credit_move_id)._filtered_access('read'))
        for line in self:
            line.reconciled_lines_ids = (line.matched_debit_ids.debit_move_id + line.matched_credit_ids.credit_move_id).filtered(accessible_lines.__contains__)
            line.first_reconciled_lines_id = line.reconciled_lines_ids[:1]
            line.count_reconciled_lines = len(line.reconciled_lines_ids)

    @api.depends('reconciled_lines_ids', 'matched_debit_ids', 'matched_credit_ids')
    def _compute_reconciled_lines_excluding_exchange_diff_ids(self):
        for line in self:
            excluded_ids = (line.matched_debit_ids + line.matched_credit_ids).exchange_move_id.line_ids
            line.sudo().reconciled_lines_excluding_exchange_diff_ids = line.reconciled_lines_ids - excluded_ids
            line.first_reconciled_lines_excluding_exchange_diff_id = line.reconciled_lines_excluding_exchange_diff_ids[:1]
            line.count_reconciled_lines_excluding_exchange_diff = len(line.reconciled_lines_excluding_exchange_diff_ids)

    def _compute_parent_id(self):
        parent_id_vals_to_lines = defaultdict(list)
        for move, lines in self.grouped('move_id').items():
            if not move:
                parent_id_vals_to_lines[False].extend(lines._ids)
                continue
            last_section = False
            last_sub = False
            for line in move.line_ids.sorted('sequence'):
                if line.display_type == 'line_section':
                    last_section = line
                    value = False
                    last_sub = False
                elif line.display_type == 'line_subsection':
                    value = last_section
                    last_sub = line
                elif line.display_type in {'line_note', 'product'}:
                    value = last_sub or last_section
                else:
                    value = False
                parent_id_vals_to_lines[value].append(line.id)

        for val, record_ids in parent_id_vals_to_lines.items():
            # We don't want to update parent_id of lines outside of the current recordset (self)
            # as it would trigger unwanted recompute recursion on records outside the protected compute batch.
            (self.browse(record_ids) & self).parent_id = val

    @api.depends('journal_id.type')
    def _compute_no_followup(self):
        for aml in self:
            aml.no_followup = aml.journal_id.type == 'general'

    def _inverse_no_followup(self):
        # If one line of an invoice gets excluded from or included in the follow up report, we want all
        # payable/receivable lines of that invoice to do the same.
        for aml in self:
            move = aml.move_id
            if move.is_invoice():
                move.no_followup = aml.no_followup

    def _search_payment_date(self, operator, value):
        # FIXME this is not in line with the compute method! (it could be removed)
        if operator == 'in':
            # recursive call with operator '='
            return Domain.OR(self._search_payment_date('=', v) for v in value)
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        if operator == '=':
            operator = '<='
        return [
                '|',
                '|',
                '&', ('discount_date', '>=', str(date.today())), ('discount_date', operator, value),
                '&', ('discount_date', '<', str(date.today())), ('date_maturity', operator, value),
                '&', ('discount_date', '=', False), ('date_maturity', operator, value),
            ]

    def action_payment_items_register_payment(self):
        return self.action_register_payment(ctx={'default_group_payment': True})

    def action_register_payment(self, ctx=None):
        ''' Open the account.payment.register wizard to pay the selected journal items.
        :return: An action opening the account.payment.register wizard.
        '''
        context = {
            'active_model': 'account.move.line',
            'active_ids': self.ids,
        }
        if ctx:
            context.update(ctx)
        return {
            'name': _('Pay'),
            'res_model': 'account.payment.register',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'context': context,
            'target': 'new',
            'type': 'ir.actions.act_window',
        }

    # -------------------------------------------------------------------------
    # INVERSE METHODS
    # -------------------------------------------------------------------------

    @api.onchange('partner_id')
    def _inverse_partner_id(self):
        self._conditional_add_to_compute('account_id', lambda line: (
            line.display_type == 'payment_term'  # recompute based on settings
        ))

    @api.onchange('product_id')
    def _inverse_product_id(self):
        # Store the current label of the product with the lines, see `MoveLineNameField`.
        for line in self.filtered(lambda line: not line.move_id.inalterable_hash):
            product = line.product_id.with_context(lang=line.move_id._get_lang())
            product_label = product.with_context(display_default_code=True).display_name
            product_name = product.with_context(display_default_code=False).display_name
            if product_label != product_name and product_label.endswith(product_name):
                # Mark the end of the internal reference, to display the label without it.
                product_label = product_label.removesuffix(product_name) + DEFAULT_CODE_MARKER + product_name
            self._fields['name'].set_product_label(line, product_label or None)

        if self.product_id or not self.account_id:
            self._conditional_add_to_compute('account_id', lambda line: (
                line.display_type == 'product' and line.move_id.is_invoice(True)
            ))

    # TODO: delete in master
    @api.onchange('amount_currency', 'currency_id')
    def _inverse_amount_currency(self):
        for line in self:
            if line.currency_id == line.company_id.currency_id and line.balance != line.amount_currency:
                line.balance = line.amount_currency
            elif (
                line.currency_id != line.company_id.currency_id
                and not line.move_id.is_invoice(True)
                and not self.env.is_protected(self._fields['balance'], line)
            ):
                line.balance = line.company_id.currency_id.round(line.amount_currency / line.currency_rate)

    @api.onchange('debit')
    def _inverse_debit(self):
        for line in self:
            line.is_storno = line.debit < 0
            if line.debit:
                line.credit = 0
            line.balance = line.debit - line.credit

    @api.onchange('credit')
    def _inverse_credit(self):
        for line in self:
            line.is_storno = line.credit < 0
            if line.credit:
                line.debit = 0
            line.balance = line.debit - line.credit

    def _inverse_analytic_distribution(self):
        """ Unlink and recreate analytic_lines when modifying the distribution."""
        if self.env.context.get('skip_analytic_sync'):
            return
        lines_to_modify = self.env['account.move.line'].browse([
            line.id for line in self if line.parent_state == "posted"
        ]).with_context(skip_analytic_sync=True)
        old_distributions = dict(self.env.execute_query(SQL(
            "SELECT id, analytic_distribution FROM account_move_line WHERE id = ANY(%s)",
            self.ids,
        )))
        for line in self:
            line.analytic_distribution = self._merge_distribution(
                old_distribution=old_distributions.get(line._origin.id) or {},
                new_distribution=line.analytic_distribution or {},
            )
        lines_to_modify.analytic_line_ids.unlink()
        lines_to_modify._create_analytic_lines()

    @api.onchange('account_id')
    def _inverse_account_id(self):
        self._inverse_analytic_distribution()
        self._conditional_add_to_compute('tax_ids', lambda line: (
            line.account_id.sudo().tax_ids.filtered(lambda tax: tax.company_id == line.company_id)
            and not line.product_id.sudo().taxes_id.filtered(lambda tax: tax.company_id == line.company_id)
        ))

    def _inverse_reconciled_lines_ids(self):
        self._reconcile_plan([
            line + line.reconciled_lines_ids
            for line in self.filtered('reconciled_lines_ids')
        ])

    # -------------------------------------------------------------------------
    # CONSTRAINT METHODS
    # -------------------------------------------------------------------------

    def _check_constrains_account_id_journal_id(self):
        # Avoid using api.constrains for fields journal_id and account_id as in case of a write on
        # account move and account move line in the same operation, the check would be done
        # before all write are complete, causing a false positive
        for line in self.filtered(lambda x: x.display_type not in ('line_section', 'line_subsection', 'line_note')):
            account = line.account_id
            journal = line.move_id.journal_id

            if not (account.active or line.is_imported or self.env.context.get('skip_account_deprecation_check')):
                raise UserError(_('The account %(name)s (%(code)s) is archived.', name=account.name, code=account.code))

            account_currency = account.currency_id
            if account_currency and account_currency != line.company_currency_id and account_currency != line.currency_id:
                raise UserError(_('The account selected on your journal entry forces to provide a secondary currency. You should remove the secondary currency on the account.'))

            if account in (journal.default_account_id, journal.suspense_account_id):
                continue

    @api.constrains('account_id', 'tax_ids', 'tax_line_id', 'reconciled')
    def _check_off_balance(self):
        for line in self.move_id.line_ids:
            if line.account_id.account_type == 'off_balance':
                if any(a.account_type != line.account_id.account_type for a in line.move_id.line_ids.account_id):
                    raise UserError(_('If you want to use "Off-Balance Sheet" accounts, all the accounts of the journal entry must be of this type'))
                if line.tax_ids or line.tax_line_id:
                    raise UserError(_('You cannot use taxes on lines with an Off-Balance account'))
                if line.reconciled:
                    raise UserError(_('Lines from "Off-Balance Sheet" accounts cannot be reconciled'))

    @api.constrains('account_id', 'display_type')
    def _check_payable_receivable(self):
        for line in self:
            account_type = line.account_id.account_type
            if line.move_id.is_sale_document(include_receipts=True):
                if account_type == 'liability_payable':
                    raise UserError(self.env._("Account '%s' is of payable type, but is used in a sale operation.", line.account_id.display_name))
                if (line.display_type == 'payment_term') and (account_type != 'asset_receivable'):
                    raise UserError(self.env._("Account '%s' used for receivable line is not of receivable type. Check if the account type is correct.", line.account_id.display_name))
                if (line.display_type != 'payment_term') and (account_type == 'asset_receivable'):
                    raise UserError(self.env._("Any journal item on '%s' (Receivable) must have a due date.", line.account_id.display_name))
            if line.move_id.is_purchase_document(include_receipts=True):
                if account_type == 'asset_receivable':
                    raise UserError(self.env._("Account '%s' is of receivable type, but is used in a purchase operation.", line.account_id.display_name))
                if (line.display_type == 'payment_term') and (account_type != 'liability_payable'):
                    raise UserError(self.env._("Account '%s' used for payable line is not of payable type. Check if the account type is correct.", line.account_id.display_name))
                if (line.display_type != 'payment_term') and (account_type == 'liability_payable'):
                    raise UserError(self.env._("Any journal item on '%s' (Payable) must have a due date.", line.account_id.display_name))

    def _affect_tax_report(self):
        self.ensure_one()
        return self.tax_ids or self.tax_line_id or self.tax_tag_ids.filtered(lambda x: x.applicability == "taxes")

    def _check_tax_lock_date(self):
        for line in self:
            move = line.move_id
            if move.state != 'posted':
                continue
            violated_lock_dates = move.company_id._get_lock_date_violations(
                move.date,
                fiscalyear=False,
                sale=False,
                purchase=False,
                tax=True,
                hard=True,
            )
            if violated_lock_dates and line._affect_tax_report():
                raise UserError(_("The operation is refused as it would impact an already issued tax statement. "
                                  "Please change the journal entry date or the following lock dates to proceed: %(lock_date_info)s.",
                                  lock_date_info=self.env['res.company']._format_lock_dates(violated_lock_dates)))
        return True

    def _check_reconciliation(self):
        for line in self.filtered(lambda x: x.parent_state == 'posted'):
            if line.matched_debit_ids or line.matched_credit_ids:
                raise UserError(_("You cannot do this modification on a reconciled journal entry. "
                                  "You can just change some non legal fields or you must unreconcile first.\n"
                                  "Journal Entry (id): %(entry)s (%(id)s)", entry=line.move_id.name, id=line.move_id.id))

    @api.constrains('tax_ids', 'tax_repartition_line_id')
    def _check_caba_non_caba_shared_tags(self):
        """ When mixing cash basis and non cash basis taxes, it is important
        that those taxes don't share tags on the repartition creating
        a single account.move.line.

        Shared tags in this context cannot work, as the tags would need to
        be present on both the invoice and cash basis move, leading to the same
        base amount to be taken into account twice; which is wrong.This is
        why we don't support that. A workaround may be provided by the use of
        a group of taxes, whose children are type_tax_use=None, and only one
        of them uses the common tag.

        Note that taxes of the same exigibility are allowed to share tags.
        """
        def get_base_repartition(base_aml, taxes):
            if not taxes:
                return self.env['account.tax.repartition.line']

            is_refund = base_aml.is_refund
            repartition_field = is_refund and 'refund_repartition_line_ids' or 'invoice_repartition_line_ids'
            return taxes.mapped(repartition_field)

        for aml in self:
            caba_taxes = aml.tax_ids.filtered(lambda x: x.tax_exigibility == 'on_payment')
            non_caba_taxes = aml.tax_ids - caba_taxes

            caba_base_tags = get_base_repartition(aml, caba_taxes).filtered(lambda x: x.repartition_type == 'base').tag_ids
            non_caba_base_tags = get_base_repartition(aml, non_caba_taxes).filtered(lambda x: x.repartition_type == 'base').tag_ids

            common_tags = caba_base_tags & non_caba_base_tags

            if not common_tags:
                # When a tax is affecting another one with different tax exigibility, tags cannot be shared either.
                tax_tags = aml.tax_repartition_line_id.tag_ids
                comparison_tags = non_caba_base_tags if aml.tax_repartition_line_id.tax_id.tax_exigibility == 'on_payment' else caba_base_tags
                common_tags = tax_tags & comparison_tags

            if common_tags:
                raise ValidationError(_("Taxes exigible on payment and on invoice cannot be mixed on the same journal item if they share some tag."))

    @api.constrains('matching_number', 'matched_debit_ids', 'matched_credit_ids', 'full_reconcile_id')
    def _constrains_matching_number(self):
        for line in self:
            if line.matching_number:
                if not re.match(r'^((P?\d+)|(I.+))$', line.matching_number):
                    raise Exception("Invalid matching number format")
                elif line.matching_number.startswith('I') and (line.matched_debit_ids or line.matched_credit_ids):
                    raise ValidationError(_("A temporary number can not be used in a real matching"))
                elif line.matching_number.startswith('P') and not (line.matched_debit_ids or line.matched_credit_ids):
                    raise Exception("Should have partials")
                elif line.matching_number.startswith('P') and line.full_reconcile_id:
                    raise Exception("Should not be partial number")
                elif line.matching_number.isdecimal() and not line.full_reconcile_id:
                    raise Exception("Should not be full number")
                elif line.full_reconcile_id and line.matching_number != str(line.full_reconcile_id.id):
                    raise Exception("Matching number should be the full reconcile")
            elif line.matched_debit_ids or line.matched_credit_ids:
                raise Exception("Should have number")

    @api.constrains('deductible_percentage')
    def _constrains_deductible_percentage(self):
        for line in self:
            if not line.move_id.is_purchase_document(include_receipts=True) and float_compare(line.deductible_percentage, 1, precision_digits=4):
                raise ValidationError(_("Only vendor bills allow for deductibility of product/services."))
            if line.deductible_percentage < 0 or line.deductible_percentage > 1:
                raise ValidationError(_("The deductibility percentage must be between 0% and 100%"))

    # -------------------------------------------------------------------------
    # CRUD/ORM
    # -------------------------------------------------------------------------

    @api.model
    def _get_default_read_fields(self):
        weirdos = {'term_key', 'epd_key', 'epd_needed', 'discount_allocation_key', 'discount_allocation_needed'}
        return [fname for fname in self.fields_get(attributes=()) if fname not in weirdos]

    def read(self, fields=None, load='_classic_read'):
        fields = fields or self._get_default_read_fields()
        return super().read(fields, load)

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None, **read_kwargs):
        fields = fields or self._get_default_read_fields()
        return super().search_read(domain, fields, offset, limit, order, **read_kwargs)

    def invalidate_model(self, fnames=None, flush=True):
        # Invalidate cache of related moves
        if fnames is None or 'move_id' in fnames:
            field = self._fields['move_id']
            field_cache = field._get_cache(self.env)
            move_ids = {id_ for id_ in field_cache.values() if id_}
            if move_ids:
                self.env['account.move'].browse(move_ids).invalidate_recordset()
        return super().invalidate_model(fnames, flush)

    def invalidate_recordset(self, fnames=None, flush=True):
        # Invalidate cache of related moves
        if fnames is None or 'move_id' in fnames:
            field = self._fields['move_id']
            field_cache = field._get_cache(self.env)
            line_ids = set(self._ids)
            move_ids = {id_ for line_id, id_ in field_cache.items() if line_id in line_ids and id_}
            if move_ids:
                self.env['account.move'].browse(move_ids).invalidate_recordset()
        return super().invalidate_recordset(fnames, flush)

    @api.model
    def _search(self, domain, *args, **kwargs):
        # To enable computing the residual_at_date, the recon_limit date needs to be included in the context
        contextualized = self
        if recon_limit := self._get_recon_limit_from_domain(domain):
            contextualized = contextualized.with_context(recon_limit=recon_limit)
        return super(AccountMoveLine, contextualized)._search(domain, *args, **kwargs)

    @api.model
    def search_fetch(self, domain, field_names=None, offset=0, limit=None, order=None):
        def to_tuple(t):
            return tuple(map(to_tuple, t)) if isinstance(t, (list, tuple, Domain)) else t
        order = (order or self._order)
        if not re.search(r'\bid\b', order):
            # Make an explicit order because we will need to reverse it
            order += ', id'
        # Add the domain and order by in order to compute the cumulated balance in _compute_cumulated_balance
        contextualized = self.with_context(
            domain_cumulated_balance=to_tuple(domain or []),
            order_cumulated_balance=order,
        )
        if recon_limit := contextualized._get_recon_limit_from_domain(domain):
            contextualized = contextualized.with_context(recon_limit=recon_limit)
        return super(AccountMoveLine, contextualized).search_fetch(domain, field_names, offset, limit, order)

    def _get_recon_limit_from_domain(self, domain):
        for condition in Domain(domain).optimize_dynamic(self).iter_conditions():
            match condition.field_expr, condition.operator, condition.value:
                case 'open_on', '<=', date() as recon_limit:
                    return recon_limit
                case 'open_on', '<', date() as recon_limit:
                    return fields.Date.add(recon_limit, days=-1)
                case 'open_on', 'in', _ as recon_limit_collection:
                    return max(recon_limit_collection)
        return None

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        quick_encode_suggestion = self.env.context.get('quick_encoding_vals')
        if quick_encode_suggestion and self.env.context.get('default_display_type') not in ('line_section', 'line_subsection', 'line_note'):
            defaults['account_id'] = quick_encode_suggestion['account_id']
            defaults['price_unit'] = quick_encode_suggestion['price_unit']
            defaults['tax_ids'] = [Command.set(quick_encode_suggestion['tax_ids'])]
        elif (
            (journal := self.env['account.journal'].browse(self.env.context.get('journal_id')))
            and journal.type not in ('sale', 'purchase')
            and journal.default_account_id):
            defaults['account_id'] = journal.default_account_id.id
        return defaults

    def _sanitize_vals(self, vals):
        if 'debit' in vals or 'credit' in vals:
            vals = vals.copy()

            # This is used for negative amounts in debit/credit for manual inputs (to stay in same debit/credit as input)
            if vals.get('move_id') and self.env['account.move'].browse(vals['move_id']).company_id.account_storno:
                vals['is_storno'] = vals.get('is_storno', False) or (vals.get('debit', 0) < 0 or vals.get('credit', 0) < 0)

            debit = vals.pop('debit', 0)
            credit = vals.pop('credit', 0)
            if 'balance' not in vals:
                vals['balance'] = debit - credit
        if (
            vals.get('matching_number')
            and not vals['matching_number'].startswith('I')
            and not self.env.context.get('skip_matching_number_check')
        ):
            vals['matching_number'] = f"I{vals['matching_number']}"

        return vals

    def _prepare_create_values(self, vals_list):
        result_vals_list = super()._prepare_create_values(vals_list)
        for init_vals, res_vals in zip(vals_list, result_vals_list):
            # Allow computing the balance based on the amount_currency if it wasn't specified in the create vals.
            if (
                'amount_currency' in init_vals
                and 'balance' not in init_vals
                and 'debit' not in init_vals
                and 'credit' not in init_vals
            ):
                res_vals.pop('balance', 0)
                res_vals.pop('debit', 0)
                res_vals.pop('credit', 0)

            if res_vals['display_type'] in ('line_section', 'line_subsection', 'line_note'):
                res_vals.pop('account_id')

        return result_vals_list

    @contextmanager
    def _sync_invoice(self, container):
        if container['records'].env.context.get('skip_invoice_line_sync'):
            yield
            return  # avoid infinite recursion

        def existing():
            return {
                line: {
                    'amount_currency': line.currency_id.round(line.amount_currency),
                    'balance': line.company_id.currency_id.round(line.balance),
                    'currency_rate': line.currency_rate,
                    'price_subtotal': line.currency_id.round(line.price_subtotal),
                    'move_type': line.move_id.move_type,
                } for line in container['records'].with_context(
                    skip_invoice_line_sync=True,
                ).filtered(lambda l: l.move_id.is_invoice(True))
            }

        def changed(fname):
            return line not in before or before[line][fname] != after[line][fname]

        before = existing()
        yield
        after = existing()
        for line in after:
            if (
                (changed('balance') or changed('move_type'))
                 and not self.env.is_protected(self._fields['amount_currency'], line)
                 and (not changed('amount_currency') or (line not in before and not line.amount_currency))
                 and line.currency_id == line.company_id.currency_id
            ):
                line.amount_currency = line.balance
            if (
                (changed('amount_currency') or changed('currency_rate') or changed('move_type'))
                and not self.env.is_protected(self._fields['balance'], line)
                and (not changed('balance') or (line not in before and not line.balance))
            ):
                balance = line.company_id.currency_id.round(line.amount_currency / line.currency_rate)
                line.balance = balance

        # Since this method is called during the sync, inside of `create`/`write`, these fields
        # already have been computed and marked as so. But this method should re-trigger it since
        # it changes the dependencies.
        self.env.add_to_compute(self._fields['debit'], container['records'])
        self.env.add_to_compute(self._fields['credit'], container['records'])

    @api.model_create_multi
    def create(self, vals_list):
        moves = self.env['account.move'].browse({vals['move_id'] for vals in vals_list})
        container = {'records': self}
        move_container = {'records': moves}
        with moves._check_balanced(move_container),\
             ExitStack() as exit_stack,\
             self.env.protecting(self.env['account.move']._get_protected_vals({}, moves)), \
             moves._sync_dynamic_lines(move_container),\
             self._sync_invoice(container):
            lines = super().create([self._sanitize_vals(vals) for vals in vals_list])
            exit_stack.enter_context(self.env.protecting([protected for vals, line in zip(vals_list, lines) for protected in self.env['account.move']._get_protected_vals(vals, line)]))
            container['records'] = lines

        if self.env.context.get('ignore_tax_lock_date') is not _ignore_tax_lock_date:
            lines._check_tax_lock_date()

        # Log changes to move lines on each move
        if not self._track_disabled():
            tracked_fnames = [f for f in self._track_get_fields() if not self._fields[f].related]
            empty_line = self.browse()  # all falsy fields
            for line in lines.filtered(lambda line: line.move_id.posted_before):
                line.move_id._track_record(
                    line,
                    tracked_fnames,
                    initial_values={line.id: {fname: empty_line[fname] for fname in tracked_fnames}},
                    body=_("Journal Item %s created", line._get_html_link(title=f"#{line.id}")),
                )

        lines.move_id._synchronize_business_models(['line_ids'])
        # Remove analytic lines created for draft AMLs, after analytic_distribution has been updated
        lines.filtered(lambda l: l.parent_state == 'draft').analytic_line_ids.with_context(skip_analytic_sync=True).unlink()
        return lines

    def write(self, vals):
        if not vals:
            return True
        protected_fields = self._get_lock_date_protected_fields()
        account_to_write = self.env['account.account'].browse(vals['account_id']) if 'account_id' in vals else None

        # Check writing a archived account.
        if account_to_write and not account_to_write.active:
            raise UserError(_('You cannot use an archived account.'))

        inalterable_fields = set(self._get_integrity_hash_fields()).union({'inalterable_hash'})
        hashed_moves = self.move_id.filtered('inalterable_hash')
        violated_fields = set(vals) & inalterable_fields
        if hashed_moves and violated_fields:
            if hashed_moves.company_id == self.env.company:
                entries = '\n'.join(hashed_moves.mapped('name'))
            else:
                entries = '\n'.join(
                    f"{company.name}: {', '.join(moves.mapped('name'))}"
                    for company, moves in hashed_moves.grouped('company_id').items()
                )
            raise UserError(_(
                "You cannot edit the following fields: %(fields)s.\n"
                "The following entries are already hashed:\n%(entries)s",
                fields=[f['string'] for f in self.fields_get(violated_fields).values()],
                entries=entries,
            ))

        line_to_write = self
        vals = self._sanitize_vals(vals)
        matching2lines = None  # lazy cache
        lines_to_unreconcile = self.env['account.move.line']
        st_lines_to_unreconcile = self.env['account.bank.statement.line']
        tax_lock_check_ids = []
        for line in self:
            if not any(self.env['account.move']._field_will_change(line, vals, field_name) for field_name in vals):
                line_to_write -= line
                continue

            if line.parent_state == 'posted' and any(self.env['account.move']._field_will_change(line, vals, field_name) for field_name in ('tax_ids', 'tax_line_id')):
                raise UserError(_('You cannot modify the taxes related to a posted journal item, you should reset the journal entry to draft to do so.'))

            # Check the lock date.
            if line.parent_state == 'posted' and any(self.env['account.move']._field_will_change(line, vals, field_name) for field_name in protected_fields['fiscal']):
                line.move_id._check_fiscal_lock_dates()

            # Check the tax lock date.
            if line.parent_state == 'posted' and any(self.env['account.move']._field_will_change(line, vals, field_name) for field_name in protected_fields['tax']):
                tax_lock_check_ids.append(line.id)

            # Break the reconciliation.
            if (
                line.matching_number
                and (changing_fields := {
                    field_name
                    for field_name in protected_fields['reconciliation']
                    if self.env['account.move']._field_will_change(line, vals, field_name)
                })
            ):
                matching2lines = self._reconciled_by_number() if matching2lines is None else matching2lines
                if (
                    # allow changing the account on all the lines of a reconciliation together
                    changing_fields - {'account_id'}
                    or not all(reconciled_line in self for reconciled_line in matching2lines[line.matching_number])
                ):
                    lines_to_unreconcile += line
                    st_lines_to_unreconcile += (line.matched_debit_ids.debit_move_id + line.matched_credit_ids.credit_move_id).statement_line_id

            # A draft invoice must not stay reconciled with lines of another commercial partner
            # once its partner changes.
            if (
                line.matching_number
                and line.parent_state == 'draft'
                and line.move_id.is_invoice(include_receipts=True)
                and self.env['account.move']._field_will_change(line, vals, 'partner_id')
            ):
                new_commercial_partner = self.env['res.partner'].browse(vals['partner_id']).commercial_partner_id
                partials = line.matched_debit_ids + line.matched_credit_ids
                counterparts = (partials.debit_move_id | partials.credit_move_id) - line
                if counterparts.partner_id.commercial_partner_id - new_commercial_partner:
                    lines_to_unreconcile += line
                    st_lines_to_unreconcile += counterparts.statement_line_id

        lines_to_unreconcile.remove_move_reconcile()
        for st_line in st_lines_to_unreconcile:
            try:
                st_line.move_id._check_fiscal_lock_dates()
                st_line.move_id.line_ids._check_tax_lock_date()
            except UserError:
                st_lines_to_unreconcile -= st_line
        if st_lines_to_unreconcile:
            st_lines_to_unreconcile.action_undo_reconciliation()

        self.browse(tax_lock_check_ids)._check_tax_lock_date()

        move_container = {'records': self.move_id}
        with self.move_id._check_balanced(move_container),\
             self.env.protecting(self.env['account.move']._get_protected_vals(vals, self)),\
             self.move_id._sync_dynamic_lines(move_container),\
             self._sync_invoice({'records': self}):
            self = line_to_write
            if not self:
                return True

            # Log changes to move lines on each move
            if not self._track_disabled():
                tracked_fnames = [f for f in self._track_get_fields() if not self._fields[f].related]
                for line in self.filtered(lambda l: l.move_id.posted_before):  # Only lines with posted once move.
                    line.move_id._track_record(line, tracked_fnames, body=_("Journal Item %s updated", line._get_html_link(title=f"#{line.id}")))

            result = super().write(vals)

            self.move_id._synchronize_business_models(['line_ids'])
            if any(field in vals for field in ['account_id', 'currency_id']):
                self._check_constrains_account_id_journal_id()

            # double check modified lines in case a tax field was changed on a line that didn't previously affect tax
            self.browse(tax_lock_check_ids)._check_tax_lock_date()

            if 'analytic_line_ids' in vals:
                self.filtered(lambda l: l.parent_state == 'draft').analytic_line_ids.with_context(skip_analytic_sync=True).unlink()

        return result

    def _parse_flush_fnames(self, fnames):
        if fnames and {'balance', 'amount_currency'} & set(fnames):
            # flush the amount currency to avoid triggering check_amount_currency_balance_sign
            fnames = {'balance', 'amount_currency'} | set(fnames)
        return fnames

    def flush_recordset(self, fnames=None):
        return super().flush_recordset(self._parse_flush_fnames(fnames))

    def flush_model(self, fnames=None):
        return super().flush_model(self._parse_flush_fnames(fnames))

    def _valid_field_parameter(self, field, name):
        # EXTENDS models
        return name == 'tracking' or super()._valid_field_parameter(field, name)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_posted(self):
        # Prevent deleting lines on posted entries
        if not self.env.context.get('force_delete'):
            non_zero_lines = self.filtered(lambda l: l.balance or l.amount_currency)
            restricted = non_zero_lines.move_id.filtered(lambda m: m.state == 'posted')
            if restricted:
                raise UserError(_("You can't delete a posted journal item. Don’t play games with your accounting records; reset the journal entry to draft before deleting it."))

    @api.ondelete(at_uninstall=False)
    def _prevent_automatic_line_deletion(self):
        if not self.env.context.get('dynamic_unlink'):
            for line in self:
                if line.display_type == 'tax' and line.move_id.line_ids.tax_ids:
                    raise ValidationError(_(
                        "You cannot delete a tax line as it would impact the tax report"
                    ))
                elif line.display_type == 'payment_term':
                    raise ValidationError(_(
                        "You cannot delete a payable/receivable line as it would not be consistent "
                        "with the payment terms"
                    ))

    @api.ondelete(at_uninstall=False)  # Hashed entres are legally required to not be deleted.
    def _except_hashed_entry_lines(self):
        """ Lines belonginig to a hashed (locked) entry should not be allowed to be deleted in order to protect the
        hash chain.
        """
        for line in self:
            if line.move_id.inalterable_hash:
                raise UserError(_('You cannot delete journal items belonging to a locked journal entry.'))

    def unlink(self):
        if not self:
            return True

        self.remove_move_reconcile()

        # Check the lock date. (Only relevant if the move is posted and non zero lines)
        non_zero_lines = self.filtered(lambda l: l.balance or l.amount_currency)

        # Lock dates
        if self.env.context.get('ignore_tax_lock_date') is not _ignore_tax_lock_date:
            moves_to_check = non_zero_lines.move_id.filtered(lambda m: m.state == 'posted')
            moves_to_check._check_fiscal_lock_dates()
            self._check_tax_lock_date()

        if not self._track_disabled():
            # Log changes to move lines on each move
            tracked_fnames = [f for f in self._track_get_fields() if not self._fields[f].related]
            empty_line = self.browse()  # all falsy fields
            for line in self.filtered(lambda l: l.move_id.posted_before):  # Only lines with posted once move.
                line.move_id._track_record(
                    line,
                    track_fnames=tracked_fnames,
                    end_values={line.id: {fname: empty_line[fname] for fname in tracked_fnames}},
                    body=_("Journal Item %s deleted", line._get_html_link(title=f"#{line.id}")),
                )
                # fire now: one track / line, and avoid spurious issues with unlink
                line._track_finalize()

        move_container = {'records': self.move_id}
        with self.move_id._check_balanced(move_container),\
             self.move_id._sync_dynamic_lines(move_container):
            res = super().unlink()

        return res

    @api.model
    def _format_aml_name(self, line_name, move_ref, move_name=None):
        ''' Format the display of an account.move.line record. As its very costly to fetch the account.move.line
        records, only line_name, move_ref, move_name are passed as parameters to deal with sql-queries more easily.

        :param line_name:   The name of the account.move.line record.
        :param move_ref:    The reference of the account.move record.
        :param move_name:   The name of the account.move record.
        :return:            The formatted name of the account.move.line record.
        '''
        names = []
        if move_name and move_name != '/':
            names.append(move_name)
        if move_ref and move_ref != '/':
            names.append(f"({move_ref})")
        if line_name and line_name not in ['/', move_name, f"{move_ref} - {move_name}", move_ref]:
            names.append(line_name)
        name = ' '.join(names)
        return name or _('Draft Entry')

    @api.depends('move_id', 'ref', 'label')
    def _compute_display_name(self):
        for line in self:
            line.display_name = line._format_aml_name(line.label, line.ref, line.move_id.name)

    @api.depends('account_id', 'company_id', 'move_id', 'product_id', 'display_type', 'analytic_distribution')
    def _compute_has_invalid_analytics(self):
        SKIPPED_ACCOUNT_TYPES = {'asset_receivable', 'liability_payable', 'asset_cash', 'liability_credit_card'}
        lines_to_validate = self.filtered(lambda line: (
            line.display_type == 'product' and
            line.account_id.account_type not in SKIPPED_ACCOUNT_TYPES
        ))
        (self - lines_to_validate).has_invalid_analytics = False
        for line in lines_to_validate:
            line.has_invalid_analytics = False
            try:
                business_domain = (
                    'invoice' if line.move_id.is_sale_document(True)
                    else 'bill' if line.move_id.is_purchase_document(True)
                    else 'general'
                )
                line.with_context(validate_analytic=True)._validate_distribution(
                    company_id=line.company_id.id,
                    product=line.product_id.id,
                    account=line.account_id.id,
                    business_domain=business_domain,
                )
            except ValidationError:
                line.has_invalid_analytics = True

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)

        for line, vals in zip(self, vals_list):
            # Don't copy the name of a payment term line.
            if line.display_type == 'payment_term' and line.move_id.is_invoice(True):
                del vals['name']
            # Don't copy restricted fields of notes
            if line.display_type in ('line_section', 'line_subsection', 'line_note'):
                del vals['balance']
                del vals['account_id']
            # Will be recomputed from the price_unit
            if line.display_type == 'product' and line.move_id.is_invoice(True):
                del vals['balance']
            if self.env.context.get('include_business_fields'):
                line._copy_data_extend_business_fields(vals)
        return vals_list

    def _search_panel_domain_image(self, field_name, domain, set_count=False, limit=None):
        if field_name != 'account_root_id' or set_count:
            return super()._search_panel_domain_image(field_name, domain, set_count, limit)

        # if domain is logically equivalent to false
        domain = Domain(domain)
        if domain.is_false():
            return {}

        query_line = self._search(domain, limit=1)
        query_line.add_where(SQL('account_account.id = account_move_line.account_id'))

        # Override in order to not read the complete move line table and use the index instead
        query_account = self.env['account.account']._search([
            ('company_ids', 'in', self.env.companies.ids),
            ('code', '!=', False),
        ])
        query_account.add_where(SQL('EXISTS(%s)', query_line.select()))
        account_codes = self.env.execute_query(query_account.select(SQL("DISTINCT %s", query_account.table.code)))
        return {
            (root := self.env['account.root']._from_account_code(code)).id: {'id': root.id, 'display_name': root.display_name}
            for code, in account_codes
        }

    # -------------------------------------------------------------------------
    # RECONCILIATION
    # -------------------------------------------------------------------------
    @api.model
    def is_payment(self, aml):
        return aml.move_id.origin_payment_id or aml.move_id.statement_line_id

    def _get_reconciliation_aml_field_value(self, field, shadowed_aml_values):
        self.ensure_one()
        if shadowed_aml_values and field in shadowed_aml_values.get(self, {}):
            return shadowed_aml_values[self][field]
        else:
            return self[field]

    @api.model
    def _prepare_move_line_residual_amounts(self, aml_values, counterpart_currency, shadowed_aml_values=None, other_aml_values=None):
        """ Prepare the available residual amounts for each currency.
        :param aml_values: The values of account.move.line to consider.
        :param counterpart_currency: The currency of the opposite line this line will be reconciled with.
        :param shadowed_aml_values: A mapping aml -> dictionary to replace some original aml values to something else.
                                    This is usefull if you want to preview the reconciliation before doing some changes
                                    on amls like changing a date or an account.
        :param other_aml_values:    The other aml values to be reconciled with the current one.
        :return: A mapping currency -> dictionary containing:
            * residual: The residual amount left for this currency.
            * rate:     The rate applied regarding the company's currency.
        """

        def get_odoo_rate(aml, other_aml, currency):
            if forced_rate := self.env.context.get('forced_rate_from_register_payment'):
                return forced_rate
            if other_aml and not self.is_payment(aml) and self.is_payment(other_aml):
                return get_accounting_rate(other_aml, currency)
            if aml.move_id.is_invoice(include_receipts=True):
                exchange_rate_date = aml.move_id.invoice_date
            else:
                exchange_rate_date = aml._get_reconciliation_aml_field_value('date', shadowed_aml_values)
            return currency._get_conversion_rate(aml.company_currency_id, currency, aml.company_id, exchange_rate_date)

        def get_accounting_rate(aml, currency):
            balance = aml._get_reconciliation_aml_field_value('balance', shadowed_aml_values)
            amount_currency = aml._get_reconciliation_aml_field_value('amount_currency', shadowed_aml_values)
            if not aml.company_currency_id.is_zero(balance) and not currency.is_zero(amount_currency):
                return abs(amount_currency / balance)

        aml = aml_values['aml']
        other_aml = (other_aml_values or {}).get('aml')
        remaining_amount_curr = aml_values['amount_residual_currency']
        remaining_amount = aml_values['amount_residual']
        company_currency = aml.company_currency_id
        currency = aml._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values)
        account = aml._get_reconciliation_aml_field_value('account_id', shadowed_aml_values)
        has_zero_residual = company_currency.is_zero(remaining_amount)
        has_zero_residual_currency = currency.is_zero(remaining_amount_curr)
        is_rec_pay_account = account.account_type in ('asset_receivable', 'liability_payable')

        available_residual_per_currency = {}

        if not has_zero_residual:
            available_residual_per_currency[company_currency] = {
                'residual': remaining_amount,
                'rate': 1,
            }
        if currency != company_currency and not has_zero_residual_currency:
            available_residual_per_currency[currency] = {
                'residual': remaining_amount_curr,
                'rate': get_accounting_rate(aml, currency),
            }

        if currency == company_currency \
            and is_rec_pay_account \
            and not has_zero_residual \
            and counterpart_currency != company_currency:
            rate = get_odoo_rate(aml, other_aml, counterpart_currency)
            residual_in_foreign_curr = counterpart_currency.round(remaining_amount * rate)
            if not counterpart_currency.is_zero(residual_in_foreign_curr):
                available_residual_per_currency[counterpart_currency] = {
                    'residual': residual_in_foreign_curr,
                    'rate': rate,
                }
        elif currency == counterpart_currency \
            and currency != company_currency \
            and not has_zero_residual_currency:
            available_residual_per_currency[counterpart_currency] = {
                'residual': remaining_amount_curr,
                'rate': get_accounting_rate(aml, currency),
            }
        return available_residual_per_currency

    @api.model
    def _prepare_reconciliation_single_partial(self, debit_values, credit_values, shadowed_aml_values=None):
        """ Prepare the values to create an account.partial.reconcile later when reconciling the dictionaries passed
        as parameters, each one representing an account.move.line.
        :param debit_values:  The values of account.move.line to consider for a debit line.
        :param credit_values: The values of account.move.line to consider for a credit line.
        :param shadowed_aml_values: A mapping aml -> dictionary to replace some original aml values to something else.
                                    This is usefull if you want to preview the reconciliation before doing some changes
                                    on amls like changing a date or an account.
        :return: A dictionary:
            * debit_values:     None if the line has nothing left to reconcile.
            * credit_values:    None if the line has nothing left to reconcile.
            * partial_values:   The newly computed values for the partial.
            * exchange_values:  The values to create an exchange difference linked to this partial.
        """
        # ==== Determine the currency in which the reconciliation will be done ====
        # In this part, we retrieve the residual amounts, check if they are zero or not and determine in which
        # currency and at which rate the reconciliation will be done.
        res = {
            'debit_values': debit_values,
            'credit_values': credit_values,
        }
        debit_aml = debit_values['aml']
        credit_aml = credit_values['aml']
        debit_currency = debit_aml._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values)
        credit_currency = credit_aml._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values)
        company_currency = debit_aml.company_currency_id

        remaining_debit_amount_curr = debit_values['amount_residual_currency']
        remaining_credit_amount_curr = credit_values['amount_residual_currency']
        remaining_debit_amount = debit_values['amount_residual']
        remaining_credit_amount = credit_values['amount_residual']

        debit_available_residual_amounts = self._prepare_move_line_residual_amounts(
            debit_values,
            credit_currency,
            shadowed_aml_values=shadowed_aml_values,
            other_aml_values=credit_values,
        )
        credit_available_residual_amounts = self._prepare_move_line_residual_amounts(
            credit_values,
            debit_currency,
            shadowed_aml_values=shadowed_aml_values,
            other_aml_values=debit_values,
        )

        if self.env.context.get('no_exchange_difference'):
            recon_currency = company_currency
        elif debit_currency != company_currency \
            and debit_currency in debit_available_residual_amounts \
            and debit_currency in credit_available_residual_amounts:
            recon_currency = debit_currency
        elif credit_currency != company_currency \
            and credit_currency in debit_available_residual_amounts \
            and credit_currency in credit_available_residual_amounts:
            recon_currency = credit_currency
        else:
            recon_currency = company_currency

        debit_recon_values = debit_available_residual_amounts.get(recon_currency)
        credit_recon_values = credit_available_residual_amounts.get(recon_currency)

        # Check if there is something left to reconcile. Move to the next loop iteration if not.
        skip_reconciliation = False
        if not debit_recon_values:
            res['debit_values'] = None
            skip_reconciliation = True
        if not credit_recon_values:
            res['credit_values'] = None
            skip_reconciliation = True
        if skip_reconciliation:
            return res

        recon_debit_amount = debit_recon_values['residual']
        recon_credit_amount = -credit_recon_values['residual']

        # ==== Match both lines together and compute amounts to reconcile ====

        # Special case for exchange difference lines. In that case, both lines are sharing the same foreign
        # currency but at least one has no amount in foreign currency.
        # In that case, we don't want a rate for the opposite line because the exchange difference is supposed
        # to reduce only the amount in company currency but not the foreign one.
        exchange_line_mode = \
            recon_currency == company_currency \
            and debit_currency == credit_currency \
            and (
                not debit_available_residual_amounts.get(debit_currency)
                or not credit_available_residual_amounts.get(credit_currency)
            )

        # Determine which line is fully matched by the other.
        compare_amounts = recon_currency.compare_amounts(recon_debit_amount, recon_credit_amount)
        min_recon_amount = min(recon_debit_amount, recon_credit_amount)
        debit_fully_matched = compare_amounts <= 0
        credit_fully_matched = compare_amounts >= 0

        def get_amount_range_after_rate(currency_from, currency_to, amount, rate):
            # Suppose balance=1000, rate=12.
            # 1000.0 could be the result of a rounding of [999.995, 1000.0049999999999].
            # Let's say the target currency could be [999.995 * 12, 1000.005 * 12] = [11999.94, 12000.06]
            # instead of just 120000.
            if not rate:
                return 0.0, 0.0, 0.0
            half_rounding = currency_from.rounding / 2
            return (
                currency_to.round((amount - half_rounding) * rate),
                currency_to.round(amount * rate),
                currency_to.round((amount + half_rounding) * rate),
            )

        # ==== Computation of partial amounts ====
        if recon_currency == company_currency:
            if exchange_line_mode:
                debit_rate = None
                credit_rate = None
            else:
                debit_rate = debit_available_residual_amounts.get(debit_currency, {}).get('rate')
                credit_rate = credit_available_residual_amounts.get(credit_currency, {}).get('rate')

            # Compute the partial amount expressed in company currency.
            partial_amount = min_recon_amount

            # Compute the partial amount expressed in foreign currency.
            if debit_rate:
                partial_debit_amount_currency = debit_currency.round(debit_rate * min_recon_amount)
                partial_debit_amount_currency = min(partial_debit_amount_currency, remaining_debit_amount_curr)
            else:
                partial_debit_amount_currency = 0.0
            if credit_rate:
                partial_credit_amount_currency = credit_currency.round(credit_rate * min_recon_amount)
                partial_credit_amount_currency = min(partial_credit_amount_currency, -remaining_credit_amount_curr)
            else:
                partial_credit_amount_currency = 0.0

        else:
            # recon_currency != company_currency
            if exchange_line_mode:
                debit_rate = None
                credit_rate = None
            else:
                debit_rate = debit_recon_values['rate']
                credit_rate = credit_recon_values['rate']

            # Compute the partial amount expressed in foreign currency.
            partial_debit_amount_range = get_amount_range_after_rate(
                currency_from=debit_currency,
                currency_to=company_currency,
                amount=min_recon_amount,
                rate=(1 / debit_rate) if debit_rate else 0.0,
            )
            partial_debit_amount = partial_debit_amount_range[1]
            partial_debit_amount = min(partial_debit_amount, remaining_debit_amount)
            partial_credit_amount_range = get_amount_range_after_rate(
                currency_from=credit_currency,
                currency_to=company_currency,
                amount=min_recon_amount,
                rate=(1 / credit_rate) if credit_rate else 0.0,
            )
            partial_credit_amount = partial_credit_amount_range[1]
            partial_credit_amount = min(partial_credit_amount, -remaining_credit_amount)
            partial_amount = min(partial_debit_amount, partial_credit_amount)

            # Prevent exchange differences if amounts are close enough to be a rounding issue
            # after applying the exchange rate and then, rounding amounts to store them into
            # the monetary fields.
            # Suppose 2 lines:
            # l1: balance=377554.0, amount_currency=20000.0
            # l2: balance=-5314.62, amount_currency=-281.53
            # ... computing min_recon_amount = min(20000.0, 281.53) = 281.53 in foreign currency to reconcile.
            # The equivalent of 281.53 for l1 in company currency is 5314.64 that could be the result of rounding any value
            # between [5314.54, 5314.7300000000005]
            # ... considering the rate of 0.05297255491929631 and the rounding applied to reach this value.
            # For l2, it will be 5314.62 in the range [5314.53, 5314.71].
            #
            # ---------
            # | 5314.73         ---------       <- max amount
            # |                 5314.71  |
            # |                          |
            # | 5314.64                  |
            # |                 5314.62  |      Every number between the min and the max are considered as valid to be the partial amount.
            # |                          |      Depending on the one we choose, we can avoid to create an exchange difference entry or
            # |                          |      we could also prevent to let an unnecessary open residual amount.
            # | 5314.54                  |
            # ---------         5314.53  |      <- min amount
            #                   ---------
            if (
                company_currency.compare_amounts(partial_debit_amount, partial_credit_amount_range[2]) <= 0
                and company_currency.compare_amounts(partial_debit_amount, partial_credit_amount_range[0]) >= 0
                and company_currency.compare_amounts(partial_credit_amount, partial_debit_amount_range[2]) <= 0
                and company_currency.compare_amounts(partial_credit_amount, partial_debit_amount_range[0]) >= 0
            ):
                partial_amount = min(remaining_debit_amount, -remaining_credit_amount)
                partial_debit_amount = partial_amount
                partial_credit_amount = partial_amount

            # Compute the partial amount expressed in foreign currency.
            # Take care to handle the case when a line expressed in company currency is mimicking the foreign
            # currency of the opposite line.
            if debit_currency == company_currency:
                partial_debit_amount_currency = partial_amount
            else:
                partial_debit_amount_currency = min_recon_amount
            if credit_currency == company_currency:
                partial_credit_amount_currency = partial_amount
            else:
                partial_credit_amount_currency = min_recon_amount

        # Computation of the partial exchange difference. You can skip this part using the
        # `no_exchange_difference` context key (when reconciling an exchange difference for example).
        if not self.env.context.get('no_exchange_difference') and not self.env.context.get('no_exchange_difference_no_recursive'):
            exchange_lines_to_fix = self.env['account.move.line']
            amounts_list = []
            if recon_currency == company_currency:
                if debit_fully_matched:
                    debit_exchange_amount = remaining_debit_amount_curr - partial_debit_amount_currency
                    if not debit_currency.is_zero(debit_exchange_amount):
                        exchange_lines_to_fix += debit_aml
                        amounts_list.append({'amount_residual_currency': debit_exchange_amount})
                        remaining_debit_amount_curr -= debit_exchange_amount
                if credit_fully_matched:
                    credit_exchange_amount = remaining_credit_amount_curr + partial_credit_amount_currency
                    if not credit_currency.is_zero(credit_exchange_amount):
                        exchange_lines_to_fix += credit_aml
                        amounts_list.append({'amount_residual_currency': credit_exchange_amount})
                        remaining_credit_amount_curr += credit_exchange_amount

            else:
                if debit_fully_matched:
                    # Create an exchange difference on the remaining amount expressed in company's currency.
                    debit_exchange_amount = remaining_debit_amount - partial_amount
                    if not company_currency.is_zero(debit_exchange_amount):
                        exchange_lines_to_fix += debit_aml
                        amounts_list.append({'amount_residual': debit_exchange_amount})
                        remaining_debit_amount -= debit_exchange_amount
                        if debit_currency == company_currency:
                            remaining_debit_amount_curr -= debit_exchange_amount
                else:
                    # Create an exchange difference ensuring the rate between the residual amounts expressed in
                    # both foreign and company's currency is still consistent regarding the rate between
                    # 'amount_currency' & 'balance'.
                    debit_exchange_amount = partial_debit_amount - partial_amount
                    if company_currency.compare_amounts(debit_exchange_amount, 0.0) > 0:
                        exchange_lines_to_fix += debit_aml
                        amounts_list.append({'amount_residual': debit_exchange_amount})
                        remaining_debit_amount -= debit_exchange_amount
                        if debit_currency == company_currency:
                            remaining_debit_amount_curr -= debit_exchange_amount

                if credit_fully_matched:
                    # Create an exchange difference on the remaining amount expressed in company's currency.
                    credit_exchange_amount = remaining_credit_amount + partial_amount
                    if not company_currency.is_zero(credit_exchange_amount):
                        exchange_lines_to_fix += credit_aml
                        amounts_list.append({'amount_residual': credit_exchange_amount})
                        remaining_credit_amount -= credit_exchange_amount
                        if credit_currency == company_currency:
                            remaining_credit_amount_curr -= credit_exchange_amount
                else:
                    # Create an exchange difference ensuring the rate between the residual amounts expressed in
                    # both foreign and company's currency is still consistent regarding the rate between
                    # 'amount_currency' & 'balance'.
                    credit_exchange_amount = partial_amount - partial_credit_amount
                    if company_currency.compare_amounts(credit_exchange_amount, 0.0) < 0:
                        exchange_lines_to_fix += credit_aml
                        amounts_list.append({'amount_residual': credit_exchange_amount})
                        remaining_credit_amount -= credit_exchange_amount
                        if credit_currency == company_currency:
                            remaining_credit_amount_curr -= credit_exchange_amount

            if exchange_lines_to_fix:
                res['exchange_values'] = exchange_lines_to_fix._prepare_exchange_difference_move_vals(
                    amounts_list,
                    exchange_date=max(
                        debit_aml._get_reconciliation_aml_field_value('date', shadowed_aml_values),
                        credit_aml._get_reconciliation_aml_field_value('date', shadowed_aml_values),
                    ),
                )
                res['exchange_values']['to_post'] = debit_aml.parent_state == 'posted' and credit_aml.parent_state == 'posted'

        # ==== Create partials ====

        remaining_debit_amount -= partial_amount
        remaining_credit_amount += partial_amount
        remaining_debit_amount_curr -= partial_debit_amount_currency
        remaining_credit_amount_curr += partial_credit_amount_currency

        res['partial_values'] = {
            'amount': partial_amount,
            'debit_amount_currency': partial_debit_amount_currency,
            'credit_amount_currency': partial_credit_amount_currency,
            'debit_move_id': debit_aml.id,
            'credit_move_id': credit_aml.id,
        }
        res['debit_aml'] = debit_aml
        res['credit_aml'] = credit_aml

        debit_values['amount_residual'] = remaining_debit_amount
        debit_values['amount_residual_currency'] = remaining_debit_amount_curr
        credit_values['amount_residual'] = remaining_credit_amount
        credit_values['amount_residual_currency'] = remaining_credit_amount_curr

        if (
            debit_currency.is_zero(debit_values['amount_residual_currency'])
            and company_currency.is_zero(debit_values['amount_residual'])
        ):
            res['debit_values'] = None
        if (
            credit_currency.is_zero(credit_values['amount_residual_currency'])
            and company_currency.is_zero(credit_values['amount_residual'])
        ):
            res['credit_values'] = None
        return res

    @api.model
    def _prepare_reconciliation_amls(self, values_list, shadowed_aml_values=None):
        """ Prepare the partials on the current journal items to perform the reconciliation.
        Note: The order of records in self is important because the journal items will be reconciled using this order.

        :param values_list: A list of dictionaries, one for each aml.
        :param shadowed_aml_values: A mapping aml -> dictionary to replace some original aml values to something else.
                                    This is usefull if you want to preview the reconciliation before doing some changes
                                    on amls like changing a date or an account.
        :return: a tuple of
            1) list of vals for partial reconciliation creation,
            2) the list of vals for the exchange difference entries to be created
        """
        debit_values_list = iter([
            x
            for x in values_list
            if x['aml']._get_reconciliation_aml_field_value('balance', shadowed_aml_values) > 0.0
               or x['aml']._get_reconciliation_aml_field_value('amount_currency', shadowed_aml_values) > 0.0
        ])
        credit_values_list = iter([
            x
            for x in values_list
            if x['aml']._get_reconciliation_aml_field_value('balance', shadowed_aml_values) < 0.0
               or x['aml']._get_reconciliation_aml_field_value('amount_currency', shadowed_aml_values) < 0.0
        ])
        debit_values = None
        credit_values = None
        fully_reconciled_aml_ids = set()

        all_results = []
        while True:

            # ==== Find the next available lines ====
            # For performance reasons, the partials are created all at once meaning the residual amounts can't be
            # trusted from one iteration to another. That's the reason why all residual amounts are kept as variables
            # and reduced "manually" every time we append a dictionary to 'partials_values_list'.

            # Move to the next available debit line.
            if not debit_values:
                debit_values = next(debit_values_list, None)
                if not debit_values:
                    break

            # Move to the next available credit line.
            if not credit_values:
                credit_values = next(credit_values_list, None)
                if not credit_values:
                    break

            # ==== Compute the amounts to reconcile ====

            results = self._prepare_reconciliation_single_partial(
                debit_values,
                credit_values,
                shadowed_aml_values=shadowed_aml_values,
            )
            if results.get('partial_values'):
                all_results.append(results)
            if results['debit_values'] is None:
                fully_reconciled_aml_ids.add(debit_values['aml'].id)
                debit_values = None
            if results['credit_values'] is None:
                fully_reconciled_aml_ids.add(credit_values['aml'].id)
                credit_values = None

        return all_results, fully_reconciled_aml_ids

    @api.model
    def _prepare_reconciliation_plan(self, plan, amls_values_map, shadowed_aml_values=None):
        """ Perform virtually the reconciliation of the plan passed as parameter.

        :param plan: The plan to know which lines to reconcile in which order.
        :param amls_values_map: A mapping aml => amount_residual/amount_residual_currency
        :param shadowed_aml_values: A mapping aml -> dictionary to replace some original aml values to something else.
                                    This is usefull if you want to preview the reconciliation before doing some changes
                                    on amls like changing a date or an account.
        :return: A list of all results returned by the '_prepare_reconciliation_amls' method.
        """
        all_fully_reconciled_aml_ids = set()
        all_results = []

        def is_exchange_line(aml):
            # Lines only fixing the amount in company currency are matched first, whatever their date.
            values = amls_values_map[aml]
            currency = aml._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values)
            return (
                currency != aml.company_currency_id
                and currency.is_zero(values['amount_residual_currency'])
                and not aml.company_currency_id.is_zero(values['amount_residual'])
            )

        def process_amls(amls):
            remaining_amls = amls.filtered(lambda aml: aml.id not in all_fully_reconciled_aml_ids)
            sort_by_partner = len(remaining_amls.mapped('partner_id')) > 1
            remaining_amls = remaining_amls.sorted(lambda aml: (
                sort_by_partner and ((aml.partner_id and aml.partner_id.id) or False),
                not is_exchange_line(aml),
            ))
            amls_results, fully_reconciled_aml_ids = self._prepare_reconciliation_amls(
                [
                    amls_values_map[aml]
                    for aml in remaining_amls
                ],
                shadowed_aml_values=shadowed_aml_values,
            )
            all_fully_reconciled_aml_ids.update(fully_reconciled_aml_ids)
            for amls_result in amls_results:
                all_results.append(amls_result)

        def process_leaf(plan_node):
            # Sub plan to evaluate.
            for child_node in plan_node.get('nodes', []):
                process_leaf(child_node)

            # Group of amls to evaluate.
            process_amls(plan_node['amls'])

        process_leaf(plan)
        return all_results

    def _check_amls_exigibility_for_reconciliation(self, shadowed_aml_values=None):
        """ Ensure the current journal items are eligible to be reconciled together.
        :param shadowed_aml_values: A mapping aml -> dictionary to replace some original aml values to something else.
                                    This is usefull if you want to preview the reconciliation before doing some changes
                                    on amls like changing a date or an account.
        """
        not_reconciled_partial_matching_numbers = set(self
            .filtered(lambda aml: not aml.reconciled and aml.matching_number and aml.matching_number.startswith('P'))
            .mapped('matching_number')
        )
        self = self.filtered(lambda aml: not aml.reconciled or aml.matching_number not in not_reconciled_partial_matching_numbers)

        if not self:
            return

        if any(aml.reconciled for aml in self):
            raise UserError(_("You are trying to reconcile some entries that are already reconciled."))
        if any(aml.parent_state == 'cancel' for aml in self):
            raise UserError(_("You can not reconcile cancelled entries."))
        accounts = self.mapped(lambda x: x._get_reconciliation_aml_field_value('account_id', shadowed_aml_values))
        if len(accounts) > 1:
            raise UserError(_(
                "Entries are not from the same account: %s",
                ", ".join(accounts.mapped('display_name')),
            ))
        if len(self.company_id.root_id) > 1:
            raise UserError(_(
                "Entries don't belong to the same company: %s",
                ", ".join(self.company_id.mapped('display_name')),
            ))

    @api.model
    def _optimize_reconciliation_plan(self, reconciliation_plan, shadowed_aml_values=None):
        """ Decode the initial reconciliation plan passed as parameter and converted it into a list of tree depicting
        the way the reconciliation should be done.
        Also, this method is responsible sorting the amls and splitting them by currency.
        Then, this method checks the parameter to ensure we are not going to perform any invalid reconciliation like
        a cross-account/cross-company partial.

        The split by currencies is made as follows.
        Suppose account.move.line(1, 2) are expressed in currency1 and account.move.line(3, 4) are expressed
        in currency2.
        If the reconciliation plan is [account.move.line(1, 2, 3, 4)], the optimizer will convert it into:
        [[account.move.line(1, 2), account.move.line(3, 4)]]

        :param reconciliation_plan: A list of reconciliation to perform.
        :param shadowed_aml_values: A mapping aml -> dictionary to replace some original aml values to something else.
                                    This is usefull if you want to preview the reconciliation before doing some changes
                                    on amls like changing a date or an account.
        :return: A list of dictionaries containing:
            * amls: A recordset.
            * aml_ids: The recordset ids.
            * nodes: A list of sub-nodes.
        """

        def process_amls(amls):
            if self.env.context.get('reduced_line_sorting'):
                sorted_amls = amls.sorted(key=lambda aml: (
                    aml._get_reconciliation_aml_field_value('date_maturity', shadowed_aml_values)
                        or aml._get_reconciliation_aml_field_value('date', shadowed_aml_values),
                    aml._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values),
                ))
            else:
                sorted_amls = amls.sorted(key=lambda aml: (
                    aml._get_reconciliation_aml_field_value('date_maturity', shadowed_aml_values)
                        or aml._get_reconciliation_aml_field_value('date', shadowed_aml_values),
                    aml._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values),
                    aml._get_reconciliation_aml_field_value('amount_currency', shadowed_aml_values),
                    aml._get_reconciliation_aml_field_value('balance', shadowed_aml_values),
                ))
            currencies = sorted_amls.mapped(lambda x: x._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values))
            results = {
                'amls': sorted_amls,
                'aml_ids': set(sorted_amls.ids),
            }

            if len(currencies) != 1:
                nodes = results['nodes'] = []
                for currency in currencies:
                    amls_in_currency = sorted_amls\
                        .filtered(lambda x: x._get_reconciliation_aml_field_value('currency_id', shadowed_aml_values) == currency)
                    nodes.append({
                        'amls': amls_in_currency,
                        'aml_ids': set(amls_in_currency.ids),
                    })
            return results

        def process_children(children):
            node = {
                'nodes': [],
                'aml_ids': set(),
            }
            for child in children:
                results = process_leaf(child)
                if results:
                    node['nodes'].append(results)
                    node['aml_ids'].update(results['aml_ids'])
            node['amls'] = self.browse(node['aml_ids'])
            return node

        def process_leaf(item):
            if not item:
                return

            if isinstance(item, models.BaseModel):
                # Group of amls to evaluate.
                return process_amls(item)
            else:
                # Sub plan to evaluate.
                return process_children(item)

        plan_list = []
        all_aml_ids = set()
        for item in reconciliation_plan:
            plan_node = process_leaf(item)
            if not plan_node or not plan_node.get('amls'):
                continue

            # Check the amls to be reconciled all together.
            amls = plan_node['amls']
            amls._check_amls_exigibility_for_reconciliation(shadowed_aml_values=shadowed_aml_values)
            plan_list.append(plan_node)
            all_aml_ids.update(plan_node['aml_ids'])

        return plan_list, self.browse(all_aml_ids)

    def _reconcile_pre_hook(self):
        invoices = self.move_id.filtered(lambda move: move.is_invoice(include_receipts=True))
        return {
            'not_paid_invoices': invoices.filtered(lambda inv: inv.payment_state not in ('paid', 'in_payment')),
            'in_payment_invoices': invoices.filtered(lambda inv: inv.payment_state == 'in_payment'),
        }

    def _reconcile_post_hook(self, data):
        (
            data['not_paid_invoices'].filtered(lambda inv: inv.payment_state in ('paid', 'in_payment'))
            + data['in_payment_invoices'].filtered(lambda inv: inv.payment_state == 'paid')
        )._invoice_paid_hook()

    @api.model
    def _reconcile_plan(self, reconciliation_plan):
        """ Reconcile the amls following the reconciliation plan.
        The plan passed as parameter is a list of either a recordset of amls, either another plan.

        For example:
        [account.move.line(1, 2), account.move.line(3, 4)] means:
        - account.move.line(1, 2) will be reconciled first.
        - account.move.line(3, 4) will be reconciled after.

        [[account.move.line(1, 2), account.move.line(3, 4)]] means:
        - account.move.line(1, 2) will be reconciled first.
        - account.move.line(3, 4) will be reconciled after.
        - account.move.line(1, 2, 3, 4).filtered(lambda x: not x.reconciled) will be reconciled at the end.

        :param reconciliation_plan: A list of reconciliation to perform.
        """
        # ==== Prepare the reconciliation ====
        # Batch the amls all together to know what should be reconciled and when.
        plan_list, all_amls = self._optimize_reconciliation_plan(reconciliation_plan)
        move_container = {'records': all_amls.move_id}
        with all_amls.move_id._check_balanced(move_container),\
             all_amls.move_id._sync_dynamic_lines(move_container):
            self._reconcile_plan_with_sync(plan_list, all_amls)

    def _reconcile_plan_with_sync(self, plan_list, all_amls):
        # ==== Prefetch the fields all at once to speedup the reconciliation ====
        # All of those fields will be cached by the orm. Since the amls are split into multiple batches, the orm is not
        # able to prefetch the data for all of them at once. For that reason, we force the orm to populate the cache
        # before doing anything.
        all_amls.move_id
        all_amls.matched_debit_ids
        all_amls.matched_credit_ids

        # ==== Track the invoice's state to call the hook when they become paid ====
        pre_hook_data = all_amls._reconcile_pre_hook()

        # ==== Collect amls data ====
        # All residual amounts are collected and updated until the creation of partials in batch.
        # This is done that way to minimize the orm time for fields invalidation/mark as recompute and
        # recomputation.
        aml_values_map = {
            aml: {
                'aml': aml,
                'amount_residual': aml.amount_residual,
                'amount_residual_currency': aml.amount_residual_currency,
                'parent_state': aml.parent_state,
            }
            for aml in all_amls
        }

        # ==== Prepare the partials ====
        partials_values_list = []
        exchange_diff_values_list = []
        all_plan_results = []
        exchange_account_per_move = {}
        for plan in plan_list:
            plan_results = self\
                .with_context(
                    no_exchange_difference=self.env.context.get('no_exchange_difference'),
                    no_exchange_difference_no_recursive=self.env.context.get('no_exchange_difference_no_recursive', False),
                )\
                ._prepare_reconciliation_plan(plan, aml_values_map)
            all_plan_results.append(plan_results)
            for results in plan_results:
                partials_values_list.append(results['partial_values'])
                exchange_values = results.get('exchange_values')
                if exchange_values and exchange_values['move_values']['line_ids']:
                    exchange_diff_values_list.append(exchange_values)
                    exchange_account_id = exchange_values['move_values']['line_ids'][1][2]['account_id']
                    for move in (results['debit_aml'] + results['credit_aml']).move_id:
                        exchange_account_per_move[move] = exchange_account_id

        # ==== Create the partials ====
        # Link the newly created partials to the plan. There are needed later for caba exchange entries.
        partials = self.env['account.partial.reconcile'].create(partials_values_list)
        if self.env.context.get('add_caba_vals'):
            partials._set_draft_caba_move_vals()
        start_range = 0
        for plan_results, plan in zip(all_plan_results, plan_list):
            size = len(plan_results)
            plan['partials'] = partials[start_range:start_range + size]
            start_range += size

        # ==== Create the partial exchange journal entries ====
        exchange_moves = self._create_exchange_difference_moves(exchange_diff_values_list)
        used_exchange_moves = set()
        used_partials = set()

        for partial in partials:
            for exchange_move in exchange_moves:
                linked_move_lines = exchange_move.line_ids.reconciled_lines_ids

                if (
                    any(line == partial.debit_move_id or line == partial.credit_move_id for line in linked_move_lines)
                    and exchange_move not in used_exchange_moves
                    and partial not in used_partials
                ):
                    partial.exchange_move_id = exchange_move
                    used_exchange_moves.add(exchange_move)
                    used_partials.add(partial)

        # ==== Create entries for cash basis taxes ====
        def is_cash_basis_needed(amls):
            return any(amls.company_id.mapped('tax_exigibility')) \
                and amls.account_id.account_type in ('asset_receivable', 'liability_payable')

        if not self.env.context.get('move_reverse_cancel') and not self.env.context.get('no_cash_basis'):
            for plan in plan_list:
                if is_cash_basis_needed(plan['amls']):
                    plan['partials']\
                        .with_context(no_exchange_difference_no_recursive=False, exchange_account_per_move=exchange_account_per_move)\
                        ._create_tax_cash_basis_moves()
                    plan['partials']._set_draft_caba_move_vals()

        # ==== Prepare full reconcile creation ====
        # First, we need to find all sub-set of amls that are candidates for a full.

        def is_line_reconciled(aml, has_multiple_currencies):
            # Check if the journal item passed as parameter is now fully reconciled.
            if aml.reconciled:
                return True
            if not aml.matched_debit_ids and not aml.matched_credit_ids:
                # Suppose a journal item having balance = 0 but an amount_currency like an exchange difference.
                return False
            if has_multiple_currencies:
                return aml.company_currency_id.is_zero(aml.amount_residual)
            else:
                return aml.currency_id.is_zero(aml.amount_residual_currency)

        full_batches = []
        all_aml_ids = set()
        number2lines = all_amls._reconciled_by_number()
        for plan in plan_list:
            for aml in plan['amls']:
                if 'full_batch_index' in aml_values_map[aml]:
                    continue

                involved_amls = plan['amls']._filter_reconciled_by_number(number2lines)
                all_aml_ids.update(involved_amls.ids)
                full_batch_index = len(full_batches)
                has_multiple_currencies = len(involved_amls.currency_id) > 1
                is_fully_reconciled = all(
                    is_line_reconciled(involved_aml, has_multiple_currencies)
                    for involved_aml in involved_amls
                )
                full_batches.append({
                    'amls': involved_amls,
                    'is_fully_reconciled': is_fully_reconciled,
                })
                for involved_aml in involved_amls:
                    if aml_values_map.get(involved_aml):
                        aml_values_map[involved_aml]['full_batch_index'] = full_batch_index

        # ==== Prefetch the fields all at once to speedup the reconciliation ====
        # Again, we do the same optimization for the prefetching. We need to do it again since most of the values have
        # been invalidated with the creation of the account.partial.reconcile records.
        all_amls = self.browse(list(all_aml_ids))
        all_amls.move_id
        all_amls.matched_debit_ids
        all_amls.matched_credit_ids

        # ==== Create the full reconcile ====
        # Note we are using Command.link and not Command.set because Command.set is triggering an unlink that is
        # slowing down the assignation of the co-fields. Indeed, unlink is forcing a flush.
        full_reconcile_values_list = []
        full_reconcile_full_batch_index = []
        for full_batch_index, full_batch in enumerate(full_batches):
            amls = full_batch['amls']
            involved_partials = amls.matched_debit_ids + amls.matched_credit_ids
            if full_batch['is_fully_reconciled']:
                full_reconcile_values_list.append({
                    'partial_reconcile_ids': [Command.link(partial.id) for partial in involved_partials],
                    'reconciled_line_ids': [Command.link(aml.id) for aml in amls],
                })
                full_reconcile_full_batch_index.append(full_batch_index)

        self.env['account.full.reconcile'].create(full_reconcile_values_list)

        # === Cash basis rounding autoreconciliation ===
        # In case a cash basis rounding difference line got created for the transition account, we reconcile it with the corresponding lines
        # on the cash basis moves (so that it reaches full reconciliation and creates an exchange difference entry for this account as well)
        for full_batch in full_batches:
            if not full_batch.get('caba_lines_to_reconcile'):
                continue

            caba_lines_to_reconcile = full_batch['caba_lines_to_reconcile']
            exchange_move = full_batch['exchange_move']
            for (_dummy, account, repartition_line), amls_to_reconcile in caba_lines_to_reconcile.items():
                exchange_line = exchange_move.line_ids.filtered(
                    lambda l: l.account_id == account and l.tax_repartition_line_id == repartition_line
                )

                (exchange_line + amls_to_reconcile)\
                    .filtered(lambda l: not l.reconciled)\
                    .reconcile()

        all_amls._reconcile_post_hook(pre_hook_data)

    def _get_exchange_journal(self, company):
        return company.currency_exchange_journal_id

    def _get_exchange_account(self, company, amount):
        if amount > 0.0:
            return company.expense_currency_exchange_account_id
        return company.income_currency_exchange_account_id

    def _prepare_exchange_difference_move_vals(self, amounts_list, company=None, exchange_date=None, **kwargs):
        """ Prepare values to create later the exchange difference journal entry.
        The exchange difference journal entry is there to fix the debit/credit of lines when the journal items are
        fully reconciled in foreign currency.
        :param amounts_list:    A list of dict, one for each aml.
        :param company:         The company in case there is no aml in self.
        :param exchange_date:   Optional date object providing the date to consider for the exchange difference.
        :return:                A python dictionary containing:
            * move_vals:    A dictionary to be passed to the account.move.create method.
            * to_reconcile: A list of tuple <move_line, sequence> in order to perform the reconciliation after the move
                            creation.
        """
        company = (
            (self.move_id.filtered(lambda m: m.is_invoice(True)) or self.move_id).company_id
            or company
        )[:1]
        if not company:
            return

        journal = self._get_exchange_journal(company)
        accounting_exchange_date = journal.with_context(move_date=exchange_date).accounting_date if journal else date.min

        move_vals = {
            'move_type': 'entry',
            'name': '/', # do not trigger the compute name before posting as it will most likely be posted immediately after
            'date': accounting_exchange_date,
            'journal_id': journal.id,
            'line_ids': [],
            'always_tax_exigible': True,
        }

        exchange_account_per_move = self.env.context.get('exchange_account_per_move', {})
        to_reconcile = []
        refs = set()
        for line, amounts in zip(self, amounts_list):
            if line.move_id.name:
                refs.add(line.move_id.name)

            move_vals['date'] = max(move_vals['date'], line.date)

            if 'amount_residual' in amounts:
                amount_residual = amounts['amount_residual']
                amount_residual_currency = 0.0
                if line.currency_id == line.company_id.currency_id:
                    amount_residual_currency = amount_residual
                amount_residual_to_fix = amount_residual
                if line.company_currency_id.is_zero(amount_residual):
                    continue
            elif 'amount_residual_currency' in amounts:
                amount_residual = 0.0
                amount_residual_currency = amounts['amount_residual_currency']
                amount_residual_to_fix = amount_residual_currency
                if line.currency_id.is_zero(amount_residual_currency):
                    continue
            else:
                continue

            exchange_line_account_id = (
                exchange_account_per_move.get(line.move_id)
                or self._get_exchange_account(company, amount_residual_to_fix).id
            )

            fiscal_position = line.move_id.fiscal_position_id
            if fiscal_position:
                original_account = self.env['account.account'].browse(exchange_line_account_id)
                mapped_account = fiscal_position.map_account(original_account)
                if mapped_account:
                    exchange_line_account_id = mapped_account.id

            sequence = len(move_vals['line_ids'])
            line_vals = [
                {
                    'name': _('Currency exchange rate difference'),
                    'debit': -amount_residual if amount_residual < 0.0 else 0.0,
                    'credit': amount_residual if amount_residual > 0.0 else 0.0,
                    'amount_currency': -amount_residual_currency,
                    'full_reconcile_id': line.full_reconcile_id.id,
                    'account_id': line.account_id.id,
                    'currency_id': line.currency_id.id,
                    'partner_id': line.partner_id.id,
                    'sequence': sequence,
                    'reconciled_lines_ids': [Command.set(line.ids)],
                },
                {
                    'name': _('Currency exchange rate difference'),
                    'debit': amount_residual if amount_residual > 0.0 else 0.0,
                    'credit': -amount_residual if amount_residual < 0.0 else 0.0,
                    'amount_currency': amount_residual_currency,
                    'account_id': exchange_line_account_id,
                    'currency_id': line.currency_id.id,
                    'partner_id': line.partner_id.id,
                    'sequence': sequence + 1,
                },
            ]

            if kwargs.get('exchange_analytic_distribution'):
                line_vals[1].update({'analytic_distribution': kwargs['exchange_analytic_distribution']})

            move_vals['line_ids'] += [Command.create(vals) for vals in line_vals]
            to_reconcile.append((line, sequence))

        move_vals['ref'] = ','.join(refs) or None

        return {'move_values': move_vals, 'to_reconcile': to_reconcile}

    @api.model
    def _create_exchange_difference_moves(self, exchange_diff_values_list):
        """ Create the exchange difference journal entry on the current journal items.

        :param exchange_diff_values_list:   A list of values to create and reconcile the exchange differences
                                            See the '_prepare_exchange_difference_move_vals' method.
        :return: An account.move recordset.
        """
        # early return to prevent endless recursive computation of reconcile plan
        if not exchange_diff_values_list:
            return self.env['account.move']

        exchange_move_values_list = []
        journal_ids = set()
        for exchange_diff_values in exchange_diff_values_list:
            move_vals = exchange_diff_values['move_values']
            exchange_move_values_list.append(move_vals)

            if not move_vals['journal_id']:
                raise UserError(_(
                    "You have to configure the 'Exchange Gain or Loss Journal' in your company settings, to manage"
                    " automatically the booking of accounting entries related to differences between exchange rates."
                ))

            journal_ids.add(move_vals['journal_id'])

        # ==== Check the config ====
        journals = self.env['account.journal'].browse(list(journal_ids))
        for journal in journals:
            if not journal.company_id.expense_currency_exchange_account_id:
                raise UserError(_(
                    "You should configure the 'Loss Exchange Rate Account' in your company settings, to manage"
                    " automatically the booking of accounting entries related to differences between exchange rates."
                ))
            if not journal.company_id.income_currency_exchange_account_id.id:
                raise UserError(_(
                    "You should configure the 'Gain Exchange Rate Account' in your company settings, to manage"
                    " automatically the booking of accounting entries related to differences between exchange rates."
                ))

        # ==== Create the moves ====
        exchange_moves = self.env['account.move'].with_context(no_exchange_difference=True, move_reverse_cancel=False).create(exchange_move_values_list)
        # The reconciliation of exchange moves is now dealt thanks to the reconciled_lines_ids field

        # ==== See if the exchange moves need to be posted or not ====
        exchange_moves_to_post = self.env['account.move']
        for exchange_move, vals in zip(exchange_moves, exchange_diff_values_list):
            if vals['to_post']:
                exchange_moves_to_post |= exchange_move

        if exchange_moves_to_post:
            exchange_moves_to_post.with_context(validate_analytic=False)._post(soft=False)

        return exchange_moves

    def reconcile(self):
        """ Reconcile the current move lines all together. """
        return self._reconcile_plan([self])

    def remove_move_reconcile(self):
        """ Undo every reconciliation involving the lines in self, whatever the counterpart is."""
        (self.matched_debit_ids + self.matched_credit_ids).unlink()

    def action_unreconcile_match_entries(self):
        """ This method will do the unreconcile action in the list view of the moves """
        active_ids = self.env.context.get('active_ids')
        if active_ids:
            move_lines = self.env['account.move.line'].browse(active_ids)._all_reconciled_lines()
            move_lines.remove_move_reconcile()

    def _reconcile_marked(self):
        """Process the pending reconciliation of entries marked (i.e. uring imports).

        The entries can be marked using the string `I*` as matching number where `*` can be anything.
        Once all the entries using identical numbers are posted, this function proceeds to do the real matching.
        """
        temp_numbers = list({
            line.matching_number
            for line in self
            if line.matching_number and line.matching_number.startswith('I')
        })
        if temp_numbers:
            self.with_context(no_exchange_difference=True, no_cash_basis=True)._reconcile_plan([
                lines
                for _matching_number, _account, lines in self._read_group(
                    domain=[('matching_number', 'in', temp_numbers)],
                    groupby=['matching_number', 'account_id'],
                    aggregates=['id:recordset'],
                )
                if all(move.state == 'posted' for move in lines.move_id)
            ])

    def _get_matched_move_ids(self):
        """ Return a record set with both self.matched_debit_ids & self.matched_credit_ids """
        return self.matched_debit_ids | self.matched_credit_ids

    # -------------------------------------------------------------------------
    # ANALYTIC
    # -------------------------------------------------------------------------

    def _validate_analytic_distribution(self):
        lines_with_missing_analytic_distribution = self.env['account.move.line']
        for line in self.filtered(lambda line: line.display_type == 'product'):
            try:
                line._validate_distribution(
                    company_id=line.company_id.id,
                    product=line.product_id.id,
                    account=line.account_id.id,
                    business_domain=(
                        'invoice' if line.move_id.is_sale_document(True)
                        else 'bill' if line.move_id.is_purchase_document(True)
                        else 'general'
                    ),
                )
            except ValidationError:
                lines_with_missing_analytic_distribution += line
        if lines_with_missing_analytic_distribution:
            msg = _("One or more lines require a 100% analytic distribution.")
            if len(self.move_id) == 1:
                raise ValidationError(msg)
            raise RedirectWarning(
                message=msg,
                action={
                    'view_mode': 'list',
                    'name': _('Items With Missing Analytic Distribution'),
                    'res_model': 'account.move.line',
                    'type': 'ir.actions.act_window',
                    'domain': [('id', 'in', lines_with_missing_analytic_distribution.ids)],
                    'views': [(self.env.ref('account.view_move_line_tree').id, 'list')],
                },
                button_text=_("See items"),
            )

    def _create_analytic_lines(self):
        """ Create analytic items upon validation of an account.move.line having an analytic distribution.
        """
        self._validate_analytic_distribution()
        analytic_line_vals = []
        for line in self:
            analytic_line_vals.extend(line._prepare_analytic_lines())

        context = dict(self.env.context)
        context.pop('default_account_id', None)
        context['skip_analytic_sync'] = True
        self.env['account.analytic.line'].with_context(context).create(analytic_line_vals)

    def _prepare_analytic_lines(self):
        self.ensure_one()
        analytic_line_vals = []
        if self.analytic_distribution:
            # distribution_on_each_plan corresponds to the proportion that is distributed to each plan to be able to
            # give the real amount when we achieve a 100% distribution
            distribution_on_each_plan = {}
            for account_ids, distribution in self.analytic_distribution.items():
                line_values = self._prepare_analytic_distribution_line(float(distribution), account_ids, distribution_on_each_plan)
                if not self.company_currency_id.is_zero(line_values.get('amount')):
                    analytic_line_vals.append(line_values)

            self._round_analytic_distribution_line(analytic_line_vals)
        return analytic_line_vals

    def _prepare_analytic_distribution_line(self, distribution, account_ids, distribution_on_each_plan):
        """ Prepare the values used to create() an account.analytic.line upon validation of an account.move.line having
            analytic tags with analytic distribution.
        """
        self.ensure_one()
        account_field_values = {}
        decimal_precision = self.env['decimal.precision'].precision_get('Percentage Analytic')
        amount = 0
        for account in self.env['account.analytic.account'].browse(map(int, account_ids.split(","))).exists():
            distribution_plan = distribution_on_each_plan.get(account.root_plan_id, 0) + distribution
            if float_compare(distribution_plan, 100, precision_digits=decimal_precision) == 0:
                amount = -self.balance * (100 - distribution_on_each_plan.get(account.root_plan_id, 0)) / 100.0
            else:
                amount = -self.balance * distribution / 100.0
            distribution_on_each_plan[account.root_plan_id] = distribution_plan
            account_field_values[account.plan_id._column_name()] = account.id
        default_name = self.label or (self.ref or '/' + ' -- ' + (self.partner_id and self.partner_id.name or '/'))
        return {
            'name': default_name,
            'date': self.date,
            **account_field_values,
            'partner_id': self.partner_id.id,
            'unit_amount': self.quantity,
            'product_id': self.product_id and self.product_id.id or False,
            'product_uom_id': self.product_uom_id and self.product_uom_id.id or False,
            'amount': amount,
            'general_account_id': self.account_id.id,
            'ref': self.ref,
            'move_line_id': self.id,
            'user_id': self.move_id.invoice_user_id.id or self.env.uid,
            'company_id': self.company_id.id or self.env.company.id,
            'category': 'invoice' if self.move_id.is_sale_document() else 'vendor_bill' if self.move_id.is_purchase_document() else 'other',
        }

    def _related_analytic_distribution(self):
        """ Returns the analytic distribution set on the record which triggered the creation of this line. """
        return {}

    def _update_analytic_distribution(self):
        if self.env.context.get('skip_analytic_sync'):
            return
        for line in self:
            line.with_context(skip_analytic_sync=True).analytic_distribution = {
                analytic_line._get_distribution_key(): -analytic_line.amount / line.balance * 100
                if line.balance else 100
                for analytic_line in line.analytic_line_ids
            }

    def _round_analytic_distribution_line(self, analytic_lines_vals):
        """ Round the analytic lines amount, and cancel the rounding error. """
        if not analytic_lines_vals:
            return

        rounding_error = 0
        for line in analytic_lines_vals:
            rounded_amount = self.company_currency_id.round(line['amount'])
            rounding_error += rounded_amount - line['amount']
            line['amount'] = rounded_amount

        # distributing the rounding error
        for line in analytic_lines_vals:
            if self.company_currency_id.is_zero(rounding_error):
                break
            amt = max(
                self.company_currency_id.rounding,
                abs(self.company_currency_id.round(rounding_error / len(analytic_lines_vals)))
            )
            if rounding_error < 0.0:
                line['amount'] += amt
                rounding_error += amt
            else:
                line['amount'] -= amt
                rounding_error -= amt

    # -------------------------------------------------------------------------
    # INSTALLMENTS
    # -------------------------------------------------------------------------

    def _get_installments_data(self, payment_currency=None, payment_date=None, next_payment_date=None):
        move = self.move_id
        move.ensure_one()

        payment_date = payment_date or fields.Date.context_today(self)

        term_lines = self.sorted(key=lambda line: (line.date_maturity or date.max, line.date))
        sign = move.direction_sign
        installments = []
        first_installment_mode = False
        current_installment_mode = False
        for i, line in enumerate(term_lines, start=1):
            installment = {
                'number': i,
                'line': line,
                'date_maturity': line.date_maturity or line.date,
                'amount_residual_currency': line.amount_residual_currency,
                'amount_residual': line.amount_residual,
                'amount_residual_currency_unsigned': -sign * line.amount_residual_currency,
                'amount_residual_unsigned': -sign * line.amount_residual,
                'type': 'other',
                'reconciled': line.reconciled,
            }
            installments.append(installment)

            # Already reconciled.
            if line.reconciled:
                continue

            # Early payment discount.
            # In that case, we want to report the difference of the epd and display it on the UI.
            if move._is_eligible_for_early_payment_discount(payment_currency or line.currency_id, payment_date):
                installment.update({
                    'amount_residual_currency': line.discount_amount_currency,
                    'amount_residual': line.discount_balance,
                    'amount_residual_currency_unsigned': -sign * line.discount_amount_currency,
                    'amount_residual_unsigned': -sign * line.discount_balance,
                    'discount_amount_currency': line.amount_currency - line.discount_amount_currency,
                    'discount_amount': line.balance - line.discount_balance,
                    'type': 'early_payment_discount',
                })
                continue

            # Installments.
            # In case of overdue, all of them are sum as a default amount to be paid.
            # The next installment is added for the difference.
            if line.display_type == 'payment_term':
                if next_payment_date and (line.date_maturity or line.date) <= next_payment_date:
                    current_installment_mode = 'before_date'
                elif (line.date_maturity or line.date) < payment_date:
                    # Collect all overdue installments.
                    first_installment_mode = current_installment_mode = 'overdue'
                elif not first_installment_mode:
                    # Suggest the next installment in case of no overdue.
                    first_installment_mode = 'next'
                    current_installment_mode = 'next'
                elif current_installment_mode == 'overdue':
                    # After an overdue, just add the next installment for the difference.
                    current_installment_mode = 'next'
                installment['type'] = current_installment_mode

        return installments

    # -------------------------------------------------------------------------
    # MISC
    # -------------------------------------------------------------------------

    def _get_integrity_hash_fields(self):
        # Use the new hash version by default, but keep the old one for backward compatibility when generating the integrity report.
        hash_version = self.env.context.get('hash_version', MAX_HASH_VERSION)
        if hash_version == 1:
            return ['debit', 'credit', 'account_id', 'partner_id']
        elif hash_version in (2, 3, 4):
            return ['name', 'debit', 'credit', 'account_id', 'partner_id']
        raise NotImplementedError(f"hash_version={hash_version} doesn't exist")

    def _reconciled_lines(self):
        ids = []
        for aml in self.filtered('reconciled'):
            ids.extend([r.debit_move_id.id for r in aml.matched_debit_ids] if aml.credit > 0 else [r.credit_move_id.id for r in aml.matched_credit_ids])
            ids.append(aml.id)
        return ids

    def _reconciled_by_number(self) -> dict:
        """Get the mapping of all the lines matched with the lines in self grouped by matching number."""
        matching_numbers = [n for n in set(self.mapped('matching_number')) if n]
        if matching_numbers:
            return {number: lines.with_env(self.env) for number, lines in self.sudo()._read_group(
                domain=[('matching_number', 'in', matching_numbers)],
                groupby=['matching_number'],
                aggregates=['id:recordset'],
            )}
        return {}

    def _filter_reconciled_by_number(self, mapping: dict):
        """Get all the the lines matched with the lines in self.

        Uses a mapping built with `_reconciled_by_number` to avoid multiple calls to the database.
        """
        # We ignore Import matching numbers as they are not truly reconciled yet
        matching_numbers = [n for n in set(self.mapped('matching_number')) if n and not n.startswith('I')]

        return self | self.browse([_id for number in matching_numbers for _id in mapping[number].ids])

    def _all_reconciled_lines(self):
        """Get all the the lines matched with the lines in self."""
        return self._filter_reconciled_by_number(self._reconciled_by_number())

    def _get_attachment_domains(self):
        domains = [[
            ('res_model', '=', 'account.move'),
            ('res_id', 'in', self.move_id.ids),
            ('res_field', 'in', (False, 'invoice_pdf_report_file')),
        ]]
        if self.statement_id:
            domains.append([('res_model', '=', 'account.bank.statement'), ('res_id', 'in', self.statement_id.ids)])
        if self.payment_id:
            domains.append([('res_model', '=', 'account.payment'), ('res_id', 'in', self.payment_id.ids)])
        return domains

    @api.model
    def _get_attachment_by_record(self, id_model2attachments, move_line):
        return (
            id_model2attachments.get(('account.move', move_line.move_id.id))
            or id_model2attachments.get(('account.bank.statement', move_line.statement_id.id))
            or id_model2attachments.get(('account.payment', move_line.payment_id.id))
        )

    @api.model
    def _get_tax_exigible_domain(self):
        """ Returns a domain to be used to identify the move lines that are allowed
        to be taken into account in the tax report.
        """
        return Domain([
            # Lines on moves without any payable or receivable line are always exigible
            '|', ('move_id.always_tax_exigible', '=', True),

            # Lines with only tags are always exigible
            '|', '&', ('tax_line_id', '=', False), ('tax_ids', '=', False),

            # Lines from CABA entries are always exigible
            '|', ('move_id.tax_cash_basis_rec_id', '!=', False),

            # Lines from non-CABA taxes are always exigible
            '|', ('tax_line_id.tax_exigibility', '!=', 'on_payment'),
            ('tax_ids.tax_exigibility', '!=', 'on_payment'), # So: exigible if at least one tax from tax_ids isn't on_payment
        ])

    def _get_invoiced_qty_per_product(self):
        qties = defaultdict(float)
        for aml in self:
            qty = aml.product_uom_id._compute_quantity(aml.quantity, aml.product_id.uom_id)
            if aml.move_id.move_type == 'out_invoice':
                qties[aml.product_id] += qty
            elif aml.move_id.move_type == 'out_refund':
                qties[aml.product_id] -= qty
        return qties

    def _get_cogs_value(self):
        """ Get the COGS price unit in the product's default unit of measure.
        """
        self.ensure_one()
        return self.product_id.standard_price

    def _use_inventory_valuation(self):
        """ Whether this line's product is valued in real time in the stock valuation account:
        used to redirect a purchase line to that account, and to decide whether a sale/purchase
        line should get a COGS/price-difference entry at all. Overridden by `stock_account` to
        exclude dropshipped (or, via `repair`, already-accounted) lines, which never touch stock.
        """
        self.ensure_one()
        if self.product_id.valuation != 'real_time':
            return False
        return bool(self.product_id.is_storable)

    def _get_lock_date_protected_fields(self):
        """ Returns the names of the fields that should be protected by the accounting fiscal year and tax lock dates
        """
        tax_fnames = ['balance', 'tax_line_id', 'tax_ids', 'tax_tag_ids']
        fiscal_fnames = tax_fnames + ['account_id', 'journal_id', 'amount_currency', 'currency_id', 'partner_id']
        reconciliation_fnames = ['account_id', 'date', 'balance', 'amount_currency', 'currency_id']
        return {
            'tax': tax_fnames,
            'fiscal': fiscal_fnames,
            'reconciliation': reconciliation_fnames,
        }

    @api.model
    def get_import_templates(self):
        return [{
            'label': _('Template for Journal Items'),
            'template': '/account/static/xls/aml_import_template.xlsx'
        }]

    def _prepare_edi_vals_to_export(self):
        ''' The purpose of this helper is the same as '_prepare_edi_vals_to_export' but for a single invoice line.
        This includes the computation of the tax details for each invoice line or the management of the discount.
        Indeed, in some EDI, we need to provide extra values depending the discount such as:
        - the discount as an amount instead of a percentage.
        - the price_unit but after subtraction of the discount.

        :return: A python dict containing default pre-processed values.
        '''
        self.ensure_one()

        if self.discount == 100.0:
            gross_price_subtotal = self.currency_id.round(self.price_unit * self.quantity)
        else:
            gross_price_subtotal = self.currency_id.round(self.price_subtotal / (1 - self.discount / 100.0))

        res = {
            'line': self,
            'price_unit_after_discount': self.currency_id.round(self.price_unit * (1 - (self.discount / 100.0))),
            'price_subtotal_before_discount': gross_price_subtotal,
            'price_subtotal_unit': self.currency_id.round(self.price_subtotal / self.quantity) if self.quantity else 0.0,
            'price_total_unit': self.currency_id.round(self.price_total / self.quantity) if self.quantity else 0.0,
            'price_discount': gross_price_subtotal - self.price_subtotal,
            'price_discount_unit': (gross_price_subtotal - self.price_subtotal) / self.quantity if self.quantity else 0.0,
            'gross_price_total_unit': self.currency_id.round(gross_price_subtotal / self.quantity) if self.quantity else 0.0,
            'unece_uom_code': self.product_id.product_tmpl_id.uom_id._get_unece_code(),
        }
        return res

    def _check_edi_line_tax_required(self):
        return self.product_id.type != 'combo'

    def _get_aml_values(self, **kwargs):
        self.ensure_one()
        return {
            'name': self.name,
            'account_id': self.account_id.id,
            'currency_id': self.currency_id.id,
            'amount_currency': self.amount_currency,
            'balance': self.balance,
            'reconcile_model_id': self.reconcile_model_id.id,
            'analytic_distribution': self.analytic_distribution,
            'tax_repartition_line_id': self.tax_repartition_line_id.id,
            'tax_ids': [Command.set(self.tax_ids.ids)] + kwargs.pop('tax_ids', []),
            'tax_tag_ids': [Command.set(self.tax_tag_ids.ids)],
            'group_tax_id': self.group_tax_id.id,
            'partner_id': self.partner_id.id,
            **kwargs,
        }

    def _filter_aml_lot_valuation(self):
        """ Method used to filter the aml taken into account when computing the invoiced lot value in get_invoiced_lot_values
        Intended to be overriden in localization.
        """
        self.ensure_one()
        return self.move_id.state == 'posted' or self.move_id.payment_state == 'invoicing_legacy'

    def _get_aml_vals(self, hide_taxes):
        self.ensure_one()
        return {
            'label': self.label,
            'product': self.product_id,
            'taxes': [] if hide_taxes else [tax.tax_label for tax in self.tax_ids if tax.tax_label],
            'price_subtotal': self.price_subtotal,
            'price_total': self.price_total,
            'display_type': self.display_type,
            'quantity': self.quantity,
            'line_uom': self.product_uom_id,
            'product_uom': self.product_id.uom_id,
            'discount': self.discount,
        }

    def _get_collapsed_lines(self, children_lines):
        """
        Return a tax-wise summary when collapse_composition is enabled.
        Group product lines by their tax IDs and return one entry per group.
        """
        product_lines = children_lines.filtered(lambda l: l.display_type == 'product')
        result = []
        for taxes, lines_iter in groupby(product_lines, key=lambda l: l.tax_ids):
            lines = sum(lines_iter, start=self.env['account.move.line'])
            tax_labels = [tax.tax_label for tax in taxes if tax.tax_label]
            subtotal = sum(lines.mapped('price_subtotal'))
            total = sum(lines.mapped('price_total'))
            if not subtotal and not total and not tax_labels:
                continue
            result.append({
                'label': self.label,
                'taxes': tax_labels,
                'price_subtotal': subtotal,
                'price_total': total,
                'display_type': 'product',
                'quantity': 1,
                'line_uom': False,
                'product_uom': False,
                'discount': 0.0,
            })
        return result or [{
            'label': self.label,
            'taxes': [],
            'price_subtotal': 0.0,
            'price_total': 0.0,
            'display_type': 'product',
            'quantity': 0,
            'line_uom': False,
            'product_uom': False,
            'discount': 0.0,
        }]

    def _get_subsection_lines(self, subsection_line, children_lines):
        result = []
        lines_in_subsection = children_lines.filtered(lambda l: l.parent_id == subsection_line)
        for taxes, lines_iter in groupby(lines_in_subsection, key=lambda l: l.tax_ids):
            lines = sum(lines_iter, start=self.env['account.move.line'])
            tax_labels = [tax.tax_label for tax in taxes if tax.tax_label]
            subtotal = sum(l.price_subtotal for l in lines)
            total = sum(l.price_total for l in lines)
            if not subtotal and not total and not tax_labels:
                continue
            if subsection_line.collapse_composition or self.collapse_composition:
                result.append({
                    'label': subsection_line.name,
                    'product': False,
                    'taxes': tax_labels,
                    'price_subtotal': subtotal,
                    'price_total': total,
                    'display_type': 'product',
                    'quantity': 1,
                    'line_uom': False,
                    'product_uom': False,
                    'discount': 0.0,
                })
            else:
                # add the subsection
                result.append({
                    **subsection_line._get_aml_vals(hide_taxes=True),
                    'product': False,
                    'price_subtotal': subtotal,
                    'price_total': total,
                })
                # add the subsection children lines
                for line in lines:
                    result.append(line._get_aml_vals(hide_taxes=False))

        return result

    def _get_detailed_lines(self, children_lines, direct_children_lines, subsection_lines):
        section_subtotal = sum(l.price_subtotal for l in children_lines)
        section_total = sum(l.price_total for l in children_lines)
        # section summary
        result = [{
            'label': self.label,
            'product': False,
            'taxes': [],
            'price_subtotal': section_subtotal,
            'price_total': section_total,
            'display_type': self.display_type,
            'quantity': 0,
            'line_uom': False,
            'product_uom': False,
            'discount': 0.0,
        }]
        # direct children
        for line in direct_children_lines:
            result.append(line._get_aml_vals(hide_taxes=False))
        # subsection groups
        for subsection_line in subsection_lines:
            result.extend(self._get_subsection_lines(subsection_line, children_lines))

        return result or [{
            'label': self.label,
            'taxes': [],
            'price_subtotal': 0.0,
            'price_total': 0.0,
            'quantity': 0,
            'display_type': 'product',
        }]

    def _get_child_lines(self):
        """Return a formatted list of dicts representing the child lines of the given section or subsection."""
        self.ensure_one()

        children_lines = self.move_id.invoice_line_ids.filtered(lambda l: self in {l.parent_id, l.parent_id.parent_id}).sorted('sequence')
        subsection_lines = children_lines.filtered(lambda l: l.display_type == 'line_subsection')
        direct_children_lines = children_lines.filtered(lambda l: l.parent_id == self and l.display_type != 'line_subsection')

        if self.collapse_composition and self.display_type in ('line_section', 'line_subsection'):
            return self._get_collapsed_lines(children_lines)

        return self._get_detailed_lines(children_lines, direct_children_lines, subsection_lines)

    def get_section_subtotal(self):
        section_lines = self._get_section_lines()
        return sum(section_lines.mapped('price_subtotal'))

    def get_section_total(self):
        section_lines = self._get_section_lines()
        return sum(section_lines.mapped('price_total'))

    def _get_section_lines(self):
        self.ensure_one()
        return self.move_id.invoice_line_ids.filtered(self._is_line_in_section)

    # -------------------------------------------------------------------------
    # PUBLIC ACTIONS
    # -------------------------------------------------------------------------

    def open_reconcile_view(self):
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_account_moves_all_grouped_matching')
        ids = self._all_reconciled_lines().filtered(lambda l: l.matched_debit_ids or l.matched_credit_ids).ids
        action['domain'] = [('id', 'in', ids)]
        return clean_action(action, self.env)

    def action_open_business_doc(self):
        return self.move_id.action_open_business_doc()

    def action_automatic_entry(self, default_action=None):
        action = self.env['ir.actions.act_window']._for_xml_id('account.account_automatic_entry_wizard_action')
        # Force the values of the move line in the context to avoid issues
        ctx = dict(self.env.context)
        ctx.pop('active_id', None)
        ctx.pop('default_journal_id', None)
        ctx['active_ids'] = self.ids
        ctx['active_model'] = 'account.move.line'
        if default_action:
            ctx['default_action'] = default_action
        action['context'] = ctx
        return action

    def action_add_from_catalog(self):
        """ Will open the catalog view """
        move = self.env['account.move'].browse(self.env.context.get('order_id'))
        return move.with_context(child_field='line_ids').action_add_from_catalog()

    # -------------------------------------------------------------------------
    # Catalog
    # -------------------------------------------------------------------------

    def _consider_in_catalog(self, *args, **kwargs) -> bool:
        return super()._consider_in_catalog(*args, **kwargs) and self.display_type == 'product'

    def _get_quantity_field(self) -> str:
        return "quantity"

    def _get_product_uom_field(self) -> str:
        return "product_uom_id"

    def _get_catalog_unit_price(self, *args, **kwargs) -> float:
        return self[0].price_unit

    def _can_be_unlinked_from_catalog(self):
        return super()._can_be_unlinked_from_catalog() and self.parent_state in {'draft', 'sent'}

    # -------------------------------------------------------------------------
    # TOOLING
    # -------------------------------------------------------------------------

    def _conditional_add_to_compute(self, fname, condition):
        field = self._fields[fname]
        to_reset = self.filtered(lambda line:
            condition(line)
            and not self.env.is_protected(field, line)
        )
        to_reset.invalidate_recordset([fname])
        self.env.add_to_compute(field, to_reset)

    # -------------------------------------------------------------------------
    # HOOKS
    # -------------------------------------------------------------------------

    def _copy_data_extend_business_fields(self, values):
        self.ensure_one()

    def _get_downpayment_lines(self):
        ''' Return the downpayment move lines associated with the move line.
        This method is overridden in the sale order module.
        '''
        return self.env['account.move.line']

    def _get_discount_lines(self):
        ''' Return the discount move lines associated with the move line.'''
        return self.filtered(lambda line: line.display_type == 'discount')
