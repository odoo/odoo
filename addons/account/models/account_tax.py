from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tools import frozendict, groupby, html2plaintext, is_html_empty, split_every, SQL
from odoo.tools.float_utils import float_is_zero, float_repr, float_round, float_compare
from odoo.tools.translate import html_translate, adapt_translated_field_value
from collections import defaultdict
from markupsafe import Markup

import ast
import copy
import math
import re

TYPE_TAX_USE = [
    ('sale', 'Sales'),
    ('purchase', 'Purchases'),
    ('none', 'None'),
]


class Compute:
    __slots__ = ('_manual_result', '_result', '_unpack')

    def __init__(self, unpack):
        """ A value computed lazily: the first access to the value calls 'unpack' that is expected to set it (and
        usually the values of the other items computed by the same function).

        :param unpack:  The function computing the value, None if the value is set directly.
        """
        self._result = None
        self._manual_result = None
        self._unpack = unpack

    def is_set(self):
        """ Tell if the value has been computed. """
        return self._result is not None

    def is_manually_set(self):
        """ Tell if the value has been forced manually (see 'set_manually'). """
        return self._manual_result is not None

    def original_value(self):
        """ Get the computed value, ignoring the one forced manually. """
        return self._result

    def value(self):
        """ Get the value, computing it if not done yet. The value forced manually wins over the computed one. """
        if not self.is_set():
            self._unpack()
        if self.is_manually_set():
            return self._manual_result
        return self._result

    def set(self, result):
        """ Set the computed value.

        :param result: The computed value.
        """
        self._result = result

    def set_manually(self, result):
        """ Force the value, e.g. when the amounts are fixed by the user or by the journal items.

        :param result: The forced value.
        """
        self._manual_result = result


class AccountTaxGroup(models.Model):
    _name = 'account.tax.group'
    _description = 'Tax Group'
    _order = 'sequence asc, id'
    _check_company_auto = True
    _check_company_domain = models.check_company_domain_parent_of

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    country_id = fields.Many2one(
        string="Country",
        comodel_name='res.country',
        compute='_compute_country_id', store=True, readonly=False, precompute=True,
        help="The country for which this tax group is applicable.",
    )
    country_code = fields.Char(related="country_id.code")
    preceding_subtotal = fields.Char(
        string="Preceding Subtotal",
        help="If set, this value will be used on documents as the label of a subtotal excluding this tax group before displaying it. " \
             "If not set, the tax group will be displayed after the 'Untaxed amount' subtotal.",
        translate=True,
    )
    pos_receipt_label = fields.Char(string='PoS receipt label')

    @api.depends('company_id')
    def _compute_country_id(self):
        for group in self:
            group.country_id = group.company_id.account_fiscal_country_id or group.company_id.country_id


class AccountTax(models.Model):
    _name = 'account.tax'
    _inherit = ['mail.thread']
    _description = 'Tax'
    _order = 'sequence,id'
    _check_company_auto = True
    _rec_names_search = ('name', 'description', 'invoice_label')
    _check_company_domain = models.check_company_domain_parent_of

    name = fields.Char(string='Tax Name', required=True, translate=True, tracking=True)
    type_tax_use = fields.Selection(TYPE_TAX_USE, string='Tax Type', required=True, default="sale", tracking=True,
        help="Determines where the tax is selectable. Note: 'None' means a tax can't be used by itself, however it can still be used in a group. 'adjustment' is used to perform tax adjustment.")
    tax_scope = fields.Selection([('service', 'Services'), ('consu', 'Goods')], string="Tax Scope")
    amount_type = fields.Selection(default='percent', string="Tax Computation", required=True, tracking=True,
        selection=[('group', 'Group of Taxes'), ('fixed', 'Fixed'), ('percent', 'Percentage'), ('division', 'Percentage Tax Included')],
        help="""
    - Group of Taxes: The tax is a set of sub taxes.
    - Fixed: The tax amount stays the same whatever the price.
    - Percentage: The tax amount is a % of the price:
        e.g 100 * (1 + 10%) = 110 (not price included)
        e.g 110 / (1 + 10%) = 100 (price included)
    - Percentage Tax Included: The tax amount is a division of the price:
        e.g 180 / (1 - 10%) = 200 (not price included)
        e.g 200 * (1 - 10%) = 180 (price included)
        """)
    fiscal_position_ids = fields.Many2many(
        comodel_name='account.fiscal.position',
        relation='account_fiscal_position_account_tax_rel',
        column1='account_tax_id',
        column2='account_fiscal_position_id',
    )
    original_tax_ids = fields.Many2many(
        comodel_name='account.tax',
        relation='account_tax_alternatives',
        column1='dest_tax_id',  # This Replacement tax
        column2='src_tax_id',  # Domestic Tax to replace
        string="Replaces",
        copy=False,
        ui_domain="""[
            ('type_tax_use', '=', type_tax_use),
            ('is_domestic', '=', True),
        ]""",
        ondelete='cascade',
        help="List of taxes to replace when applying any of the stipulated fiscal positions.",
    )
    replacing_tax_ids = fields.Many2many(
        comodel_name='account.tax',
        relation='account_tax_alternatives',
        column1='src_tax_id',  # Domestic Tax to replace
        column2='dest_tax_id',  # This Replacement tax
        readonly=True,
        string="Replaced by",
    )
    display_alternative_taxes_field = fields.Boolean(compute='_compute_display_alternative_taxes_field')
    is_domestic = fields.Boolean(compute='_compute_is_domestic', store=True, precompute=True)
    active = fields.Boolean(default=True, help="Set active to false to hide the tax without removing it.")
    company_id = fields.Many2one('res.company', string='Company', required=True, readonly=True, default=lambda self: self.env.company)
    children_tax_ids = fields.Many2many('account.tax',
        'account_tax_filiation_rel', 'parent_tax', 'child_tax',
        check_company=True,
        string='Children Taxes')
    sequence = fields.Integer(required=True, default=1,
        help="The sequence field is used to define order in which the tax lines are applied.")
    amount = fields.Float(required=True, digits=(16, 4), default=0.0, tracking=True)
    description = fields.Html(string='Description', translate=html_translate)
    invoice_label = fields.Char(string='Label on Invoices', translate=True)
    tax_label = fields.Char(compute='_compute_tax_label')
    price_include = fields.Boolean(
        compute='_compute_price_include',
        search='_search_price_include',
        help="Determines whether the price you use on the product and invoices includes this tax.")
    company_price_include = fields.Selection(related="company_id.account_price_include")
    price_include_override = fields.Selection(
        selection=[('tax_included', 'Tax Included'), ('tax_excluded', 'Tax Excluded')],
        string='Included in Price',
        tracking=True,
        help="Overrides the Company's default on whether the price you use on the product and invoices includes this tax."
    )
    include_base_amount = fields.Boolean(string='Affect Base of Subsequent Taxes', default=False, tracking=True,
        help="If set, taxes with a higher sequence than this one will be affected by it, provided they accept it.")
    is_base_affected = fields.Boolean(
        string="Base Affected by Previous Taxes",
        default=True,
        tracking=True,
        help="If set, taxes with a lower sequence might affect this one, provided they try to do it.")
    analytic = fields.Boolean(string="Include in Analytic Cost", help="If set, the amount computed by this tax will be assigned to the same analytic account as the invoice line (if any)")
    tax_group_id = fields.Many2one(
        comodel_name='account.tax.group',
        string="Tax Group",
        compute='_compute_tax_group_id',
        inverse='_inverse_tax_group_id',
        readonly=False, store=True,
        required=True, precompute=True,
        ui_domain="[('country_id', 'in', (country_id, False))]")
    # Technical field to make the 'tax_exigibility' field invisible if the same named field is set to false in 'res.company' model
    hide_tax_exigibility = fields.Boolean(string='Hide Use Cash Basis Option', related='company_id.tax_exigibility', readonly=True)
    tax_exigibility = fields.Selection(
        [('on_invoice', 'Based on Invoice'),
         ('on_payment', 'Based on Payment'),
        ], string='Tax Exigibility', default='on_invoice',
        help="Based on Invoice: the tax is due as soon as the invoice is validated.\n"
        "Based on Payment: the tax is due as soon as the payment of the invoice is received.")
    cash_basis_transition_account_id = fields.Many2one(string="Cash Basis Transition Account",
        check_company=True,
        ui_domain="[('account_type', 'not in', ('asset_receivable', 'liability_payable'))]",
        comodel_name='account.account',
        help="Account used to transition the tax amount for cash basis taxes. It will contain the tax amount as long as the original invoice has not been reconciled ; at reconciliation, this amount cancelled on this account and put on the regular tax account.")
    invoice_repartition_line_ids = fields.One2many(
        string="Distribution for Invoices",
        comodel_name="account.tax.repartition.line",
        compute='_compute_invoice_repartition_line_ids', store=True, readonly=False,
        inverse_name="tax_id",
        domain=[('document_type', '=', 'invoice')],
        help="Distribution when the tax is used on an invoice",
    )
    refund_repartition_line_ids = fields.One2many(
        string="Distribution for Refund Invoices",
        comodel_name="account.tax.repartition.line",
        compute='_compute_refund_repartition_line_ids', store=True, readonly=False,
        inverse_name="tax_id",
        domain=[('document_type', '=', 'refund')],
        help="Distribution when the tax is used on a refund",
    )
    repartition_line_ids = fields.One2many(
        string="Distribution",
        comodel_name="account.tax.repartition.line",
        inverse_name="tax_id",
        copy=True,
    )
    country_id = fields.Many2one(
        string="Country",
        comodel_name='res.country',
        compute='_compute_country_id', readonly=False, store=True,
        required=True, precompute=True,
        help="The country for which this tax is applicable.",
    )
    country_code = fields.Char(related='country_id.code', readonly=True)
    company_country_code = fields.Char(
        related='company_id.account_fiscal_country_id.code',
        string="Fiscal Country Code of the Company",
    )
    is_used = fields.Boolean(string="Tax used", compute='_compute_is_used')
    repartition_lines_str = fields.Char(string="Distribution Lines", tracking=True, compute='_compute_repartition_lines_str')
    invoice_legal_notes = fields.Html(string="Legal Notes", translate=True, help="Legal mentions that have to be printed on the invoices.")
    # Technical field depicting if the tax has at least one repartition line with a percentage below 0.
    # Used for the taxes computation to manage the reverse charge taxes having a repartition +100 -100.
    has_negative_factor = fields.Boolean(compute='_compute_has_negative_factor')
    non_deductible_amount = fields.Float(compute='_compute_non_deductible_amount')
    account_move_line_ids = fields.Many2many(
        comodel_name='account.move.line',
        relation='account_move_line_account_tax_rel',
        column1='account_tax_id',
        column2='account_move_line_id',
        copy=False,
        readonly=True,
    )
    account_reconcile_model_line_ids = fields.Many2many(
        comodel_name='account.reconcile.model.line',
        relation='account_reconcile_model_line_account_tax_rel',
        column1='account_tax_id',
        column2='account_reconcile_model_line_id',
        copy=False,
        readonly=True,
    )

    @api.constrains('company_id', 'name', 'type_tax_use', 'tax_scope', 'country_id')
    def _constrains_name(self):
        for taxes in split_every(100, self.ids, self.browse):
            domains = []
            for tax in taxes:
                if tax.type_tax_use != 'none':
                    domains.append([
                        ('company_id', 'child_of', tax.company_id.root_id.id),
                        ('name', '=', tax.name),
                        ('type_tax_use', '=', tax.type_tax_use),
                        ('tax_scope', '=', tax.tax_scope),
                        ('country_id', '=', tax.country_id.id),
                        ('id', '!=', tax.id),
                    ])
            if duplicates := self.sudo().search(Domain.OR(domains)):
                raise ValidationError(
                    self.env._(
                        "Tax names must be unique!\n%(taxes)s",
                        taxes="\n".join(
                            self.env._(
                                "- %(name)s in %(company)s",
                                name=duplicate.name,
                                company=duplicate.company_id.name,
                            )
                            for duplicate in duplicates
                        ),
                    ),
                )

    @api.constrains('tax_group_id')
    def validate_tax_group_id(self):
        for record in self:
            if record.tax_group_id.country_id and record.tax_group_id.country_id != record.country_id:
                raise ValidationError(_("The tax group must have the same country_id as the tax using it."))

    @api.constrains('type_tax_use', 'company_id')
    def _check_default_taxes(self):
        for tax in self:
            if tax.company_id.account_sale_tax_id == tax and tax.type_tax_use != 'sale':
                raise ValidationError(_("Default Sale Tax must be a tax with 'Sales' type."))
            if tax.company_id.account_purchase_tax_id == tax and tax.type_tax_use != 'purchase':
                raise ValidationError(_("Default Purchase Tax must be a tax with 'Purchases' type."))

    @api.model
    @api.readonly
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        domain = Domain(domain or Domain.TRUE)
        if 'search_default_domestictax' in self.env.context:
            domain &= Domain('fiscal_position_ids', '=', False) | Domain('fiscal_position_ids.is_domestic', '=', True)
        if fp_id := self.env.context.get('dynamic_fiscal_position_id'):
            domain &= Domain('fiscal_position_ids', 'in', [False, int(fp_id)])
        if self.env.context.get('hide_original_tax_ids') and fp_id:
            domain &= Domain('replacing_tax_ids', 'not any', domain) | Domain.custom(
                to_sql=lambda table: SQL(
                    "EXISTS (SELECT 1 FROM %s WHERE %s = %s AND %s = %s)",
                    SQL.identifier('account_tax_alternatives'),
                    SQL.identifier('src_tax_id'),
                    table.id,
                    SQL.identifier('dest_tax_id'),
                    table.id,
                ),
            )
        return super().name_search(name, domain, operator, limit)

    @api.depends('company_id')
    def _compute_country_id(self):
        for tax in self:
            tax.country_id = tax.tax_group_id.country_id or tax.company_id.account_fiscal_country_id or tax.company_id.country_id or tax.country_id

    @api.depends('company_id', 'country_id')
    def _compute_tax_group_id(self):
        by_country_company = defaultdict(self.browse)
        for tax in self:
            country = tax.country_id or tax.company_id.account_fiscal_country_id or tax.company_id.country_id
            if (
                not tax.tax_group_id
                or tax.tax_group_id.country_id != country
                or tax.tax_group_id.company_id != tax.company_id
            ):
                by_country_company[country, tax.company_id] += tax
        for (country, company), taxes in by_country_company.items():
            taxes.tax_group_id = self.env['account.tax.group'].search([
                *self.env['account.tax.group']._check_company_domain(company),
                ('country_id', '=', country.id),
            ], limit=1) or self.env['account.tax.group'].search([
                *self.env['account.tax.group']._check_company_domain(company),
                ('country_id', '=', False),
            ], limit=1)

    def _inverse_tax_group_id(self):
        for tax in self:
            if tax.tax_group_id.country_id:
                tax.country_id = tax.tax_group_id.country_id

    @api.depends('price_include_override')
    def _compute_price_include(self):
        for tax in self:
            tax.price_include = (
                tax.price_include_override == 'tax_included'
                or (tax.company_price_include == 'tax_included'
                    and not tax.price_include_override)
            )

    def _search_price_include(self, operator, value):
        if operator not in ('in', 'not in'):
            return NotImplemented
        assert list(value) == [True]
        tax_value = 'tax_included' if operator == 'in' else 'tax_excluded'
        return [
            '|', ('price_include_override', '=', tax_value),
                '&', ('price_include_override', '=', False),
                        ('company_price_include', '=', tax_value),
        ]

    @api.depends('company_id', 'company_id.domestic_fiscal_position_id', 'fiscal_position_ids')
    def _compute_is_domestic(self):
        for tax in self:
            tax.is_domestic = not tax.fiscal_position_ids or tax.company_id.domestic_fiscal_position_id in tax.fiscal_position_ids._origin

    @api.depends('fiscal_position_ids')
    def _compute_display_alternative_taxes_field(self):
        for tax in self:
            tax.display_alternative_taxes_field = (
                tax.original_tax_ids
                or (
                    tax.fiscal_position_ids
                    and tax.fiscal_position_ids._origin != tax.company_id.domestic_fiscal_position_id  # _origin used to get the actual records
                )
            )

    @api.depends('account_move_line_ids', 'account_reconcile_model_line_ids')
    def _compute_is_used(self):
        TaxesSudo = self.env['account.tax'].sudo()
        used_taxes = TaxesSudo.search([
            ('id', 'in', self._origin.ids),
            ('account_move_line_ids', '!=', False),
        ])
        if taxes_to_check := self._origin - used_taxes:
            used_taxes |= TaxesSudo.search([
                ('id', 'in', taxes_to_check.ids),
                ('account_reconcile_model_line_ids', '!=', False),
            ])
        for tax in self:
            tax.is_used = tax._origin in used_taxes

    @api.depends('is_used', 'repartition_line_ids.account_id', 'repartition_line_ids.sequence', 'repartition_line_ids.factor_percent', 'repartition_line_ids.use_in_tax_closing', 'repartition_line_ids.tag_ids')
    def _compute_repartition_lines_str(self):
        for tax in self:
            repartition_lines_str = tax.repartition_lines_str or ""
            if tax.is_used:
                repartition_line_info = {}
                invoice_sequence = 0
                refund_sequence = 0
                for repartition_line in tax.repartition_line_ids.sorted(key=lambda r: (r.document_type, r.sequence)):
                    # Clean sequence numbers to avoid unnecessary logging when complex
                    # operations are executed such as:
                    #   1. Create a invoice repartition line with a factor of 50%
                    #   2. Delete the invoice line above
                    #   3. Update the last refund repartition line factor to 50%
                    sequence = (invoice_sequence := invoice_sequence + 1) if repartition_line.document_type == 'invoice' else (refund_sequence := refund_sequence + 1)
                    repartition_line_info[(repartition_line.document_type, sequence)] = {
                        _('Factor Percent'): repartition_line.factor_percent,
                        _('Account'): repartition_line.account_id.display_name or _('None'),
                        _('Tax Grids'): repartition_line.tag_ids.mapped('name') or _('None'),
                        _('Use in tax closing'): _('True') if repartition_line.use_in_tax_closing else _('False'),
                    }
                repartition_lines_str = str(repartition_line_info)
            tax.repartition_lines_str = repartition_lines_str

    def _message_log_repartition_lines(self, old_values_str, new_values_str):
        self.ensure_one()
        if not self.is_used:
            return

        old_line_values_dict = ast.literal_eval(old_values_str or '{}')
        new_line_values_dict = ast.literal_eval(new_values_str)

        # Categorize the lines that were added/removed/modified
        modified_lines = [
            (line, old_line_values_dict[line], new_line_values_dict[line])
            for line in old_line_values_dict.keys() & new_line_values_dict.keys()
        ]
        added_and_deleted_lines = [
            (line, self.env._('Removed'), old_line_values_dict[line])
            if line in old_line_values_dict
            else (line, self.env._('New'), new_line_values_dict[line])
            for line in old_line_values_dict.keys() ^ new_line_values_dict.keys()
        ]

        for (document_type, sequence), old_value, new_value in modified_lines:
            diff_keys = [key for key in old_value if old_value[key] != new_value[key]]
            if diff_keys:
                self._track_add(
                    {self.id: {fname: str(old_value[fname]) for fname in diff_keys}},  # everything logged as pure char
                    end_values={self.id: {fname: str(new_value[fname]) for fname in diff_keys}},  # everything logged as pure char
                    fields_info={fname: {'type': 'char', 'string': fname} for fname in diff_keys},
                    body=Markup("<b>{type}</b> {rep} {seq}").format(
                        type=document_type.capitalize(),
                        rep=_('repartition line'),
                        seq=sequence,
                    )
                )
                self._track_finalize()

        for (document_type, sequence), operation, value in added_and_deleted_lines:
            changed = [key for key in value if value[key]]
            if changed:
                self._track_add(
                    {self.id: {fname: False for fname in changed}},
                    end_values={self.id: {fname: str(value[fname]) for fname in changed}},  # everything logged as pure char
                    fields_info={fname: {'type': 'char', 'string': fname} for fname in changed},
                    body=Markup("<b>{op} {type}</b> {rep} {seq}").format(
                        op=operation,
                        type=document_type.capitalize(),
                        rep=_('repartition line'),
                        seq=sequence,
                    )
                )
                self._track_finalize()
        return

    def _track_execute(self, track_init_values, trackings, track_records=None):
        to_update, old_values, new_values = self.browse(), [], []
        super_trackings = {}
        for record in self:
            changes, tracking_values = trackings.get(record.id, (None, None))
            if changes and 'repartition_lines_str' in changes:
                to_update |= record
                repartition_lines_str_track = next((value for value in tracking_values if value.get('field_name') == 'repartition_lines_str'), {})
                old_values.append(repartition_lines_str_track.get('old_value_char'))
                new_values.append(repartition_lines_str_track.get('new_value_char'))
            super_changes = [fname for fname in changes if fname != 'repartition_lines_str']
            super_trackings[record.id] = (super_changes, tracking_values)
        res = super()._track_execute(track_init_values, super_trackings, track_records=track_records)
        for record, old_value, new_value in zip(to_update, old_values, new_values):
            record._message_log_repartition_lines(old_value, new_value)
        return res

    @api.depends('company_id')
    def _compute_invoice_repartition_line_ids(self):
        for tax in self:
            if not tax.invoice_repartition_line_ids:
                tax.invoice_repartition_line_ids = [
                    Command.create({'document_type': 'invoice', 'repartition_type': 'base', 'tag_ids': []}),
                    Command.create({'document_type': 'invoice', 'repartition_type': 'tax', 'tag_ids': []}),
                ]

    @api.depends('company_id')
    def _compute_refund_repartition_line_ids(self):
        for tax in self:
            if not tax.refund_repartition_line_ids:
                tax.refund_repartition_line_ids = [
                    Command.create({'document_type': 'refund', 'repartition_type': 'base', 'tag_ids': []}),
                    Command.create({'document_type': 'refund', 'repartition_type': 'tax', 'tag_ids': []}),
                ]

    @api.depends('invoice_repartition_line_ids.factor', 'invoice_repartition_line_ids.repartition_type')
    def _compute_has_negative_factor(self):
        for tax in self:
            tax_reps = tax.invoice_repartition_line_ids.filtered(lambda x: x.repartition_type == 'tax')
            tax.has_negative_factor = bool(tax_reps.filtered(lambda tax_rep: tax_rep.factor < 0.0))

    @staticmethod
    def _parse_name_search(name):
        """
        Parse the name to search the taxes faster.
        Technical:  0EUM      => 0%E%U%M
                    21M       => 2%1%M%   where the % represents 0, 1 or multiple characters in a SQL 'LIKE' search.
                    21" M"    => 2%1% M%
                    21" M"co  => 2%1% M%c%o%
        Examples:   0EUM      => VAT 0% EU M.
                    21M       => 21% M , 21% EU M, 21% M.Cocont and 21% EX M.
                    21" M"    => 21% M and 21% M.Cocont.
                    21" M"co  => 21% M.Cocont.
        """
        regex = r"(\"[^\"]*\")"
        list_name = re.split(regex, name)
        for i, name in enumerate(list_name.copy()):
            if not name:
                continue
            if re.search(regex, name):
                list_name[i] = "%" + name.replace("%", "_").replace("\"", "") + "%"
            else:
                list_name[i] = '%'.join(re.sub(r"\W+", "", name))
        return ''.join(list_name)

    @api.model
    def _search(self, domain, *args, **kwargs):
        """
        Intercept the search on `name` to allow searching more freely on taxes
        when using `like` or `ilike`.
        """
        def preprocess_name(cond):
            if (
                cond.field_expr in ('name', 'display_name')
                and cond.operator in ('like', 'ilike')
                and isinstance(cond.value, str)
            ):
                return Domain(cond.field_expr, cond.operator, AccountTax._parse_name_search(cond.value))
            return cond
        domain = Domain(domain).map_conditions(preprocess_name)
        return super()._search(domain, *args, **kwargs)

    def _check_repartition_lines(self, lines):
        self.ensure_one()

        base_line = lines.filtered(lambda x: x.repartition_type == 'base')
        if len(base_line) != 1:
            raise ValidationError(_("Invoice and credit note distribution should each contain exactly one line for the base."))

    @api.constrains('invoice_repartition_line_ids', 'refund_repartition_line_ids', 'repartition_line_ids')
    def _validate_repartition_lines(self):
        for record in self:
            # if the tax is an aggregation of its sub-taxes (group) it can have no repartition lines
            if record.amount_type == 'group' and \
                    not record.invoice_repartition_line_ids and \
                    not record.refund_repartition_line_ids:
                continue

            invoice_repartition_line_ids = record.invoice_repartition_line_ids.sorted(lambda l: (l.sequence, l.id))
            refund_repartition_line_ids = record.refund_repartition_line_ids.sorted(lambda l: (l.sequence, l.id))
            record._check_repartition_lines(invoice_repartition_line_ids)
            record._check_repartition_lines(refund_repartition_line_ids)

            if len(invoice_repartition_line_ids) != len(refund_repartition_line_ids):
                raise ValidationError(_("Invoice and credit note distribution should have the same number of lines."))

            if not invoice_repartition_line_ids.filtered(lambda x: x.repartition_type == 'tax') or \
                    not refund_repartition_line_ids.filtered(lambda x: x.repartition_type == 'tax'):
                raise ValidationError(_("Invoice and credit note repartition should have at least one tax repartition line."))

            index = 0
            while index < len(invoice_repartition_line_ids):
                inv_rep_ln = invoice_repartition_line_ids[index]
                ref_rep_ln = refund_repartition_line_ids[index]
                if inv_rep_ln.repartition_type != ref_rep_ln.repartition_type or inv_rep_ln.factor_percent != ref_rep_ln.factor_percent:
                    raise ValidationError(_("Invoice and credit note distribution should match (same percentages, in the same order)."))
                index += 1

            tax_reps = invoice_repartition_line_ids.filtered(lambda tax_rep: tax_rep.repartition_type == 'tax')
            total_pos_factor = sum(tax_reps.filtered(lambda tax_rep: tax_rep.factor > 0.0).mapped('factor'))
            if float_compare(total_pos_factor, 1.0, precision_digits=2):
                raise ValidationError(_("Invoice and credit note distribution should have a total factor (+) equals to 100."))
            total_neg_factor = sum(tax_reps.filtered(lambda tax_rep: tax_rep.factor < 0.0).mapped('factor'))
            if total_neg_factor and float_compare(total_neg_factor, -1.0, precision_digits=2):
                raise ValidationError(_("Invoice and credit note distribution should have a total factor (-) equals to 100."))

    @api.constrains('children_tax_ids', 'type_tax_use')
    def _check_children_scope(self):
        for tax in self:
            if tax._has_cycle('children_tax_ids'):
                raise ValidationError(_("Recursion found for tax “%s”.", tax.name))
            if any(
                child.type_tax_use not in ('none', tax.type_tax_use)
                or child.tax_scope not in (tax.tax_scope, False)
                for child in tax.children_tax_ids
            ):
                raise ValidationError(_('The application scope of taxes in a group must be either the same as the group or left empty.'))
            if any(
                child.amount_type == 'group'
                for child in tax.children_tax_ids
            ):
                raise ValidationError(_('Nested group of taxes are not allowed.'))

    @api.constrains('company_id')
    def _check_company_consistency(self):
        if self.env.context.get('from_account_tax_creation') is True:
            # we're creating a new tax, skip usage consistency check as there
            # could not be any usage prior to its creation.
            return
        for company, taxes in groupby(self, lambda tax: tax.company_id):
            if self.env['account.move.line'].search_count([
                '|',
                ('tax_line_id', 'in', [tax.id for tax in taxes]),
                ('tax_ids', 'in', [tax.id for tax in taxes]),
                '!', ('company_id', 'child_of', company.id)
            ], limit=1):
                raise UserError(_("You can't change the company of your tax since there are some journal items linked to it."))

    def _sanitize_vals(self, vals):
        """Normalize the create/write values."""
        sanitized = vals.copy()

        # Wrap plain text in <div> if description has no HTML tags to avoid the padding with automatically added <p>
        if sanitized.get('description'):
            sanitized['description'] = adapt_translated_field_value(
                self.env,
                self._fields["description"],
                sanitized.get('description'),
                lambda lang, v: f"<div>{v}</div>" if not re.search(r'<[^>]+>', v) else v,
            )

        # Allow to provide invoice_repartition_line_ids and refund_repartition_line_ids by dispatching them
        # correctly in the repartition_line_ids
        if 'repartition_line_ids' in sanitized and (
            'invoice_repartition_line_ids' in sanitized
            or 'refund_repartition_line_ids' in sanitized
        ):
            del sanitized['repartition_line_ids']
        for doc_type in ('invoice', 'refund'):
            fname = f"{doc_type}_repartition_line_ids"
            if fname in sanitized:
                repartition = sanitized.setdefault('repartition_line_ids', [])
                for command_vals in sanitized.pop(fname):
                    if command_vals[0] == Command.CREATE:
                        repartition.append(Command.create({'document_type': doc_type, **command_vals[2]}))
                    elif command_vals[0] == Command.UPDATE:
                        repartition.append(Command.update(command_vals[1], {'document_type': doc_type, **command_vals[2]}))
                    else:
                        repartition.append(command_vals)
                sanitized[fname] = []
        return sanitized

    @api.model_create_multi
    def create(self, vals_list):
        self.env.cr.cache.pop('retrieved_tax_map', None)
        # Remove all 'default_*' keys from the context except 'default_type_tax_use'
        # so that taxes quick-created from views retain the expected tax type.
        context = {
            k: v for k, v in self.env.context.items()
            if not k.startswith('default_') or k == 'default_type_tax_use'
        }
        context.update({
            'mail_create_nosubscribe': True,  # At create or message_post, do not subscribe the current user to the record thread
            'mail_auto_subscribe_no_notify': True,  # Do no notify users set as followers of the mail thread
            'mail_create_nolog': True,  # At create, do not log the automatic "<Document> created" message
            'from_account_tax_creation': True,  # At create, skip some usage consistency checks
        })
        taxes = super(AccountTax, self.with_context(context)).create([self._sanitize_vals(vals) for vals in vals_list])
        return taxes.with_context(self.env.context)

    def write(self, vals):
        self.env.cr.cache.pop('retrieved_tax_map', None)
        return super().write(self._sanitize_vals(vals))

    @api.depends('type_tax_use', 'tax_scope')
    @api.depends_context('append_fields', 'formatted_display_name')
    def _compute_display_name(self):
        type_tax_uses = dict(self._fields['type_tax_use']._description_selection(self.env))
        scopes = dict(self._fields['tax_scope']._description_selection(self.env))

        needs_markdown = self.env.context.get('formatted_display_name')
        wrapper = "\t--%s--" if needs_markdown else " (%s)"
        fields_to_include = set(self.env.context.get('append_fields') or [])

        for record in self:
            if name := record.name:
                if 'type_tax_use' in fields_to_include and (use := type_tax_uses.get(record.type_tax_use)):
                    name += wrapper % use
                if 'company_id' in fields_to_include and len(self.env.companies) > 1:
                    name += wrapper % record.company_id.display_name
                if needs_markdown and (scope := scopes.get(record.tax_scope)):  # scope is always in the dropdown options, never in the tag
                    name += wrapper % scope
                if record.country_id != record.company_id._accessible_branches()[:1].account_fiscal_country_id:
                    name += wrapper % record.country_code

            record.display_name = name

    @api.depends('name', 'invoice_label')
    def _compute_tax_label(self):
        for tax in self:
            tax.tax_label = tax.invoice_label or tax.name

    @api.depends(
        'invoice_repartition_line_ids.repartition_type',
        'invoice_repartition_line_ids.use_in_tax_closing',
        'invoice_repartition_line_ids.factor_percent',
    )
    def _compute_non_deductible_amount(self):
        for tax in self:
            tax.non_deductible_amount = sum(
                rep_line.factor_percent / 100.0
                for rep_line in tax.invoice_repartition_line_ids
                if rep_line.repartition_type == 'tax' and not rep_line.use_in_tax_closing
            )

    @api.onchange('amount_type')
    def onchange_amount_type(self):
        if self.amount_type != 'group':
            self.children_tax_ids = [(5,)]
        if self.amount_type == 'group':
            self.invoice_label = None

    @api.onchange('price_include')
    def onchange_price_include(self):
        if self.price_include:
            self.include_base_amount = True

    # -------------------------------------------------------------------------
    # HELPERS IN BOTH PYTHON/JAVASCRIPT (account_tax.js / account_tax.py)
    # -------------------------------------------------------------------------

    # -------------------------------------------------------------------------
    # GENERIC REPRESENTATION OF BUSINESS OBJECTS & METHODS
    # -------------------------------------------------------------------------

    @api.model
    def _export_base_line_extra_tax_data(self, base_line):
        """ Export the extra values about the taxes engine into the extra_tax_data json field.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_line: A base line generated by '_prepare_base_line_for_taxes_computation'.
        :return: A dictionary to be stored into the 'extra_tax_data' field.
        """
        results = {}
        if base_line['computation_key']:
            results['computation_key'] = base_line['computation_key']

        store_source_data = False
        if base_line['manual_total_excluded_currency'] is not None:
            results['manual_total_excluded_currency'] = base_line['manual_total_excluded_currency']
            store_source_data = True
        if base_line['manual_total_excluded'] is not None:
            results['manual_total_excluded'] = base_line['manual_total_excluded']
            store_source_data = True
        if base_line['manual_tax_amounts']:
            results['manual_tax_amounts'] = base_line['manual_tax_amounts']
            store_source_data = True

        if store_source_data:
            results.update({
                'currency_id': base_line['currency_id'].id,
                'price_unit': base_line['price_unit'],
                'discount': base_line['discount'],
                'quantity': base_line['quantity'],
                'rate': base_line['rate'],
            })
        return results

    @api.model
    def _import_base_line_extra_tax_data(self, base_line, extra_tax_data):
        """ Import the 'extra_tax_data' json value into the base line passed as parameter.
        For 'manual_tax_amounts', if the setup of the base line has been manually edited, we don't import the custom tax amounts from
        'extra_tax_data.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_line:       A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param extra_tax_data:  The value stored in one of the 'extra_tax_data' field.
        :return:                The values to be added into the base line.
        """
        results = {}
        if extra_tax_data and extra_tax_data.get('computation_key'):
            results['computation_key'] = extra_tax_data['computation_key']

        manual_tax_amounts = extra_tax_data.get('manual_tax_amounts') or {} if extra_tax_data else None
        extra_tax_data_tax_ids = set(manual_tax_amounts or {})
        sorted_taxes = base_line['tax_ids']._flatten_taxes_and_sort_them()[0]
        if (
            extra_tax_data
            and extra_tax_data.get('currency_id')
            and base_line['currency_id'].id == extra_tax_data['currency_id']
            and base_line['currency_id'].compare_amounts(base_line['price_unit'], extra_tax_data['price_unit']) == 0
            and base_line['currency_id'].compare_amounts(base_line['discount'], extra_tax_data['discount']) == 0
            and base_line['currency_id'].compare_amounts(base_line['quantity'], extra_tax_data['quantity']) == 0
            and len(sorted_taxes) == len(extra_tax_data_tax_ids)
            and all(str(tax.id) in extra_tax_data_tax_ids for tax in sorted_taxes)
        ):
            results['price_unit'] = extra_tax_data['price_unit']

            if base_line['rate'] and extra_tax_data.get('rate'):
                delta_rate = base_line['rate'] / extra_tax_data['rate']
            else:
                delta_rate = 1.0

            if 'manual_total_excluded_currency' in extra_tax_data:
                results['manual_total_excluded_currency'] = extra_tax_data['manual_total_excluded_currency']
            if 'manual_total_excluded' in extra_tax_data:
                results['manual_total_excluded'] = extra_tax_data['manual_total_excluded'] / delta_rate

            if manual_tax_amounts:
                results['manual_tax_amounts'] = {}
                for tax_id_str, amounts in extra_tax_data['manual_tax_amounts'].items():
                    results['manual_tax_amounts'][tax_id_str] = dict(amounts)
                    if 'tax_amount' in amounts:
                        results['manual_tax_amounts'][tax_id_str]['tax_amount'] /= delta_rate
                    if 'base_amount' in amounts:
                        results['manual_tax_amounts'][tax_id_str]['base_amount'] /= delta_rate

        return results

    @api.model
    def _reverse_quantity_base_line_extra_tax_data(self, extra_tax_data):
        """ Reverse all sign in extra_tax_data using the quantity.

        [!] Only added python-side.

        :param extra_tax_data: The manual taxes data stored on records.
        :return: The extra_tax_data but reversed.
        """
        if not extra_tax_data:
            return None

        new_extra_tax_data = copy.deepcopy(extra_tax_data)
        for field in ('quantity', 'manual_total_excluded_currency', 'manual_total_excluded'):
            if new_extra_tax_data.get(field):
                new_extra_tax_data[field] *= -1
        if new_extra_tax_data.get('manual_tax_amounts'):
            for current_manual_tax_amounts in new_extra_tax_data['manual_tax_amounts'].values():
                for suffix in ('_currency', ''):
                    for prefix in ('base', 'tax'):
                        field = f'{prefix}_amount{suffix}'
                        if current_manual_tax_amounts.get(field):
                            current_manual_tax_amounts[field] *= -1
        return new_extra_tax_data

    def _reverse_base_line_sign(self, base_line, field='quantity'):
        """ Reverse the sign of the quantity/price_unit plus all data in tax details.

        [!] Only added python-side.

        :param base_line: The base_line.
        :return: The base_line that is no longer a refund line.
        """
        if not base_line['is_refund']:
            return base_line

        new_base_line = {**base_line}
        if field == 'quantity':
            new_base_line['quantity'] = -base_line['quantity']
        else:  # field == 'price_unit'
            new_base_line['price_unit'] = -base_line['price_unit']
        tax_details = new_base_line['tax_details']
        new_tax_details = new_base_line['tax_details'] = {
            f'{prefix}{field}{suffix}': -tax_details[f'{prefix}{field}{suffix}']
            for prefix in ('raw_', '')
            for field in ('total_excluded', 'total_included')
            for suffix in ('_currency', '')
        }
        for suffix in ('_currency', ''):
            field = f'delta_total_excluded{suffix}'
            new_tax_details[field] = -tax_details[field]

        new_tax_details['taxes_data'] = new_taxes_data = []
        for tax_data in tax_details['taxes_data']:
            new_tax_data = {**tax_data}
            for prefix in ('raw_', ''):
                for suffix in ('_currency', ''):
                    for field in ('base_amount', 'tax_amount'):
                        field = f'{prefix}{field}{suffix}'
                        new_tax_data[field] = -tax_data[field]
            new_taxes_data.append(new_tax_data)

        return new_base_line

    @api.model
    def _turn_base_line_is_refund_flag_off(self, base_line):
        """ Reverse the sign of the quantity plus all data in tax details.

        [!] Only added python-side.

        :param base_line: The base_line.
        :return: The base_line that is no longer a refund line.
        """
        if not base_line['is_refund']:
            return base_line

        new_base_line = self._reverse_base_line_sign(base_line)
        new_base_line['is_refund'] = False
        return new_base_line

    @api.model
    def _turn_base_lines_is_refund_flag_off(self, base_lines):
        """ Reverse the sign of the quantity plus all data in tax details.

        [!] Only added python-side.

        :param base_lines: The base_lines.
        :return: The base_lines that is no longer a refund lines.
        """
        return [self._turn_base_line_is_refund_flag_off(base_line) for base_line in base_lines]

    @api.model
    def _get_base_line_field_value_from_record(self, record, field, extra_values, fallback, from_base_line=False):
        """ Helper to extract a default value for a record or something looking like a record.

        Suppose field is 'product_id' and fallback is 'self.env['product.product']'

        if record is an account.move.line, the returned product_id will be `record.product_id._origin`.
        if record is a dict, the returned product_id will be `record.get('product_id', fallback)`.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param record:          A record or a dict or a falsy value.
        :param field:           The name of the field to extract.
        :param extra_values:    The extra kwargs passed in addition of 'record'.
        :param fallback:        The value to return if not found in record or extra_values.
        :param from_base_line:  Indicate if the value has to be retrieved automatically from the base_line and not the record.
                                False by default.
        :return:                The field value corresponding to 'field'.
        """
        need_origin = isinstance(fallback, models.Model)
        if field in extra_values:
            value = extra_values[field] or fallback
        elif isinstance(record, models.Model) and field in record._fields and not from_base_line:
            value = record[field]
        elif isinstance(record, dict):
            value = record.get(field, fallback)
        else:
            value = fallback
        if need_origin:
            value = value._origin
        return value

    @api.model
    def _prepare_base_line_for_taxes_computation(self, record, **kwargs):
        """ Convert any representation of a business object ('record') into a base line being a python
        dictionary that will be used to use the generic helpers for the taxes computation.

        The whole method is designed to ease the conversion from a business record.
        For example, when passing either account.move.line, either sale.order.line or purchase.order.line,
        providing explicitely a 'product_id' in kwargs is not necessary since all those records already have
        an `product_id` field.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param record:  A representation of a business object a.k.a a record or a dictionary.
        :param kwargs:  The extra values to override some values that will be taken from the record.
        :return:        A dictionary representing a base line.
        """
        def load(field, fallback):
            return self._get_base_line_field_value_from_record(record, field, kwargs, fallback)

        currency = (
            load('currency_id', None)
            or load('company_currency_id', None)
            or load('company_id', self.env['res.company']).currency_id
            or self.env['res.currency']
        )

        base_line = {
            **kwargs,
            'record': record,
            'id': load('id', 0),

            # Basic fields:
            'product_id': load('product_id', self.env['product.product']),
            'product_uom_id': load('product_uom_id', self.env['uom.uom']),
            'tax_ids': load('tax_ids', self.env['account.tax']),
            'price_unit': load('price_unit', 0.0),
            'quantity': load('quantity', 0.0),
            'discount': load('discount', 0.0),
            'currency_id': currency,

            # The special_mode for the taxes computation:
            # - False for the normal behavior.
            # - total_included to force all taxes to be price included.
            # - total_excluded to force all taxes to be price excluded.
            'special_mode': kwargs.get('special_mode') or False,

            # The document_tax_mode for the taxes computation:
            # - False for non-document cases.
            # - tax_included to get price_unit including all taxes.
            # - tax_excluded to get price_unit excluding all taxes.
            'document_tax_mode': load('document_tax_mode', False),

            # A special typing of base line for some custom behavior:
            # - False for the normal behavior.
            # - early_payment if the base line represent an early payment in mixed mode.
            # - cash_rounding if the base line is a delta to round the business object for the cash rounding feature.
            # - non_deductible if the base line is used to compute non deductible amounts in bills.
            'special_type': kwargs.get('special_type') or False,

            # All computation are managing the foreign currency and the local one.
            # This is the rate to be applied when generating the tax details (see '_add_tax_details').
            'rate': load('rate', 1.0),

            # ===== Accounting stuff =====

            # The sign of the business object regarding its accounting balance.
            'sign': load('sign', 1.0),

            # If the document is a refund or not to know which repartition lines must be used.
            'is_refund': load('is_refund', False),

            # Extra fields for tax lines generation:
            'partner_id': load('partner_id', self.env['res.partner']),
            'account_id': load('account_id', self.env['account.account']),
            'analytic_distribution': load('analytic_distribution', None),
        }

        extra_tax_data = self._import_base_line_extra_tax_data(base_line, load('extra_tax_data', {}) or {})
        base_line.update({
            # Allow to split the computation of taxes on subset of lines. For example with a down payment of 300 on a sale order of 1000,
            # the last invoice will have an amount of 1000 - 300 = 700. However, the taxes should be computed in 2 subsets of lines:
            # - the original lines for a total of 1000.0
            # - the previous down payment lines for a total of -300.0
            'computation_key': kwargs.get('computation_key') or extra_tax_data.get('computation_key'),

            # For all computation that are inferring a base amount in order to reach a total you know in advance, you have to force some
            # base/tax amounts for the computation (E.g. down payment, combo products, global discounts etc).
            'manual_total_excluded_currency': kwargs.get('manual_total_excluded_currency') or extra_tax_data.get('manual_total_excluded_currency'),
            'manual_total_excluded': kwargs.get('manual_total_excluded') or extra_tax_data.get('manual_total_excluded'),
            'manual_tax_amounts': kwargs.get('manual_tax_amounts') or extra_tax_data.get('manual_tax_amounts'),
        })
        if 'price_unit' in extra_tax_data:
            base_line['price_unit'] = extra_tax_data['price_unit']

        # Propagate custom values.
        if record and isinstance(record, dict):
            for k, v in record.items():
                if k.startswith('_') and k not in base_line:
                    base_line[k] = v

        return base_line

    @api.model
    def _prepare_tax_line_for_taxes_computation(self, record, **kwargs):
        """ Convert any representation of an accounting tax line ('record') into a python
        dictionary that will be used to use by `_prepare_tax_lines` to detect which tax line
        could be updated, the ones to be created and the ones to be deleted.
        We can't use directly an account.move.line because this is also used by
        - expense (to create the journal entry)
        - the bank reconciliation widget
        All fields in this list are the same as the corresponding fields defined in account.move.line.

        The mechanism is the same as '_prepare_base_line_for_taxes_computation'.

        [!] Only added python-side.

        :param record:  A representation of a business object a.k.a a record or a dictionary.
        :param kwargs:  The extra values to override some values that will be taken from the record.
        :return:        A dictionary representing a tax line.
        """
        def load(field, fallback):
            return self._get_base_line_field_value_from_record(record, field, kwargs, fallback)

        currency = (
            load('currency_id', None)
            or load('company_currency_id', None)
            or load('company_id', self.env['res.company']).currency_id
            or self.env['res.currency']
        )

        return {
            **kwargs,
            'record': record,
            'id': load('id', 0),
            'tax_repartition_line_id': load('tax_repartition_line_id', self.env['account.tax.repartition.line']),
            'group_tax_id': load('group_tax_id', self.env['account.tax']),
            'tax_ids': load('tax_ids', self.env['account.tax']),
            'tax_tag_ids': load('tax_tag_ids', self.env['account.account.tag']),
            'currency_id': currency,
            'partner_id': load('partner_id', self.env['res.partner']),
            'account_id': load('account_id', self.env['account.account']),
            'analytic_distribution': load('analytic_distribution', None),
            'sign': load('sign', 1.0),
            'amount_currency': load('amount_currency', 0.0),
            'balance': load('balance', 0.0),
        }

    # -------------------------------------------------------------------------
    # FLOAT UTILS
    # -------------------------------------------------------------------------

    @api.model
    def _distribute_delta(self, delta, weights, rounding=None):
        """ Spread a delta (e.g. a rounding difference) proportionally to the absolute value of the weights.

        Every part has the sign of 'delta', whatever the sign of its weight. Since the absolute values are used,
        the result stays stable when the weights compensate each other.
        When 'rounding' is set, the largest remainder method is used: the parts are rounded and sum up exactly to
        the rounded delta, each one being at most one 'rounding' away from its exact share.

        :param delta:       The amount to spread.
        :param weights:     A list of weights.
        :param rounding:    The optional rounding of the parts.
        :return:            A list of amounts, one per weight.
        """
        total_weight = sum(abs(weight) for weight in weights)
        if not total_weight:
            return [0.0] * len(weights)

        norm_weights = [abs(weight) / total_weight for weight in weights]
        delta_sign = -1 if delta < 0.0 else 1
        if not rounding:
            return [delta_sign * norm_weight * abs(delta) for norm_weight in norm_weights]

        # Each weight first receives the integer part of its share (expressed in number of 'rounding').
        # Then, the remaining units are given to the biggest remainders, the biggest weight first in case of tie.
        # That way, no part is moved by more than one unit from its exact share. For example, a share of
        # 37799.9982 cents always gives 37800 cents, whatever the rounding of the others.
        nb_of_units = round(abs(float_round(delta, precision_rounding=rounding)) / rounding)
        shares = [norm_weight * nb_of_units for norm_weight in norm_weights]
        nb_of_units_per_weight = [math.floor(share) for share in shares]
        parts = [delta_sign * nb * rounding for nb in nb_of_units_per_weight]
        remaining_units = nb_of_units - sum(nb_of_units_per_weight)
        indexes = sorted(
            range(len(weights)),
            key=lambda i: (shares[i] - nb_of_units_per_weight[i], norm_weights[i]),
            reverse=True,
        )
        for i in indexes[:remaining_units]:
            parts[i] += delta_sign * rounding
        return parts

    @api.model
    def _distribute_by_sign(self, weights, total_amount, plus_amount, neg_amount, rounding=None):
        """ Distribute 'plus_amount' on the positive weights and 'neg_amount' on the negative ones.

        Working on each sign separately keeps the results symmetrical: reversing the sign of all the amounts and weights
        (e.g. an invoice and its refund) gives exactly the opposite results.
        An amount having no weight to be distributed on goes to the weights having the opposite sign.
        When 'rounding' is set, the amount having the biggest magnitude is rounded and the other one takes the rest of
        the rounded total, so the parts always sum up to the rounded total.

        :param weights:         A list of weights.
        :param total_amount:    The total amount being 'plus_amount' + 'neg_amount'. It is passed explicitly to round the
                                original total and not a sum altered by the float arithmetic.
        :param plus_amount:     The amount to distribute on the positive weights.
        :param neg_amount:      The amount to distribute on the negative weights.
        :param rounding:        The optional rounding of the parts.
        :return:                A list of amounts, one per weight.
        """
        plus_indexes = [i for i, weight in enumerate(weights) if weight >= 0]
        neg_indexes = [i for i, weight in enumerate(weights) if weight < 0]
        if not any(weights[i] for i in plus_indexes):
            plus_amount, neg_amount = 0.0, plus_amount + neg_amount
        elif not neg_indexes:
            plus_amount, neg_amount = plus_amount + neg_amount, 0.0

        if rounding:
            total_amount = float_round(total_amount, precision_rounding=rounding)
            if abs(plus_amount) >= abs(neg_amount):
                plus_amount = float_round(plus_amount, precision_rounding=rounding)
                neg_amount = float_round(total_amount - plus_amount, precision_rounding=rounding)
            else:
                neg_amount = float_round(neg_amount, precision_rounding=rounding)
                plus_amount = float_round(total_amount - neg_amount, precision_rounding=rounding)

        parts = [0.0] * len(weights)
        for amount, indexes in ((plus_amount, plus_indexes), (neg_amount, neg_indexes)):
            sign_weights = [weights[i] for i in indexes]
            for i, part in zip(indexes, self._distribute_delta(amount, sign_weights, rounding=rounding)):
                parts[i] = part
        return parts

    @api.model
    def _distribute_amount(self, amount, weights, rounding=None):
        """ Split an amount proportionally to the signed weights: part_i = amount * weight_i / sum(weights).
        e.g. 4.62 on the weights [11.55, -6.93] gives [11.55, -6.93].

        When 'rounding' is set, the parts are rounded and sum up exactly to the rounded amount (see '_distribute_by_sign').
        Use '_distribute_delta' instead to spread a delta: with weights compensating each other, the signed proportions
        can be much bigger than the amount itself.

        :param amount:      The amount to split.
        :param weights:     A list of weights.
        :param rounding:    The optional rounding of the parts.
        :return:            A list of amounts, one per weight.
        """
        sum_plus_weight = sum(weight for weight in weights if weight >= 0)
        sum_neg_weight = sum(weight for weight in weights if weight < 0)
        sum_weight = sum_plus_weight + sum_neg_weight
        if sum_weight:
            plus_amount = amount * sum_plus_weight / sum_weight
            neg_amount = amount * sum_neg_weight / sum_weight
        elif amount >= 0:
            # The weights compensate each other: there is no proportion to follow so the amount goes to the weights
            # having its sign.
            plus_amount, neg_amount = amount, 0.0
        else:
            plus_amount, neg_amount = 0.0, amount
        return self._distribute_by_sign(weights, amount, plus_amount, neg_amount, rounding=rounding)

    @api.model
    def _distribute_sum(self, amounts, weights=None, rounding=None):
        """ Sum the amounts and distribute the total back proportionally to the weights.

        With 'rounding', it rounds globally a list of raw amounts: the parts are rounded and sum up exactly to the
        rounded total. The amounts having a positive weight are distributed on the positive weights and the amounts
        having a negative weight on the negative ones (see '_distribute_by_sign').

        :param amounts:     A list of amounts to sum.
        :param weights:     An optional list of weights, one per amount. By default, the amounts themselves.
        :param rounding:    The optional rounding of the parts.
        :return:            A list of amounts, one per amount.
        """
        if weights is None:
            weights = amounts
        plus_amount = sum(amount for amount, weight in zip(amounts, weights) if weight >= 0)
        neg_amount = sum(amount for amount, weight in zip(amounts, weights) if weight < 0)
        return self._distribute_by_sign(weights, sum(amounts), plus_amount, neg_amount, rounding=rounding)

    @api.model
    def _get_delta_amount_to_reach_target(
        self,
        target_amount,
        target_currency,
        raw_current_amount,
        raw_current_amount_precision_digits,
        target_amount_precision_digits=None,
    ):
        """ Get the minimum missing amount having 'raw_current_amount_precision_digits' as precision
        to be added to 'raw_current_amount' to give 'target_amount' after rounding using 'target_currency'.

        :param target_amount:                       The amount to reach after rounding the raw amount using 'target_currency'.
        :param target_currency:                     The currency used to round 'target_amount'.
        :param raw_current_amount:                  The raw amount that needs to reach 'target_amount'.
        :param raw_current_amount_precision_digits: The precision of the delta returned by this method.
        :return:
            Suppose 'raw_current_amount' is expressed with 'raw_current_amount_precision_digits'.
            Then, the delta returned by this method will be expressed with 'raw_current_amount_precision_digits'
            such as target_currency.round(raw_current_amount + delta) == target_amount
        """
        target_amount_sign = -1 if target_amount < 0.0 else 1
        raw_current_amount_rounding = math.pow(10, -raw_current_amount_precision_digits)
        if target_currency:
            target_amount_rounding = target_currency.rounding
        else:
            target_amount_rounding = math.pow(10, -target_amount_precision_digits)
        tolerance_bounds = (
            float_round(
                abs(target_amount) + (target_amount_rounding / 2) - raw_current_amount_rounding,
                precision_digits=raw_current_amount_precision_digits,
            ),
            float_round(
                abs(target_amount) - (target_amount_rounding / 2),
                precision_digits=raw_current_amount_precision_digits,
            ),
        )

        signed_raw_current_amount = target_amount_sign * raw_current_amount
        if signed_raw_current_amount > tolerance_bounds[0]:
            delta_raw_amount = tolerance_bounds[0] - signed_raw_current_amount
        elif signed_raw_current_amount < tolerance_bounds[1]:
            delta_raw_amount = tolerance_bounds[1] - signed_raw_current_amount
        else:
            return 0.0

        return float_round(target_amount_sign * delta_raw_amount, precision_digits=raw_current_amount_precision_digits)

    # -------------------------------------------------------------------------
    # TAXES ENGINE - utils
    # -------------------------------------------------------------------------

    def _eval_taxes_computation_prepare_product_fields(self):
        """ Get the fields to create the evaluation context from the product for the taxes computation.

        This method is not there in the javascript code.
        Anybody wanted to use the product during the taxes computation js-side needs to preload the product fields
        using this method.

        [!] Only added python-side.

        :return: A set of fields to be extracted from the product to evaluate the taxes computation.
        """
        return set()

    @api.model
    def _eval_taxes_computation_prepare_product_default_values(self, field_names):
        """ Prepare the default values for the product according the fields passed as parameter.
        The dictionary contains the default values to be considered if there is no product at all.

        This method is not there in the javascript code.
        Anybody wanted to use the product during the taxes computation js-side needs to preload the default product fields
        using this method.

        [!] Only added python-side.

        :param field_names: A set of fields returned by '_eval_taxes_computation_get_product_fields'.
        :return: A mapping <field_name> => <field_info> where field_info is a dict containing:
            * type: the type of the field.
            * default_value: the default value in case there is no product.
        """
        default_value_map = {
            'integer': 0,
            'float': 0.0,
            'monetary': 0.0,
        }
        product_fields_values = {}
        for field_name in field_names:
            field = self.env['product.product']._fields[field_name]
            product_fields_values[field_name] = {
                'type': field.type,
                'default_value': default_value_map[field.type],
            }
        return product_fields_values

    @api.model
    def _eval_taxes_computation_prepare_product_values(self, default_product_values, product=None):
        """ Convert the product passed as parameter to a dictionary to be passed to '_eval_taxes_computation_prepare_context'.

        Note: In javascript, this method is not available. You have to ensure the necessary product fields are well
        loaded to not break the management of taxes with custom formula by using
        '_eval_taxes_computation_prepare_product_fields'.

        [!] Only added python-side.

        :param default_product_values:  The default product values generated by '_eval_taxes_computation_prepare_product_default_values'.
        :param product:                 An optional product.product record.
        :return:                        The values representing the product.
        """
        product = product and product.sudo()  # tax computation may depend on restricted fields
        product_values = {}
        for field_name, field_info in default_product_values.items():
            product_values[field_name] = product and product[field_name] or field_info['default_value']
        return product_values

    def _eval_taxes_computation_turn_to_product_values(self, product=None):
        """ Helper purely in Python to call:
            '_eval_taxes_computation_prepare_product_fields'
            '_eval_taxes_computation_prepare_product_default_values'
            '_eval_taxes_computation_prepare_product_values'
        all at once.

        [!] Only added python-side.

        :param product: An optional product.product record.
        :return:        The values representing the product.
        """
        product_fields = self._eval_taxes_computation_prepare_product_fields()
        default_product_values = self._eval_taxes_computation_prepare_product_default_values(product_fields)
        return self._eval_taxes_computation_prepare_product_values(
            default_product_values=default_product_values,
            product=product,
        )

    def _eval_taxes_computation_prepare_product_uom_fields(self):
        """ Get the fields to create the evaluation context from the product uom for the taxes computation.

        This method is not there in the javascript code.
        Anybody wanted to use the product during the taxes computation js-side needs to preload the product uom fields
        using this method.

        [!] Only added python-side.

        :return: A set of fields to be extracted from the product to evaluate the taxes computation.
        """
        return set()

    @api.model
    def _eval_taxes_computation_prepare_product_uom_default_values(self, field_names):
        """ Prepare the default values for the product uom according the fields passed as parameter.
        The dictionary contains the default values to be considered if there is no product uom at all.

        This method is not there in the javascript code.
        Anybody wanted to use the product uom during the taxes computation js-side needs to preload the default
        product uom fields using this method.

        [!] Only added python-side.

        :param field_names: A set of fields returned by '_eval_taxes_computation_get_product_uom_fields'.
        :return: A mapping <field_name> => <field_info> where field_info is a dict containing:
            * type: the type of the field.
            * default_value: the default value in case there is no product.
        """
        default_value_map = {
            'integer': 0,
            'float': 0.0,
            'monetary': 0.0,
        }
        product_uom_fields_values = {}
        for field_name in field_names:
            field = self.env['uom.uom']._fields[field_name]
            product_uom_fields_values[field_name] = {
                'type': field.type,
                'default_value': default_value_map[field.type],
            }
        return product_uom_fields_values

    @api.model
    def _eval_taxes_computation_prepare_product_uom_values(self, default_product_uom_values, product_uom=None):
        """ Convert the product uom passed as parameter to a dictionary to be passed to '_eval_taxes_computation_prepare_context'.

        Note: In javascript, this method takes an additional parameter being the results of the
        '_eval_taxes_computation_prepare_product_uom_default_values' method because this method is not callable in javascript but must
        be passed to the client instead.

        [!] Only added python-side.

        :param default_product_uom_values:  The default product values generated by '_eval_taxes_computation_prepare_product_uom_default_values'.
        :param product_uom:                 An optional product.uom record.
        :return:                            The values representing the product uom.
        """
        product_uom = product_uom and product_uom.sudo()  # tax computation may depend on restricted fields
        product_uom_values = {}
        for field_name, field_info in default_product_uom_values.items():
            product_uom_values[field_name] = product_uom and product_uom[field_name] or field_info['default_value']
        return product_uom_values

    def _eval_taxes_computation_turn_to_product_uom_values(self, product_uom=None):
        """ Helper purely in Python to call:
            '_eval_taxes_computation_prepare_product_uom_fields'
            '_eval_taxes_computation_prepare_product_uom_default_values'
            '_eval_taxes_computation_prepare_product_uom_values'
        all at once.

        [!] Only added python-side.

        :param product_uom: An optional product.uom record.
        :return:            The values representing the product uom.
        """
        product_uom_fields = self._eval_taxes_computation_prepare_product_uom_fields()
        default_product_uom_values = self._eval_taxes_computation_prepare_product_uom_default_values(product_uom_fields)
        return self._eval_taxes_computation_prepare_product_uom_values(
            default_product_uom_values=default_product_uom_values,
            product_uom=product_uom,
        )

    @api.model
    def _get_inverse_rate(self, rate):
        """ Get the rate to convert an amount expressed in foreign currency into the company currency.

        :param rate:    The rate of the foreign currency.
        :return:        The inverse of 'rate' or 0.0 if there is no rate.
        """
        return (1 / rate) if rate else 0.0

    def _flatten_taxes_and_sort_them(self):
        """ Flattens the taxes contained in this recordset, returning all the
        children at the bottom of the hierarchy, in a recordset, ordered by sequence.
          Eg. considering letters as taxes and alphabetic order as sequence :
          [G, B([A, D, F]), E, C] will be computed as [A, D, F, C, E, G]

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :return: A tuple <sorted_taxes, group_per_tax> where:
            - sorted_taxes is a recordset of taxes.
            - group_per_tax maps each tax to its parent group of taxes if exists.
        """

        def sort_key(tax):
            return not tax.price_include, tax.sequence, tax.id or None

        group_per_tax = {}
        sorted_taxes = self.env['account.tax']
        for tax in self.sorted(key=sort_key):
            if tax.amount_type == 'group':
                children = tax.children_tax_ids.sorted(key=sort_key)
                sorted_taxes |= children
                for child in children:
                    group_per_tax[child.id] = tax
            else:
                sorted_taxes |= tax
        return sorted_taxes, group_per_tax

    @api.model
    def _is_base_line_price_included(self, base_line, company):
        """ Get the price_include value of the base_line.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_line:   A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param company:     The company owning the base_line.
        :return:            True if the tax is price included, False otherwise.
        """
        special_mode = base_line['special_mode']
        if special_mode == 'total_included':
            return True
        if special_mode == 'total_excluded':
            return False
        if base_line['document_tax_mode']:
            return base_line['document_tax_mode'] == 'tax_included'
        return company.account_price_include == 'tax_included'

    def _is_price_included(self, document_tax_mode=None, special_mode=False):
        """ Get the price_include value of the tax.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param document_tax_mode:   The tax mode of the document.
        :param special_mode:        The special mode of the base_line.
        :return:                    True if the tax is price included, False otherwise.
        """
        self.ensure_one()
        if self.has_negative_factor:
            return False
        if special_mode == 'total_included':
            return True
        if special_mode == 'total_excluded':
            return False
        if self.price_include_override:
            return self.price_include_override == 'tax_included'
        if document_tax_mode:
            return document_tax_mode == 'tax_included'
        return self.price_include

    @api.model
    def _get_taxes_engine_base_line_sorted_taxes(self, global_context, base_line):
        """ Get the taxes to be evaluated by the taxes engine for the base line passed as parameter.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_line:       A base line generated by '_prepare_base_line_for_taxes_computation'.
        :return:                A tuple <sorted_taxes, group_per_tax> (see '_flatten_taxes_and_sort_them').
        """
        return base_line['tax_ids']._flatten_taxes_and_sort_them()

    @api.model
    def _get_base_line_grouping_key(self, global_context, base_line):
        """ Get a grouping key about how base_lines will be grouped together to compute their total amount excluded of tax.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_line:       A base line generated by '_prepare_base_line_for_taxes_computation'.
        :return:                A grouping key.
        """
        return {
            'currency': base_line['currency_id'],
            'is_refund': base_line['is_refund'],
            'rate': base_line['rate'],
            'price_include': self._is_base_line_price_included(base_line, global_context['company']),
        }

    @api.model
    def _get_base_line_tax_data_grouping_key(self, global_context, base_line, tax):
        """ Get a grouping key about how taxes will be grouped together to compute their base and tax amounts.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_line:       A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param tax:             A tax belonging to the base line.
        :return:                A grouping key.
        """
        return {
            'tax': tax,
            'price_include': tax._is_price_included(document_tax_mode=base_line['document_tax_mode'],
                                                    special_mode=base_line['special_mode']),
            'original_price_include': tax._is_price_included(document_tax_mode=base_line['document_tax_mode']),
        }

    @api.model
    def _get_tax_line_grouping_key(self, global_context, tax_line):
        """ Get a grouping key about how tax_lines will be grouped together to adapt the tax amounts according them.

        [!] Only added python-side.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param tax_line:        A tax line generated by '_prepare_tax_line_for_taxes_computation'.
        :return:                A grouping key.
        """
        tax_rep = tax_line['tax_repartition_line_id']
        return {
            'currency': tax_line['currency_id'],
            'is_refund': tax_rep.document_type == 'refund',
            'is_reverse_charge': tax_rep.factor_percent < 0.0,
            'tax': tax_rep.tax_id,
        }

    @api.model
    def _batch_taxes_per_computation_base(self, base_line):
        """ Group taxes into distinct computation batches.

        Taxes requiring the same mathematical base and having the same type are batched together.
        This method is the key to know in which sequence the taxes will be evaluated and how they
        are affecting the others.

        Indian case:
        A base_line having 2 taxes: t1 <CGST 6%> + t2 <SGST 6%>, both a price included and affect the base
        of the others except t2 is not affected by the previous tax.
        It means both taxes are included in the price and need to be computed together.
        Suppose now t3 being a 3% price-excluded tax after.
        Since t1 & t2 affect the base of t3, 2 batches will be created: one for t1 & t2, one for t3.

        base_line:  <t1>    <t2>    <t3>
                    |__________|   |____|
                    batch 1        batch 2

        :param base_line:       A base line generated by '_prepare_base_line_for_taxes_computation'.
        :return:                A list of batches, each one being a dictionary containing:
            * amount_type:          The 'amount_type' of the contained taxes.
            * price_include:        If the batch is included in price or not.
            * include_base_amount:  If the batch affects the base of the subsequent batches.
            * is_base_affected:     If the batch has a base that is affected by the previous batches having 'include_base_amount' set to True.
            * taxes_data:           A list of tax_data belonging to the base_line passed as parameter that are part of the batch.
            * affect_base_taxes:    A recordset of account.tax that are the taxes having a base affected by this batch.
            * dependencies:         A list of <factor, dep_batch> defining which batches have to be computed before the current one.
                                    The factor defined if the tax amounts of the dependencies have to be added or subtracted from the
                                    initial computation base (price_unit * quantity * (1 - discount)) to be able to compute the current batch
                                    in the right order.
        """

        def get_tax_config(tax_data):
            tax = tax_data['tax']

            return {
                'amount_type': tax.amount_type,
                'price_include': tax_data['price_include'],
                'include_base_amount': tax.include_base_amount,
                'is_base_affected': tax.is_base_affected,
            }

        def can_join_batch(batch, tax_data):
            """ Tell if 'tax_data' can be computed in the same batch as the taxes already in 'batch'. """
            tax = batch['taxes_data'][0]['tax']
            next_tax = tax_data['tax']
            if tax_data['price_include'] != batch['price_include'] or next_tax.amount_type != batch['amount_type']:
                return False

            # The reverse charge part of a tax is computed with it.
            if next_tax == tax:
                return True

            # The price-included taxes are computed together, unless they affect the base of the next ones.
            if batch['price_include']:
                return (not tax.include_base_amount and not next_tax.include_base_amount) or not next_tax.is_base_affected

            # The price-excluded taxes are computed together when they affect the base the same way, unless they affect
            # the base of the next ones.
            if tax.include_base_amount != next_tax.include_base_amount:
                return False
            return not tax.include_base_amount or not next_tax.is_base_affected

        def add_dependency(batch, dep_batch, factor):
            batch['dependencies'].append((factor, dep_batch))

        def add_affect_base_taxes(batch, affect_batch):
            for tax_data in affect_batch['taxes_data']:
                batch['affect_base_taxes'] |= tax_data['tax']

        # Group the consecutive taxes that can be computed together.
        batches = []
        for tax_data in base_line['tax_details']['taxes_data']:
            if batches and can_join_batch(batches[-1], tax_data):
                batches[-1]['taxes_data'].append(tax_data)
            else:
                batches.append({
                    **get_tax_config(tax_data),
                    'taxes_data': [tax_data],
                    'dependencies': [],
                    'affect_base_taxes': self.env['account.tax'],
                })

        # Define how each batch depends on the previous ones.
        for index, batch in enumerate(batches):
            for previous_batch in batches[:index]:
                if (
                    not batch['price_include']
                    and previous_batch['price_include']
                ):
                    if previous_batch['include_base_amount']:
                        if batch['is_base_affected']:
                            add_affect_base_taxes(previous_batch, batch)
                        else:
                            add_dependency(batch, previous_batch, -1)
                    elif batch['is_base_affected']:
                        add_dependency(batch, previous_batch, -1)
                elif (
                    not batch['price_include']
                    and not previous_batch['price_include']
                ):
                    if previous_batch['include_base_amount'] and batch['is_base_affected']:
                        add_dependency(batch, previous_batch, 1)
                        add_affect_base_taxes(previous_batch, batch)
                elif (
                    batch['price_include']
                    and previous_batch['price_include']
                ):
                    add_dependency(previous_batch, batch, -1)
                    add_affect_base_taxes(previous_batch, batch)

        if not batches:
            batches.append({
                'taxes_data': [],
                'price_include': False,
                'include_base_amount': False,
                'is_base_affected': True,
            })

        return batches

    # -------------------------------------------------------------------------
    # TAXES ENGINE - batch
    # -------------------------------------------------------------------------

    @api.model
    def _get_computed_raw_tax_amount(self, batch, tax_data, base, fix_rate=1.0):
        """ Compute the tax amount for a specific tax.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param batch:       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param tax_data:    The current tax_data inside the batch that is evaluated.
        :param base:        The computation base. Typically, it's the computation base (price_unit * quantity * (1 - discount))
                            plus or minus the taxes affecting the base of the current batch.
                            Therefore, it's the base on which we have to compute the tax amount.
                            Since this method is called in both the price-excluded and price-included cases,
                            using it is probably a bad idea in this method.
        :param fix_rate:    For taxes that don't scale based on the 'base' passed as parameter, we have to multiply the
                            result by 'fix_rate' that might be different of 1.0 when the taxes engine is computed using the currency
                            of the company instead of the foreign one.
                            In other words, when computed in company currency, 'fix_rate' contains the rate between the foreign currency
                            and the national currency.
        :return:            The raw tax amount for this tax.
        """
        evaluation_context = batch['_evaluation_context']

        if tax_data['is_reverse_charge']:
            return -tax_data['related_tax_data']['raw_tax_amount_currency'].value()

        tax = tax_data['tax']
        if tax.amount_type == 'fixed':
            sign = -1 if evaluation_context['price_unit'] < 0.0 else 1
            return sign * evaluation_context['quantity'] * tax.amount * fix_rate

    @api.model
    def _get_price_excluded_computed_raw_tax_amount(self, batch, tax_data, base_untaxed, fix_rate=1.0):
        """ Compute the tax amount for a specific tax in the price-excluded context.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param batch:           The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param tax_data:        The current tax_data inside the batch that is evaluated.
        :param base_untaxed:    The computation base without tax (price_unit * quantity * (1 - discount))
                                plus or minus the taxes affecting the base of the current batch
                                on which we have to compute the tax amount.
        :param fix_rate:        For taxes that don't scale based on the 'base' passed as parameter, we have to multiply the
                                result by 'fix_rate' that might be different of 1.0 when the taxes engine is computed using the currency
                                of the company instead of the foreign one.
                                In other words, when computed in company currency, 'fix_rate' contains the rate between the foreign currency
                                and the national currency.
        :return:                The raw tax amount for this tax.
        """
        if (amount := self._get_computed_raw_tax_amount(batch, tax_data, base_untaxed, fix_rate=fix_rate)) is not None:
            return amount

        tax = tax_data['tax']
        if tax.amount_type == 'division':
            division_total_percentage = sum(
                tax_data['tax'].amount
                    for tax_data in tax_data['_batch']['taxes_data']
                    if tax_data['tax'].amount_type == 'division'
            ) / 100.0
            division_incl_base_multiplicator = 1.0 if float_is_zero(division_total_percentage - 1.0, precision_digits=6) else 1 - division_total_percentage
            return tax.amount * base_untaxed / 100.0 / division_incl_base_multiplicator

        if tax.amount_type == 'percent':
            return tax.amount * base_untaxed / 100.0

    @api.model
    def _get_price_included_computed_raw_tax_amount(self, batch, tax_data, base_taxed, fix_rate=1.0):
        """ Compute the tax amount for a specific tax in the price-included context.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param batch:           The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param tax_data:        The current tax_data inside the batch that is evaluated.
        :param base_taxed:      The computation base tax included (price_unit * quantity * (1 - discount))
                                plus or minus the taxes affecting the base of the current batch
                                on which we have to compute the tax amount.
        :param fix_rate:        For taxes that don't scale based on the 'base' passed as parameter, we have to multiply the
                                result by 'fix_rate' that might be different of 1.0 when the taxes engine is computed using the currency
                                of the company instead of the foreign one.
                                In other words, when computed in company currency, 'fix_rate' contains the rate between the foreign currency
                                and the national currency.
        :return:                The raw tax amount for this tax.
        """
        if (amount := self._get_computed_raw_tax_amount(batch, tax_data, base_taxed, fix_rate=fix_rate)) is not None:
            return amount

        tax = tax_data['tax']
        if tax.amount_type == 'division':
            return tax.amount * base_taxed / 100.0

        if tax.amount_type == 'percent':
            total_percentage = sum(
                tax_data['tax'].amount
                    for tax_data in tax_data['_batch']['taxes_data']
                    if tax_data['tax'].amount_type == 'percent'
            ) / 100.0
            percentage_incl_base_multiplicator = 1 / (1 + total_percentage) if total_percentage != -1 else 0.0
            return percentage_incl_base_multiplicator * tax.amount * base_taxed / 100.0

    @api.model
    def _get_batch_tax_amount(self, batch, field_type='raw', in_foreign_currency=True):
        """ Compute the total tax amount for the current batch.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param batch:                   The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param field_type:              'rounded', 'rounded_distr' or 'raw'. See '_get_batch_affect_base_tax_amount' for more details.
        :param in_foreign_currency:     True if we want the amounts in foreign currency, False if we want the amounts expressed in company
                                        currency.
        :return:                        The total tax amount for the current batch.
        """
        if field_type == 'rounded':
            field = 'tax_amount_currency' if in_foreign_currency else 'tax_amount'
        elif field_type == 'rounded_distr':
            field = 'tax_amount_currency_distr' if in_foreign_currency else 'tax_amount_distr'
        else:  # elif field_type == 'raw':
            field = 'raw_tax_amount_currency' if in_foreign_currency else 'raw_tax_amount'
        return sum(tax_data[field].value() for tax_data in batch['taxes_data'])

    @api.model
    def _get_batch_affect_base_tax_amount(self, batch, field_type, in_foreign_currency=True):
        """ Compute the tax amount affecting the computation base of the current batch.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param batch:               The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param field_type:          Define the value to be taken into account to affect the base.

                                    Let's jump directly in an example. Suppose:
                                        t1 a fixed tax of 0.374 that affects the base of the subsequent taxes.
                                        t2 a percent tax of 21%.
                                        2 base lines b1 & b2 of 100.0 having both taxes.

                                    Let's say the computation of t1 is giving those results:
                                        <b1:t1:raw_tax_amount> = 0.374
                                        <b2:t1:raw_tax_amount> = 0.374
                                    After the rounding of the tax amounts and a global distribution on both lines:
                                        <b1:t1:tax_amount> = 0.38
                                        <b2:t1:tax_amount> = 0.37
                                    After the distribution of rounded amounts across the base_lines:
                                        <b1:t1:tax_amount_distr> = 0.375
                                        <b2:t1:tax_amount_distr> = 0.375

            * rounded:                  It means we want to account the tax amounts after rounding from the dependencies of the current
                                        batch. In our example, this method will return <b1:t1:tax_amount> for <b1:t2>.
            * rounded_distr:            It means we want to account the tax amounts distributed after rounding from the dependencies of the current
                                        batch. In our example, this method will return <b1:t1:tax_amount_distr> for <b1:t2>.
            * raw:                      It means we want to account the raw tax amounts from the dependencies of the current
                                        batch. In our example, this method will return <b1:t1:raw_tax_amount> for <b1:t2>.
        :param in_foreign_currency:     True if we want the amounts in foreign currency, False if we want the amounts expressed in company
                                        currency.
        :return:                        The tax amount affecting the computation base of the current batch.
        """
        return sum(
            sign * self._get_batch_tax_amount(dep_batch, field_type=field_type, in_foreign_currency=in_foreign_currency)
            for sign, dep_batch in batch['dependencies']
        )

    @api.model
    def _set_base_line_taxes_price_exclude_raw_base_amount(self, global_context, batch, in_foreign_currency=True):
        """ Set the 'raw_base_amount[_currency]' of the price-excluded taxes of the batch: the raw base of the base line
        (price_unit * quantity * (1 - discount)) plus the tax amounts of the previous batches affecting the base
        (the rounded and distributed tax amounts when applying the taxes on the rounded base, the raw ones otherwise).

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param in_foreign_currency:         True to compute the amounts in foreign currency, False in company currency.
        """
        inverse_rate = 1.0 if in_foreign_currency else self._get_inverse_rate(batch['_base_line']['rate'])

        suffix = '_currency' if in_foreign_currency else ''
        apply_tax_on_rounded_base = global_context['_apply_tax_on_rounded_base']

        raw_base = batch['_evaluation_context']['raw_base'] * inverse_rate
        delta_base_untaxed = self._get_batch_affect_base_tax_amount(
            batch,
            field_type='rounded_distr' if apply_tax_on_rounded_base else 'raw',
            in_foreign_currency=in_foreign_currency,
        )

        raw_base_untaxed = raw_base + delta_base_untaxed

        for tax_data in batch['taxes_data']:
            tax_data[f'raw_base_amount{suffix}'].set(raw_base_untaxed)

    @api.model
    def _set_base_line_taxes_price_exclude_raw_tax_amount(self, global_context, batch, in_foreign_currency=True):
        """ Set the 'raw_tax_amount[_currency]' of the price-excluded taxes of the batch, computed on their base amount
        (the rounded and distributed base when applying the taxes on the rounded base, the raw one otherwise).

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param in_foreign_currency:         True to compute the amounts in foreign currency, False in company currency.
        """
        inverse_rate = 1.0 if in_foreign_currency else self._get_inverse_rate(batch['_base_line']['rate'])

        suffix = '_currency' if in_foreign_currency else ''
        apply_tax_on_rounded_base = global_context['_apply_tax_on_rounded_base']

        for tax_data in batch['taxes_data']:
            if apply_tax_on_rounded_base:
                base_untaxed = tax_data[f'base_amount{suffix}_distr'].value()
            else:
                base_untaxed = tax_data[f'raw_base_amount{suffix}'].value()

            computed_raw_tax_amount = self._get_price_excluded_computed_raw_tax_amount(
                batch,
                tax_data,
                base_untaxed,
                fix_rate=inverse_rate,
            )
            tax_data[f'raw_tax_amount{suffix}'].set(computed_raw_tax_amount)

    @api.model
    def _set_base_line_taxes_price_include_raw_base_amount(self, global_context, batch, in_foreign_currency=True):
        """ Set the 'raw_base_amount[_currency]' of the price-included taxes of the batch: the raw base of the base line plus the
        tax amounts of the batches affecting the base, minus the tax amounts of the batch itself since they are included in
        the price.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param in_foreign_currency:         True to compute the amounts in foreign currency, False in company currency.
        """
        inverse_rate = 1.0 if in_foreign_currency else self._get_inverse_rate(batch['_base_line']['rate'])

        suffix = '_currency' if in_foreign_currency else ''
        apply_tax_on_rounded_base = global_context['_apply_tax_on_rounded_base']

        delta_base_taxed = self._get_batch_affect_base_tax_amount(
            batch,
            field_type='rounded_distr' if apply_tax_on_rounded_base else 'raw',
            in_foreign_currency=in_foreign_currency,
        )

        raw_base = batch['_evaluation_context']['raw_base'] * inverse_rate
        raw_base_untaxed = raw_base + delta_base_taxed

        # In case of price-included taxes like 2 x 10% taxes applied on 1000.0,
        # both tax amounts are computed as 1000 / 1.2 * 0.1 = 83.3333....3333 ≃ 83.33
        # In that case, we want to use 'rounded_distr' to keep the consistency
        # between the untaxed amount and the tax amount to keep the same original total amount
        # at the end.
        # Here, by using 'rounded_distr', the base amount will be 1000 - 83.33 - 83.33 = 833.34.
        # If we don't use it, the base amount will be computed as 1000 - 83.3333...3333 - 83.3333...3333 = 833.3333...3333 ≃ 833.33
        # but 833.33 + 83.33 + 83.33 = 999.99 != 1000.0. So we enforce 'rounded_distr' in all cases.
        raw_base_untaxed -= self._get_batch_tax_amount(
            batch,
            field_type='rounded_distr' if apply_tax_on_rounded_base else 'raw',
            in_foreign_currency=in_foreign_currency,
        )
        for tax_data in batch['taxes_data']:
            tax_data[f'raw_base_amount{suffix}'].set(raw_base_untaxed)

    @api.model
    def _set_base_line_taxes_price_include_raw_tax_amount(self, global_context, batch, in_foreign_currency=True):
        """ Set the 'raw_tax_amount[_currency]' of the price-included taxes of the batch, extracted from the raw base of the base line
        plus the tax amounts of the batches affecting the base.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        :param in_foreign_currency:         True to compute the amounts in foreign currency, False in company currency.
        """
        inverse_rate = 1.0 if in_foreign_currency else self._get_inverse_rate(batch['_base_line']['rate'])

        suffix = '_currency' if in_foreign_currency else ''
        apply_tax_on_rounded_base = global_context['_apply_tax_on_rounded_base']

        raw_base = batch['_evaluation_context']['raw_base'] * inverse_rate
        delta_base_taxed = self._get_batch_affect_base_tax_amount(
            batch,
            field_type='rounded_distr' if apply_tax_on_rounded_base else 'raw',
            in_foreign_currency=in_foreign_currency,
        )
        raw_base_taxed = raw_base + delta_base_taxed
        for tax_data in batch['taxes_data']:
            computed_raw_tax_amount = self._get_price_included_computed_raw_tax_amount(
                batch,
                tax_data,
                raw_base_taxed,
                fix_rate=inverse_rate,
            )
            tax_data[f'raw_tax_amount{suffix}'].set(computed_raw_tax_amount)

    # -------------------------------------------------------------------------
    # TAXES ENGINE - global_base_lines
    # -------------------------------------------------------------------------

    @api.model
    def _set_base_lines_raw_total_excluded_currency(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'raw_total_excluded_currency' being the raw untaxed amount expressed in foreign currency for each line.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['raw_total_excluded_currency'].set(first_tax_data['raw_base_amount_currency'].value())
            else:
                tax_details['raw_total_excluded_currency'].set(tax_details['_evaluation_context']['raw_base'])

    @api.model
    def _set_base_lines_total_excluded_currency_per_line(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'total_excluded_currency' being the untaxed amount (rounded) expressed in foreign currency for each line.
        This method is computing it using a "per line" approach so every single line is rounded independently that the others.

        Suppose two base_lines b1 & b2, both having a raw_total_excluded_currency = 0.375 EUR.
        Using this method <b1|b2:total_excluded_currency> will be computed as round(0.375, 2) = 0.38 EUR.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        currency = base_lines_grouping_key['currency']
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['total_excluded_currency'].set(first_tax_data['base_amount_currency'].value())
            else:
                tax_details['total_excluded_currency'].set(currency.round(tax_details['raw_total_excluded_currency'].value()))

    @api.model
    def _get_base_lines_total_excluded_globally_factor_amount(
        self,
        global_context,
        base_line,
        in_foreign_currency=True,
    ):
        """ Get the raw untaxed amount of the base line to be rounded globally with the others.

        When the taxes of the first batch are price-included and not computed on the rounded base, their raw tax amounts are
        replaced by their rounded and distributed tax amounts, so that the untaxed amount plus the taxes keep the original price.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_line:                   A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param in_foreign_currency:         True to get the amount in foreign currency, False in company currency.
        :return:                            The raw untaxed amount.
        """
        tax_details = base_line['tax_details']
        first_batch = tax_details['_batches'][0]
        taxes_data = first_batch['taxes_data']
        suffix = '_currency' if in_foreign_currency else ''

        raw_total_excluded = tax_details[f'raw_total_excluded{suffix}'].value()

        if (
            taxes_data
            and first_batch['price_include']
            and not global_context['_apply_tax_on_rounded_base']
        ):
            # In case of price-included taxes like 2 x 10% taxes applied on 1000.0,
            # both tax amounts are computed as 1000 / 1.2 * 0.1 = 83.3333....3333 ≃ 83.33
            # In that case, we want to use 'rounded_distr' to keep the consistency
            # between the untaxed amount and the tax amount to keep the same original total amount
            # at the end.
            # If we use the raw values, the raw_base_amount_currency will be computed
            # as 1000 - 83.3333...3333 - 83.3333...3333 = 833.3333...3333 ≃ 833.33
            # but 833.33 + 83.33 + 83.33 = 999.99 != 1000.0.
            # So we do the same computation here but using 'rounded_distr' in all cases.
            raw_total_excluded += self._get_batch_tax_amount(
                first_batch,
                field_type='raw',
                in_foreign_currency=in_foreign_currency,
            )
            raw_total_excluded -= self._get_batch_tax_amount(
                first_batch,
                field_type='rounded_distr',
                in_foreign_currency=in_foreign_currency,
            )

        return raw_total_excluded

    @api.model
    def _set_base_lines_total_excluded_currency_globally(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'total_excluded_currency' of the base lines by rounding globally their raw untaxed amounts
        (see '_get_base_lines_total_excluded_globally_factor_amount'): the rounded total is distributed back on the base lines
        proportionally to their 'raw_total_excluded_currency'.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        tax_details_list = [base_line['tax_details'] for base_line in base_lines]
        raw_amounts = [tax_details['raw_total_excluded_currency'].value() for tax_details in tax_details_list]
        amounts = [
            self._get_base_lines_total_excluded_globally_factor_amount(global_context, base_line, in_foreign_currency=True)
            for base_line in base_lines
        ]
        rounding = base_lines_grouping_key['currency'].rounding
        for tax_details, amount in zip(tax_details_list, self._distribute_sum(amounts, weights=raw_amounts, rounding=rounding)):
            tax_details['total_excluded_currency'].set(amount)

    @api.model
    def _set_base_lines_raw_total_excluded(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'raw_total_excluded' of the base lines, being the untaxed amount expressed in company currency: the raw base
        amount of the first tax or, without tax, the untaxed amount in foreign currency converted using the rate.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        inverse_rate = self._get_inverse_rate(base_lines_grouping_key['rate'])
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['raw_total_excluded'].set(first_tax_data['raw_base_amount'].value())
            else:
                tax_details['raw_total_excluded'].set(tax_details['total_excluded_currency'].value() * inverse_rate)

    @api.model
    def _set_base_lines_total_excluded_per_line(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'total_excluded' of the base lines, rounded line by line in company currency: the base amount of the first tax
        or, without tax, the rounded 'raw_total_excluded'.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        company = global_context['company']
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['total_excluded'].set(first_tax_data['base_amount'].value())
            else:
                tax_details['total_excluded'].set(company.currency_id.round(tax_details['raw_total_excluded'].value()))

    @api.model
    def _set_base_lines_total_excluded_globally(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'total_excluded' of the base lines by rounding globally their raw untaxed amounts in company currency
        (see '_set_base_lines_total_excluded_currency_globally').

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        tax_details_list = [base_line['tax_details'] for base_line in base_lines]
        raw_amounts = [tax_details['raw_total_excluded'].value() for tax_details in tax_details_list]
        amounts = [
            self._get_base_lines_total_excluded_globally_factor_amount(global_context, base_line, in_foreign_currency=False)
            for base_line in base_lines
        ]
        rounding = global_context['company'].currency_id.rounding
        for tax_details, amount in zip(tax_details_list, self._distribute_sum(amounts, weights=raw_amounts, rounding=rounding)):
            tax_details['total_excluded'].set(amount)

    # -------------------------------------------------------------------------
    # TAXES ENGINE - taxes_data
    # -------------------------------------------------------------------------

    @api.model
    def _set_taxes_data_base_amount_currency_per_line(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount_currency' of the taxes data, rounded line by line: the rounded raw base of the base line plus the
        rounded tax amounts affecting the base, minus the rounded tax amounts of the batch for price-included taxes.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        currency = taxes_data_grouping_key['currency']
        for tax_data in taxes_data:
            batch = tax_data['_batch']
            raw_base = batch['_evaluation_context']['raw_base']

            tax_data['base_amount_currency'].set(
                currency.round(raw_base)
                + self._get_batch_affect_base_tax_amount(batch, field_type='rounded')
                - (
                    self._get_batch_tax_amount(batch, field_type='rounded')
                    if batch['price_include']
                    else 0.0
                )
            )

    @api.model
    def _set_taxes_data_base_amount_currency_globally(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount_currency' of the taxes data by rounding globally their 'raw_base_amount_currency'.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_base_amount_currency'].value() for tax_data in taxes_data]
        amounts = self._distribute_sum(raw_amounts, rounding=taxes_data_grouping_key['currency'].rounding)
        for tax_data, amount in zip(taxes_data, amounts):
            tax_data['base_amount_currency'].set(amount)

    @api.model
    def _set_taxes_data_base_amount_currency_distr(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount_currency_distr' of the taxes data: their rounded 'base_amount_currency' distributed back
        proportionally to their 'raw_base_amount_currency', without rounding. It gives the share of the rounded amounts
        for each base line, used to compute the subsequent amounts on the rounded base.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_base_amount_currency'].value() for tax_data in taxes_data]
        amounts = [tax_data['base_amount_currency'].value() for tax_data in taxes_data]
        for tax_data, amount in zip(taxes_data, self._distribute_sum(amounts, weights=raw_amounts)):
            tax_data['base_amount_currency_distr'].set(amount)

    @api.model
    def _set_taxes_data_tax_amount_currency_per_line(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'tax_amount_currency' of the taxes data by rounding line by line their 'raw_tax_amount_currency'.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        currency = taxes_data_grouping_key['currency']
        for tax_data in taxes_data:
            tax_data['tax_amount_currency'].set(currency.round(tax_data['raw_tax_amount_currency'].value()))

    @api.model
    def _set_taxes_data_tax_amount_currency_globally(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'tax_amount_currency' of the taxes data by rounding globally their 'raw_tax_amount_currency'.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_tax_amount_currency'].value() for tax_data in taxes_data]
        amounts = self._distribute_sum(raw_amounts, rounding=taxes_data_grouping_key['currency'].rounding)
        for tax_data, amount in zip(taxes_data, amounts):
            tax_data['tax_amount_currency'].set(amount)

    @api.model
    def _set_taxes_data_tax_amount_currency_distr(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'tax_amount_currency_distr' of the taxes data: their rounded 'tax_amount_currency' distributed back
        proportionally to their 'raw_tax_amount_currency', without rounding (see '_set_taxes_data_base_amount_currency_distr').

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_tax_amount_currency'].value() for tax_data in taxes_data]
        amounts = [tax_data['tax_amount_currency'].value() for tax_data in taxes_data]
        for tax_data, amount in zip(taxes_data, self._distribute_sum(amounts, weights=raw_amounts)):
            tax_data['tax_amount_currency_distr'].set(amount)

    @api.model
    def _set_taxes_data_base_amount_per_line(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount' of the taxes data by rounding line by line their 'raw_base_amount' in company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        company = global_context['company']
        for tax_data in taxes_data:
            tax_data['base_amount'].set(company.currency_id.round(tax_data['raw_base_amount'].value()))

    @api.model
    def _set_taxes_data_base_amount_globally(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount' of the taxes data by rounding globally their 'raw_base_amount' in company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_base_amount'].value() for tax_data in taxes_data]
        amounts = self._distribute_sum(raw_amounts, rounding=global_context['company'].currency_id.rounding)
        for tax_data, amount in zip(taxes_data, amounts):
            tax_data['base_amount'].set(amount)

    @api.model
    def _set_taxes_data_base_amount_distr(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount_distr' of the taxes data: their rounded 'base_amount' distributed back proportionally to their
        'raw_base_amount', without rounding (see '_set_taxes_data_base_amount_currency_distr').

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_base_amount'].value() for tax_data in taxes_data]
        amounts = [tax_data['base_amount'].value() for tax_data in taxes_data]
        for tax_data, amount in zip(taxes_data, self._distribute_sum(amounts, weights=raw_amounts)):
            tax_data['base_amount_distr'].set(amount)

    @api.model
    def _set_taxes_data_tax_amount_per_line(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'tax_amount' of the taxes data by rounding line by line their 'raw_tax_amount' in company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        company = global_context['company']
        for tax_data in taxes_data:
            tax_data['tax_amount'].set(company.currency_id.round(tax_data['raw_tax_amount'].value()))

    @api.model
    def _set_taxes_data_tax_amount_globally(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'tax_amount' of the taxes data by rounding globally their 'raw_tax_amount' in company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_tax_amount'].value() for tax_data in taxes_data]
        amounts = self._distribute_sum(raw_amounts, rounding=global_context['company'].currency_id.rounding)
        for tax_data, amount in zip(taxes_data, amounts):
            tax_data['tax_amount'].set(amount)

    @api.model
    def _set_taxes_data_tax_amount_distr(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'tax_amount_distr' of the taxes data: their rounded 'tax_amount' distributed back proportionally to their
        'raw_tax_amount', without rounding (see '_set_taxes_data_base_amount_currency_distr').

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_amounts = [tax_data['raw_tax_amount'].value() for tax_data in taxes_data]
        amounts = [tax_data['tax_amount'].value() for tax_data in taxes_data]
        for tax_data, amount in zip(taxes_data, self._distribute_sum(amounts, weights=raw_amounts)):
            tax_data['tax_amount_distr'].set(amount)

    # -------------------------------------------------------------------------
    # TAXES ENGINE - TEMPLATE 1 - Taxes computation in foreign currency
    # -------------------------------------------------------------------------

    @api.model
    def _set_template1_base_line_taxes_raw_base_amount_currency(self, global_context, batch):
        """ Set the 'raw_base_amount_currency' of the taxes of the batch, depending on whether the batch is price-included.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        """
        if batch['price_include']:
            self._set_base_line_taxes_price_include_raw_base_amount(global_context, batch, in_foreign_currency=True)
        else:
            self._set_base_line_taxes_price_exclude_raw_base_amount(global_context, batch, in_foreign_currency=True)

    @api.model
    def _set_template1_base_line_taxes_raw_tax_amount_currency(self, global_context, batch):
        """ Set the 'raw_tax_amount_currency' of the taxes of the batch, depending on whether the batch is price-included.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        """
        if batch['price_include']:
            self._set_base_line_taxes_price_include_raw_tax_amount(global_context, batch, in_foreign_currency=True)
        else:
            self._set_base_line_taxes_price_exclude_raw_tax_amount(global_context, batch, in_foreign_currency=True)

    @api.model
    def _set_template1_base_lines_raw_total_excluded_currency(self, global_context, base_lines_grouping_key, base_lines):
        """ Same as '_set_base_lines_raw_total_excluded_currency'. """
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['raw_total_excluded_currency'].set(first_tax_data['raw_base_amount_currency'].value())
            else:
                tax_details['raw_total_excluded_currency'].set(tax_details['_evaluation_context']['raw_base'])

    @api.model
    def _set_template1_base_lines_raw_total_excluded(self, global_context, base_lines_grouping_key, base_lines):
        """ Same as '_set_base_lines_raw_total_excluded'. """
        inverse_rate = self._get_inverse_rate(base_lines_grouping_key['rate'])
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['raw_total_excluded'].set(first_tax_data['raw_base_amount'].value())
            else:
                tax_details['raw_total_excluded'].set(tax_details['total_excluded_currency'].value() * inverse_rate)

    @api.model
    def _set_template1_taxes_data_raw_base_amount(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'raw_base_amount' of the taxes data by converting their 'base_amount_currency_distr' into the company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        inverse_rate = self._get_inverse_rate(taxes_data_grouping_key['rate'])
        for tax_data in taxes_data:
            tax_data['raw_base_amount'].set(tax_data['base_amount_currency_distr'].value() * inverse_rate)

    @api.model
    def _set_template1_taxes_data_raw_tax_amount(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'raw_tax_amount' of the taxes data by converting their 'tax_amount_currency_distr' into the company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        inverse_rate = self._get_inverse_rate(taxes_data_grouping_key['rate'])
        for tax_data in taxes_data:
            tax_data['raw_tax_amount'].set(tax_data['tax_amount_currency_distr'].value() * inverse_rate)

    @api.model
    def _get_taxes_engine_functions_template1(self, global_context):
        """ Get the functions computing the taxes in foreign currency: the amounts in company currency are deduced from the
        distributed rounded amounts in foreign currency. '/' means the field is computed by another function.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        return {
            'base_line_batch_raw_base_amount': '/',
            'base_line_batch_raw_tax_amount': '/',
            'base_line_batch_raw_base_amount_currency': self._set_template1_base_line_taxes_raw_base_amount_currency,
            'base_line_batch_raw_tax_amount_currency': self._set_template1_base_line_taxes_raw_tax_amount_currency,

            'taxes_raw_base_amount_currency': '/',
            'taxes_raw_base_amount': self._set_template1_taxes_data_raw_base_amount,
            'taxes_raw_tax_amount_currency': '/',
            'taxes_raw_tax_amount': self._set_template1_taxes_data_raw_tax_amount,
        }

    # -------------------------------------------------------------------------
    # TAXES ENGINE - TEMPLATE 2 - Taxes computation in company currency
    # -------------------------------------------------------------------------

    @api.model
    def _set_template2_base_line_taxes_raw_base_amount(self, global_context, batch):
        """ Set the 'raw_base_amount' of the taxes of the batch, depending on whether the batch is price-included.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        """
        if batch['price_include']:
            self._set_base_line_taxes_price_include_raw_base_amount(global_context, batch, in_foreign_currency=False)
        else:
            self._set_base_line_taxes_price_exclude_raw_base_amount(global_context, batch, in_foreign_currency=False)

    @api.model
    def _set_template2_base_line_taxes_raw_tax_amount(self, global_context, batch):
        """ Set the 'raw_tax_amount' of the taxes of the batch, depending on whether the batch is price-included.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param batch:                       The current batch that is evaluated (see '_batch_taxes_per_computation_base').
        """
        if batch['price_include']:
            self._set_base_line_taxes_price_include_raw_tax_amount(global_context, batch, in_foreign_currency=False)
        else:
            self._set_base_line_taxes_price_exclude_raw_tax_amount(global_context, batch, in_foreign_currency=False)

    @api.model
    def _set_template2_base_line_taxes_raw_base_amount_currency(self, global_context, batch):
        """ Same as '_set_template1_base_line_taxes_raw_base_amount_currency'. """
        self._set_template1_base_line_taxes_raw_base_amount_currency(global_context, batch)

    @api.model
    def _set_template2_taxes_data_raw_tax_amount_currency(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'raw_tax_amount_currency' of the taxes data by converting their 'tax_amount_distr' into the foreign currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        rate = taxes_data_grouping_key['rate']
        for tax_data in taxes_data:
            tax_data['raw_tax_amount_currency'].set(tax_data['tax_amount_distr'].value() * rate)

    @api.model
    def _get_taxes_engine_functions_template2(self, global_context):
        """ Get the functions computing the taxes in company currency: the tax amounts in foreign currency are deduced from the
        distributed rounded amounts in company currency. '/' means the field is computed by another function.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        return {
            'base_line_batch_raw_base_amount': self._set_template2_base_line_taxes_raw_base_amount,
            'base_line_batch_raw_tax_amount': self._set_template2_base_line_taxes_raw_tax_amount,
            'base_line_batch_raw_base_amount_currency': self._set_template2_base_line_taxes_raw_base_amount_currency,
            'base_line_batch_raw_tax_amount_currency': '/',

            'taxes_raw_base_amount_currency': '/',
            'taxes_raw_base_amount': '/',
            'taxes_raw_tax_amount_currency': self._set_template2_taxes_data_raw_tax_amount_currency,
            'taxes_raw_tax_amount': '/',
        }

    # -------------------------------------------------------------------------
    # TAXES ENGINE - default behavior in a future version
    # For now, it's the base behavior from which the custom implementation
    # are based on.
    # -------------------------------------------------------------------------

    @api.model
    def _get_taxes_engine_functions_default(self, global_context):
        """ Get the functions of the new taxes engine: the taxes are computed in foreign currency (see
        '_get_taxes_engine_functions_template1'), the untaxed and base amounts are rounded per line, the tax amounts are rounded
        globally and the taxes are applied on the rounded base.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        return {
            **self._get_taxes_engine_functions_template1(global_context),

            'base_lines_raw_total_excluded_currency': self._set_base_lines_raw_total_excluded_currency,
            'base_lines_total_excluded_currency': self._set_base_lines_total_excluded_currency_per_line,
            'base_lines_raw_total_excluded': self._set_base_lines_raw_total_excluded,
            'base_lines_total_excluded': self._set_base_lines_total_excluded_per_line,

            'taxes_base_amount_currency': self._set_taxes_data_base_amount_currency_per_line,
            'taxes_base_amount_currency_distr': self._set_taxes_data_base_amount_currency_distr,
            'taxes_tax_amount_currency': self._set_taxes_data_tax_amount_currency_globally,
            'taxes_tax_amount_currency_distr': self._set_taxes_data_tax_amount_currency_distr,
            'taxes_base_amount': self._set_taxes_data_base_amount_per_line,
            'taxes_base_amount_distr': self._set_taxes_data_base_amount_distr,
            'taxes_tax_amount': self._set_taxes_data_tax_amount_globally,
            'taxes_tax_amount_distr': self._set_taxes_data_tax_amount_distr,

            '_apply_tax_on_rounded_base': True,
        }

    # -------------------------------------------------------------------------
    # TAXES ENGINE - round_globally (default)
    # -------------------------------------------------------------------------

    @api.model
    def _set_base_lines_raw_total_excluded_round_globally_default(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'raw_total_excluded' of the base lines: the raw base amount of the first tax or, without tax, the
        'raw_total_excluded_currency' converted into the company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        inverse_rate = self._get_inverse_rate(base_lines_grouping_key['rate'])
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            if first_tax_data := tax_details['_first_tax_data']:
                tax_details['raw_total_excluded'].set(first_tax_data['raw_base_amount'].value())
            else:
                tax_details['raw_total_excluded'].set(tax_details['raw_total_excluded_currency'].value() * inverse_rate)

    @api.model
    def _set_taxes_data_raw_base_amount_round_globally_default(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'raw_base_amount' of the taxes data by converting their 'raw_base_amount_currency' into the company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        inverse_rate = self._get_inverse_rate(taxes_data_grouping_key['rate'])
        for tax_data in taxes_data:
            tax_data['raw_base_amount'].set(tax_data['raw_base_amount_currency'].value() * inverse_rate)

    @api.model
    def _set_taxes_data_raw_tax_amount_round_globally_default(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'raw_tax_amount' of the taxes data by converting their 'raw_tax_amount_currency' into the company currency.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        inverse_rate = self._get_inverse_rate(taxes_data_grouping_key['rate'])
        for tax_data in taxes_data:
            tax_data['raw_tax_amount'].set(tax_data['raw_tax_amount_currency'].value() * inverse_rate)

    @api.model
    def _get_taxes_engine_functions_round_globally_default(self, global_context):
        """ Get the functions overriding the default ones (see '_get_taxes_engine_functions_default') for the 'round_globally'
        rounding method: all the amounts are rounded globally, the amounts in company currency are converted from the raw amounts
        in foreign currency and the taxes are not applied on the rounded base.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        return {
            'base_lines_total_excluded_currency': self._set_base_lines_total_excluded_currency_globally,
            'base_lines_raw_total_excluded': self._set_base_lines_raw_total_excluded_round_globally_default,
            'base_lines_total_excluded': self._set_base_lines_total_excluded_globally,

            'taxes_base_amount_currency': self._set_taxes_data_base_amount_currency_globally,
            'taxes_raw_base_amount': self._set_taxes_data_raw_base_amount_round_globally_default,
            'taxes_base_amount': self._set_taxes_data_base_amount_globally,
            'taxes_raw_tax_amount': self._set_taxes_data_raw_tax_amount_round_globally_default,

            '_apply_tax_on_rounded_base': False,
        }

    # -------------------------------------------------------------------------
    # TAXES ENGINE - round_per_line (default)
    # -------------------------------------------------------------------------

    @api.model
    def _get_taxes_engine_functions_round_per_line_default(self, global_context):
        """ Get the functions overriding the default ones (see '_get_taxes_engine_functions_default') for the 'round_per_line'
        rounding method: the tax amounts are rounded line by line and the taxes are not applied on the rounded base.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        return {
            'taxes_tax_amount_currency': self._set_taxes_data_tax_amount_currency_per_line,
            'taxes_tax_amount': self._set_taxes_data_tax_amount_per_line,

            '_apply_tax_on_rounded_base': False,
        }

    # -------------------------------------------------------------------------
    # TAXES ENGINE - l10n_pt (Portugal)
    # -------------------------------------------------------------------------

    @api.model
    def _set_base_lines_total_excluded_currency_globally_l10n_pt(self, global_context, base_lines_grouping_key, base_lines):
        """ Set the 'total_excluded_currency' of the base lines for Portugal: the total included amounts are rounded globally and
        the untaxed amounts are deduced from them, so the rounding is made on the total included amounts.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_lines_grouping_key:     The grouping_key used to group the base_lines together.
        :param base_lines:                  The base_lines.
        """
        tax_details_list = [base_line['tax_details'] for base_line in base_lines]
        raw_total_included_amounts = [
            tax_details['raw_total_excluded_currency'].value()
            + sum(tax_data['raw_tax_amount_currency'].value() for tax_data in tax_details['taxes_data'])
            for tax_details in tax_details_list
        ]
        total_included_amounts = self._distribute_sum(
            raw_total_included_amounts,
            rounding=base_lines_grouping_key['currency'].rounding,
        )
        for tax_details, total_included_amount in zip(tax_details_list, total_included_amounts):
            tax_details['total_excluded_currency'].set(
                total_included_amount
                - sum(tax_data['tax_amount_currency'].value() for tax_data in tax_details['taxes_data'])
            )

    @api.model
    def _set_taxes_data_base_amount_currency_globally_l10n_pt(self, global_context, taxes_data_grouping_key, taxes_data):
        """ Set the 'base_amount_currency' of the taxes data for Portugal: the base amounts including the tax amounts of their batch
        are rounded globally and the base amounts are deduced from them.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param taxes_data_grouping_key:     The grouping_key used to group the taxes_data together.
        :param taxes_data:                  The taxes_data.
        """
        raw_total_included_amounts = [
            tax_data['raw_base_amount_currency'].value()
            + sum(batch_tax_data['raw_tax_amount_currency'].value() for batch_tax_data in tax_data['_batch']['taxes_data'])
            for tax_data in taxes_data
        ]
        total_included_amounts = self._distribute_sum(
            raw_total_included_amounts,
            rounding=taxes_data_grouping_key['currency'].rounding,
        )
        for tax_data, total_included_amount in zip(taxes_data, total_included_amounts):
            tax_data['base_amount_currency'].set(
                total_included_amount
                - sum(batch_tax_data['tax_amount_currency'].value() for batch_tax_data in tax_data['_batch']['taxes_data'])
            )

    @api.model
    def _get_taxes_engine_custom_functions_l10n_pt(self, global_context):
        """ Get the functions overriding the default ones for Portugal, rounding globally the total included amounts.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        return {
            'base_lines_total_excluded_currency': self._set_base_lines_total_excluded_currency_globally_l10n_pt,
            'base_lines_total_excluded': self._set_base_lines_total_excluded_globally,

            'taxes_base_amount_currency': self._set_taxes_data_base_amount_currency_globally_l10n_pt,
            'taxes_base_amount': self._set_taxes_data_base_amount_globally,

            '_apply_tax_on_rounded_base': False,
        }

    # -------------------------------------------------------------------------
    # TAXES ENGINE
    # -------------------------------------------------------------------------

    @api.model
    def _init_taxes_engine_global_context(
        self,
        base_lines,
        company,
        tax_lines=None,
        rounding_method=None,
        **kwargs,
    ):
        """ Initialize the global context shared by all the functions of the taxes engine.

        :param base_lines:      A list of base lines generated by '_prepare_base_line_for_taxes_computation'.
        :param company:         The company owning the base lines.
        :param tax_lines:       An optional list of tax lines generated by '_prepare_tax_line_for_taxes_computation' to adapt the
                                tax amounts to (see '_apply_tax_lines').
        :param rounding_method: An optional rounding method forcing the one of the company.
        :param kwargs:          Extra parameters stored in the global context, e.g. 'calculate_withholding_taxes'.
        :return:                The global context.
        """
        country_code = company.account_fiscal_country_id.code
        force_rounding_method = bool(rounding_method)
        rounding_method = rounding_method or company.tax_calculation_rounding_method

        return {
            **kwargs,
            'country_code': country_code,
            'company': company,
            'force_rounding_method': force_rounding_method,
            'rounding_method': rounding_method,
            'base_lines': base_lines,
            'tax_lines': tax_lines,
        }

    @api.model
    def _init_taxes_engine_base_line_batches(self, global_context, base_line):
        """ Group the taxes data of the base line into batches (see '_batch_taxes_per_computation_base'), link them to the
        base line and chain them: the taxes affecting the base keep a reference to the subsequent taxes data.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_line:                   A base line generated by '_prepare_base_line_for_taxes_computation'.
        """
        tax_details = base_line['tax_details']
        evaluation_context = tax_details['_evaluation_context']

        batches = self._batch_taxes_per_computation_base(base_line)
        tax_details['_batches'] = batches

        # The base amount of the first evaluated tax is the untaxed amount of the base line.
        first_batch_taxes_data = batches[0]['taxes_data']
        tax_details['_first_tax_data'] = first_batch_taxes_data[0] if first_batch_taxes_data else None

        for batch in batches:
            batch['_evaluation_context'] = evaluation_context
            batch['_base_line'] = base_line
            for tax_data in batch['taxes_data']:
                tax_data['_batch'] = batch

        # Chain the batches together.
        for i, batch in enumerate(batches):
            subsequent_taxes_data = []
            if batch['include_base_amount']:
                for other_batch in batches[i + 1:]:
                    for other_tax_data in other_batch['taxes_data']:
                        if not other_tax_data['is_reverse_charge']:
                            subsequent_taxes_data.append(other_tax_data)
            for tax_data in batch['taxes_data']:
                tax_data['subsequent_taxes_data'] = subsequent_taxes_data

    @api.model
    def _init_taxes_engine_base_line_taxes_data(self, global_context, base_line):
        """ Create the taxes data of the base line, one per tax to evaluate. A tax having a negative repartition factor gets a second
        tax data for its reverse charge part.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :param base_line:                   A base line generated by '_prepare_base_line_for_taxes_computation'.
        """
        tax_details = base_line['tax_details']
        taxes_data = tax_details['taxes_data']
        evaluation_context = tax_details['_evaluation_context']
        group_per_tax = evaluation_context['group_per_tax']
        sorted_taxes = evaluation_context['sorted_taxes']

        def build_tax_data(tax, common_grouping_key, is_reverse_charge):
            grouping_key = frozendict({
                **tax_details['_grouping_key'],
                **common_grouping_key,
                'is_reverse_charge': is_reverse_charge,
            })
            fix_manual_grouping_key = frozendict({
                **tax_details['_fix_manual_grouping_key'],
                **common_grouping_key,
                'is_reverse_charge': is_reverse_charge,
            })
            return {
                'tax': tax,
                'group': group_per_tax.get(tax.id) or self.env['account.tax'],
                'price_include': grouping_key['price_include'],
                'original_price_include': grouping_key['original_price_include'],
                'is_reverse_charge': is_reverse_charge,
                'skip': False,

                '_base_line': base_line,
                '_grouping_key': grouping_key,
                '_fix_manual_grouping_key': fix_manual_grouping_key,
            }

        for tax in sorted_taxes:
            common_grouping_key = self._get_base_line_tax_data_grouping_key(global_context, base_line, tax)
            tax_data = build_tax_data(tax, common_grouping_key, is_reverse_charge=False)
            taxes_data.append(tax_data)

            # The non-deductible part of a bill has no reverse charge.
            if tax.has_negative_factor and base_line['special_type'] != 'non_deductible':
                taxes_data.append({
                    **build_tax_data(tax, common_grouping_key, is_reverse_charge=True),
                    'related_tax_data': tax_data,
                })

    @api.model
    def _init_taxes_engine_base_lines(self, global_context):
        """ Initialize the 'tax_details' of each base line: the grouping keys, the evaluation context, the taxes data
        and the batches.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        """
        base_lines = global_context['base_lines']

        for base_line in base_lines:
            # Define how the base lines will be combined together to compute the
            # total excluded amount.
            fix_manual_base_lines_grouping_key = frozendict(self._get_base_line_grouping_key(global_context, base_line))
            base_lines_grouping_key = frozendict({
                **fix_manual_base_lines_grouping_key,
                'computation_key': base_line['computation_key'],
            })

            # Sort the taxes and keep track of the parent group of taxes.
            sorted_taxes, group_per_tax = self._get_taxes_engine_base_line_sorted_taxes(global_context, base_line)

            # The context defining what you have access to compute the tax amount.
            evaluation_context = {
                'sorted_taxes': sorted_taxes,
                'group_per_tax': group_per_tax,
                'product': sorted_taxes._eval_taxes_computation_turn_to_product_values(product=base_line['product_id']),
                'uom': sorted_taxes._eval_taxes_computation_turn_to_product_uom_values(product_uom=base_line['product_uom_id']),
                'rate': base_line['rate'],
                'price_unit': base_line['price_unit'],
                'quantity': base_line['quantity'],
                'discount': base_line['discount'],
                'raw_base': base_line['price_unit'] * base_line['quantity'] * (1 - (base_line['discount'] / 100.0)),
            }

            base_line['tax_details'] = {
                'taxes_data': [],
                '_grouping_key': base_lines_grouping_key,
                '_fix_manual_grouping_key': fix_manual_base_lines_grouping_key,
                '_evaluation_context': evaluation_context,
            }

            self._init_taxes_engine_base_line_taxes_data(global_context, base_line)
            self._init_taxes_engine_base_line_batches(global_context, base_line)

    @api.model
    def _trigger_base_lines_lazy_functions(self, global_context):
        """ Evaluate all the lazy values of the base lines and their taxes data.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        """
        base_lines = global_context['base_lines']

        for base_line in base_lines:
            tax_details = base_line['tax_details']
            for compute in tax_details.values():
                if isinstance(compute, Compute):
                    compute.value()
            for tax_data in tax_details['taxes_data']:
                for compute in tax_data.values():
                    if isinstance(compute, Compute):
                        compute.value()

    @api.model
    def _cleanup_base_lines(self, global_context):
        """ Turn the 'tax_details' of the base lines into their final form: the lazy values are replaced by their value,
        the internal data and the skipped taxes data are removed and the total included amounts and the
        'delta_total_excluded[_currency]' are added.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        """
        base_lines = global_context['base_lines']
        company = global_context['company']
        apply_tax_on_rounded_base = global_context['_apply_tax_on_rounded_base']

        for base_line in base_lines:
            old_tax_details = base_line['tax_details']
            tax_details = base_line['tax_details'] = {
                k: v.value()
                for k, v in old_tax_details.items()
                if isinstance(v, Compute)
            }

            batches = old_tax_details['_batches']
            taxes_data = tax_details['taxes_data'] = []
            raw_total_tax_amount_currency = 0.0
            raw_total_tax_amount = 0.0
            for batch in batches:
                for old_tax_data in batch['taxes_data']:
                    # The evaluation of a tax can decide to exclude it (e.g. a python tax formula returning nothing).
                    if old_tax_data['skip']:
                        continue
                    tax_data = {
                        k: v.value()
                        for k, v in old_tax_data.items()
                        if isinstance(v, Compute)
                    }
                    for k in ('tax', 'group', 'price_include', 'original_price_include', 'is_reverse_charge'):
                        tax_data[k] = old_tax_data[k]

                    # For price-included taxes, the raw base has been computed by subtracting the
                    # 'tax_amount_currency_distr' when applying the taxes on the rounded base, the raw tax amounts otherwise
                    # (see '_set_base_line_taxes_price_include_raw_base_amount').
                    # Use the same amounts to keep 'raw_total_included[_currency]' equal to the original price.
                    if batch['price_include'] and apply_tax_on_rounded_base:
                        raw_total_tax_amount_currency += tax_data['tax_amount_currency_distr']
                        raw_total_tax_amount += tax_data['tax_amount_distr']
                    else:
                        raw_total_tax_amount_currency += tax_data['raw_tax_amount_currency']
                        raw_total_tax_amount += tax_data['raw_tax_amount']

                    for k in ('base_amount_distr', 'base_amount_currency_distr', 'tax_amount_distr', 'tax_amount_currency_distr'):
                        tax_data.pop(k)

                    tax_data['taxes'] = batch['affect_base_taxes']

                    taxes_data.append(tax_data)

            # Add '[raw_]total_included[_currency]'
            tax_details['raw_total_included'] = tax_details['raw_total_excluded'] + raw_total_tax_amount
            tax_details['raw_total_included_currency'] = tax_details['raw_total_excluded_currency'] + raw_total_tax_amount_currency
            tax_details['total_included'] = (
                tax_details['total_excluded']
                + sum(tax_data['tax_amount'] for tax_data in tax_details['taxes_data'])
            )
            tax_details['total_included_currency'] = (
                tax_details['total_excluded_currency']
                + sum(tax_data['tax_amount_currency'] for tax_data in tax_details['taxes_data'])
            )

            # Add 'delta_total_excluded[_currency]'
            currency = base_line['currency_id']
            if 'delta_total_excluded_currency' in old_tax_details:
                tax_details['delta_total_excluded_currency'] = old_tax_details['delta_total_excluded_currency']
            else:
                tax_details['delta_total_excluded_currency'] = currency.round(
                    tax_details['total_excluded_currency']
                    - currency.round(tax_details['raw_total_excluded_currency'])
                )
                tax_details['total_excluded_currency'] -= tax_details['delta_total_excluded_currency']

            if 'delta_total_excluded' in old_tax_details:
                tax_details['delta_total_excluded'] = old_tax_details['delta_total_excluded']
            else:
                tax_details['delta_total_excluded'] = company.currency_id.round(
                    tax_details['total_excluded']
                    - company.currency_id.round(tax_details['raw_total_excluded'])
                )
                tax_details['total_excluded'] -= tax_details['delta_total_excluded']

    @api.model
    def _get_taxes_engine_custom_functions(self, global_context):
        """ Get the functions overriding the default ones depending on the country of the company, the rounding method and the
        'account.use_new_taxes_engine' parameter. A forced rounding method takes precedence over the country customizations.

        :param global_context:              A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        :return:                            A mapping <key> => <function> (see '_init_taxes_engine_functions').
        """
        country_code = global_context['country_code']
        force_rounding_method = global_context['force_rounding_method']
        rounding_method = global_context['rounding_method']
        force_new_taxes_engine = self.env['ir.config_parameter'].sudo().get_bool('account.use_new_taxes_engine')

        if country_code == 'PT':
            custom_functions = self._get_taxes_engine_custom_functions_l10n_pt(global_context)
        elif (
            country_code in (
                'AT', 'BE', 'CH', 'CY', 'CZ', 'DE', 'DK', 'EE', 'FI',
                'FR', 'IE', 'IS', 'LT', 'LU', 'LV', 'MT', 'NL', 'NO', 'SE',
                'SI', 'AR',
            )
            or force_new_taxes_engine
        ):
            custom_functions = self._get_taxes_engine_functions_default(global_context)
        else:
            custom_functions = None

        if not force_rounding_method and custom_functions:
            return custom_functions

        if rounding_method == 'round_per_line':
            return self._get_taxes_engine_functions_round_per_line_default(global_context)
        return self._get_taxes_engine_functions_round_globally_default(global_context)

    @api.model
    def _init_taxes_engine_functions(self, global_context):
        """ Attach a lazy value to each field of the base lines and taxes data computed by the functions of the taxes
        engine. The keys of the functions are prefixed by what they compute:
            * base_line_batch_<field>:  The field of the taxes data, computed batch by batch.
            * base_lines_<field>:       The field of the base lines tax details, computed per group of base lines.
            * taxes_<field>:            The field of the taxes data, computed per group of taxes data.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        """
        def set_lazy(items, field, method, *args):
            def unpack():
                method(*args)

            for item in items:
                item[field] = Compute(unpack)

        def set_zero(items, field):
            for item in items:
                item[field] = Compute(None)
                item[field].set(0.0)

        functions = global_context['functions']

        def init_lazy_fields(prefix, items, args):
            for key, method in functions.items():
                if not key.startswith(prefix) or method == '/':
                    continue
                field = key.removeprefix(prefix)
                if method:
                    set_lazy(items, field, method, *args)
                else:
                    set_zero(items, field)

        base_lines = global_context['base_lines']
        base_lines_per_grouping_key = {}
        taxes_data_per_grouping_key = {}
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            base_lines_per_grouping_key.setdefault(tax_details['_grouping_key'], []).append(base_line)
            for tax_data in tax_details['taxes_data']:
                taxes_data_per_grouping_key.setdefault(tax_data['_grouping_key'], []).append(tax_data)

        for base_line in base_lines:
            for batch in base_line['tax_details']['_batches']:
                init_lazy_fields('base_line_batch_', batch['taxes_data'], [global_context, batch])
        for grouping_key, sub_base_lines in base_lines_per_grouping_key.items():
            items = [base_line['tax_details'] for base_line in sub_base_lines]
            init_lazy_fields('base_lines_', items, [global_context, grouping_key, sub_base_lines])
        for grouping_key, taxes_data in taxes_data_per_grouping_key.items():
            init_lazy_fields('taxes_', taxes_data, [global_context, grouping_key, taxes_data])

    @api.model
    def _apply_tax_lines(self, global_context):
        """ Adapt the tax amounts of the base lines to the tax lines passed to '_add_tax_details', e.g. the tax journal items
        of a stored move that could have been edited manually. The amount of each tax line is distributed on the matching taxes data
        proportionally to their raw tax amounts, after deducing the tax amounts of the base lines having a special type.

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        """
        base_lines = global_context['base_lines']
        tax_lines = global_context['tax_lines']
        if not tax_lines:
            return

        company = global_context['company']

        total_per_tax_line_key = defaultdict(lambda: {
            'tax_amount_currency': 0.0,
            'tax_amount': 0.0,
            'taxes_data': [],
        })
        matching_keys = set()
        for tax_line in tax_lines:
            grouping_key = self._get_tax_line_grouping_key(global_context, tax_line)
            matching_keys.update(grouping_key)

            sign = tax_line['sign']
            values = total_per_tax_line_key[frozendict(grouping_key)]
            values['tax_amount_currency'] += sign * tax_line['amount_currency']
            values['tax_amount'] += sign * tax_line['balance']

        for base_line in base_lines:
            for tax_data in base_line['tax_details']['taxes_data']:
                tax_data_grouping_key = frozendict({
                    k: v
                    for k, v in tax_data['_grouping_key'].items()
                    if k in matching_keys
                })
                # The tax amounts of the base lines having a special type (e.g. an early payment discount) are kept as
                # computed: only the rest of the tax lines is distributed on the other base lines.
                if base_line['special_type']:
                    total_per_tax_line_key[tax_data_grouping_key]['tax_amount_currency'] -= tax_data['tax_amount_currency'].value()
                    total_per_tax_line_key[tax_data_grouping_key]['tax_amount'] -= tax_data['tax_amount'].value()
                elif tax_data_grouping_key in total_per_tax_line_key:
                    total_per_tax_line_key[tax_data_grouping_key]['taxes_data'].append(tax_data)

        for key, values in total_per_tax_line_key.items():
            for suffix, currency in (('_currency', key['currency']), ('', company.currency_id)):
                taxes_data = values['taxes_data']
                amounts = self._distribute_amount(
                    values[f'tax_amount{suffix}'],
                    [tax_data['raw_tax_amount_currency'].value() for tax_data in taxes_data],
                    rounding=currency.rounding,
                )
                for tax_data, amount in zip(taxes_data, amounts):
                    tax_data[f'tax_amount{suffix}'].set_manually(amount)

    @api.model
    def _apply_manual_tax_amounts(self, global_context):
        """ Force the untaxed, base and tax amounts set manually on the base lines ('manual_total_excluded[_currency]' and
        'manual_tax_amounts').

        :param global_context:  A dictionary containing global information about how the taxes engine (e.g. the rounding method to be used).
        """
        base_lines = global_context['base_lines']
        company = global_context['company']
        for base_line in base_lines:
            manual_tax_amounts = base_line['manual_tax_amounts']
            tax_details = base_line['tax_details']
            for suffix, currency in (('_currency', base_line['currency_id']), ('', company.currency_id)):
                total_field = f'total_excluded{suffix}'
                delta_field = f'delta_{total_field}'
                manual_field = f'manual_{total_field}'
                if base_line[manual_field] is not None:
                    tax_details[total_field].set_manually(base_line[manual_field])
                    tax_details[delta_field] = 0.0

                for tax_data in tax_details['taxes_data']:
                    tax = tax_data['tax']
                    reverse_charge_sign = -1 if tax_data['is_reverse_charge'] else 1
                    current_manual_tax_amounts = manual_tax_amounts and manual_tax_amounts.get(str(tax.id)) or {}
                    for prefix, factor in (('base', 1), ('tax', reverse_charge_sign)):
                        field = f'{prefix}_amount{suffix}'
                        if field in current_manual_tax_amounts:
                            tax_data[field].set_manually(currency.round(factor * current_manual_tax_amounts[field]))

    @api.model
    def _add_tax_details(self, base_lines, company, tax_lines=None, rounding_method=None, **kwargs):
        """ Compute the taxes of the base lines passed as parameter and add the result under the 'tax_details' key of each one.

        :param base_lines:      A list of base lines generated by '_prepare_base_line_for_taxes_computation'.
        :param company:         The company owning the base lines.
        :param tax_lines:       An optional list of tax lines generated by '_prepare_tax_line_for_taxes_computation' to adapt the
                                tax amounts to (see '_apply_tax_lines').
        :param rounding_method: An optional rounding method forcing the one of the company.
        :param kwargs:          Extra parameters stored in the global context, e.g. 'calculate_withholding_taxes'.
        """
        global_context = self._init_taxes_engine_global_context(base_lines, company, tax_lines=tax_lines, rounding_method=rounding_method, **kwargs)
        self._init_taxes_engine_base_lines(global_context)
        functions = self._get_taxes_engine_functions_default(global_context)
        functions.update(self._get_taxes_engine_custom_functions(global_context))
        global_context['functions'] = functions

        # Copy the config from 'functions' to 'global_context' to ease the access.
        # E.g. '_apply_tax_on_rounded_base'.
        for key, value in functions.items():
            if key.startswith('_'):
                global_context[key] = value

        self._init_taxes_engine_functions(global_context)
        self._apply_manual_tax_amounts(global_context)
        self._apply_tax_lines(global_context)
        self._trigger_base_lines_lazy_functions(global_context)
        self._cleanup_base_lines(global_context)

    # -------------------------------------------------------------------------
    # ACCOUNTING TAX DETAILS
    # -------------------------------------------------------------------------

    @api.model
    def _add_accounting_data_to_base_line_tax_details(self, base_line, company, include_caba_tags=False):
        """ Add all informations about repartition lines to base_line['tax_details']['taxes_data'].

        Considering a single tax_data, this method adds 'tax_reps_data', being a list of python dictionaries containing:
            tax_rep:                The account.tax.repartition.line record.
            tax_amount_currency:    The tax amount expressed in foreign currency.
            tax_amount:             The tax amount expressed in local currency.
            account:                The accounting account record to consider for this tax repartition line.
            taxes:                  The taxes to be set on the tax line if the tax affects the base of subsequent taxes.
            tax_tags:               The tags for the tax report.
            grouping_key:           The grouping key used to generate this tax line.

        This method also adds 'tax_tag_ids' to the base line containing the tags for the tax report.

        [!] Only added python-side.

        :param base_line:               A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param company:                 The company owning the base line.
        :param include_caba_tags:       Indicate if the cash basis tags need to be taken into account.
        """
        is_refund = base_line['is_refund']
        currency = base_line['currency_id']
        product = base_line['product_id']
        company_currency = company.currency_id
        if is_refund:
            repartition_lines_field = 'refund_repartition_line_ids'
        else:
            repartition_lines_field = 'invoice_repartition_line_ids'

        # Tags on the base line.
        taxes_data = base_line['tax_details']['taxes_data']
        base_line['tax_tag_ids'] = self.env['account.account.tag']
        product_tags = self.env['account.account.tag']
        if product:
            countries = {tax_data['tax'].country_id for tax_data in taxes_data}
            countries.add(False)
            product_tags = product.sudo().account_tag_ids
            base_line['tax_tag_ids'] |= product_tags

        for tax_data in taxes_data:
            tax = tax_data['tax']

            # Tags on the base line.
            if not tax_data['is_reverse_charge'] and (include_caba_tags or tax.tax_exigibility == 'on_invoice'):
                base_line['tax_tag_ids'] |= tax[repartition_lines_field].filtered(lambda x: x.repartition_type == 'base').tag_ids

            # Compute repartition lines amounts.
            if tax_data['is_reverse_charge']:
                tax_reps = tax[repartition_lines_field].filtered(lambda x: x.repartition_type == 'tax' and x.factor < 0.0)
                tax_rep_sign = -1.0
            else:
                tax_reps = tax[repartition_lines_field].filtered(lambda x: x.repartition_type == 'tax' and x.factor >= 0.0)
                tax_rep_sign = 1.0

            total_tax_rep_amounts = {
                'tax_amount_currency': 0.0,
                'tax_amount': 0.0,
            }
            tax_reps_data = tax_data['tax_reps_data'] = []
            for tax_rep in tax_reps:
                tax_amount_currency = tax_data.get('tax_amount_currency')

                if self.env.context.get('compute_all_use_raw_base_lines'):
                    tax_amount_currency = tax_data.get('raw_tax_amount_currency')

                tax_rep_data = {
                    'tax_rep': tax_rep,
                    'tax_amount_currency': currency.round(tax_amount_currency * tax_rep.factor * tax_rep_sign),
                    'tax_amount': company_currency.round(tax_data['tax_amount'] * tax_rep.factor * tax_rep_sign),
                    'account': tax_rep._get_aml_target_tax_account(force_caba_exigibility=include_caba_tags) or base_line['account_id'],
                }
                total_tax_rep_amounts['tax_amount_currency'] += tax_rep_data['tax_amount_currency']
                total_tax_rep_amounts['tax_amount'] += tax_rep_data['tax_amount']
                tax_reps_data.append(tax_rep_data)

            # Distribute the delta on the repartition lines.
            sorted_tax_reps_data = sorted(
                tax_reps_data,
                key=lambda tax_rep: (-abs(tax_rep['tax_amount_currency']), -abs(tax_rep['tax_amount'])),
            )
            for delta_suffix, delta_currency in (
                ('_currency', currency),
                ('', company_currency),
            ):
                field = f'tax_amount{delta_suffix}'
                tax_amount = tax_data.get(field)
                if self.env.context.get('compute_all_use_raw_base_lines'):
                    tax_amount = tax_data.get(f"raw_{field}")

                parts = self._distribute_delta(
                    tax_amount - total_tax_rep_amounts[field],
                    [tax_rep_data[field] for tax_rep_data in sorted_tax_reps_data],
                    rounding=delta_currency.rounding,
                )
                for tax_rep_data, part in zip(sorted_tax_reps_data, parts):
                    tax_rep_data[field] += part

        subsequent_tags_per_tax = defaultdict(lambda: self.env['account.account.tag'])
        for tax_data in reversed(taxes_data):
            tax = tax_data['tax']

            for tax_rep_data in tax_data['tax_reps_data']:
                tax_rep = tax_rep_data['tax_rep']

                # Compute subsequent taxes/tags.
                tax_rep_data['taxes'] = tax_data['taxes']
                tax_rep_data['tax_tags'] = product_tags
                if include_caba_tags or tax.tax_exigibility == 'on_invoice':
                    tax_rep_data['tax_tags'] |= tax_rep.tag_ids
                if tax.include_base_amount:
                    for other_tax, tags in subsequent_tags_per_tax.items():
                        if tax != other_tax:
                            tax_rep_data['tax_tags'] |= tags

                # Add the accounting grouping_key to create the tax lines.
                base_line_grouping_key = self._prepare_base_line_grouping_key(base_line)
                tax_rep_data['grouping_key'] = self._prepare_base_line_tax_repartition_grouping_key(
                    base_line,
                    base_line_grouping_key,
                    tax_data,
                    tax_rep_data,
                )

            if tax.is_base_affected:
                if include_caba_tags or tax.tax_exigibility == 'on_invoice':
                    subsequent_tags_per_tax[tax] |= tax[repartition_lines_field].filtered(lambda x: x.repartition_type == 'base').tag_ids

    @api.model
    def _add_accounting_data_in_base_lines_tax_details(self, base_lines, company, include_caba_tags=False):
        """ Shortcut to call '_add_accounting_data_to_base_line_tax_details' on multiple base lines at once.

        [!] Only added python-side.

        :param base_lines:          A list of base lines.
        :param company:             The company owning the base lines.
        :param include_caba_tags:   Indicate if the cash basis tags need to be taken into account.
        """
        for base_line in base_lines:
            self._add_accounting_data_to_base_line_tax_details(base_line, company, include_caba_tags=include_caba_tags)

    # -------------------------------------------------------------------------
    # AGGREGATOR OF TAX DETAILS
    # -------------------------------------------------------------------------

    @api.model
    def _aggregate_base_line_tax_details(self, base_line, grouping_function):
        """ Aggregate the tax details for a single line according a custom grouping function passed as parameter.
        This method is mainly use for EDI to report some data per line. Most of the time, having the amounts grouped
        by tax is not enough because some details should be excluded, aggregated together or just moved into a separated section
        having another grouping key.

        In case the base_line has no tax, the grouping_function is called with an empty tax_data to get the grouping key for the line.

        Don't forget to call '_add_tax_details' before calling this method.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_line:           A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param grouping_function:   A function taking <base_line, tax_data> as parameter and returning anything
                                    that could be used as key in a dictionary.
                                    Note: you must never return None (explanation in the docstring above).
        :return: A mapping <grouping_key, amounts> where:
            grouping_key                is the grouping_key returned by the 'grouping_function' or 'None'.
            amounts                     is a dictionary containing:
                base_amount_currency:           The base amount of this grouping key expressed in foreign currency.
                base_amount:                    The base amount of this grouping key expressed in local currency.
                raw_base_amount_currency:       The base amount of this grouping key expressed in foreign currency before any rounding.
                raw_base_amount:                The base amount of this grouping key expressed in local currency before any rounding.
                target_base_amount_currency:    The same as 'raw_base_amount_currency' but considering the manual amounts.
                target_base_amount:             The same as 'raw_base_amount' but considering the manual amounts.
                tax_amount_currency:            The tax amount of this grouping key expressed in foreign currency.
                tax_amount:                     The tax amount of this grouping key expressed in local currency.
                raw_tax_amount_currency:        The tax amount of this grouping key expressed in foreign currency before any rounding.
                raw_tax_amount:                 The tax amount of this grouping key expressed in local currency before any rounding.
                target_tax_amount_currency:     The same as 'raw_tax_amount_currency' but considering the manual amounts.
                target_tax_amount:              The same as 'raw_tax_amount' but considering the manual amounts.
                total_excluded_currency:        The delta base amount for the base line involved in this grouping key expressed
                                                in foreign currency.
                total_excluded:                 The delta base amount for the base line involved in this grouping key expressed
                                                in local currency.
                raw_total_excluded_currency:    The delta base amount for the base line involved in this grouping key expressed
                                                in foreign currency before any rounding.
                raw_total_excluded:             The delta base amount for the base line involved in this grouping key expressed
                                                in local currency before any rounding.
                target_total_excluded_currency: The same as 'raw_total_excluded_currency' but considering the manual amounts.
                target_total_excluded:          The same as 'raw_total_excluded' but considering the manual amounts.
                taxes_data:                     The subset of base_line['tax_details']['taxes_data'] aggregated under this grouping_key.
        """
        values_per_grouping_key = {}
        tax_details = base_line['tax_details']
        taxes_data = tax_details['taxes_data']
        manual_tax_amounts = base_line['manual_tax_amounts']
        tax_amount_to_propagate = defaultdict(lambda: defaultdict(float))

        # If there are no taxes, we pass None to the grouping function.
        for tax_data in (taxes_data or [None]):
            current_manual_tax_amounts = manual_tax_amounts and tax_data and manual_tax_amounts.get(str(tax_data['tax'].id)) or {}

            grouping_key = grouping_function(base_line, tax_data)
            if isinstance(grouping_key, dict):
                grouping_key = frozendict(grouping_key)

            # Base amount.
            if grouping_key not in values_per_grouping_key:
                values = values_per_grouping_key[grouping_key] = {
                    'grouping_key': grouping_key,
                    'taxes_data': [],
                }
                for suffix in ('_currency', ''):
                    excluded_rounded_field = f'total_excluded{suffix}'
                    excluded_delta_field = f'delta_{excluded_rounded_field}'
                    excluded_raw_field = f'raw_{excluded_rounded_field}'
                    excluded_target_field = f'target_{excluded_rounded_field}'
                    excluded_manual_field = f'manual_{excluded_rounded_field}'
                    excluded_rounded_amount = tax_details[excluded_rounded_field] + tax_details[excluded_delta_field]
                    excluded_raw_amount = tax_details[excluded_raw_field]
                    if tax_data:
                        excluded_rounded_amount += tax_amount_to_propagate[tax_data['tax']][excluded_rounded_field]
                        excluded_raw_amount += tax_amount_to_propagate[tax_data['tax']][excluded_raw_field]
                    values[excluded_rounded_field] = excluded_rounded_amount
                    values[excluded_raw_field] = excluded_raw_amount
                    if base_line[excluded_manual_field] is not None:
                        excluded_target_amount = base_line[excluded_manual_field]
                    elif not suffix and base_line['manual_total_excluded_currency'] is not None:
                        excluded_target_amount = excluded_rounded_amount
                    else:
                        excluded_target_amount = excluded_raw_amount
                    values[excluded_target_field] = excluded_target_amount

                    tax_base_rounded_field = f'base_amount{suffix}'
                    tax_base_raw_field = f'raw_{tax_base_rounded_field}'
                    tax_base_target_field = f'target_{tax_base_rounded_field}'
                    if tax_data:
                        values[tax_base_rounded_field] = tax_data[tax_base_rounded_field]
                        values[tax_base_raw_field] = tax_data[tax_base_raw_field]
                        if tax_base_rounded_field in current_manual_tax_amounts:
                            values[tax_base_target_field] = current_manual_tax_amounts[tax_base_rounded_field]
                        elif not suffix and 'base_amount_currency' in current_manual_tax_amounts:
                            values[tax_base_target_field] = tax_data[tax_base_rounded_field]
                        else:
                            values[tax_base_target_field] = tax_data[tax_base_raw_field]
                    else:
                        values[tax_base_rounded_field] = excluded_rounded_amount
                        values[tax_base_raw_field] = excluded_raw_amount
                        values[tax_base_target_field] = excluded_target_amount

                    tax_rounded_field = f'tax_amount{suffix}'
                    tax_raw_field = f'raw_{tax_rounded_field}'
                    tax_target_field = f'target_{tax_rounded_field}'
                    values[tax_rounded_field] = 0.0
                    values[tax_raw_field] = 0.0
                    values[tax_target_field] = 0.0

            # Tax amount.
            if tax_data:
                # Compute the amount that should be propagated by tax
                for tax in tax_data['taxes']:
                    tax_amount_to_propagate[tax]['raw_total_excluded'] += tax_data['raw_tax_amount']
                    tax_amount_to_propagate[tax]['raw_total_excluded_currency'] += tax_data['raw_tax_amount_currency']
                    tax_amount_to_propagate[tax]['total_excluded'] += tax_data['tax_amount']
                    tax_amount_to_propagate[tax]['total_excluded_currency'] += tax_data['tax_amount_currency']

                reverse_charge_sign = -1 if tax_data['is_reverse_charge'] else 1
                values = values_per_grouping_key[grouping_key]
                for suffix in ('_currency', ''):
                    tax_rounded_field = f'tax_amount{suffix}'
                    tax_raw_field = f'raw_{tax_rounded_field}'
                    tax_target_field = f'target_{tax_rounded_field}'
                    values[tax_rounded_field] += tax_data[tax_rounded_field]
                    values[tax_raw_field] += tax_data[tax_raw_field]
                    if tax_rounded_field in current_manual_tax_amounts:
                        values[tax_target_field] += reverse_charge_sign * current_manual_tax_amounts[tax_rounded_field]
                    elif not suffix and 'tax_amount_currency' in current_manual_tax_amounts:
                        values[tax_target_field] = tax_data[tax_rounded_field]
                    else:
                        values[tax_target_field] += tax_data[tax_raw_field]
                values['taxes_data'].append(tax_data)

        return values_per_grouping_key

    @api.model
    def _aggregate_base_lines_tax_details(self, base_lines, grouping_function):
        """ Shortcut to call '_aggregate_base_line_tax_details' on multiple base lines at once.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          A list of base lines.
        :param grouping_function:   See '_aggregate_base_line_tax_details'.
        :return                     A list of tuple <base_line, results> that associates the result of
                                    '_aggregate_base_line_tax_details' for each base line independently.
        """
        return [
            (base_line, self._aggregate_base_line_tax_details(base_line, grouping_function))
            for base_line in base_lines
        ]

    @api.model
    def _aggregate_base_lines_aggregated_values(self, base_lines_aggregated_values):
        """ Aggregate the values returned by '_aggregate_base_lines_tax_details' for the whole document.
        Most of the time, in EDI, you have to report unrounded amounts for each base line first and then,
        you need to report all rounded amounts for the whole business document.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines_aggregated_values:    The result of '_aggregate_base_lines_tax_details'.
        :return: A mapping <grouping_key, amounts> where:
            grouping_key                is the grouping_key returned by the 'grouping_function' or 'None'.
            amounts                     is a dictionary containing:
                base_amount_currency:       The base amount of this grouping key expressed in foreign currency.
                base_amount:                The base amount of this grouping key expressed in local currency.
                raw_base_amount_currency:   The base amount of this grouping key expressed in foreign currency before any rounding.
                raw_base_amount:            The base amount of this grouping key expressed in local currency before any rounding.
                tax_amount_currency:        The tax amount of this grouping key expressed in foreign currency.
                tax_amount:                 The tax amount of this grouping key expressed in local currency.
                raw_tax_amount_currency:    The tax amount of this grouping key expressed in foreign currency before any rounding.
                raw_tax_amount:             The tax amount of this grouping key expressed in local currency before any rounding.
                total_excluded_currency:    The delta base amount for the base line involved in this grouping key expressed
                                            in foreign currency.
                total_excluded:             The delta base amount for the base line involved in this grouping key expressed
                                            in local currency.
                base_line_x_taxes_data:     A list of tuple <base_line, taxes_data> that associates for each base_line the
                                            subset of base_line['tax_details']['taxes_data'] aggregated under this grouping_key.
        """
        default_float_fields = set()
        for prefix in ('', 'raw_', 'target_'):
            for suffix in ('_currency', ''):
                for field in ('base_amount', 'tax_amount', 'total_excluded'):
                    default_float_fields.add(f'{prefix}{field}{suffix}')

        values_per_grouping_key = defaultdict(lambda: {
            **dict.fromkeys(default_float_fields, 0.0),
            'base_line_x_taxes_data': [],
        })
        for base_line, aggregated_values in base_lines_aggregated_values:
            for grouping_key, values in aggregated_values.items():
                agg_values = values_per_grouping_key[grouping_key]
                for field in default_float_fields:
                    agg_values[field] += values[field]
                agg_values['grouping_key'] = grouping_key
                agg_values['base_line_x_taxes_data'].append((base_line, values['taxes_data']))
        return values_per_grouping_key

    # -------------------------------------------------------------------------
    # TAX TOTALS SUMMARY
    # -------------------------------------------------------------------------

    @api.model
    def _get_tax_totals_summary(self, base_lines, currency, company, cash_rounding=None):
        """ Compute the tax totals details for the business documents.

        Don't forget to call '_add_tax_details' before calling this method.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param currency:            The tax totals is only available when all base lines share the same currency.
                                    Since the tax totals can be computed when there is no base line at all, a currency must be
                                    specified explicitely for that case.
        :param company:             The company owning the base lines.
        :param cash_rounding:       A optional account.cash.rounding object. When specified, the delta base amount added
                                    to perform the cash rounding is specified in the results.
        :return: A dictionary containing:
            currency_id:                            The id of the currency used.
            currency_pd:                            The currency rounding (to be used js-side by the widget).
            company_currency_id:                    The id of the company's currency used.
            company_currency_pd:                    The company's currency rounding (to be used js-side by the widget).
            has_tax_groups:                         Flag indicating if there is at least one involved tax group.
            same_tax_base:                          Flag indicating the base amount of all tax groups are the same and it's
                                                    redundant to display them.
            base_amount_currency:                   The untaxed amount expressed in foreign currency.
            base_amount:                            The untaxed amount expressed in local currency.
            tax_amount_currency:                    The tax amount expressed in foreign currency.
            tax_amount:                             The tax amount expressed in local currency.
            total_amount_currency:                  The total amount expressed in foreign currency.
            total_amount:                           The total amount expressed in local currency.
            cash_rounding_base_amount_currency:     The delta added by 'cash_rounding' expressed in foreign currency.
                                                    If there is no amount added, the key is not in the result.
            cash_rounding_base_amount:              The delta added by 'cash_rounding' expressed in local currency.
                                                    If there is no amount added, the key is not in the result.
            has_biggest_tax_cash_rounding:          Flag indicating the delta added by 'cash_rounding' has been added to the
                                                    tax group having the biggest tax amount.
                                                    If there is no amount added, the key is not in the result.
            subtotals:                              A list of subtotal (like "Untaxed Amount"), each one being a python dictionary
                                                    containing:
                base_amount_currency:                   The base amount expressed in foreign currency.
                base_amount:                            The base amount expressed in local currency.
                tax_amount_currency:                    The tax amount expressed in foreign currency.
                tax_amount:                             The tax amount expressed in local currency.
                tax_groups:                             A list of python dictionary, one for each tax group, containing:
                    id:                                     The id of the account.tax.group.
                    group_name:                             The name of the group.
                    group_label:                            The short label of the group to be displayed on POS receipt.
                    involved_tax_ids:                       A list of the tax ids aggregated in this tax group.
                    base_amount_currency:                   The base amount expressed in foreign currency.
                    base_amount:                            The base amount expressed in local currency.
                    tax_amount_currency:                    The tax amount expressed in foreign currency.
                    tax_amount:                             The tax amount expressed in local currency.
                    display_base_amount_currency:           The base amount to display expressed in foreign currency.
                                                            The flat base amount and the amount to be displayed are sometimes different
                                                            (e.g. division/fixed taxes).
                    display_base_amount:                    The base amount to display expressed in local currency.
                                                            The flat base amount and the amount to be displayed are sometimes different
                                                            (e.g. division/fixed taxes).
                    non_deductible_tax_amount_currency:     The tax delta added by 'non_deductible' expressed in foreign currency.
                                                            If there is no amount added, the key is not in the result.
                    non_deductible_tax_amount:              The tax delta added by 'non_deductible' expressed in local currency.
                                                            If there is no amount added, the key is not in the result.
        """
        tax_totals_summary = {
            'currency_id': currency.id,
            'currency_pd': currency.rounding,
            'company_currency_id': company.currency_id.id,
            'company_currency_pd': company.currency_id.rounding,
            'has_tax_groups': False,
            'subtotals': [],
            'base_amount_currency': 0.0,
            'base_amount': 0.0,
            'tax_amount_currency': 0.0,
            'tax_amount': 0.0,
        }

        # Global tax values.
        def global_grouping_function(base_line, tax_data):
            return True if tax_data else None

        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(base_lines, global_grouping_function)
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        for grouping_key, values in values_per_grouping_key.items():
            if grouping_key:
                tax_totals_summary['has_tax_groups'] = True
            tax_totals_summary['base_amount_currency'] += values['total_excluded_currency']
            tax_totals_summary['base_amount'] += values['total_excluded']
            tax_totals_summary['tax_amount_currency'] += values['tax_amount_currency']
            tax_totals_summary['tax_amount'] += values['tax_amount']

        # Tax groups.
        untaxed_amount_subtotal_label = self.env._("Untaxed Amount")
        subtotals = defaultdict(lambda: {
            'tax_groups': [],
            'tax_amount_currency': 0.0,
            'tax_amount': 0.0,
            'base_amount_currency': 0.0,
            'base_amount': 0.0,
        })

        def tax_group_grouping_function(base_line, tax_data):
            return tax_data['tax'].tax_group_id if tax_data else None

        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(base_lines, tax_group_grouping_function)
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        sorted_total_per_tax_group = sorted(
            [values for grouping_key, values in values_per_grouping_key.items() if grouping_key],
            key=lambda values: (values['grouping_key'].sequence, values['grouping_key'].id),
        )

        encountered_base_amounts = set()
        subtotals_order = {}
        for order, values in enumerate(sorted_total_per_tax_group):
            tax_group = values['grouping_key']

            # Get all involved taxes in the tax group.
            involved_taxes = self.env['account.tax']
            involved_price_include = set()
            for base_line, taxes_data in values['base_line_x_taxes_data']:
                for tax_data in taxes_data:
                    tax = tax_data['tax']
                    involved_taxes |= tax
                    involved_price_include.add(tax_data['price_include'])

            # Compute the display base amounts.
            if set(involved_taxes.mapped('amount_type')) == {'fixed'}:
                display_base_amount = False
                display_base_amount_currency = False
            elif set(involved_taxes.mapped('amount_type')) == {'division'} and involved_price_include == {True}:
                display_base_amount = 0.0
                display_base_amount_currency = 0.0
                for base_line, _taxes_data in values['base_line_x_taxes_data']:
                    tax_details = base_line['tax_details']
                    display_base_amount += (
                        tax_details['total_excluded']
                        + tax_details['delta_total_excluded']
                    )
                    display_base_amount_currency += (
                        tax_details['total_excluded_currency']
                        + tax_details['delta_total_excluded_currency']
                    )
                    for tax_data in tax_details['taxes_data']:
                        if tax_data['tax'].amount_type == 'division':
                            display_base_amount_currency += tax_data['tax_amount_currency']
                            display_base_amount += tax_data['tax_amount']
            else:
                display_base_amount = values['base_amount']
                display_base_amount_currency = values['base_amount_currency']

            if display_base_amount_currency is not False:
                encountered_base_amounts.add(float_repr(display_base_amount_currency, currency.decimal_places))

            # Order of the subtotals.
            preceding_subtotal = tax_group.preceding_subtotal or untaxed_amount_subtotal_label
            if preceding_subtotal not in subtotals_order:
                subtotals_order[preceding_subtotal] = order

            subtotals[preceding_subtotal]['tax_groups'].append({
                'id': tax_group.id,
                'involved_tax_ids': involved_taxes.ids,
                'tax_amount_currency': values['tax_amount_currency'],
                'tax_amount': values['tax_amount'],
                'base_amount_currency': values['base_amount_currency'],
                'base_amount': values['base_amount'],
                'display_base_amount_currency': display_base_amount_currency,
                'display_base_amount': display_base_amount,
                'group_name': tax_group.name,
                'group_label': tax_group.pos_receipt_label,
            })

        # Subtotals.
        if not subtotals:
            subtotals[untaxed_amount_subtotal_label]

        ordered_subtotals = sorted(subtotals.items(), key=lambda item: subtotals_order.get(item[0], 0))
        accumulated_tax_amount_currency = 0.0
        accumulated_tax_amount = 0.0
        for subtotal_label, subtotal in ordered_subtotals:
            subtotal['name'] = subtotal_label
            subtotal['base_amount_currency'] = tax_totals_summary['base_amount_currency'] + accumulated_tax_amount_currency
            subtotal['base_amount'] = tax_totals_summary['base_amount'] + accumulated_tax_amount
            for tax_group in subtotal['tax_groups']:
                subtotal['tax_amount_currency'] += tax_group['tax_amount_currency']
                subtotal['tax_amount'] += tax_group['tax_amount']
                accumulated_tax_amount_currency += tax_group['tax_amount_currency']
                accumulated_tax_amount += tax_group['tax_amount']
            tax_totals_summary['subtotals'].append(subtotal)

        # Cash rounding
        cash_rounding_lines = [base_line for base_line in base_lines if base_line['special_type'] == 'cash_rounding']
        if cash_rounding_lines:
            tax_totals_summary['cash_rounding_base_amount_currency'] = 0.0
            tax_totals_summary['cash_rounding_base_amount'] = 0.0
            for base_line in cash_rounding_lines:
                tax_details = base_line['tax_details']
                tax_totals_summary['cash_rounding_base_amount_currency'] += tax_details['total_excluded_currency']
                tax_totals_summary['cash_rounding_base_amount'] += tax_details['total_excluded']
        elif cash_rounding:
            strategy = cash_rounding.strategy
            cash_rounding_pd = cash_rounding.rounding
            cash_rounding_method = cash_rounding.rounding_method
            # Round first so cash rounding doesn't inflate a sub-unit float residue.
            total_amount_currency = currency.round(tax_totals_summary['base_amount_currency'] + tax_totals_summary['tax_amount_currency'])
            total_amount = company.currency_id.round(tax_totals_summary['base_amount'] + tax_totals_summary['tax_amount'])
            expected_total_amount_currency = float_round(
                total_amount_currency,
                precision_rounding=cash_rounding_pd,
                rounding_method=cash_rounding_method,
            )
            cash_rounding_base_amount_currency = expected_total_amount_currency - total_amount_currency
            rate = abs(total_amount_currency / total_amount) if total_amount else 0.0
            cash_rounding_base_amount = company.currency_id.round(cash_rounding_base_amount_currency / rate) if rate else 0.0
            if not currency.is_zero(cash_rounding_base_amount_currency):
                if strategy == 'add_invoice_line':
                    tax_totals_summary['cash_rounding_base_amount_currency'] = cash_rounding_base_amount_currency
                    tax_totals_summary['cash_rounding_base_amount'] = cash_rounding_base_amount
                    tax_totals_summary['base_amount_currency'] += cash_rounding_base_amount_currency
                    tax_totals_summary['base_amount'] += cash_rounding_base_amount
                    subtotals[untaxed_amount_subtotal_label]['base_amount_currency'] += cash_rounding_base_amount_currency
                    subtotals[untaxed_amount_subtotal_label]['base_amount'] += cash_rounding_base_amount
                elif strategy == 'biggest_tax':
                    all_subtotal_tax_group = [
                        (subtotal, tax_group)
                        for subtotal in tax_totals_summary['subtotals']
                        for tax_group in subtotal['tax_groups']
                    ]

                    if all_subtotal_tax_group:
                        max_subtotal, max_tax_group = max(
                            all_subtotal_tax_group,
                            key=lambda item: item[1]['tax_amount_currency'],
                        )
                        max_tax_group['tax_amount_currency'] += cash_rounding_base_amount_currency
                        max_tax_group['tax_amount'] += cash_rounding_base_amount
                        max_subtotal['tax_amount_currency'] += cash_rounding_base_amount_currency
                        max_subtotal['tax_amount'] += cash_rounding_base_amount
                        tax_totals_summary['tax_amount_currency'] += cash_rounding_base_amount_currency
                        tax_totals_summary['tax_amount'] += cash_rounding_base_amount
                        tax_totals_summary['has_biggest_tax_cash_rounding'] = True
                    else:
                        # Failed to apply the cash rounding since there is no tax.
                        cash_rounding_base_amount_currency = 0.0
                        cash_rounding_base_amount = 0.0

        # Subtract the cash rounding from the untaxed amounts.
        cash_rounding_base_amount_currency = tax_totals_summary.get('cash_rounding_base_amount_currency', 0.0)
        cash_rounding_base_amount = tax_totals_summary.get('cash_rounding_base_amount', 0.0)
        tax_totals_summary['base_amount_currency'] -= cash_rounding_base_amount_currency
        tax_totals_summary['base_amount'] -= cash_rounding_base_amount
        for subtotal in tax_totals_summary['subtotals']:
            subtotal['base_amount_currency'] -= cash_rounding_base_amount_currency
            subtotal['base_amount'] -= cash_rounding_base_amount
        encountered_base_amounts.add(float_repr(tax_totals_summary['base_amount_currency'], currency.decimal_places))
        tax_totals_summary['same_tax_base'] = len(encountered_base_amounts) == 1

        # Non deductible lines (this part is not implemented in the JS-part of the tax total summary computation)
        taxed_non_deductible_lines = [
            base_line
            for base_line in base_lines
            if base_line['special_type'] == 'non_deductible'
            and base_line['tax_ids']
        ]
        if taxed_non_deductible_lines:
            base_lines_aggregated_values = self._aggregate_base_lines_tax_details(taxed_non_deductible_lines, tax_group_grouping_function)
            values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
            for subtotal in tax_totals_summary['subtotals']:
                for tax_group in subtotal['tax_groups']:
                    tax_values = values_per_grouping_key[self.env['account.tax.group'].browse(tax_group['id'])]
                    tax_group['non_deductible_tax_amount'] = tax_values['tax_amount']
                    tax_group['non_deductible_tax_amount_currency'] = tax_values['tax_amount_currency']

                    tax_group['tax_amount'] -= tax_values['tax_amount']
                    tax_group['tax_amount_currency'] -= tax_values['tax_amount_currency']
                    tax_group['base_amount'] -= tax_values['base_amount']
                    tax_group['base_amount_currency'] -= tax_values['base_amount_currency']

                    subtotal['tax_amount'] -= tax_values['tax_amount']
                    subtotal['tax_amount_currency'] -= tax_values['tax_amount_currency']

                    tax_totals_summary['tax_amount'] -= tax_values['tax_amount']
                    tax_totals_summary['tax_amount_currency'] -= tax_values['tax_amount_currency']

        # Total amount.
        tax_totals_summary['total_amount_currency'] = \
            tax_totals_summary['base_amount_currency'] + tax_totals_summary['tax_amount_currency'] + cash_rounding_base_amount_currency
        tax_totals_summary['total_amount'] = \
            tax_totals_summary['base_amount'] + tax_totals_summary['tax_amount'] + cash_rounding_base_amount

        return tax_totals_summary

    @api.model
    def _exclude_tax_groups_from_tax_totals_summary(self, tax_totals, ids_to_exclude):
        """ Helper to post-process the tax totals and wrap some tax groups into the base amount.
        It's used in some localizations to exclude some taxes from the details.

        [!] Only added python-side.

        :param tax_totals:          The tax totals generated by '_get_tax_totals_summary'.
        :param ids_to_exclude:      The ids of the tax groups to exclude.
        :return:                    A new tax totals without the excluded ids.
        """
        tax_totals = copy.deepcopy(tax_totals)
        ids_to_exclude = set(ids_to_exclude)

        subtotals = []
        for subtotal in tax_totals['subtotals']:
            tax_groups = []
            for tax_group in subtotal['tax_groups']:
                if tax_group['id'] in ids_to_exclude:
                    subtotal['base_amount_currency'] += tax_group['tax_amount_currency']
                    subtotal['base_amount'] += tax_group['tax_amount']
                    subtotal['tax_amount_currency'] -= tax_group['tax_amount_currency']
                    subtotal['tax_amount'] -= tax_group['tax_amount']
                    tax_totals['base_amount_currency'] += tax_group['tax_amount_currency']
                    tax_totals['base_amount'] += tax_group['tax_amount']
                    tax_totals['tax_amount_currency'] -= tax_group['tax_amount_currency']
                    tax_totals['tax_amount'] -= tax_group['tax_amount']
                else:
                    tax_groups.append(tax_group)

            if tax_groups:
                subtotal['tax_groups'] = tax_groups
                subtotals.append(subtotal)

        tax_totals['subtotals'] = subtotals
        return tax_totals

    # -------------------------------------------------------------------------
    # TAX LINES GENERATION
    # -------------------------------------------------------------------------

    @api.model
    def _prepare_base_line_grouping_key(self, base_line):
        """ Used by '_prepare_tax_lines' to build the accounting grouping key to generate the tax lines.
        This method takes all relevant fields from the base line that will be used to build the grouping_key.

        [!] Only added python-side.

        :param base_line: A base line generated by '_prepare_base_line_for_taxes_computation'.
        :return: The grouping key to generate the tax line for a single base line.
        """
        return {
            'partner_id': base_line['partner_id'].id,
            'currency_id': base_line['currency_id'].id,
            'analytic_distribution': base_line['analytic_distribution'],
            'account_id': base_line['account_id'].id,
            'tax_ids': [Command.set(base_line['tax_ids'].ids)],
        }

    @api.model
    def _prepare_base_line_tax_repartition_grouping_key(self, base_line, base_line_grouping_key, tax_data, tax_rep_data):
        """ Used by '_prepare_tax_lines' to build the accounting grouping key to generate the tax lines.
        This method adds all relevant fields from a single tax data to the grouping key.

        [!] Only added python-side.

        :param base_line:               A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param base_line_grouping_key:  The grouping key created by '_prepare_base_line_grouping_key'.
        :param tax_data:                One of the tax data in base_line['tax_details']['taxes_data'].
        :param tax_rep_data:            One of the tax repartition data in tax_data['tax_reps_data'].
        :return: The grouping key to generate the tax line for tax repartition line.
        """
        tax = tax_data['tax']
        tax_rep = tax_rep_data['tax_rep']
        return {
            **base_line_grouping_key,
            'tax_repartition_line_id': tax_rep.id,
            'partner_id': base_line['partner_id'].id,
            'currency_id': base_line['currency_id'].id,
            'group_tax_id': tax_data['group'].id,
            'analytic_distribution': (
                base_line_grouping_key['analytic_distribution']
                if tax.analytic or not tax_rep.use_in_tax_closing
                else False
            ),
            'account_id': tax_rep_data['account'].id or base_line_grouping_key['account_id'],
            'tax_ids': [Command.set(tax_rep_data['taxes'].ids)],
            'tax_tag_ids': [Command.set(tax_rep_data['tax_tags'].ids)],
            '__keep_zero_line': False,
        }

    @api.model
    def _prepare_tax_line_repartition_grouping_key(self, tax_line):
        """ Used by '_prepare_tax_lines' to build the accounting grouping key to know if the tax line could be updated
        or not when recomputing the tax lines.
        Take care this method should remain consistent regarding the grouping key built from the base line.

        [!] Only added python-side.

        :param tax_line: A tax line generated by '_prepare_tax_line_for_taxes_computation'.
        :return: The grouping key for the tax line passed as parameter.
        """
        return {
            'tax_repartition_line_id': tax_line['tax_repartition_line_id'].id,
            'partner_id': tax_line['partner_id'].id,
            'currency_id': tax_line['currency_id'].id,
            'group_tax_id': tax_line['group_tax_id'].id,
            'analytic_distribution': tax_line['analytic_distribution'],
            'account_id': tax_line['account_id'].id,
            'tax_ids': [Command.set(tax_line['tax_ids'].ids)],
            'tax_tag_ids': [Command.set(tax_line['tax_tag_ids'].ids)],
        }

    @api.model
    def _prepare_tax_lines(self, base_lines, company, tax_lines=None):
        """ Prepare the tax journal items for the base lines.

        After calling '_add_tax_details', the tax details is there on base lines.
        After calling '_add_accounting_data_in_base_lines_tax_details', each tax_data in the tax details
        contains all accounting informations about the repartition lines.

        When calling this method, all 'tax_reps_data' in each 'tax_data' will be aggregated all together
        and rounded. The total tax amount will not change whatever the number of involved accounting
        grouping keys.
        The 'sign' value in base lines is very important for this method because that key decide the sign
        of the 'amount_currency'/'balance' of the base lines/tax lines to be updated/created.

        Don't forget to call '_add_tax_details' and '_add_accounting_data_in_base_lines_tax_details'
        before calling this method.

        [!] Only added python-side.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company owning the base lines.
        :param tax_lines:           A optional list of base lines generated using the '_prepare_tax_line_for_taxes_computation'
                                    method. If specified, this method will indicate which tax lines must be deleted or updated instead
                                    of creating again all tax lines everytime.
        :return: The base amounts for base lines and the full diff about tax lines as a dictionary containing:
            tax_lines_to_add:       A list of values to be passed to account.move.line's create function.
            tax_lines_to_delete:    The list of tax lines to be removed.
            tax_lines_to_update:    A list of tuple <tax_line, grouping_key, amounts> where:
                tax_line                is the tax line to be updated,
                grouping_key            is the accounting grouping key matching the tax line and used to determine the tax line can be
                                        updated instead of created again,
                amounts                 is a dictionary containing the new values for 'tax_base_amount', 'amount_currency', 'balance'.
            base_lines_to_update:   A list of tuple <base_line, amounts> where:
                base_line               is the base line to be updated.
                amounts                 is a dictionary containing the new values for 'tax_tag_ids', 'amount_currency', 'balance'.
        """
        tax_lines_mapping = defaultdict(lambda: {
            'tax_base_amount': 0.0,
            'amount_currency': 0.0,
            'balance': 0.0,
        })

        base_lines_to_update = []
        for base_line in base_lines:
            sign = base_line['sign']
            tax_details = base_line['tax_details']
            base_lines_to_update.append((
                base_line,
                {
                    'tax_tag_ids': [Command.set(base_line['tax_tag_ids'].ids)],
                    'amount_currency': sign * (tax_details['total_excluded_currency'] + tax_details['delta_total_excluded_currency']),
                    'balance': sign * (tax_details['total_excluded'] + tax_details['delta_total_excluded']),
                },
            ))
            for tax_data in tax_details['taxes_data']:
                tax = tax_data['tax']
                for tax_rep_data in tax_data['tax_reps_data']:
                    grouping_key = frozendict(tax_rep_data['grouping_key'])
                    tax_line = tax_lines_mapping[grouping_key]
                    tax_line['name'] = base_line.get('manual_tax_line_name', tax.name)
                    tax_line['tax_base_amount'] += sign * tax_data['base_amount']
                    tax_line['amount_currency'] += sign * tax_rep_data['tax_amount_currency']
                    tax_line['balance'] += sign * tax_rep_data['tax_amount']

        # Remove tax lines having a zero amount.
        tax_lines_mapping = {
            frozendict({grouping_k: k[grouping_k] for grouping_k in k if not grouping_k.startswith('__')}): v
            for k, v in tax_lines_mapping.items()
            if (
                k['__keep_zero_line'] or (
                not self.env['res.currency'].browse(k['currency_id']).is_zero(v['amount_currency'])
                or not company.currency_id.is_zero(v['balance'])
            )
            )
        }

        # Compute 'tax_lines_to_update' / 'tax_lines_to_delete' / 'tax_lines_to_add'.
        tax_lines_to_update = []
        tax_lines_to_delete = []
        for tax_line in tax_lines or []:
            grouping_key = frozendict(self._prepare_tax_line_repartition_grouping_key(tax_line))
            if grouping_key in tax_lines_mapping and grouping_key not in tax_lines_to_update:
                amounts = tax_lines_mapping.pop(grouping_key)
                tax_lines_to_update.append((tax_line, grouping_key, amounts))
            else:
                tax_lines_to_delete.append(tax_line)
        tax_lines_to_add = [{**grouping_key, **values} for grouping_key, values in tax_lines_mapping.items()]

        return {
            'tax_lines_to_add': tax_lines_to_add,
            'tax_lines_to_delete': tax_lines_to_delete,
            'tax_lines_to_update': tax_lines_to_update,
            'base_lines_to_update': base_lines_to_update,
        }

    # -------------------------------------------------------------------------
    # MAPPING PRICE_UNIT
    # -------------------------------------------------------------------------

    @api.model
    def _adapt_price_unit_to_another_taxes(self, price_unit, product, original_taxes, new_taxes, product_uom=None, document_tax_mode=None, currency=None, company=None):
        """ From the price unit and taxes given as parameter, compute a new price unit corresponding to the
        new taxes.

        For example, from price_unit=106 and taxes=[6% tax-included], this method can compute a price_unit=121
        if new_taxes=[21% tax-included].

        The price_unit is only adapted when all taxes in 'original_taxes' are price-included even when
        'new_taxes' contains price-included taxes. This is made that way for the following example:

        Suppose a fiscal position B2C mapping 15% tax-excluded => 6% tax-included.
        If price_unit=100 with [15% tax-excluded], the price_unit is computed as 100 / 1.06 instead of becoming 106.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param price_unit:          The original price_unit.
        :param product:             The product.
        :param currency:            The currency of price_unit.
        :param company:             The company.
        :param original_taxes:      A recordset of taxes from where you come from.
        :param new_taxes:           A recordset of the taxes you are mapping the price unit to.
        :param product_uom:         The product uom.
        :param document_tax_mode:   The tax mode of the document.
        :return:                    The price_unit after mapping of taxes.
        """
        if original_taxes == new_taxes:
            return price_unit

        if not original_taxes:
            company = self.env.company
        else:
            company = original_taxes[0].company_id._accessible_branches()[:1] or original_taxes[0].company_id
        currency = currency or company.currency_id

        base_line = self._prepare_base_line_for_taxes_computation(
            record=None,
            price_unit=price_unit,
            quantity=1,
            product_id=product,
            product_uom_id=product_uom,
            currency_id=currency,
            tax_ids=original_taxes,
            document_tax_mode=document_tax_mode,
        )
        self._add_tax_details(
            base_lines=[base_line],
            company=company,
            rounding_method='round_globally',
        )
        tax_details = base_line['tax_details']
        if any(not tax_data['price_include'] for tax_data in tax_details['taxes_data']):
            return price_unit

        # Keep the untaxed amount and add the new price-included taxes to it.
        new_base_line = self._prepare_base_line_for_taxes_computation(
            record=base_line,
            price_unit=tax_details['raw_total_excluded_currency'],
            tax_ids=new_taxes,
            special_mode='total_excluded',
        )
        self._add_tax_details(
            base_lines=[new_base_line],
            company=company,
            rounding_method='round_globally',
        )
        new_tax_details = new_base_line['tax_details']
        return new_tax_details['raw_total_excluded_currency'] + sum(
            tax_data['raw_tax_amount_currency']
            for tax_data in new_tax_details['taxes_data']
            if tax_data['original_price_include']
        )

    # -------------------------------------------------------------------------
    # ADVANCED LINES MANIPULATION HELPERS
    # -------------------------------------------------------------------------

    def _can_be_discounted(self):
        """ Detect if a tax is affected by the discount.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :return: A boolean.
        """
        self.ensure_one()
        return self.amount_type not in ('fixed', 'code')

    @api.model
    def _merge_tax_details(self, tax_details_1, tax_details_2):
        """ Helper merging 2 tax details together coming from base lines.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param tax_details_1: First tax details.
        :param tax_details_2: Second tax details.
        :return: A new tax details combining the 2 passed as parameter.
        """
        results = {
            f'{prefix}{field}{suffix}': tax_details_1[f'{prefix}{field}{suffix}'] + tax_details_2[f'{prefix}{field}{suffix}']
            for prefix in ('raw_', '')
            for field in ('total_excluded', 'total_included')
            for suffix in ('_currency', '')
        }
        for suffix in ('_currency', ''):
            field = f'delta_total_excluded{suffix}'
            results[field] = tax_details_1[field] + tax_details_2[field]

        agg_taxes_data = {}
        for tax_details in (tax_details_1, tax_details_2):
            for tax_data in tax_details['taxes_data']:
                tax = tax_data['tax']
                if tax in agg_taxes_data:
                    agg_tax_data = agg_taxes_data[tax]
                    for prefix in ('raw_', ''):
                        for suffix in ('_currency', ''):
                            for field in ('base_amount', 'tax_amount'):
                                field_with_prefix = f'{prefix}{field}{suffix}'
                                agg_tax_data[field_with_prefix] += tax_data[field_with_prefix]
                else:
                    agg_taxes_data[tax] = dict(tax_data)
        results['taxes_data'] = list(agg_taxes_data.values())

        # In case there is some taxes that are in tax_details_1 but not on tax_details_2,
        # we have to shift manually the base amount. It happens with fixed taxes in which the base
        # is meaningless but still used in the computations.
        taxes_data_in_2 = {tax_data['tax'] for tax_data in tax_details_2['taxes_data']}
        not_discountable_taxes_data = {
            tax_data['tax']
            for tax_data in tax_details_1['taxes_data']
            if (
                tax_data['tax'] not in taxes_data_in_2
                and not tax_data['tax']._can_be_discounted()
            )
        }
        for tax_data in results['taxes_data']:
            if tax_data['tax'] in not_discountable_taxes_data:
                for suffix in ('_currency', ''):
                    for prefix in ('raw_', ''):
                        tax_data[f'{prefix}base_amount{suffix}'] += tax_details_2[f'{prefix}total_excluded{suffix}']
                    tax_data[f'base_amount{suffix}'] += tax_details_2[f'delta_total_excluded{suffix}']

        return results

    @api.model
    def _get_base_lines_total_excluded_amounts_grouping_key(self, base_line):
        """ Get the grouping key used to aggregate the untaxed amounts of the base lines
        (see '_get_base_lines_total_excluded_amounts').

        :param base_line:   A base line generated by '_prepare_base_line_for_taxes_computation'.
        :return:            A grouping key.
        """
        return {'currency': base_line['currency_id']}

    @api.model
    def _get_base_lines_total_excluded_amounts(self, base_lines, company):
        """ Aggregate the untaxed amounts of the base lines passed as parameter.

        :param base_lines:  A list of base lines generated by '_prepare_base_line_for_taxes_computation' having their tax details.
        :param company:     The company owning the base lines.
        :return:            A mapping <grouping_key> => <values> (see '_get_base_lines_total_excluded_amounts_grouping_key') where
                            values is a dictionary containing:
            * base_lines:               The base lines having this grouping key.
            * total_excluded_currency:  The untaxed amount expressed in foreign currency.
            * total_excluded:           The untaxed amount expressed in company currency.
        """
        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(
            base_lines,
            lambda base_line, tax_data: self._get_base_lines_total_excluded_amounts_grouping_key(base_line)
        )
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        return {
            grouping_key: {
                'base_lines': [base_line for base_line, _taxes_data in values['base_line_x_taxes_data']],
                'total_excluded_currency': values['total_excluded_currency'],
                'total_excluded': values['total_excluded'],
            }
            for grouping_key, values in values_per_grouping_key.items()
        }

    @api.model
    def _ensure_base_lines_total_excluded_consistency(self, base_lines, company, expected_amounts_map):
        """ Spread the difference between the untaxed amounts of the base lines and the expected ones on the
        'delta_total_excluded[_currency]' of the base lines, proportionally to their raw untaxed amounts.

        :param base_lines:              A list of base lines generated by '_prepare_base_line_for_taxes_computation' having their tax details.
        :param company:                 The company owning the base lines.
        :param expected_amounts_map:    The expected amounts as returned by '_get_base_lines_total_excluded_amounts'.
                                        The grouping keys missing in this mapping are left untouched.
        """
        current_amounts = self._get_base_lines_total_excluded_amounts(base_lines, company)
        for grouping_key, amounts in current_amounts.items():
            expected_amounts = expected_amounts_map.get(grouping_key)
            if not expected_amounts:
                continue

            tax_details_list = [base_line['tax_details'] for base_line in amounts['base_lines']]
            for suffix, currency in (('_currency', grouping_key['currency']), ('', company.currency_id)):
                field = f'total_excluded{suffix}'
                parts = self._distribute_delta(
                    expected_amounts[field] - amounts[field],
                    [tax_details[f'raw_{field}'] for tax_details in tax_details_list],
                    rounding=currency.rounding,
                )
                for tax_details, part in zip(tax_details_list, parts):
                    tax_details[f'delta_{field}'] += part

    @api.model
    def _get_base_lines_tax_amounts_grouping_key(self, base_line, tax_data):
        """ Get the grouping key used to aggregate the base and tax amounts of the base lines
        (see '_get_base_lines_tax_amounts').

        :param base_line:   A base line generated by '_prepare_base_line_for_taxes_computation'.
        :param tax_data:    One of the tax data of the base line or None.
        :return:            A grouping key or None to ignore the base line without tax.
        """
        if not tax_data:
            return None
        return {
            'currency': base_line['currency_id'],
            'tax': tax_data['tax'],
        }

    @api.model
    def _get_base_lines_tax_amounts(self, base_lines, company):
        """ Aggregate the base and tax amounts of the base lines passed as parameter per tax.

        :param base_lines:  A list of base lines generated by '_prepare_base_line_for_taxes_computation' having their tax details.
        :param company:     The company owning the base lines.
        :return:            A mapping <grouping_key> => <values> (see '_get_base_lines_tax_amounts_grouping_key') where values
                            is a dictionary containing:
            * taxes_data:               The tax data having this grouping key.
            * base_amount_currency:     The base amount expressed in foreign currency.
            * base_amount:              The base amount expressed in company currency.
            * tax_amount_currency:      The tax amount expressed in foreign currency.
            * tax_amount:               The tax amount expressed in company currency.
        """
        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(
            base_lines,
            self._get_base_lines_tax_amounts_grouping_key,
        )
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        return {
            grouping_key: {
                'taxes_data': [
                    tax_data
                    for base_line, taxes_data in values['base_line_x_taxes_data']
                    for tax_data in taxes_data
                ],
                'tax_amount_currency': values['tax_amount_currency'],
                'tax_amount': values['tax_amount'],
                'base_amount_currency': values['base_amount_currency'],
                'base_amount': values['base_amount'],
            }
            for grouping_key, values in values_per_grouping_key.items()
            if grouping_key
        }

    @api.model
    def _ensure_base_lines_tax_amounts_consistency(self, base_lines, company, expected_amounts_map):
        """ Spread the difference between the base / tax amounts of the base lines and the expected ones on their tax data,
        proportionally to their raw amounts.

        :param base_lines:              A list of base lines generated by '_prepare_base_line_for_taxes_computation' having their tax details.
        :param company:                 The company owning the base lines.
        :param expected_amounts_map:    The expected amounts as returned by '_get_base_lines_tax_amounts'.
                                        The grouping keys missing in this mapping are left untouched.
        """
        current_amounts = self._get_base_lines_tax_amounts(base_lines, company)
        for grouping_key, amounts in current_amounts.items():
            expected_amounts = expected_amounts_map.get(grouping_key)
            if not expected_amounts:
                continue

            taxes_data = amounts['taxes_data']
            for prefix in ('base', 'tax'):
                for suffix, currency in (('_currency', grouping_key['currency']), ('', company.currency_id)):
                    field = f'{prefix}_amount{suffix}'
                    parts = self._distribute_delta(
                        expected_amounts[field] - amounts[field],
                        [tax_data[f'raw_{field}'] for tax_data in taxes_data],
                        rounding=currency.rounding,
                    )
                    for tax_data, part in zip(taxes_data, parts):
                        tax_data[field] += part

    @api.model
    def _ensure_base_lines_consistency(self, base_lines, new_base_lines, company):
        """ Ensure the new base lines passed as parameter have exactly the same untaxed, base and tax amounts as the
        original ones. It is used when the base lines are transformed (split, aggregated, squashed...) to keep the totals.

        :param base_lines:      The original base lines having their tax details.
        :param new_base_lines:  The new base lines having their tax details, to be fixed in place.
        :param company:         The company owning the base lines.
        """
        self._ensure_base_lines_total_excluded_consistency(
            base_lines=new_base_lines,
            company=company,
            expected_amounts_map=self._get_base_lines_total_excluded_amounts(base_lines, company),
        )
        self._ensure_base_lines_tax_amounts_consistency(
            base_lines=new_base_lines,
            company=company,
            expected_amounts_map=self._get_base_lines_tax_amounts(base_lines, company),
        )

    @api.model
    def _fix_base_lines_tax_details_on_manual_tax_amounts(self, base_lines, company, filter_function=None):
        """ Store the tax details into manual_tax_amounts to fix the results.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:      A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:         The company owning the base lines.
        :param filter_function: An optional function taking <base_line, tax_data> as parameter and telling which tax will have
                                its amounts stored.
        """
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            taxes_data = tax_details['taxes_data']

            base_line['manual_total_excluded_currency'] = (
                tax_details['total_excluded_currency']
                + tax_details['delta_total_excluded_currency']
            )
            base_line['manual_total_excluded'] = (
                tax_details['total_excluded']
                + tax_details['delta_total_excluded']
            )
            base_line['manual_tax_amounts'] = {}

            for tax_data in taxes_data:
                if tax_data['is_reverse_charge']:
                    continue
                tax = tax_data['tax']
                tax_id_str = str(tax.id)
                base_line['manual_tax_amounts'][tax_id_str] = {}
                if filter_function and not filter_function(base_line, tax_data):
                    continue

                base_line['manual_tax_amounts'][tax_id_str] = {
                    'tax_amount_currency': tax_data['tax_amount_currency'],
                    'tax_amount': tax_data['tax_amount'],
                    'base_amount_currency': tax_data['base_amount_currency'],
                    'base_amount': tax_data['base_amount'],
                }

        # The amounts will be stored in the manual amounts including the manual modifications that have been made on it
        # like when preparing the global discount / down payment lines.
        # The next time the taxes engine will be called, since some values are now forced, some values might be slightly different
        # than before. To keep the things consistent, we have to call the taxes again on it.
        self._add_tax_details(base_lines, company)

    @api.model
    def _fix_base_lines_price_unit_after_manual_tax_amounts(self, base_lines, company):
        """ Recompute the price unit of the base lines passed as parameter from their tax details, after the tax amounts
        have been fixed manually (see '_fix_base_lines_tax_details_on_manual_tax_amounts'), so the price unit stays consistent
        with the price-included tax amounts.

        :param base_lines:  A list of base lines generated by '_prepare_base_line_for_taxes_computation' having their tax details.
        :param company:     The company owning the base lines.
        """
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            # The untaxed amount of the base line could differ from its rounded raw untaxed amount (e.g. the global rounding
            # spread on the lines or the delta added to keep the totals consistent). This difference has to be reported on the
            # price unit, otherwise the price unit is no longer consistent with the untaxed amount.
            currency = base_line['currency_id']
            rounding_delta = currency.round(
                tax_details['total_excluded_currency']
                + tax_details['delta_total_excluded_currency']
                - currency.round(tax_details['raw_total_excluded_currency'])
            )
            base_line['price_unit'] = self._infer_new_price_unit_from_new_base(
                base_line=base_line,
                new_base=(
                    tax_details['raw_total_excluded_currency']
                    + rounding_delta
                    + sum(
                        tax_data['tax_amount_currency']
                        for tax_data in base_line['tax_details']['taxes_data']
                        if tax_data['original_price_include']
                    )
                ),
            )

    @api.model
    def _reduce_base_lines_with_grouping_function(
        self,
        base_lines,
        company,
        grouping_function=None,
        aggregate_function=None,
        filter_function=None,
        computation_key=None,
    ):
        """ Create the new base lines that will get the discount.
        Since they no longer contain fixed taxes, we can remove the quantity and aggregate them depending on
        the grouping_function passed as parameter.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          The base lines to be aggregated.
        :param grouping_function:   An optional function taking a base line as parameter and returning a grouping key
                                    being the way the base lines will be aggregated all together.
                                    By default, the base lines will be aggregated by taxes.
        :param aggregate_function:  An optional function taking the 2 base lines as parameter to be aggregated together.
        :param filter_function:     An optional function taking the base line as parameter.
                                    If the method returns True, then the base line will be grouped.
        :param computation_key:     The computation_key to be set on the aggregated base_lines.
        :return:                    The base lines aggregated.
        """
        aggregated_base_lines_mapping = {}
        order_base_lines_mapping = []
        for base_line in base_lines:
            has_to_be_grouped = filter_function is None or filter_function(base_line)
            if not has_to_be_grouped:
                order_base_lines_mapping.append(('line_without_group', base_line))
                continue

            price_unit_after_discount = base_line['price_unit'] * (1 - (base_line['discount'] / 100.0))
            new_base_line = {
                **base_line,
                'price_unit': base_line['quantity'] * price_unit_after_discount,
                'quantity': 1.0,
                'discount': 0.0,
            }
            grouping_key = {'tax_ids': new_base_line['tax_ids']}
            if grouping_function:
                grouping_key.update(grouping_function(base_line))
            grouping_key = frozendict(grouping_key)

            target_base_line, aggregated_base_lines = aggregated_base_lines_mapping.get(grouping_key, (None, None))
            if target_base_line:
                target_base_line['price_unit'] += new_base_line['price_unit']
                if aggregate_function:
                    aggregate_function(target_base_line, base_line)
                aggregated_base_lines_mapping[grouping_key][1].append(base_line)
            else:
                target_base_line = self._prepare_base_line_for_taxes_computation(
                    new_base_line,
                    **grouping_key,
                    computation_key=computation_key,
                )
                aggregated_base_lines_mapping[grouping_key] = (target_base_line, [base_line])
                order_base_lines_mapping.append(('group', grouping_key))
                if aggregate_function:
                    aggregate_function(target_base_line, base_line)

        new_base_lines = []
        grouped_base_lines = []
        aggregated_new_base_lines = []
        for quid, item in order_base_lines_mapping:
            if quid == 'line_without_group':
                new_base_lines.append(item)
            else:
                target_base_line, aggregated_base_lines = aggregated_base_lines_mapping[item]
                grouped_base_lines += aggregated_base_lines

                # Remove zero lines.
                if target_base_line['currency_id'].is_zero(target_base_line['price_unit']):
                    continue

                # Compute the analytic distribution for the new base line.
                # To do so, we have to aggregate the analytic distribution of each line that has been aggregated.
                # We need to take care about the negative lines but also of the negative distribution.
                # Suppose:
                # - line1 of 1000 having an analytic distribution of 100%
                # - line2 of -100 having an analytic distribution of 50%
                # After the aggregation, the result will be an analytic distribution of
                # ((1000 * 1) + (-100 * 0.5)) / (1000 - 100) = 1.055555556
                # In the special case the aggregated line total is 0, set analytic distribution to 100% by default
                # (could be anything since 100% of 0 or 50% of 0 is the same)
                total_factor = 0.0
                analytic_distribution_to_aggregate = defaultdict(float)
                for aggregated_base_line in aggregated_base_lines:
                    amount = aggregated_base_line['tax_details']['raw_total_excluded_currency']
                    total_factor += amount
                    for account_id, distribution in (aggregated_base_line['analytic_distribution'] or {}).items():
                        analytic_distribution_to_aggregate[account_id] += distribution * amount / 100.0
                analytic_distribution = {}
                for account_id, amount in analytic_distribution_to_aggregate.items():
                    analytic_distribution[account_id] = (amount * 100 / total_factor) if total_factor else 100.0
                target_base_line['analytic_distribution'] = analytic_distribution

                new_base_lines.append(target_base_line)
                aggregated_new_base_lines.append(target_base_line)

        # Only the aggregated base lines have to be computed. The base lines filtered out by 'filter_function' are kept as
        # they are: recomputing their taxes would lose the amounts fixed on them (e.g. by the tax lines of an invoice).
        self._add_tax_details(aggregated_new_base_lines, company)

        self._ensure_base_lines_consistency(
            base_lines=grouped_base_lines,
            new_base_lines=aggregated_new_base_lines,
            company=company,
        )
        self._fix_base_lines_tax_details_on_manual_tax_amounts(
            base_lines=aggregated_new_base_lines,
            company=company,
        )

        return new_base_lines

    @api.model
    def _infer_new_price_unit_from_new_base(self, base_line, new_base=None):
        """ Infer the price unit giving 'new_base' as raw untaxed amount for the base line passed as parameter,
        taking its discount and quantity into account.

        :param base_line:   A base line generated by '_prepare_base_line_for_taxes_computation' having its tax details.
        :param new_base:    The expected raw untaxed amount. By default, the current raw untaxed amount of the base line.
        :return:            The new price unit.
        """
        discount = base_line['discount']
        price_unit = base_line['price_unit']
        quantity = base_line['quantity']
        raw_total_excluded_currency = base_line['tax_details']['raw_total_excluded_currency']
        if new_base is None:
            new_base = raw_total_excluded_currency

        discount_factor = 1 - (discount / 100.0)
        if discount_factor:
            new_base /= discount_factor
            if quantity:
                new_base /= quantity
            return new_base
        else:
            if raw_total_excluded_currency:
                price_unit *= abs(new_base / raw_total_excluded_currency)
            return price_unit

    @api.model
    def _split_base_line(self, base_line, company, target_factors, populate_function=None):
        """ Split a base lines into multiple ones. When computing taxes, the results should be
        exactly the same with a single base_line or after the split.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_line:           A base line.
        :param company:             The company owning the base line.
        :param target_factors:      A list of dictionary containing at least 'factor' being the weight
                                    defining how much delta will be allocated to this factor.
        :param populate_function:   An optional method to change the parameter of '_prepare_base_line_for_taxes_computation'
                                    when creating the new base lines from the one passed as parameter. This method takes
                                    the same parameter as '_prepare_base_line_for_taxes_computation'.
        :return:                    A list of base lines.
        """
        total_factor = sum(abs(target_factor['factor']) for target_factor in target_factors)
        new_base_lines = []
        for target_factor in target_factors:
            norm_factor = (abs(target_factor['factor']) / total_factor) if total_factor else 0.0
            kwargs = {
                'price_unit': norm_factor * base_line['price_unit'],
            }
            if populate_function:
                populate_function(base_line, target_factor, kwargs)
            new_base_lines.append(self._prepare_base_line_for_taxes_computation(base_line, **kwargs))
        self._add_tax_details(new_base_lines, company)

        self._ensure_base_lines_consistency(
            base_lines=[base_line],
            new_base_lines=new_base_lines,
            company=company,
        )

        self._fix_base_lines_tax_details_on_manual_tax_amounts(new_base_lines, company)
        return new_base_lines

    @api.model
    def _reduce_base_lines_total_amount(
        self,
        base_lines,
        company,
        amount_type,
        amount,
        computation_key=None,
    ):
        """ Create new base lines representing a part of the base lines passed as parameter.

        The base lines are expected to share the same foreign currency.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param amount_type:         'fixed' or 'percent' indicating the type of the down payment.
        :param amount:              The amount of the down payment in case of 'fixed' amount_type. Otherwise, a percentage [0-100].
        :param computation_key:     The key that will be used to split the base lines to round the tax amounts.
        :return:                    A new list of base lines having total amounts exactly matching the expected 'amount'/'amount_type'.
        """
        if not base_lines:
            return []

        currency = base_lines[0]['currency_id']
        company_currency = company.currency_id

        total_excluded_amounts = self._get_base_lines_total_excluded_amounts(base_lines, company)
        tax_amounts = self._get_base_lines_tax_amounts(base_lines, company)
        total_amount_currency = currency.round(
            sum(amounts['total_excluded_currency'] for amounts in total_excluded_amounts.values())
            + sum(amounts['tax_amount_currency'] for amounts in tax_amounts.values())
        )
        total_amount = company_currency.round(
            sum(amounts['total_excluded'] for amounts in total_excluded_amounts.values())
            + sum(amounts['tax_amount'] for amounts in tax_amounts.values())
        )

        # Turn the 'amount_type' / 'amount' into the factor to apply on the base lines.
        if amount_type == 'fixed':
            factor = (amount / total_amount_currency) if total_amount_currency else 0.0
        else:  # if amount_type == 'percent':
            factor = amount / 100.0

        # Compute exactly the expected amounts for the new lines.
        expected_tax_amounts = {
            grouping_key: {
                'tax_amount_currency': currency.round(amounts['tax_amount_currency'] * factor),
                'tax_amount': company_currency.round(amounts['tax_amount'] * factor),
                'base_amount_currency': currency.round(amounts['base_amount_currency'] * factor),
                'base_amount': company_currency.round(amounts['base_amount'] * factor),
            }
            for grouping_key, amounts in tax_amounts.items()
        }
        expected_total_excluded_amounts = {
            grouping_key: {
                'total_excluded_currency': (
                    currency.round(total_amount_currency * factor)
                    - sum(amounts['tax_amount_currency'] for amounts in expected_tax_amounts.values())
                ),
                'total_excluded': (
                    company_currency.round(total_amount * factor)
                    - sum(amounts['tax_amount'] for amounts in expected_tax_amounts.values())
                ),
            }
            for grouping_key in total_excluded_amounts
        }

        # Create the new base_lines that should reach this total.
        new_base_lines = []
        for base_line in base_lines:
            new_base_lines.append(self._prepare_base_line_for_taxes_computation(
                base_line,
                price_unit=base_line['price_unit'] * factor,
                computation_key=computation_key,
                # '_prepare_base_line_for_taxes_computation' doesn't propagate the special type of a base line. Keep it so
                # the grouping function used when aggregating the new base lines can still rely on it.
                special_type=base_line['special_type'],
            ))
        self._add_tax_details(new_base_lines, company)

        self._ensure_base_lines_total_excluded_consistency(
            base_lines=new_base_lines,
            company=company,
            expected_amounts_map=expected_total_excluded_amounts,
        )
        self._ensure_base_lines_tax_amounts_consistency(
            base_lines=new_base_lines,
            company=company,
            expected_amounts_map=expected_tax_amounts,
        )
        self._fix_base_lines_tax_details_on_manual_tax_amounts(new_base_lines, company)
        return new_base_lines

    @api.model
    def _reduce_base_lines_to_target_amount(
        self,
        base_lines,
        company,
        amount_type,
        amount,
        computation_key=None,
        grouping_function=None,
        aggregate_function=None,
    ):
        """

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param amount_type:         'fixed' or 'percent' indicating the type of the down payment.
        :param amount:              The amount of the down payment in case of 'fixed' amount_type. Otherwise, a percentage [0-100].
        :param computation_key:     The key that will be used to split the base lines to round the tax amounts.
        :param grouping_function:   An optional function taking a base line as parameter and returning a grouping key
                                    being the way the base lines will be aggregated all together.
                                    By default, the base lines will be aggregated by taxes.
        :param aggregate_function:  An optional function taking the 2 base lines as parameter to be aggregated together.
        :return:                    A new list of base lines having total amounts exactly matching the expected 'amount'/'amount_type'.
        """
        new_base_lines = self._reduce_base_lines_total_amount(
            base_lines,
            company,
            amount_type,
            amount,
            computation_key=computation_key,
        )

        return self._reduce_base_lines_with_grouping_function(
            base_lines=new_base_lines,
            company=company,
            grouping_function=grouping_function,
            aggregate_function=aggregate_function,
            computation_key=computation_key,
        )

    @api.model
    def _partition_base_lines_taxes(self, base_lines, partition_function):
        """ Partition the taxes of base lines passed as parameter.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:              The base lines.
        :param partition_function:      A function taking <base_line, tax_data> as parameter and returning
                                        True if the tax has to be kept or not.
        :return:                        A tuple <base_lines_partition_taxes, has_taxes_to_exclude> where
            * base_lines_partition_taxes:   A list of tuple <base_line, taxes_to_keep, taxes_to_exclude>
            * has_taxes_to_exclude:         A boolean indicating if at least one tax to exclude has been found.
        """
        has_taxes_to_exclude = False
        base_lines_partition_taxes = []
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            taxes_data = tax_details['taxes_data']
            taxes_to_keep = self.env['account.tax']
            taxes_to_exclude = self.env['account.tax']
            for tax_data in taxes_data:
                if partition_function(base_line, tax_data):
                    taxes_to_keep += tax_data['tax']
                else:
                    taxes_to_exclude += tax_data['tax']
            if taxes_to_exclude:
                has_taxes_to_exclude = True
            base_lines_partition_taxes.append((base_line, taxes_to_keep, taxes_to_exclude))
        return base_lines_partition_taxes, has_taxes_to_exclude

    @api.model
    def _prepare_discountable_base_lines(self, base_lines, company, exclude_function=None):
        """ Prepare base lines on which we can compute all kind of discount.
        This method remove all part of base lines / taxes that are not eligible for a discount.
        Those taxes are given by the '_can_be_discounted' method giving False if not discountable.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param exclude_function:    An optional function taking a base line and a tax_data as parameter and returning
                                    a boolean indicating if the tax_data has to be exclude from the computation.
        :return:                    The base lines that are discountable.
        """
        def dispatch_exclude_function(base_line, tax_data):
            return not tax_data['tax']._can_be_discounted() or (exclude_function and exclude_function(base_line, tax_data))

        return self._dispatch_taxes_into_new_base_lines(base_lines, company, dispatch_exclude_function)

    # -------------------------------------------------------------------------
    # GLOBAL DISCOUNT
    # -------------------------------------------------------------------------

    @api.model
    def _prepare_global_discount_lines(
        self,
        base_lines,
        company,
        amount_type,
        amount,
        computation_key='global_discount',
        grouping_function=None,
    ):
        """ Prepare negative lines to be added representing a global discount.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param amount_type:         'fixed' or 'percent' indicating the type of the discount.
        :param amount:              The amount to be discounted in case of 'fixed' amount_type. Otherwise, a percentage [0-100].
        :param computation_key:     The key that will be used to split the base lines to round the tax amounts.
        :param grouping_function:   An optional function taking a base line as parameter and returning a grouping key
                                    being the way the base lines will be aggregated all together.
                                    By default, the base lines will be aggregated by taxes.
        :return:                    The negative base lines representing the global discount.
        """
        discountable_base_lines = self._prepare_discountable_base_lines(base_lines, company)
        new_base_lines = self._reduce_base_lines_total_amount(
            base_lines=discountable_base_lines,
            company=company,
            amount_type=amount_type,
            amount=-amount,
            computation_key=computation_key,
        )
        reduced_base_lines = self._reduce_base_lines_with_grouping_function(
            base_lines=new_base_lines,
            company=company,
            grouping_function=grouping_function,
            computation_key=computation_key,
        )
        self._fix_base_lines_price_unit_after_manual_tax_amounts(
            base_lines=reduced_base_lines,
            company=company,
        )
        return reduced_base_lines

    # -------------------------------------------------------------------------
    # DOWN PAYMENT
    # -------------------------------------------------------------------------

    @api.model
    def _prepare_base_lines_for_down_payment(
        self,
        base_lines,
        company,
        exclude_function=None,
    ):
        """ Prepare base lines on which we can compute down payments.
        This method wrap all part of base lines / taxes that are not eligible for a down payment into the base amount.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param exclude_function:    An optional function taking a base line and a tax_data as parameter and returning
                                    a boolean indicating if the tax_data has to be exclude from the computation.
        :return:                    The negative base lines representing the global discount.
        """
        def dispatch_exclude_function(base_line, tax_data):
            return not tax_data['tax']._can_be_discounted() or (exclude_function and exclude_function(base_line, tax_data))

        return self._dispatch_taxes_into_new_base_lines(base_lines, company, dispatch_exclude_function)

    @api.model
    def _prepare_down_payment_lines(
        self,
        base_lines,
        company,
        amount_type,
        amount,
        computation_key='down_payment',
        grouping_function=None,
    ):
        """ Prepare the base lines to be added representing a down payment.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param amount_type:         'fixed' or 'percent' indicating the type of the down payment.
        :param amount:              The amount of the down payment in case of 'fixed' amount_type. Otherwise, a percentage [0-100].
        :param computation_key:     The key that will be used to split the base lines to round the tax amounts.
        :param grouping_function:   An optional function taking a base line as parameter and returning a grouping key
                                    being the way the base lines will be aggregated all together.
                                    By default, the base lines will be aggregated by taxes.
        :return:                    The negative base lines representing the global discount.
        """
        base_lines_for_dp = self._prepare_base_lines_for_down_payment(base_lines, company)
        new_base_lines = self._reduce_base_lines_total_amount(
            base_lines=base_lines_for_dp,
            company=company,
            amount_type=amount_type,
            amount=amount,
            computation_key=computation_key,
        )
        reduced_base_lines = self._reduce_base_lines_with_grouping_function(
            base_lines=new_base_lines,
            company=company,
            grouping_function=grouping_function,
            computation_key=computation_key,
        )
        self._fix_base_lines_price_unit_after_manual_tax_amounts(
            base_lines=reduced_base_lines,
            company=company,
        )
        return reduced_base_lines

    # -------------------------------------------------------------------------
    # DISPATCHING OF LINES
    # -------------------------------------------------------------------------

    @api.model
    def _dispatch_taxes_into_new_base_lines(self, base_lines, company, exclude_function):
        """ Extract taxes from base lines and turn them into sub-base lines.

        [!] Mirror of the same method in account_tax.js.
        PLZ KEEP BOTH METHODS CONSISTENT WITH EACH OTHERS.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company of the base lines.
        :param exclude_function:    A function taking a base line and a tax_data as parameter and returning
                                    a boolean indicating if the tax_data has to be exclude or not.
        :return:                    The new base lines with some extra data that have been removed.
                                    The newly created base lines will be under the 'removed_taxes_data_base_lines' key.
        """
        def partition_function(base_line, tax_data):
            return not exclude_function(base_line, tax_data)

        base_lines_partition_taxes = self._partition_base_lines_taxes(base_lines, partition_function)[0]

        new_base_lines_list = [[] for _base_line in base_lines]
        to_process = [
            (index, base_line, taxes_to_exclude)
            for index, (base_line, taxes_to_keep, taxes_to_exclude) in enumerate(base_lines_partition_taxes)
        ]
        while to_process:
            index, base_line, taxes_to_exclude = to_process[0]
            to_process = to_process[1:]

            tax_details = base_line['tax_details']
            taxes_data = tax_details['taxes_data']

            # Get the index of the next 'tax_data' to exclude.
            next_split_index = None
            for i, tax_data in enumerate(taxes_data):
                if tax_data['tax'] in taxes_to_exclude:
                    next_split_index = i
                    break

            if next_split_index is None:
                new_base_lines_list[index].append(dict(base_line))
                continue

            common_taxes_data = taxes_data[:next_split_index]
            tax_data_to_remove = taxes_data[next_split_index]
            remaining_taxes_data = taxes_data[next_split_index + 1:]

            common_taxes = self.env['account.tax']
            for tax_data in common_taxes_data:
                common_taxes += tax_data['tax']
            remaining_taxes = self.env['account.tax']
            for tax_data in remaining_taxes_data:
                remaining_taxes += tax_data['tax']

            total_excluded_first_base_line = self._prepare_base_line_for_taxes_computation(
                base_line,
                price_unit=self._infer_new_price_unit_from_new_base(base_line),
                tax_ids=common_taxes + remaining_taxes,
                special_mode='total_excluded',
            )
            second_base_line_taxes = remaining_taxes.filtered(lambda tax: (
                tax._can_be_discounted()
                and tax in tax_data_to_remove['taxes']
            ))
            total_excluded_second_base_line = self._prepare_base_line_for_taxes_computation(
                base_line,
                price_unit=self._infer_new_price_unit_from_new_base(
                    base_line=base_line,
                    new_base=tax_data_to_remove['raw_tax_amount_currency'],
                ),
                tax_ids=second_base_line_taxes,
                special_mode='total_excluded',
            )
            new_base_lines = [total_excluded_first_base_line, total_excluded_second_base_line]
            self._add_tax_details(new_base_lines, company)

            first_base_line = self._prepare_base_line_for_taxes_computation(
                total_excluded_first_base_line,
                price_unit=self._infer_new_price_unit_from_new_base(
                    base_line=total_excluded_first_base_line,
                    new_base=(
                        total_excluded_first_base_line['tax_details']['raw_total_excluded_currency']
                        + sum(
                            tax_data['tax_amount_currency']
                            for tax_data in total_excluded_first_base_line['tax_details']['taxes_data']
                            if tax_data['original_price_include']
                        )
                    ),
                ),
                special_mode=base_line['special_mode'],
            )
            second_base_line = self._prepare_base_line_for_taxes_computation(
                total_excluded_second_base_line,
                price_unit=self._infer_new_price_unit_from_new_base(
                    base_line=total_excluded_second_base_line,
                    new_base=(
                        total_excluded_second_base_line['tax_details']['raw_total_excluded_currency']
                        + sum(
                            tax_data['tax_amount_currency']
                            for tax_data in total_excluded_second_base_line['tax_details']['taxes_data']
                            if tax_data['original_price_include']
                        )
                    ),
                ),
                special_mode=base_line['special_mode'],
                _removed_tax_data=tax_data_to_remove,
            )

            new_base_lines = [first_base_line, second_base_line]
            self._add_tax_details(new_base_lines, company)

            # Ensure consistency between amounts.
            expected_total_excluded_amounts_map = self._get_base_lines_total_excluded_amounts([base_line], company)
            values = expected_total_excluded_amounts_map[frozendict(self._get_base_lines_total_excluded_amounts_grouping_key(base_line))]
            values['total_excluded_currency'] += tax_data_to_remove['tax_amount_currency']
            values['total_excluded'] += tax_data_to_remove['tax_amount']
            self._ensure_base_lines_total_excluded_consistency(
                base_lines=new_base_lines,
                company=company,
                expected_amounts_map=expected_total_excluded_amounts_map,
            )

            expected_tax_amounts_map = self._get_base_lines_tax_amounts([base_line], company)
            self._ensure_base_lines_tax_amounts_consistency(
                base_lines=new_base_lines,
                company=company,
                expected_amounts_map=expected_tax_amounts_map,
            )
            self._fix_base_lines_tax_details_on_manual_tax_amounts(
                base_lines=new_base_lines,
                company=company,
            )

            to_process = [
                (index, first_base_line, taxes_to_exclude),
                (index, second_base_line, taxes_to_exclude),
            ] + to_process

        final_base_lines = []
        for new_base_lines in new_base_lines_list:
            new_base_lines[0]['removed_taxes_data_base_lines'] = new_base_lines[1:]
            final_base_lines.append(new_base_lines[0])

        return final_base_lines

    @api.model
    def _turn_removed_taxes_into_new_base_lines(self, base_lines, company, grouping_function=None, aggregate_function=None):
        """ Merge the sub 'removed_taxes_data_base_lines' generated by '_dispatch_taxes_into_new_base_lines'
        into the parent line.

        [!] Only added python-side.

        :param base_lines:          A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:             The company owning the base lines.
        :param grouping_function:   An optional function taking a base line as parameter and returning a grouping key
                                    being the way the base lines will be aggregated all together.
                                    By default, the base lines will be aggregated by taxes.
        :param aggregate_function:  An optional function taking the 2 base lines as parameter to be aggregated together.
        """
        extra_base_lines = []
        for base_line in base_lines:
            extra_base_lines += base_line['removed_taxes_data_base_lines']
        return self._reduce_base_lines_with_grouping_function(
            base_lines=extra_base_lines,
            company=company,
            grouping_function=grouping_function,
            aggregate_function=aggregate_function,
        )

    @api.model
    def _dispatch_global_discount_lines(self, base_lines, company):
        """ Dispatch the global discount lines present inside the base_lines passed as parameter across the others under the
        'discount_base_lines' key.

        [!] Only added python-side.

        :param base_lines:  A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:     The company owning the base lines.
        :return:            New base lines without any global discount but sub-lines added under the 'discount_base_lines' key.
        """
        # Dispatch lines.
        # First, we need to distinguish the mapping between the global discount lines and the others.
        # For now, we only dispatch base on taxes.
        new_base_lines = []
        discount_data_per_taxes = {}
        dispatched_neg_base_lines = []
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            taxes_data = tax_details['taxes_data']

            # Get all the taxes flattened.
            taxes = self.env['account.tax']
            for gb_tax_data in taxes_data:
                taxes += gb_tax_data['tax']
            taxes = taxes.filtered(lambda tax: tax._can_be_discounted())

            discount_data = discount_data_per_taxes.setdefault(taxes, {
                'base_lines': [],
                'discount_base_lines': [],
            })

            new_base_line = {
                **base_line,
                'discount_base_lines': [],
            }

            if base_line['special_type'] == 'global_discount':
                discount_data['discount_base_lines'].append(new_base_line)
            elif not base_line['special_type']:
                # By default, we don't modify a special line.
                discount_data['base_lines'].append(new_base_line)
            new_base_lines.append(new_base_line)

        # Split the discount base line across the others.
        for discount_data in discount_data_per_taxes.values():
            discount_data['target_factors'] = [
                {
                    'base_line': base_line,
                    'factor': base_line['tax_details']['raw_total_excluded_currency'],
                }
                for base_line in discount_data['base_lines']
            ]
            if discount_data['target_factors']:
                dispatched_neg_base_lines += discount_data['discount_base_lines']
            else:
                continue

            for discount_base_line in discount_data['discount_base_lines']:
                splitted_base_lines = self._split_base_line(
                    base_line=discount_base_line,
                    company=company,
                    target_factors=discount_data['target_factors'],
                )
                for base_line, new_base_line in zip(discount_data['base_lines'], splitted_base_lines):
                    base_line['discount_base_lines'].append(new_base_line)
        return [x for x in new_base_lines if x not in dispatched_neg_base_lines]

    @api.model
    def _squash_global_discount_lines(self, base_lines, company):
        """ Merge the sub global discount base lines generated by '_dispatch_global_discount_lines'
        into the parent line.

        [!] Only added python-side.

        :param base_lines:  A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:     The company owning the base lines.
        """
        new_base_lines = []
        base_lines_with_discount_lines = []
        for base_line in base_lines:
            discount_base_lines = base_line['discount_base_lines']

            base_lines_with_discount_lines.append(base_line)
            base_lines_with_discount_lines += discount_base_lines

            if discount_base_lines:
                raw_gross_total_excluded_currency_before = self._get_gross_total_without_tax(base_line, company)
                raw_discount_amount_currency = self._get_discount_amount_without_tax(base_line, company, raw_gross_total_excluded_currency_before)
                if raw_gross_total_excluded_currency_before:
                    for discount_base_line in discount_base_lines:
                        raw_discount_amount_currency -= self._get_gross_total_without_tax(
                            discount_base_line,
                            company,
                        )

                    # We are squashing a line into an existing one. Let's keep most of the original values.
                    new_base_line = {
                        **base_line,
                        'discount': raw_discount_amount_currency * 100 / raw_gross_total_excluded_currency_before,
                        'manual_total_excluded_currency': None,
                        'manual_total_excluded': None,
                        'manual_tax_amounts': None,
                    }
                    new_base_lines.append(new_base_line)
                    continue

            new_base_lines.append(base_line)

        self._add_tax_details(new_base_lines, company)
        self._ensure_base_lines_consistency(
            base_lines=base_lines_with_discount_lines,
            new_base_lines=new_base_lines,
            company=company,
        )
        self._fix_base_lines_tax_details_on_manual_tax_amounts(
            base_lines=new_base_lines,
            company=company,
        )
        return new_base_lines

    @api.model
    def _dispatch_return_of_merchandise_lines(self, base_lines, company):
        """ Dispatch the return of merchandise lines present inside the base_lines passed as parameter across the others under the
        'return_of_merchandise_base_lines' key.
        What we call a return of merchandise is when the negative line matches exactly the parent line but has a negative quantity.
        So if you have 2 base lines, one with a quantity of 3 and the other with a quantity of -1, this method tries to reduce the
        quantity instead of considering the negative lines as a discount.

        [!] Only added python-side.

        :param base_lines:  A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:     The company owning the base lines.
        :return:            New base lines without any return of merchandise but sub-lines added under the 'return_of_merchandise_base_lines' key.
        """
        new_base_lines = []
        mapping = defaultdict(lambda: {
            '+': [],
            '-': [],
        })
        dispatched_neg_base_lines = []
        for base_line in base_lines:
            new_base_line = {
                **base_line,
                'return_of_merchandise_base_lines': [],
            }
            new_base_lines.append(new_base_line)

            if not base_line['product_id'] or not base_line['quantity']:
                continue

            key = frozendict({
                'tax_ids': base_line['tax_ids'].ids,
                'product': base_line['product_id'].id,
                'price_unit': base_line['price_unit'],
                'discount': base_line['discount'],
            })

            is_negative = base_line['tax_details']['raw_total_excluded_currency'] < 0.0
            mapping[key]['-' if is_negative else '+'].append(new_base_line)

        for signed_base_lines in mapping.values():
            plus_base_lines = sorted(signed_base_lines['+'], key=lambda base_line: -base_line['quantity'])
            iter_plus_base_lines = iter(plus_base_lines)
            neg_base_lines = sorted(signed_base_lines['-'], key=lambda base_line: base_line['quantity'])
            iter_neg_base_lines = iter(neg_base_lines)
            plus_base_line = None
            plus_base_line_quantity = None
            neg_base_line = None
            neg_base_line_quantity = None
            target_factors_per_neg_base_line = []
            target_factors = None
            while True:

                if not neg_base_line or not neg_base_line_quantity:
                    neg_base_line = next(iter_neg_base_lines, None)
                    if neg_base_line:
                        neg_base_line_quantity = abs(neg_base_line['quantity'])
                        target_factors = []
                        target_factors_per_neg_base_line.append(target_factors)
                    else:
                        break

                if not plus_base_line or not plus_base_line_quantity:
                    plus_base_line = next(iter_plus_base_lines, None)
                    if plus_base_line:
                        if plus_base_line['special_type']:
                            # By default, we don't modify a special line.
                            continue
                        plus_base_line_quantity = abs(plus_base_line['quantity'])
                    else:
                        break

                quantity_to_dispatch = min(neg_base_line_quantity, plus_base_line_quantity)
                target_factors.append({
                    'factor': quantity_to_dispatch / abs(neg_base_line['quantity']),
                    'quantity_to_dispatch': quantity_to_dispatch,
                    'plus_base_line': plus_base_line,
                    'quantity': -quantity_to_dispatch,
                })
                plus_base_line_quantity -= quantity_to_dispatch
                neg_base_line_quantity -= quantity_to_dispatch

            def populate_function(base_line, target_factor, kwargs):
                kwargs['price_unit'] = base_line['price_unit']
                kwargs['quantity'] = -target_factor['quantity_to_dispatch']

            for target_factors, neg_base_line in zip(target_factors_per_neg_base_line, neg_base_lines):
                if not target_factors:
                    continue

                dispatched_neg_base_lines.append(neg_base_line)
                splitted_base_lines = self._split_base_line(
                    base_line=neg_base_line,
                    company=company,
                    target_factors=target_factors,
                    populate_function=populate_function,
                )
                for target_factor, new_base_line in zip(target_factors, splitted_base_lines):
                    target_factor['plus_base_line']['return_of_merchandise_base_lines'].append(new_base_line)

        return [x for x in new_base_lines if x not in dispatched_neg_base_lines]

    @api.model
    def _squash_return_of_merchandise_lines(self, base_lines, company):
        """ Merge the sub return of merchandise base lines generated by '_dispatch_return_of_merchandise_lines'
        into the parent line.

        [!] Only added python-side.

        :param base_lines:  A list of base lines generated using the '_prepare_base_line_for_taxes_computation' method.
        :param company:     The company owning the base lines.
        """
        new_base_lines = []
        base_lines_with_return_lines = []
        for base_line in base_lines:
            return_of_merchandise_base_lines = base_line['return_of_merchandise_base_lines']

            base_lines_with_return_lines.append(base_line)
            base_lines_with_return_lines += return_of_merchandise_base_lines

            # We are squashing a line into an existing one. Let's keep most of the original values.
            new_base_line = {
                **base_line,
                'quantity': base_line['quantity'] + sum(
                    sub_base_line['quantity']
                    for sub_base_line in return_of_merchandise_base_lines
                ),
                'manual_total_excluded_currency': None,
                'manual_total_excluded': None,
                'manual_tax_amounts': None,
            }
            new_base_lines.append(new_base_line)

        self._add_tax_details(new_base_lines, company)
        self._ensure_base_lines_consistency(
            base_lines=base_lines_with_return_lines,
            new_base_lines=new_base_lines,
            company=company,
        )
        self._fix_base_lines_tax_details_on_manual_tax_amounts(
            base_lines=new_base_lines,
            company=company,
        )
        return new_base_lines

    # -------------------------------------------------------------------------
    # EDI HELPERS
    # -------------------------------------------------------------------------

    @api.model
    def _round_raw_total_excluded(
        self,
        base_lines,
        company,
        precision_digits=6,
        apply_strict_tolerance=False,
        in_foreign_currency=True,
    ):
        """ Round 'raw_total_excluded[_currency]' according 'precision_digits'.

        :param base_lines:              A list of python dictionaries created using the '_prepare_base_line_for_taxes_computation' method.
        :param company:                 The company owning the base lines.
        :param precision_digits:        The precision to be used to round.
        :param apply_strict_tolerance:  A flag ensuring a strict equality between rounded and raw amounts such as
                                            ROUND(SUM(raw_total_excluded FOREACH base_line), precision_digits)
                                            and SUM(total_excluded FOREACH base_line)
                                        If specified, the difference will be spread into the raw amounts to satisfy the equality.
        :param in_foreign_currency:     True if to be applied on amounts expressed in foreign currency,
                                        False for amounts expressed in company currency.
        """
        if not base_lines:
            return

        suffix_currency = base_lines[0]['currency_id'] if in_foreign_currency else company.currency_id
        suffix = '_currency' if in_foreign_currency else ''
        raw_field = f'raw_total_excluded{suffix}'

        for base_line in base_lines:
            tax_details = base_line['tax_details']
            tax_details[raw_field] = float_round(tax_details[raw_field], precision_digits=precision_digits)

        # Tolerance.
        if not apply_strict_tolerance:
            return

        def grouping_function(base_line, tax_data):
            return True

        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(base_lines, grouping_function)
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        expected_total_excluded = sum(
            values[f'total_excluded{suffix}']
            for values in values_per_grouping_key.values()
        )
        current_raw_total_excluded = sum(
            base_line['tax_details'][raw_field]
            for base_line in base_lines
        )

        delta_raw_amount = self._get_delta_amount_to_reach_target(
            target_amount=expected_total_excluded,
            target_currency=suffix_currency,
            raw_current_amount=current_raw_total_excluded,
            raw_current_amount_precision_digits=precision_digits,
        )
        tax_details_list = [base_line['tax_details'] for base_line in base_lines]
        parts = self._distribute_delta(
            delta_raw_amount,
            [tax_details[raw_field] for tax_details in tax_details_list],
            rounding=10 ** -precision_digits,
        )
        for tax_details, part in zip(tax_details_list, parts):
            tax_details[raw_field] += part

    @api.model
    def _get_gross_total_without_tax(self, base_line, company, in_foreign_currency=True, precision_digits=None):
        """ Infer the gross total without tax from the base line.

        :param base_line:                   A base line (see '_prepare_base_line_for_taxes_computation').
        :param company:                     The company owning the base line.
        :param in_foreign_currency:         True if to be applied on amounts expressed in foreign currency,
                                            False for amounts expressed in company currency.
        :param precision_digits:            The precision to be used to round.
        :return:                            The gross total without tax.
        """
        suffix = '_currency' if in_foreign_currency else ''

        tax_details = base_line['tax_details']
        raw_total_excluded = tax_details[f'raw_total_excluded{suffix}']

        discount_factor = 1 - (base_line['discount'] / 100.0)
        if discount_factor:
            raw_gross_total_excluded = raw_total_excluded / discount_factor
        elif in_foreign_currency:
            raw_gross_total_excluded = base_line['price_unit'] * base_line['quantity']
        elif base_line['rate']:
            raw_gross_total_excluded = base_line['price_unit'] * base_line['quantity'] / base_line['rate']
        else:
            raw_gross_total_excluded = 0.0
        if precision_digits is not None:
            raw_gross_total_excluded = float_round(raw_gross_total_excluded, precision_digits=precision_digits)
        return raw_gross_total_excluded

    @api.model
    def _get_price_unit_without_tax(self, base_line, company, raw_gross_total_excluded, in_foreign_currency=True, precision_digits=None):
        """ Infer the gross price unit without tax from the base line.

        :param base_line:                   A base line (see '_prepare_base_line_for_taxes_computation').
        :param company:                     The company owning the base line.
        :param raw_gross_total_excluded:    The gross total without tax.
        :param in_foreign_currency:         True if to be applied on amounts expressed in foreign currency,
                                            False for amounts expressed in company currency.
        :param precision_digits:            The precision to be used to round.
        :return:                            The gross price unit without tax.
        """
        if (
            (precision_digits and float_is_zero(raw_gross_total_excluded, precision_digits=precision_digits))
            or not raw_gross_total_excluded
        ):
            if in_foreign_currency:
                raw_gross_price_unit = base_line['price_unit']
            elif base_line['rate']:
                raw_gross_price_unit = base_line['price_unit'] / base_line['rate']
            else:
                raw_gross_price_unit = 0.0
        elif not base_line['quantity']:
            raw_gross_price_unit = raw_gross_total_excluded
        else:
            raw_gross_price_unit = raw_gross_total_excluded / base_line['quantity']

        if precision_digits is not None:
            raw_gross_price_unit = float_round(raw_gross_price_unit, precision_digits=precision_digits)
        return raw_gross_price_unit

    @api.model
    def _get_discount_amount_without_tax(self, base_line, company, raw_gross_total_excluded, in_foreign_currency=True, precision_digits=None):
        """ Infer the discount amount without tax from the base line.

        :param base_line:                   A base line (see '_prepare_base_line_for_taxes_computation').
        :param company:                     The company owning the base line.
        :param raw_gross_total_excluded:    The gross total without tax.
        :param in_foreign_currency:         True if to be applied on amounts expressed in foreign currency,
                                            False for amounts expressed in company currency.
        :param precision_digits:            The precision to be used to round.
        :return:                            The discount amount without tax.
        """
        suffix = '_currency' if in_foreign_currency else ''
        raw_discount_amount = raw_gross_total_excluded - base_line['tax_details'][f'raw_total_excluded{suffix}']

        if precision_digits is not None:
            raw_discount_amount = float_round(raw_discount_amount, precision_digits=precision_digits)
        return raw_discount_amount

    @api.model
    def _add_and_round_raw_gross_total_excluded_and_discount(
        self,
        base_lines,
        company,
        precision_digits=6,
        apply_strict_tolerance=False,
        in_foreign_currency=True,
    ):
        """ Compute and add 'raw_gross_total_excluded[_currency]' / 'raw_gross_price_unit[_currency]' / 'raw_discount_amount[_currency]'
        to the tax details according 'precision_digits' / 'in_foreign_currency'.

        :param base_lines:                  A list of python dictionaries created using the '_prepare_base_line_for_taxes_computation' method.
        :param company:                     The company owning the base lines.
        :param precision_digits:            The precision to be used to round.
        :param apply_strict_tolerance:      A flag ensuring a strict equality between rounded and raw amounts such as
                                                ROUND(SUM(raw_total_excluded + raw_discount_amount FOREACH base_line), precision_digits)
                                                and SUM(total_excluded FOREACH base_line) + ROUND(SUM(raw_discount_amount FOREACH base_line))
                                            If specified, the difference will be spread into the 'raw_gross_total_excluded' to satisfy the
                                            equality.
        :param in_foreign_currency:         True if to be applied on amounts expressed in foreign currency,
                                            False for amounts expressed in company currency.
        """
        if not base_lines:
            return

        suffix_currency = base_lines[0]['currency_id'] if in_foreign_currency else company.currency_id
        suffix = '_currency' if in_foreign_currency else ''
        raw_field = f'raw_total_excluded{suffix}'

        for base_line in base_lines:
            tax_details = base_line['tax_details']
            raw_total_excluded = tax_details[raw_field]

            global_discount_sum = 0.0
            discount_factor = 1 - (base_line['discount'] / 100.0)
            if discount_factor:
                raw_gross_total_excluded = (raw_total_excluded - global_discount_sum) / discount_factor
            elif suffix == '_currency':
                raw_gross_total_excluded = base_line['price_unit'] * base_line['quantity']
            elif base_line['rate']:
                raw_gross_total_excluded = base_line['price_unit'] * base_line['quantity'] / base_line['rate']
            else:
                raw_gross_total_excluded = 0.0
            tax_details[f'raw_gross_total_excluded{suffix}'] = float_round(raw_gross_total_excluded, precision_digits=precision_digits)

            # Same as before but per unit.
            raw_gross_price_unit = self._get_price_unit_without_tax(
                base_line=base_line,
                company=company,
                raw_gross_total_excluded=raw_gross_total_excluded,
                in_foreign_currency=in_foreign_currency,
                precision_digits=precision_digits,
            )
            tax_details[f'raw_gross_price_unit{suffix}'] = raw_gross_price_unit

            # Compute the amount of the discount due to the 'discount' value set on 'base_line'.
            raw_discount_amount = self._get_discount_amount_without_tax(
                base_line=base_line,
                company=company,
                raw_gross_total_excluded=raw_gross_total_excluded,
                in_foreign_currency=in_foreign_currency,
                precision_digits=precision_digits,
            )
            tax_details[f'raw_discount_amount{suffix}'] = raw_discount_amount

        # Tolerance.
        if not apply_strict_tolerance:
            return

        def grouping_function(base_line, tax_data):
            return True

        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(base_lines, grouping_function)
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        expected_total_excluded = sum(
            values[f'total_excluded{suffix}']
            for values in values_per_grouping_key.values()
        )
        raw_total_discount_amount = sum(
            base_line['tax_details'][f'raw_discount_amount{suffix}']
            for values in values_per_grouping_key.values()
            for base_line, _taxes_data in values['base_line_x_taxes_data']
        )
        raw_total_gross_amount = sum(
            base_line['tax_details'][f'raw_gross_total_excluded{suffix}']
            for values in values_per_grouping_key.values()
            for base_line, _taxes_data in values['base_line_x_taxes_data']
        )
        total_discount_amount = suffix_currency.round(raw_total_discount_amount)
        expected_total_gross_amount = expected_total_excluded + total_discount_amount

        delta_raw_amount = self._get_delta_amount_to_reach_target(
            target_amount=expected_total_gross_amount,
            target_currency=suffix_currency,
            raw_current_amount=raw_total_gross_amount,
            raw_current_amount_precision_digits=precision_digits,
        )
        tax_details_list = [
            base_line['tax_details']
            for values in values_per_grouping_key.values()
            for base_line, _taxes_data in values['base_line_x_taxes_data']
        ]
        parts = self._distribute_delta(
            delta_raw_amount,
            [tax_details[f'raw_total_excluded{suffix}'] for tax_details in tax_details_list],
            rounding=10 ** -precision_digits,
        )
        for tax_details, part in zip(tax_details_list, parts):
            tax_details[f'raw_gross_total_excluded{suffix}'] += part

    @api.model
    def _round_raw_gross_total_excluded_and_discount(
        self,
        base_lines,
        company,
        in_foreign_currency=True,
    ):
        """ Round the 'raw_gross_total_excluded[_currency]' and 'raw_discount_amount[_currency]' computed by
        '_add_and_round_raw_gross_total_excluded_and_discount' into 'gross_total_excluded[_currency]' and 'discount_amount[_currency]'.
        The rounding differences are spread across the base lines so that the gross total minus the discount gives exactly
        the untaxed amount.

        :param base_lines:          A list of base lines generated by '_prepare_base_line_for_taxes_computation' having their tax details.
        :param company:             The company owning the base lines.
        :param in_foreign_currency: True if to be applied on amounts expressed in foreign currency,
                                    False for amounts expressed in company currency.
        """
        if not base_lines:
            return

        suffix_currency = base_lines[0]['currency_id'] if in_foreign_currency else company.currency_id
        suffix = '_currency' if in_foreign_currency else ''

        # Raw rounding.
        current_gross_total_excluded = 0.0
        current_discount_amount = 0.0
        current_raw_discount_amount = 0.0
        for base_line in base_lines:
            tax_details = base_line['tax_details']
            gross_total_excluded = tax_details[f'gross_total_excluded{suffix}'] = float_round(
                value=tax_details[f'raw_gross_total_excluded{suffix}'],
                precision_rounding=suffix_currency.rounding,
            )
            current_gross_total_excluded += gross_total_excluded

            raw_discount_amount = tax_details[f'raw_discount_amount{suffix}']
            discount_amount = tax_details[f'discount_amount{suffix}'] = float_round(
                value=raw_discount_amount,
                precision_rounding=suffix_currency.rounding,
            )
            current_discount_amount += discount_amount
            current_raw_discount_amount += raw_discount_amount

        # Collect the 'total_excluded'.
        def grouping_function(base_line, tax_data):
            return True

        base_lines_aggregated_values = self._aggregate_base_lines_tax_details(base_lines, grouping_function)
        values_per_grouping_key = self._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)
        expected_total_excluded = sum(
            values[f'total_excluded{suffix}']
            for values in values_per_grouping_key.values()
        )

        # Fix rounding issues for 'gross_total_excluded'.
        # Note: 'expected_gross_total_excluded' contains also the 'delta_total_excluded' to put all the difference due to the
        # global taxes rounding on it instead of putting it on 'discount_amount' since the discount won't always be there.
        expected_gross_total_excluded = expected_total_excluded + float_round(
            value=current_raw_discount_amount,
            precision_rounding=suffix_currency.rounding,
        )

        # By default, we avoid to have more than one cent as a difference per line.
        tax_details_list = [base_line['tax_details'] for base_line in base_lines]
        weights = [1.0] * len(tax_details_list)
        parts = self._distribute_delta(
            expected_gross_total_excluded - current_gross_total_excluded,
            weights,
            rounding=suffix_currency.rounding,
        )
        for tax_details, part in zip(tax_details_list, parts):
            tax_details[f'gross_total_excluded{suffix}'] += part

        # Fix rounding issues for 'discount_amount'.
        expected_discount_amount = expected_gross_total_excluded - expected_total_excluded
        parts = self._distribute_delta(
            expected_discount_amount - current_discount_amount,
            weights,
            rounding=suffix_currency.rounding,
        )
        for tax_details, part in zip(tax_details_list, parts):
            tax_details[f'discount_amount{suffix}'] += part

    # =========================================================================
    # END HELPERS IN BOTH PYTHON/JAVASCRIPT (account_tax.js)
    # =========================================================================

    def flatten_taxes_hierarchy(self):
        return self._flatten_taxes_and_sort_them()[0]

    def get_tax_tags(self, is_refund, repartition_type):
        document_type = 'refund' if is_refund else 'invoice'
        return self.repartition_line_ids\
            .filtered(lambda x: x.repartition_type == repartition_type and x.document_type == document_type)\
            .mapped('tag_ids')

    def compute_all(self, price_unit, currency=None, quantity=1.0, product=None, partner=None, is_refund=False, handle_price_include=True, include_caba_tags=False, rounding_method=None, document_tax_mode=None):
        """Compute all information required to apply taxes (in self + their children in case of a tax group).
        We consider the sequence of the parent for group of taxes.
        Eg. considering letters as taxes and alphabetic order as sequence::

            [G, B([A, D, F]), E, C] will be computed as [A, D, F, C, E, G]

        :param price_unit: The unit price of the line to compute taxes on.
        :param currency: The optional currency in which the price_unit is expressed.
        :param quantity: The optional quantity of the product to compute taxes on.
        :param product: The optional product to compute taxes on.
            Used to get the tags to apply on the lines.

        :param partner: The optional partner compute taxes on.
            Used to retrieve the lang to build strings and for potential extensions.

        :param is_refund: The optional boolean indicating if this is a refund.
        :param handle_price_include: Used when we need to ignore all tax included in price. If False, it means the
            amount passed to this method will be considered as the base of all computations.

        :param include_caba_tags: The optional boolean indicating if CABA tags need to be taken into account.
        :returns:
            ::

                {
                    'total_excluded': 0.0,    # Total without taxes
                    'total_included': 0.0,    # Total with taxes
                    'total_void'    : 0.0,    # Total with those taxes, that don't have an account set
                    'base_tags: : list<int>,  # Tags to apply on the base line
                    'taxes': [{               # One dict for each tax in self and their children
                        'id': int,
                        'name': str,
                        'amount': float,
                        'base': float,
                        'sequence': int,
                        'account_id': int,
                        'refund_account_id': int,
                        'analytic': bool,
                        'price_include': bool,
                        'tax_exigibility': str,
                        'tax_repartition_line_id': int,
                        'group': recordset,
                        'tag_ids': list<int>,
                        'tax_ids': list<int>,
                    }],
                }
        """
        if not self:
            company = self.env.company
        else:
            company = self[0].company_id._accessible_branches()[:1] or self[0].company_id

        # Compute tax details for a single line.
        currency = currency or company.currency_id
        if 'force_price_include' in self.env.context:
            special_mode = 'total_included' if self.env.context['force_price_include'] else 'total_excluded'
        elif not handle_price_include:
            special_mode = 'total_excluded'
        else:
            special_mode = False
        base_line = self._prepare_base_line_for_taxes_computation(
            None,
            partner_id=partner,
            currency_id=currency,
            product_id=product,
            tax_ids=self,
            price_unit=price_unit,
            quantity=quantity,
            is_refund=is_refund,
            special_mode=special_mode,
            document_tax_mode=document_tax_mode,
        )

        rounding_method = rounding_method or company.tax_calculation_rounding_method
        self._add_tax_details([base_line], company, rounding_method=rounding_method)
        self.with_context(
            compute_all_use_raw_base_lines=True,
        )._add_accounting_data_to_base_line_tax_details(base_line, company, include_caba_tags=include_caba_tags)

        tax_details = base_line['tax_details']
        total_void = total_excluded = tax_details['raw_total_excluded_currency']
        total_included = tax_details['raw_total_included_currency']

        # Convert to the 'old' compute_all api.
        taxes = []
        for tax_data in tax_details['taxes_data']:
            tax = tax_data['tax']
            for tax_rep_data in tax_data['tax_reps_data']:
                rep_line = tax_rep_data['tax_rep']
                taxes.append({
                    'id': tax.id,
                    'name': partner and tax.with_context(lang=partner.lang).name or tax.name,
                    'amount': tax_rep_data['tax_amount_currency'],
                    'base': tax_data['raw_base_amount_currency'],
                    'sequence': tax.sequence,
                    'account_id': tax_rep_data['account'].id,
                    'analytic': tax.analytic,
                    'use_in_tax_closing': rep_line.use_in_tax_closing,
                    'is_reverse_charge': tax_data['is_reverse_charge'],
                    'price_include': tax._is_price_included(base_line['document_tax_mode']),
                    'tax_exigibility': tax.tax_exigibility,
                    'tax_repartition_line_id': rep_line.id,
                    'group': tax_data['group'],
                    'tag_ids': tax_rep_data['tax_tags'].ids,
                    'tax_ids': tax_rep_data['taxes'].ids,
                })
                if not rep_line.account_id:
                    total_void += tax_rep_data['tax_amount_currency']

        if self.env.context.get('round_base', True):
            total_excluded = currency.round(total_excluded)
            total_included = currency.round(total_included)

        return {
            'base_tags': base_line['tax_tag_ids'].ids,
            'taxes': taxes,
            'total_excluded': total_excluded,
            'total_included': total_included,
            'total_void': total_void,
        }

    def _filter_taxes_by_company(self, company=None):
        """ Filter taxes by the given company
            It goes through the company hierarchy until a tax is found
        """
        if not self:
            return self

        company = company or self.env.company
        taxes = self.env['account.tax']
        while not taxes and company:
            taxes = self.filtered(lambda t: t.company_id == company)
            company = company.sudo().parent_id
        return taxes

    @api.model
    def _fix_tax_included_price(self, price, prod_taxes, line_taxes, document_tax_mode=None):
        """Subtract tax amount from price when corresponding "price included" taxes do not apply"""
        # FIXME get currency in param?
        prod_taxes = prod_taxes._origin
        line_taxes = line_taxes._origin
        incl_tax = prod_taxes.filtered(lambda tax: tax not in line_taxes and tax._is_price_included(document_tax_mode))
        if incl_tax:
            return incl_tax.compute_all(price)['total_excluded']
        return price

    @api.model
    def _fix_tax_included_price_company(self, price, prod_taxes, line_taxes, company_id, document_tax_mode=None):
        if company_id:
            #To keep the same behavior as in _compute_tax_id
            prod_taxes = prod_taxes._filter_taxes_by_company(company_id)
            line_taxes = line_taxes._filter_taxes_by_company(company_id)
        return self._fix_tax_included_price(price, prod_taxes, line_taxes, document_tax_mode)

    def _get_description_plaintext(self):
        self.ensure_one()
        if is_html_empty(self.description):
            return ''
        return html2plaintext(self.description)

    @api.ondelete(at_uninstall=False)
    def unlink_except_tax_used(self):
        if any(self.mapped('is_used')):
            raise ValidationError(self.env._("You cannot delete taxes that are currently in use. Consider archiving them instead."))

    @api.model
    def _import_retrieve_tax_from_account_default_tax(self, tax_values):
        account = tax_values.get('account')
        if not account or not account.tax_ids:
            return

        return {
            'criteria': [{
                'domain': [('id', 'in', account.tax_ids.ids)],
            }],
        }

    @api.model
    def _import_retrieve_tax_from_predicted_tax(self, tax_values):
        predicted_tax_ids = tax_values.get('predicted_tax_ids')
        if not predicted_tax_ids:
            return

        return {
            'criteria': [{
                'domain': [('id', 'in', predicted_tax_ids.ids)],
            }],
        }

    @api.model
    def _import_retrieve_tax_from_price_include_exclude(self, tax_values):
        price_include = tax_values.get('price_include')
        fiscal_position = tax_values.get('fiscal_position')

        fpos_domain = []
        if fiscal_position:
            fpos_domain = Domain('fiscal_position_ids', '=', fiscal_position.id)
            if fiscal_position.is_domestic:
                fpos_domain |= Domain('fiscal_position_ids', '=', False)

        criteria = []
        if not price_include:
            if fiscal_position:
                criteria.append({'domain': [('price_include', '=', False)] + fpos_domain})
            criteria.append({'domain': [('price_include', '=', False)]})
        if price_include is None or price_include:
            if fiscal_position:
                criteria.append({'domain': [('price_include', '=', True)] + fpos_domain})
            criteria.append({'domain': [('price_include', '=', True)]})

        return {'criteria': criteria}

    @api.model
    def _import_retrieve_tax_from_fixed_allowance_charge(self, tax_values):
        if tax_values.get('amount_type') != 'fixed':
            return

        invoice = tax_values.get('invoice_predictive', {}).get('invoice')
        company_id = invoice.company_id.id if invoice else self.env.company.id
        calculated_amount = tax_values.get('amount', 0.0)
        reason = (tax_values.get('name') or '').strip().lower()
        type_tax_use = tax_values.get('type_tax_use')

        # ignore values param as it has a flawed static_domain, but we have to use it in the function signature
        def search_fixed_tax_fuzzy(values):
            candidate_taxes = self.search([
                ('company_id', 'in', [company_id, False]),
                ('amount_type', '=', 'fixed'),
                ('type_tax_use', '=', type_tax_use),
                ('amount', '>=', calculated_amount - 0.01),
                ('amount', '<=', calculated_amount + 0.01),
            ])

            if not candidate_taxes:
                return self

            if len(candidate_taxes) == 1:
                return candidate_taxes[0]

            for tax in candidate_taxes:
                tax_name = tax.name.strip().lower()
                if reason in tax_name or tax_name in reason:
                    return tax
            return self

        cache_key = (
            company_id,
            type_tax_use,
            calculated_amount,
            reason,
        )

        return {
            'criteria': [{
                'search_method': search_fixed_tax_fuzzy,
                'cache_key': cache_key,
            }],
        }

    @api.model
    def _import_retrieve_tax(self, search_plan, company, tax_values_list):
        cache = self.env.cr.cache.setdefault('retrieved_tax_map', {}).setdefault(company.id, {})

        static_domain = Domain(self._check_company_domain(company))
        for tax_values in tax_values_list:
            if tax_values.get('tax'):
                continue
            tax_domain = (
               Domain('amount_type', '=', tax_values['amount_type'])
               & Domain('type_tax_use', '=', tax_values['type_tax_use'])
            )
            ubl_cii_tax_category_code = 'ubl_cii_tax_category_code' in self._fields and tax_values.get('ubl_cii_tax_category_code')
            if tax_values['amount'] or ubl_cii_tax_category_code != 'AE':
                tax_domain &= Domain('amount', '=', tax_values['amount'])
            else:
                # Reverse charge taxes can be reported as 0% in the document even though the
                # tax itself isn't, so ignore the amount and rely on the category code instead.
                tax_domain &= Domain('ubl_cii_tax_category_code', '=', 'AE')
            orders = ['sequence', 'id']
            if invoice_predictive := tax_values.get('invoice_predictive'):
                fiscal_position = tax_values.get('fiscal_position')
                if fiscal_position and fiscal_position.foreign_vat:
                    country = fiscal_position.country_id
                else:
                    country = invoice_predictive['invoice'].tax_country_id
                tax_domain &= Domain('country_id', '=', country.id)
            if name := tax_values.get('name'):
                tax_domain &= Domain('name', '=', name)
            if tax_exigibility := tax_values.get('tax_exigibility'):
                tax_domain &= Domain('tax_exigibility', '=', tax_exigibility)
            if ubl_cii_tax_category_code:
                allowed_tax_category_codes = [ubl_cii_tax_category_code, False]
                if company.vat_disabled and ubl_cii_tax_category_code != 'O':
                    allowed_tax_category_codes.append('O')
                tax_domain &= Domain('ubl_cii_tax_category_code', 'in', allowed_tax_category_codes)
                orders.insert(0, 'ubl_cii_tax_category_code')
            if extra_domain := tax_values.get("extra_domain"):
                tax_domain &= Domain(extra_domain)

            for plan in search_plan:
                tax = None
                plan_values = plan(tax_values)
                if not plan_values:
                    continue

                for criteria in plan_values['criteria']:
                    domain = criteria.get('domain')
                    search_method = criteria.get('search_method')
                    if domain:
                        domain = tax_domain & Domain(domain)
                        cache_key = repr(domain.optimize(self.env['account.tax']))
                    else:
                        cache_key = criteria.get('cache_key')
                        if cache_key:
                            cache_key = (cache_key, str(tax_domain))

                    # Look at the cache if the value has already been tested with this key.
                    if cache_key and cache_key in cache:
                        if tax := cache[cache_key]:
                            tax_values['tax'] = tax
                            break
                        else:
                            continue

                    if domain:
                        full_domain = static_domain & Domain(domain)
                        tax = self.search(full_domain, order=','.join(orders), limit=1)
                    elif search_method:
                        tax = search_method({
                            **criteria,
                            'static_domain': tax_domain & static_domain,
                        })

                    if cache_key:
                        cache[cache_key] = tax
                    if tax:
                        tax_values['tax'] = tax
                        break

                if tax:
                    break


class AccountTaxRepartitionLine(models.Model):
    _name = 'account.tax.repartition.line'
    _description = "Tax Repartition Line"
    _order = 'document_type, repartition_type, sequence, id'
    _check_company_auto = True
    _check_company_domain = models.check_company_domain_parent_of

    factor_percent = fields.Float(
        string="%",
        default=100,
        digits=(16, 12),
        required=True,
        help="Factor to apply on the journal items generated from this distribution line, in percents",
    )
    factor = fields.Float(string="Factor Ratio", compute="_compute_factor", help="Factor to apply on the journal items generated from this distribution line")
    repartition_type = fields.Selection(string="Based On", selection=[('base', 'Base'), ('tax', 'of tax')], required=True, default='tax', help="Base on which the factor will be applied.")
    document_type = fields.Selection(string="Related to", selection=[('invoice', 'Invoice'), ('refund', 'Refund')], required=True)
    account_id = fields.Many2one(string="Account",
        comodel_name='account.account',
        ui_domain="[('account_type', 'not in', ('asset_receivable', 'liability_payable', 'off_balance'))]",
        check_company=True,
        index='btree_not_null',
        help="Account on which to post the tax amount")
    account_active = fields.Boolean(related='account_id.active', string="Account Active")
    tag_ids = fields.Many2many(string="Tax Grids", comodel_name='account.account.tag', domain=[('applicability', '=', 'taxes')], copy=True, ondelete='restrict')
    tax_id = fields.Many2one(comodel_name='account.tax', index='btree_not_null', ondelete='cascade', check_company=True)
    company_id = fields.Many2one(string="Company", comodel_name='res.company', related="tax_id.company_id", store=True, help="The company this distribution line belongs to.")
    sequence = fields.Integer(string="Sequence", default=1,
        help="The order in which distribution lines are displayed and matched. For refunds to work properly, invoice distribution lines should be arranged in the same order as the credit note distribution lines they correspond to.")
    use_in_tax_closing = fields.Boolean(
        string="Tax Closing Entry",
        compute='_compute_use_in_tax_closing', store=True, readonly=False, precompute=True,
    )

    tag_ids_domain = fields.Json(string="tag domain", help="Dynamic domain used for the tag that can be set on tax", compute="_compute_tag_ids_domain")

    @api.depends('company_id.multi_vat_foreign_country_ids', 'company_id.account_fiscal_country_id')
    def _compute_tag_ids_domain(self):
        for rep_line in self:
            allowed_country_ids = (False, rep_line.company_id.account_fiscal_country_id.id, *rep_line.company_id.multi_vat_foreign_country_ids.ids,)
            rep_line.tag_ids_domain = [('applicability', '=', 'taxes'), ('country_id', 'in', allowed_country_ids)]

    @api.depends('account_id', 'repartition_type')
    def _compute_use_in_tax_closing(self):
        for rep_line in self:
            rep_line.use_in_tax_closing = (
                rep_line.repartition_type == 'tax'
                and rep_line.account_id
                and rep_line.account_id.internal_group not in ('income', 'expense')
            )

    @api.depends('factor_percent')
    def _compute_factor(self):
        for record in self:
            record.factor = record.factor_percent / 100.0

    @api.onchange('repartition_type')
    def _onchange_repartition_type(self):
        if self.repartition_type == 'base':
            self.account_id = None

    def _get_aml_target_tax_account(self, force_caba_exigibility=False):
        """ Get the default tax account to set on a business line.

        :return: An account.account record or an empty recordset.
        """
        self.ensure_one()
        if not force_caba_exigibility and self.tax_id.tax_exigibility == 'on_payment' and not self.env.context.get('caba_no_transition_account'):
            return self.tax_id.cash_basis_transition_account_id
        else:
            return self.account_id
