from collections import defaultdict
from datetime import date, datetime, time, timedelta
import calendar

from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import LockError, RedirectWarning, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, date_utils, format_list
from odoo.tools.business_data import split_vat
from odoo.tools.mail import is_html_empty
from odoo.tools.misc import format_date

from odoo.addons.account.models.account_move import MAX_HASH_VERSION
from odoo.addons.account.models.product_template import ACCOUNT_DOMAIN
from odoo.addons.base.models.res_company import company_default_for
from odoo.addons.base.models.res_partner import _ref_vat

MONTH_SELECTION = [
    ('1', 'January'),
    ('2', 'February'),
    ('3', 'March'),
    ('4', 'April'),
    ('5', 'May'),
    ('6', 'June'),
    ('7', 'July'),
    ('8', 'August'),
    ('9', 'September'),
    ('10', 'October'),
    ('11', 'November'),
    ('12', 'December'),
]

# List of countries where Peppol should be used by default.
# !!! KEEP ALIGNED WITH ACCOUNT_PEPPOL MANIFEST -> COUNTRIES
PEPPOL_DEFAULT_COUNTRIES = [
    'AT', 'BE', 'CH', 'CY', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI',
    'FR', 'IE', 'IS', 'LT', 'LU', 'LV', 'MT', 'NL', 'NO', 'SE',
    'SI', 'SK',
]

# List of countries where Peppol footnote will be added when sending by mail.
PEPPOL_MAILING_COUNTRIES = [
    'BE', 'LU', 'NL', 'SE', 'NO',
]

# List of countries where Peppol is accessible.
PEPPOL_LIST = PEPPOL_DEFAULT_COUNTRIES + [
    'AD', 'AL', 'AX', 'BA', 'BG', 'BL', 'GB', 'GF', 'GP', 'GR', 'HR', 'HU', 'IT', 'LI',
    'MC', 'ME', 'MF', 'MK', 'MQ', 'NC', 'PF', 'PL', 'PM', 'PT', 'RE', 'RO', 'RS', 'SM',
    'TF', 'TR', 'VA', 'WF', 'YT'
]

STORNO_MANDATORY_COUNTRIES = {'BA', 'CN', 'CZ', 'HR', 'ME', 'PL', 'RO', 'RS', 'RU', 'SI', 'SK', 'UA'}
STORNO_OPTIONAL_COUNTRIES = {'AT', 'CH', 'DE', 'IT', 'MK'}

INTEGRITY_HASH_BATCH_SIZE = 1000

SOFT_LOCK_DATE_FIELDS = [
    'fiscalyear_lock_date',
    'tax_lock_date',
    'sale_lock_date',
    'purchase_lock_date',
]

LOCK_DATE_FIELDS = [
    *SOFT_LOCK_DATE_FIELDS,
    'hard_lock_date',
]


class ResCompany(models.Model):
    _name = 'res.company'
    _inherit = ["res.company", "mail.thread"]

    fiscalyear_last_day = fields.Integer(default=31, required=True)
    fiscalyear_last_month = fields.Selection(MONTH_SELECTION, default='12', required=True)
    fiscalyear_lock_date = fields.Date(
        string="Global Lock Date",
        tracking=True,
        help="Any entry up to and including that date will be postponed to a later time, in accordance with its journal's sequence.",
    )
    tax_lock_date = fields.Date(
        string="Tax Return Lock Date",
        tracking=True,
        help="Any entry with taxes up to and including that date will be postponed to a later time, in accordance with its journal's sequence. "
             "The tax lock date is automatically set when the tax closing entry is posted.",
    )
    sale_lock_date = fields.Date(
        string='Sales Lock Date',
        tracking=True,
        help="Any sales entry prior to and including this date will be postponed to a later date, in accordance with its journal's sequence.",
    )
    purchase_lock_date = fields.Date(
        string='Purchase Lock date',
        tracking=True,
        help="Any purchase entry prior to and including this date will be postponed to a later date, in accordance with its journal's sequence.",
    )
    hard_lock_date = fields.Date(
        string='Hard Lock Date',
        tracking=True,
        help="Any entry up to and including that date will be postponed to a later time, in accordance with its journal sequence. "
             "This lock date is irreversible and does not allow any exception.",
    )
    # The user lock date fields are explicitly invalidated when
    #   * writing the corresponding lock date field on any company
    #   * an exception for that field is created (for any company)
    #   * an exception for that field is revoked (for any company)
    # A `@api.depends` is necessary for the `@api.depends_context` to work correctly
    user_fiscalyear_lock_date = fields.Date(compute='_compute_user_fiscalyear_lock_date')
    user_tax_lock_date = fields.Date(compute='_compute_user_tax_lock_date')
    user_sale_lock_date = fields.Date(compute='_compute_user_sale_lock_date')
    user_purchase_lock_date = fields.Date(compute='_compute_user_purchase_lock_date')
    user_hard_lock_date = fields.Date(compute='_compute_user_hard_lock_date')
    transfer_account_id = fields.Many2one('account.account',
        check_company=True,
        domain=[('reconcile', '=', True), ('account_type', '=', 'asset_current')], string="Inter-Banks Transfer Account", help="Intermediary account used when moving money from a liquidity account to another")
    expects_chart_of_accounts = fields.Boolean(string='Expects a Chart of Accounts', default=True)
    chart_template = fields.Selection(selection='_chart_template_selection')
    bank_account_code_prefix = fields.Char(string='Prefix of the bank accounts')
    cash_account_code_prefix = fields.Char(string='Prefix of the cash accounts')
    default_cash_difference_income_account_id = fields.Many2one('account.account', string="Cash Difference Income", check_company=True)
    default_cash_difference_expense_account_id = fields.Many2one('account.account', string="Cash Difference Expense", check_company=True)
    account_journal_suspense_account_id = fields.Many2one('account.account', string='Journal Suspense Account', check_company=True)
    account_journal_early_pay_discount_gain_account_id = fields.Many2one(comodel_name='account.account', string='Cash Discount Write-Off Gain Account', check_company=True)
    account_journal_early_pay_discount_loss_account_id = fields.Many2one(comodel_name='account.account', string='Cash Discount Write-Off Loss Account', check_company=True)
    transfer_account_code_prefix = fields.Char(string='Prefix of the transfer accounts')
    account_sale_tax_id = fields.Many2one('account.tax', string="Default Sale Tax", check_company=True)
    account_purchase_tax_id = fields.Many2one('account.tax', string="Default Purchase Tax", check_company=True)
    account_purchase_receipt_fiscal_position_id = fields.Many2one('account.fiscal.position', string="Default Purchase Receipt Fiscal Position", check_company=True)
    tax_calculation_rounding_method = fields.Selection([
        ('round_globally', 'Round per Tax'),
        ('round_per_line', 'Round per Line'),
        ], default='round_globally', string='Tax Calculation Rounding Method')
    currency_exchange_journal_id = fields.Many2one('account.journal', string="Exchange Gain or Loss Journal", domain=[('type', '=', 'general')])
    income_currency_exchange_account_id = fields.Many2one(
        comodel_name='account.account',
        string="Gain Exchange Rate Account",
        check_company=True,
        domain=[('internal_group', '=', 'income')])
    expense_currency_exchange_account_id = fields.Many2one(
        comodel_name='account.account',
        string="Loss Exchange Rate Account",
        check_company=True,
        domain=[('account_type', 'in', ('expense', 'expense_other'))])
    anglo_saxon_accounting = fields.Boolean(string="Use anglo-saxon accounting")
    bank_journal_ids = fields.One2many('account.journal', 'company_id', domain=[('type', '=', 'bank')], string='Bank Journals')
    incoterm_id = fields.Many2one('account.incoterms', string='Default incoterm',
        help='International Commercial Terms are a series of predefined commercial terms used in international transactions.')

    display_qr_code = fields.Boolean(string='Display QR-code on invoices', compute='_compute_display_qr_code', store=True, readonly=False)
    display_payment_link = fields.Boolean(string='Display Payment Link')

    display_invoice_amount_total_words = fields.Boolean(string='Total amount of invoice in words')
    display_invoice_tax_company_currency = fields.Boolean(
        string="Taxes in company currency",
        default=True,
    )
    account_use_credit_limit = fields.Boolean(
        string='Sales Credit Limit', help='Enable the use of credit limit on partners.')
    account_credit_limit = fields.Float(
        string="Default Credit Limit",
        **company_default_for('account_credit_limit', 'res.partner', 'credit_limit'),
    )

    batch_payment_sequence_id = fields.Many2one(
        comodel_name='ir.sequence',
        readonly=True,
        copy=False,
    )
    vat_check_vies = fields.Boolean(string='Verify VAT Numbers with VIES')

    # Fields of the setup step for opening move
    account_opening_move_id = fields.Many2one(string='Opening Journal Entry', comodel_name='account.move', help="The journal entry containing the initial balance of all this company's accounts.")
    account_opening_journal_id = fields.Many2one(string='Opening Journal', comodel_name='account.journal', related='account_opening_move_id.journal_id', help="Journal where the opening entry of this company's accounting has been posted.", readonly=False)
    account_opening_date = fields.Date(string='Opening Entry', help="That is the date of the opening entry.", default=lambda self: fields.Date.today())

    invoice_terms = fields.Html(string='Default Terms and Conditions', translate=True)
    terms_type = fields.Selection([('plain', 'Add a Note'), ('html', 'Add a link to a Web Page')],
                                  string='Terms & Conditions format', default='plain')
    invoice_terms_html = fields.Html(string='Default Terms and Conditions as a Web page', translate=True,
                                     sanitize_attributes=False, sanitize_form=False,
                                     compute='_compute_invoice_terms_html', store=True, readonly=False)

    # Needed in the Point of Sale
    account_default_pos_receivable_account_id = fields.Many2one('account.account', string="Default PoS Receivable Account", check_company=True)

    # Accrual Accounting
    expense_accrual_account_id = fields.Many2one('account.account',
        help="Account used to move the period of an expense",
        check_company=True,
        ui_domain="[('internal_group', '=', 'liability'), ('account_type', 'not in', ('asset_receivable', 'liability_payable'))]")
    revenue_accrual_account_id = fields.Many2one('account.account',
        help="Account used to move the period of a revenue",
        check_company=True,
        ui_domain="[('internal_group', '=', 'asset'), ('account_type', 'not in', ('asset_receivable', 'liability_payable'))]")
    automatic_entry_default_journal_id = fields.Many2one(
        'account.journal',
        ui_domain="[('type', '=', 'general')]",
        check_company=True,
        help="Journal used by default for moving the period of an entry",
    )

    # Taxes
    domestic_fiscal_position_id = fields.Many2one(
        comodel_name='account.fiscal.position',
        compute='_compute_domestic_fiscal_position_id',
        store=True,
    )
    account_fiscal_country_id = fields.Many2one(
        string="Fiscal Country",
        comodel_name='res.country',
        compute='_compute_account_tax_fiscal_country',
        store=True,
        readonly=False,
        recursive=True,
        help="The country to use the tax reports from for this company")
    account_fiscal_country_group_codes = fields.Json(compute="_compute_account_fiscal_country_group_codes")

    account_enabled_tax_country_ids = fields.Many2many(
        string="l10n-used countries",
        comodel_name='res.country',
        compute='_compute_account_enabled_tax_country_ids',
        help="Technical field containing the countries for which this company is using tax-related features"
             "(hence the ones for which l10n modules need to show tax-related fields).")
    vat_disabled = fields.Boolean(
        string="Not Subject to VAT",
        compute='_compute_vat_disabled',
        inverse='_inverse_vat_disabled',
        store=True,
    )
    vat_disabled_available = fields.Boolean(
        string="'Not Subject to VAT' Available",
        compute='_compute_vat_disabled_available',
    )

    # Cash basis taxes
    tax_exigibility = fields.Boolean(string='Use Cash Basis')
    tax_cash_basis_journal_id = fields.Many2one(
        comodel_name='account.journal',
        check_company=True,
        string="Cash Basis Journal")
    account_cash_basis_base_account_id = fields.Many2one(
        comodel_name='account.account',
        check_company=True,
        string="Base Tax Received Account",
        help="Account that will be set on lines created in cash basis journal entry and used to keep track of the "
             "tax base amount.")

    # Storno Accounting
    account_storno = fields.Boolean(string="Storno accounting", readonly=False, store=True, compute="_compute_account_storno")
    display_account_storno = fields.Boolean(compute="_compute_display_account_storno")

    # Multivat
    fiscal_position_ids = fields.One2many(comodel_name="account.fiscal.position", inverse_name="company_id")
    multi_vat_foreign_country_ids = fields.Many2many(
        string="Foreign Tax ID countries",
        help="Countries for which the company has a Tax ID",
        comodel_name='res.country',
        compute='_compute_multi_vat_foreign_country',
    )

    # Fiduciary mode
    quick_edit_mode_enabled = fields.Boolean(string="Quick encoding")
    quick_edit_mode = fields.Selection(
        selection=[
            ('out_invoices', 'Customer Invoices'),
            ('in_invoices', 'Vendor Bills'),
            ('out_and_in_invoices', 'Customer Invoices and Vendor Bills')],
        default='out_and_in_invoices',
    )
    document_sequence_editable = fields.Boolean(string="Editable Document Sequence")
    set_to_review_documents = fields.Boolean(string="Review data")

    # Separate account for allocation of discounts
    account_discount_income_allocation_id = fields.Many2one(comodel_name='account.account', string='Separate account for income discount')
    account_discount_expense_allocation_id = fields.Many2one(comodel_name='account.account', string='Separate account for expense discount')

    # Audit trail
    restrictive_audit_trail = fields.Boolean(
        string='Restrictive Audit Trail',
        tracking=True,
        help="Enable this option to prevent deletion of journal item related logs",
    )
    force_restrictive_audit_trail = fields.Boolean(
        string='Force Audit Trail',
        compute='_compute_force_restrictive_audit_trail',
    )  # Force the restrictive audit trail mode, and hide the corresponding setting.",

    # Autopost Wizard
    autopost_bills = fields.Boolean(string='Auto-validate bills', default=True)

    # Tax ex/included in prices
    account_price_include = fields.Selection(
        selection=[('tax_included', 'Tax Included'), ('tax_excluded', 'Tax Excluded')],
        string='Default Sales Price Include',
        default='tax_excluded',
        required=True,
        help="Default on whether the sales price used on the product and invoices with this Company includes its taxes."
    )
    company_vat_placeholder = fields.Char(compute='_compute_company_vat_placeholder')

    income_account_id = fields.Many2one(
        comodel_name='account.account',
        string="Income Account",
        **company_default_for('income_account_id', 'product.category', 'property_account_income_categ_id'),
        domain=ACCOUNT_DOMAIN,
        help="This account will be used when validating a customer invoice.",
    )
    expense_account_id = fields.Many2one(
        comodel_name='account.account',
        string="Expense Account",
        **company_default_for('expense_account_id', 'product.category', 'property_account_expense_categ_id'),
        domain=ACCOUNT_DOMAIN,
        help="The expense is accounted for when a vendor bill is validated, except in anglo-saxon"
             " accounting with perpetual inventory valuation in which case the expense (Cost of"
             " Goods Sold account) is recognized at the customer invoice validation.",
    )
    receivable_account_id = fields.Many2one(
        comodel_name='account.account',
        string='Receivable Account',
        **company_default_for('receivable_account_id', 'res.partner', 'property_account_receivable_id'),
        domain=[('account_type', '=', 'asset_receivable')],
    )
    payable_account_id = fields.Many2one(
        comodel_name='account.account',
        string='Payable Account',
        **company_default_for('payable_account_id', 'res.partner', 'property_account_payable_id'),
        domain=[('account_type', '=', 'liability_payable')],
    )
    price_difference_account_id = fields.Many2one(
        comodel_name='account.account',
        string="Price Difference Account",
        domain=ACCOUNT_DOMAIN,
        help="During perpetual valuation, this account will hold the price difference between the standard price and the bill price.",
    )
    account_stock_valuation_id = fields.Many2one(
        'account.account',
        string='Stock Valuation Account',
        **company_default_for('account_stock_valuation_id', 'product.category', 'property_stock_valuation_account_id'),
        check_company=True,
    )
    inventory_valuation = fields.Selection(
        string='Valuation',
        selection=[
            ('periodic', 'Periodic (at closing)'),
            ('real_time', 'Perpetual (at invoicing)'),
        ],
        **company_default_for('inventory_valuation', 'product.category', 'property_valuation'),
        default='periodic',
    )
    account_stock_journal_id = fields.Many2one(
        'account.journal',
        string='Stock Journal',
        **company_default_for('account_stock_journal_id', 'product.category', 'property_stock_journal'),
        check_company=True,
    )
    inventory_period = fields.Selection(
        string='Inventory Period',
        selection=[
            ('manual', 'Manual'),
            ('daily', 'Daily'),
            ('monthly', 'Monthly'),
        ],
        default='manual',
        required=True)
    cost_method = fields.Selection(
        string="Cost Method",
        selection=[
            ('standard', "Standard Price"),
            ('average', "Average Cost (AVCO)"),
        ],
        **company_default_for('cost_method', 'product.category', 'property_cost_method'),
        default='standard',
        required=True,
    )

    # Cash Rounding default accounts
    cash_rounding_profit_account_id = fields.Many2one(
        comodel_name='account.account',
        **company_default_for('cash_rounding_profit_account_id', 'account.cash.rounding', 'profit_account_id'),
    )
    cash_rounding_loss_account_id = fields.Many2one(
        comodel_name='account.account',
        **company_default_for('cash_rounding_loss_account_id', 'account.cash.rounding', 'loss_account_id'),
    )

    # If company has Ledgers
    has_ledger = fields.Boolean(
        compute='_compute_has_ledger',
    )

    def get_next_batch_payment_communication(self):
        '''
        When in need of a batch payment communication reference (several invoices paid at the same time)
        use batch_payment_sequence_id to get it (eventually create it first): e.g BATCH/2024/00001
        '''
        self.ensure_one()
        self.sudo()._create_batch_payment_sequence()
        return self.sudo().batch_payment_sequence_id.next_by_id()

    def _get_company_root_delegated_field_names(self):
        return super()._get_company_root_delegated_field_names() + [
            'fiscalyear_last_day',
            'fiscalyear_last_month',
            'account_storno',
            'tax_exigibility',
        ]

    @api.constrains('restrictive_audit_trail')
    def _check_audit_trail_restriction(self):
        companies = self.filtered(lambda c: not c.restrictive_audit_trail and c.force_restrictive_audit_trail)
        if companies:
            raise ValidationError(_("Can't disable restricted audit trail: forced by localization."))

    @api.constrains('account_opening_move_id', 'fiscalyear_last_day', 'fiscalyear_last_month')
    def _check_fiscalyear_last_day(self):
        # if the user explicitly chooses the 29th of February we allow it:
        # there is no "fiscalyear_last_year" so we do not know his intentions.
        for rec in self:
            if rec.fiscalyear_last_day == 29 and rec.fiscalyear_last_month == '2':
                continue

            if rec.account_opening_date:
                year = rec.account_opening_date.year
            else:
                year = datetime.now().year

            max_day = calendar.monthrange(year, int(rec.fiscalyear_last_month))[1]
            if rec.fiscalyear_last_day <= 0 or rec.fiscalyear_last_day > max_day:
                raise ValidationError(_("Invalid fiscal year last day"))

    def _compute_force_restrictive_audit_trail(self):
        for company in self:
            company.force_restrictive_audit_trail = False

    @api.depends('fiscal_position_ids', 'fiscal_position_ids.sequence', 'fiscal_position_ids.country_id', 'fiscal_position_ids.country_group_id')
    def _compute_domestic_fiscal_position_id(self):
        for company in self:
            potential_domestic_fps = company.fiscal_position_ids.filtered_domain(
            Domain('country_id', '=', company.account_fiscal_country_id.id)
            | Domain([
                    ('country_id', '=', False),
                    ('country_group_id', 'in', company.account_fiscal_country_id.country_group_ids.ids),
                ]),
            ).sorted(lambda x: x.country_id.id or float('inf')).sorted('sequence')
            company.domestic_fiscal_position_id = potential_domestic_fps[0] if potential_domestic_fps else False

    @api.depends('account_fiscal_country_id')
    def _compute_account_fiscal_country_group_codes(self):
        for company in self:
            company.account_fiscal_country_group_codes = (
                company.account_fiscal_country_id.country_group_codes if company.account_fiscal_country_id else ['']
            )

    @api.constrains('account_sale_tax_id', 'account_purchase_tax_id')
    def _check_default_taxes_type(self):
        for company in self:
            if company.account_sale_tax_id and company.account_sale_tax_id.type_tax_use != 'sale':
                raise ValidationError(_("Default Sale Tax must be a tax with 'Sales' type."))
            if company.account_purchase_tax_id and company.account_purchase_tax_id.type_tax_use != 'purchase':
                raise ValidationError(_("Default Purchase Tax must be a tax with 'Purchases' type."))

    @api.depends('fiscal_position_ids.foreign_vat')
    def _compute_multi_vat_foreign_country(self):
        company_to_foreign_vat_country = {
            company.id: country_ids
            for company, country_ids in self.env['account.fiscal.position']._read_group(
                domain=[
                    *self.env['account.fiscal.position']._check_company_domain(self),
                    ('foreign_vat', '!=', False),
                ],
                groupby=['company_id'],
                aggregates=['country_id:array_agg'],
            )
        }
        for company in self:
            company.multi_vat_foreign_country_ids = self.env['res.country'].browse(company_to_foreign_vat_country.get(company.id))

    @api.depends('country_id', 'parent_id.account_fiscal_country_id')
    def _compute_account_tax_fiscal_country(self):
        for record in self:
            if record.parent_id:
                record.account_fiscal_country_id = record.parent_id.account_fiscal_country_id
            elif not record.account_fiscal_country_id:
                record.account_fiscal_country_id = record.country_id

    @api.depends('account_fiscal_country_id')
    def _compute_account_enabled_tax_country_ids(self):
        for record in self:
            if record not in self.env.user.company_ids:
                # can have access to the company form without having access to its content (see base.res_company_rule_erp_manager)
                record.account_enabled_tax_country_ids = False
                continue
            foreign_vat_fpos = self.env['account.fiscal.position'].search([
                *self.env['account.fiscal.position']._check_company_domain(record),
                ('foreign_vat', '!=', False)
            ])
            record.account_enabled_tax_country_ids = foreign_vat_fpos.country_id + record.account_fiscal_country_id

    @api.depends('country_id')
    def _compute_vat_disabled_available(self):
        for company in self:
            company.vat_disabled_available = 'EU' in company.account_fiscal_country_group_codes or company.country_code == 'CH'

    @api.depends('parent_id')
    def _compute_vat_disabled(self):
        for company in self:
            if company.parent_id:
                company.vat_disabled = company.parent_id.vat_disabled

    def _inverse_vat_disabled(self):
        """
        This function does two things:
        1. Enables or disables Sales Tax when VAT applicability is changed.
        2. Changes the default sale tax of the company to a tax specified in the localisation.
        Can be overridden by localisations to perform specific actions when VAT is disabled.
        """
        for company in self:
            if company.parent_id or not company.vat_disabled_available or not company.chart_template:
                continue
            ChartTemplate = self.env['account.chart.template'].with_company(self)
            chart_template_data = ChartTemplate._get_chart_template_data(company.chart_template)

            tax_data = chart_template_data['account.tax']
            default_inactive_tax_ids = {
                tax.id for key, values in tax_data.items()
                if ((tax := ChartTemplate.ref(key, raise_if_not_found=False))
                    and not values.get('active', True))
            }

            taxes_to_toggle = self.env['account.tax'].with_context(active_test=False).search([
                *self.env['account.tax']._check_company_domain(company),
                ('type_tax_use', '=', 'sale'),
                ('id', 'not in', default_inactive_tax_ids),
            ])
            company_data = chart_template_data['res.company'][company.id]
            default_sale_tax = ChartTemplate.ref(company_data['account_sale_tax_id'], raise_if_not_found=None)
            no_vat_tax = self._get_default_vat_disabled_tax()

            taxes_to_toggle.write({'active': not company.vat_disabled})
            company.account_sale_tax_id = no_vat_tax if company.vat_disabled else default_sale_tax
            no_vat_tax.active = company.vat_disabled

    @api.depends('terms_type')
    def _compute_invoice_terms_html(self):
        for company in self.filtered(lambda company: is_html_empty(company.invoice_terms_html) and company.terms_type == 'html'):
            html = self.env['ir.qweb']._render('account.account_default_terms_and_conditions',
                        {'company_name': company.name, 'company_country': company.country_id.name},
                        raise_if_not_found=False)
            if html:
                company.invoice_terms_html = html

    @api.depends('fiscalyear_lock_date')
    @api.depends_context('uid', 'ignore_exceptions')
    def _compute_user_fiscalyear_lock_date(self):
        ignore_exceptions = bool(self.env.context.get('ignore_exceptions', False))
        for company in self:
            company.user_fiscalyear_lock_date = company._get_user_lock_date('fiscalyear_lock_date', ignore_exceptions)

    @api.depends('tax_lock_date')
    @api.depends_context('uid', 'ignore_exceptions')
    def _compute_user_tax_lock_date(self):
        ignore_exceptions = bool(self.env.context.get('ignore_exceptions', False))
        for company in self:
            company.user_tax_lock_date = company._get_user_lock_date('tax_lock_date', ignore_exceptions)

    @api.depends('sale_lock_date')
    @api.depends_context('uid', 'ignore_exceptions')
    def _compute_user_sale_lock_date(self):
        ignore_exceptions = bool(self.env.context.get('ignore_exceptions', False))
        for company in self:
            company.user_sale_lock_date = company._get_user_lock_date('sale_lock_date', ignore_exceptions)

    @api.depends('purchase_lock_date')
    @api.depends_context('uid', 'ignore_exceptions')
    def _compute_user_purchase_lock_date(self):
        ignore_exceptions = bool(self.env.context.get('ignore_exceptions', False))
        for company in self:
            company.user_purchase_lock_date = company._get_user_lock_date('purchase_lock_date', ignore_exceptions)

    @api.depends('hard_lock_date')
    def _compute_user_hard_lock_date(self):
        for company in self:
            company.user_hard_lock_date = max(
                c.hard_lock_date or date.min
                for c in company.with_context(active_test=False).sudo().parent_ids
            )

    @api.depends('account_fiscal_country_id')
    def _compute_account_storno(self):
        for company in self:
            company.account_storno = company.account_fiscal_country_id.code in STORNO_MANDATORY_COUNTRIES

    @api.depends('account_fiscal_country_id')
    def _compute_display_account_storno(self):
        for company in self:
            company.display_account_storno = company.account_fiscal_country_id.code in STORNO_MANDATORY_COUNTRIES | STORNO_OPTIONAL_COUNTRIES

    def _compute_display_qr_code(self):
        pass

    def _compute_has_ledger(self):
        self.has_ledger = bool(self.env['account.journal.group'].search_count(
            domain=[],
            limit=1,
        ))

    def _get_default_vat_disabled_tax(self):
        """Return the default tax to be used as sale tax when the company is `vat_disabled`. Needs to be overridden by localisations."""
        return self.env['account.tax']

    def _initiate_account_onboardings(self):
        account_onboarding_routes = [
            'account_dashboard',
            'account_return_dashboard',
        ]
        onboardings = self.env['onboarding.onboarding'].sudo().search([('route_name', 'in', account_onboarding_routes)])
        for company in self:
            onboardings.with_company(company)._search_or_create_progress()

    def _get_batch_payment_sequence_values(self):
        self.ensure_one()
        return {
            'name': _("Group Payments Number Sequence"),
            'implementation': 'no_gap',
            'padding': 5,
            'use_date_range': True,
            'company_id': self.id,
            'prefix': 'GROUP/%(range_year)s/',
        }

    def _create_batch_payment_sequence(self):
        for company in self:
            if not company.batch_payment_sequence_id:
                sequence = self.env['ir.sequence'].sudo().create(
                    company._get_batch_payment_sequence_values()
                )
                company.batch_payment_sequence_id = sequence

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        for company in companies:
            if root_template := company.parent_ids[0].chart_template:
                def try_loading(company=company, root_template=root_template):
                    self.env['account.chart.template']._load(
                        root_template,
                        company,
                        install_demo=False,
                    )
                self.env.cr.precommit.add(try_loading)
            company._create_batch_payment_sequence()
        return companies

    def get_new_account_code(self, current_code, old_prefix, new_prefix):
        digits = len(current_code)
        return new_prefix + current_code.replace(old_prefix, '', 1).lstrip('0').rjust(digits - len(new_prefix), '0')

    def reflect_code_prefix_change(self, old_code, new_code):
        if not old_code or new_code == old_code:
            return
        accounts = self.env['account.account'].with_company(self).search([
            *self.env['account.account']._check_company_domain(self),
            ('code', '=like', old_code + '%'),
            ('account_type', 'in', ('asset_cash', 'liability_credit_card')),
        ], order='code asc')
        for account in accounts:
            account.write({'code': self.get_new_account_code(account.code, old_code, new_code)})

    def _get_unreconciled_statement_lines_redirect_action(self, unreconciled_statement_lines):
        """ Get the action redirecting to the statement lines that are not already reconciled.
        It can i.e. be used when setting a fiscal year lock date or hashing all entries until a certain date.

        :param unreconciled_statement_lines: The statement lines.
        :return: A dictionary representing a window action.
        """

        action = {
            'name': _("Unreconciled Transactions"),
            'type': 'ir.actions.act_window',
            'res_model': 'account.bank.statement.line',
            'context': {'create': False},
        }
        if len(unreconciled_statement_lines) == 1:
            action.update({
                'view_mode': 'form',
                'res_id': unreconciled_statement_lines.id,
            })
        else:
            action.update({
                'view_mode': 'list,form',
                'domain': [('id', 'in', unreconciled_statement_lines.ids)],
            })
        return action

    def _get_unreconciled_statement_lines_domain(self, last_date):
        return [
            ('company_id', 'child_of', self.ids),
            ('is_reconciled', '=', False),
            ('date', '<=', last_date),
            ('move_id.state', 'in', ('draft', 'posted')),
        ]

    def _validate_locks(self, values):
        """Check that the lock date changes are valid.
        * Check that we do not decrease or remove the hard lock dates.
        * Check there are no unreconciled bank statement lines in the period we want to lock.
        * Check there are no unhashed journal entries in the period we want to lock.
        :param vals: The values passed to the write method.
        """
        new_locks = {field: fields.Date.to_date(values[field]) for field in LOCK_DATE_FIELDS if field in values}

        fiscalyear_lock_date = new_locks.get('fiscalyear_lock_date')
        hard_lock_date = new_locks.get('hard_lock_date')
        fiscal_lock_date = None
        if fiscalyear_lock_date or hard_lock_date:
            fiscal_lock_date = max(fiscalyear_lock_date or date.min, hard_lock_date or date.min)

        if 'hard_lock_date' in new_locks:
            for company in self:
                if not company.hard_lock_date:
                    continue
                if not hard_lock_date:
                    raise UserError(_("The Hard Lock Date cannot be removed."))
                if hard_lock_date < company.hard_lock_date:
                    raise UserError(_("A new Hard Lock Date must be posterior (or equal) to the previous one."))

        if hard_lock_date:
            draft_entries = self.env['account.move'].search([
                ('company_id', 'child_of', self.ids),
                ('state', '=', 'draft'),
                ('date', '<=', hard_lock_date)])
            if draft_entries:
                error_msg = _('There are still draft entries in the period you want to hard lock. You should either post or delete them.')
                action_error = {
                    'view_mode': 'list',
                    'name': _('Draft Entries'),
                    'res_model': 'account.move',
                    'type': 'ir.actions.act_window',
                    'domain': [('id', 'in', draft_entries.ids)],
                    'search_view_id': [self.env.ref('account.view_account_move_filter').id, 'search'],
                    'views': [[self.env.ref('account.view_move_tree_multi_edit').id, 'list'], [self.env.ref('account.view_move_form').id, 'form']],
                }
                raise RedirectWarning(error_msg, action_error, _('Show draft entries'))

        # Check for unreconciled bank statement lines
        if fiscal_lock_date:
            unreconciled_statement_lines = self.env['account.bank.statement.line'].search(
                self._get_unreconciled_statement_lines_domain(fiscal_lock_date)
            )
            if unreconciled_statement_lines:
                error_msg = self.env._(
                    "There are still unreconciled bank transactions in the period you want to lock. "
                    "You should either reconcile or delete them."
                )
                action_error = self._get_unreconciled_statement_lines_redirect_action(unreconciled_statement_lines)
                raise RedirectWarning(error_msg, action_error, self.env._("Show Unreconciled Bank Transactions"))

    def _get_user_lock_date(self, soft_lock_date_field, ignore_exceptions=False):
        """Get the lock date called `soft_lock_date_field` for this company depending on the user.
        We consider the field and exceptions (except if `ignore_exceptions`) for it in this company and the parent companies.
        :param str soft_lock_date_field: One of the lock date fields (except 'hard_lock_date'; see SOFT_LOCK_DATE_FIELDS)
        :param bool ignore_exceptions: Whether we ignore exceptions or not
        :return the user lock date
        """
        self.ensure_one()
        soft_lock_date = date.min
        # We need to use sudo, since we might not have access to a parent company.
        for company in self.sudo().parent_ids:
            if company[soft_lock_date_field]:
                if ignore_exceptions:
                    exception = None
                else:
                    exception = self.env['account.lock_exception'].search(
                        [
                          ('state', '=', 'active'),  # checks the datetime
                          '|',
                              ('user_id', '=', None),
                              ('user_id', '=', self.env.user.id),
                          (soft_lock_date_field, '<', company[soft_lock_date_field]),
                          ('company_id', '=', company.id),
                        ],
                        order='lock_date asc NULLS FIRST',
                        limit=1,
                    )
                if exception:
                    # The search domain of the exception ensures `exception[soft_lock_date_field] < company[soft_lock_date_field]`
                    # or `exception[soft_lock_date_field] is False`
                    soft_lock_date = max(soft_lock_date, exception[soft_lock_date_field] or date.min)
                else:
                    soft_lock_date = max(soft_lock_date, company[soft_lock_date_field])
        return soft_lock_date

    def _get_user_fiscal_lock_date(self, journal, ignore_exceptions=False):
        """Get the fiscal lock date for this company (depending on the affected journal) accounting for potential user exceptions
        :param bool ignore_exceptions: Whether we ignore exceptions or not
        :return the lock date
        """
        self.ensure_one()
        company = self.with_context(ignore_exceptions=ignore_exceptions)
        lock = max(company.user_fiscalyear_lock_date, company.user_hard_lock_date)
        if journal.type == 'sale':
            lock = max(company.user_sale_lock_date, lock)
        elif journal.type == 'purchase':
            lock = max(company.user_purchase_lock_date, lock)
        return lock

    def _get_violated_soft_lock_date(self, soft_lock_date_field, date):
        """
        Check whether `date` violates the lock date called `soft_lock_date_field`.
        :param str soft_lock_date_field: One of the lock date fields (except 'hard_lock_date'; see SOFT_LOCK_DATE_FIELDS)
        :param date: We check whether this date is prior or equal to the lock date.
        :return the violated lock date as a date (or `None`)
        """
        violated_date = None
        if not self:
            return violated_date
        self.ensure_one()
        user_lock_date_field = f'user_{soft_lock_date_field}'
        regular_lock_date = self.with_context(ignore_exceptions=True)[user_lock_date_field]
        if date <= regular_lock_date:
            violated_date = regular_lock_date
            user_lock_date = self.with_context(ignore_exceptions=False)[user_lock_date_field]
            violated_date = None if date > user_lock_date else user_lock_date
        return violated_date

    def _get_lock_date_violations(self, accounting_date, fiscalyear=True, sale=True, purchase=True, tax=True, hard=True):
        """Get all the lock dates affecting the current accounting_date.
        :param accounting_date:      The accounting date
        :param bool fiscalyear:      Whether we should check the `fiscalyear_lock_date`
        :param bool sale:            Whether we should check the `sale_lock_date`
        :param bool purchase:        Whether we should check the `purchase_lock_date`
        :param bool tax:             Whether we should check the `tax_lock_date`
        :param bool hard:            Whether we should check the `hard_lock_date`
        :return: a list of tuples containing the lock dates (not ordered chronologically).
        """
        self.ensure_one()
        locks = []

        if not accounting_date:
            return locks

        soft_lock_date_fields_to_check = [
            # (field, "to check")
            ('fiscalyear_lock_date', fiscalyear),
            ('sale_lock_date', sale),
            ('purchase_lock_date', purchase),
            ('tax_lock_date', tax),
        ]
        for field, to_check in soft_lock_date_fields_to_check:
            if not to_check:
                continue
            violated_date = self._get_violated_soft_lock_date(field, accounting_date)
            if violated_date:
                locks.append((violated_date, field))

        if hard:
            hard_lock_date = self.user_hard_lock_date
            if accounting_date <= hard_lock_date:
                locks.append((hard_lock_date, 'hard_lock_date'))

        return locks

    @api.model
    def _format_lock_dates(self, lock_dates):
        """Format a list of lock dates as a string.
        :param lock_date_violations: list of tuple (lock_date, lock_date_field)
        :return: a (localized) string listing all the lock date fields and their values
        """
        return format_list(self.env, [
            f"{self.fields_get([field])[field]['string']} ({format_date(self.env, lock_date)})"
            for lock_date, field in sorted(lock_dates)
        ])

    def _get_violated_lock_dates(self, accounting_date, has_tax, journal):
        """Get all the lock dates affecting the current accounting_date.
        :param accounting_date: The accounting date
        :param has_tax: If any taxes are involved in the lines of the invoice
        :param journal: The affected journal
        :return: a list of tuples containing the lock dates ordered chronologically.
        """
        locks = self._get_lock_date_violations(
            accounting_date,
            fiscalyear=True,
            sale=(journal and journal.type == 'sale'),
            purchase=(journal and journal.type == 'purchase'),
            tax=has_tax,
            hard=True,
        )
        locks.sort()
        return locks

    def write(self, vals):
        self._validate_locks(vals)

        self.env['res.company'].invalidate_model(fnames=[f'user_{field}' for field in LOCK_DATE_FIELDS if field in vals])

        if vals.get('fiscalyear_last_day') or vals.get('fiscalyear_last_month'):
            self.env.cr.cache.pop('cached_fiscalyears_by_company', None)
            self.env.cr.cache.pop('res_currency_to_company_rates', None)

        # Reflect the change on accounts
        for company in self:
            if vals.get('bank_account_code_prefix'):
                new_bank_code = vals.get('bank_account_code_prefix') or company.bank_account_code_prefix
                company.reflect_code_prefix_change(company.bank_account_code_prefix, new_bank_code)

            if vals.get('cash_account_code_prefix'):
                new_cash_code = vals.get('cash_account_code_prefix') or company.cash_account_code_prefix
                company.reflect_code_prefix_change(company.cash_account_code_prefix, new_cash_code)

            # forbid the change of currency_id if there are already some accounting entries existing
            if 'currency_id' in vals and vals['currency_id'] != company.currency_id.id:
                if company.root_id._existing_accounting():
                    raise UserError(_('You cannot change the currency of the company since some journal items already exist'))

        companies = super().write(vals)

        if vals.get('tax_exigibility'):
            # The Cash Basis journal comes archived with the chart, until cash basis is enabled
            self.tax_cash_basis_journal_id.action_unarchive()

        # We revoke all active exceptions affecting the changed lock dates and recreate them (with the updated lock dates)
        changed_soft_lock_fields = [field for field in SOFT_LOCK_DATE_FIELDS if field in vals]
        for company in self:
            active_exceptions = self.env['account.lock_exception'].search(
                self.env['account.lock_exception']._get_active_exceptions_domain(company, changed_soft_lock_fields),
            )
            active_exceptions._recreate()

        return companies

    @api.model
    def setting_init_bank_account_action(self):
        """ Called by the 'Bank Accounts' button of the setup bar or from the Financial configuration menu."""
        view_id = self.env.ref('account.setup_bank_account_wizard').id
        context = {'dialog_size': 'medium', **self.env.context}
        return {
            'type': 'ir.actions.act_window',
            'name': _('Setup Bank Account'),
            'res_model': 'account.setup.bank.manual.config',
            'target': 'new',
            'view_mode': 'form',
            'views': [[view_id, 'form']],
            'context': context,
        }

    @api.model
    def setting_init_credit_card_account_action(self):
        """ Called by the Financial configuration menu 'Add a credit card account' """
        view_id = self.env.ref('account.setup_credit_card_account_wizard').id
        context = {'dialog_size': 'medium', **self.env.context}
        return {
            'type': 'ir.actions.act_window',
            'name': _('Setup Credit Card Account'),
            'res_model': 'account.setup.bank.manual.config',
            'target': 'new',
            'view_mode': 'form',
            'views': [[view_id, 'form']],
            'context': context,
        }

    @api.model
    def _get_default_opening_move_values(self):
        """ Get the default values to create the opening move.

        :return: A dictionary to be passed to account.move.create.
        """
        self.ensure_one()
        default_journal = self.env['account.journal'].search(
            domain=[
                *self.env['account.journal']._check_company_domain(self),
                ('type', '=', 'general'),
            ],
            limit=1,
        )

        if not default_journal:
            raise UserError(_("Please install a chart of accounts or create a miscellaneous journal before proceeding."))

        return {
            'ref': _('Opening Journal Entry'),
            'company_id': self.id,
            'journal_id': default_journal.id,
            'date': (self.account_opening_date or fields.Date.start_of(fields.Date.context_today(self), 'year')) - timedelta(days=1),
        }

    def opening_move_posted(self):
        """ Returns true if this company has an opening account move and this move is posted."""
        return bool(self.account_opening_move_id) and self.account_opening_move_id.state == 'posted'

    def get_unaffected_earnings_account(self):
        """ Returns the unaffected earnings account for this company, creating one
        if none has yet been defined.
        """
        unaffected_earnings_type = "equity_unaffected"
        account = self.env['account.account'].with_company(self).search([
            *self.env['account.account']._check_company_domain(self),
            ('account_type', '=', unaffected_earnings_type),
        ], limit=1)
        if account:
            return account
        # Do not assume '999999' doesn't exist since the user might have created such an account
        # manually.
        code = 999999
        while self.env['account.account'].with_company(self).with_context(active_test=False).search_count([
            *self.env['account.account']._check_company_domain(self),
            ('code', '=', str(code)),
        ], limit=1):
            code -= 1
        return self.env['account.account']._load_records([
            {
                'xml_id': f"account.{self.id!s}_unaffected_earnings_account",
                'values': {
                              'code': str(code),
                              'name': _('Profit or Loss Appropriation'),
                              'account_type': unaffected_earnings_type,
                              'company_ids': [Command.link(self.id)],
                          },
                'noupdate': True,
            }
        ])

    def _update_opening_move(self, to_update):
        """ Create or update the opening move for the accounts passed as parameter.

        :param to_update:   A dictionary mapping each account with a tuple (debit, credit).
                            A separated opening line is created for both fields. A None value on debit/credit means the corresponding
                            line will not be updated.
        """
        self.ensure_one()

        # Don't allow to modify the opening move if not in draft.
        opening_move = self.account_opening_move_id
        if opening_move and opening_move.state != 'draft':
            raise UserError(_(
                'You cannot import the "openning_balance" if the opening move (%s) is already posted. \
                If you are absolutely sure you want to modify the opening balance of your accounts, reset the move to draft.',
                self.account_opening_move_id.name,
            ))

        def del_lines(lines):
            nonlocal open_balance
            for line in lines:
                open_balance -= line.balance
                yield Command.delete(line.id)

        def update_vals(account, side, balance, balancing=False):
            nonlocal open_balance
            corresponding_lines = corresponding_lines_per_account[account, side]
            currency = account.currency_id or self.currency_id
            amount_currency = balance if balancing else self.currency_id._convert(balance, currency, date=conversion_date)
            open_balance += balance
            if self.currency_id.is_zero(balance):
                yield from del_lines(corresponding_lines)
            elif corresponding_lines:
                line_to_update = corresponding_lines[0]
                open_balance -= line_to_update.balance
                yield Command.update(line_to_update.id, {
                    'balance': balance,
                    'amount_currency': amount_currency,
                })
                yield from del_lines(corresponding_lines[1:])
            else:
                yield Command.create({
                    'name': _("Automatic Balancing Line") if balancing else _("Opening balance"),
                    'account_id': account.id,
                    'balance': balance,
                    'amount_currency': amount_currency,
                    'currency_id': currency.id,
                })

        # Decode the existing opening move.
        corresponding_lines_per_account = defaultdict(lambda: self.env['account.move.line'])
        corresponding_lines_per_account.update(opening_move.line_ids.grouped(lambda line: (
            line.account_id,
            'debit' if line.balance > 0.0 or line.amount_currency > 0.0 else 'credit',
        )))

        # Update the opening move's lines.
        balancing_account = self.get_unaffected_earnings_account()
        open_balance = (
            sum(corresponding_lines_per_account[balancing_account, 'credit'].mapped('credit'))
            - sum(corresponding_lines_per_account[balancing_account, 'debit'].mapped('debit'))
        )
        commands = []
        move_values = {'line_ids': commands}
        if opening_move:
            conversion_date = opening_move.date
        else:
            move_values.update(self._get_default_opening_move_values())
            conversion_date = move_values['date']
        for account, (debit, credit) in to_update.items():
            if debit is not None:
                commands.extend(update_vals(account, 'debit', debit))
            if credit is not None:
                commands.extend(update_vals(account, 'credit', -credit))

        commands.extend(update_vals(balancing_account, 'debit', max(-open_balance, 0), balancing=True))
        commands.extend(update_vals(balancing_account, 'credit', -max(open_balance, 0), balancing=True))

        # Nothing to do.
        if not commands:
            return

        if opening_move:
            opening_move.write(move_values)
        else:
            self.account_opening_move_id = self.env['account.move'].create(move_values)

    def action_save_onboarding_sale_tax(self):
        """ Set the onboarding step as done """
        self.env['onboarding.onboarding.step'].action_validate_step('account.onboarding_onboarding_step_sales_tax')

    def action_save_onboarding_company_data(self):
        self.ensure_one()
        if self.street:
            ref = 'account.onboarding_onboarding_step_company_data'
            self.env['onboarding.onboarding.step'].with_company(self).action_validate_step(ref)
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    def get_chart_of_accounts_or_fail(self):
        account = self.env['account.account'].search(self.env['account.account']._check_company_domain(self), limit=1)
        if len(account) == 0:
            action = self.env.ref('account.action_account_config')
            msg = _(
                "We cannot find a chart of accounts for this company, you should configure it. \n"
                "Please go to Account Configuration and select or install a fiscal localization.")
            raise RedirectWarning(msg, action.id, _("Go to the configuration panel"))
        return account

    def install_l10n_modules(self):
        if self.env.context.get('chart_template_load'):
            # No automatic install during the loading of a chart_template
            return False
        if res := super().install_l10n_modules():
            env = self.env
            for company in self.filtered(lambda c: c.country_id and not c.chart_template):
                template_code = company.parent_id.chart_template or self.env['account.chart.template']._guess_chart_template(company.country_id)
                if template_code != 'generic_coa':
                    @self.env.cr.precommit.add
                    def try_loading(template_code=template_code, company=company):
                        company = env['res.company'].browse(company.id)
                        # A chart template may have been loaded since, e.g. when the country was set by `_load`
                        if not company.chart_template:
                            env['account.chart.template'].try_loading(template_code, company)
        return res

    def _existing_accounting(self) -> bool:
        """Return True iff some accounting entries have already been made for the current company."""
        self.ensure_one()
        child_company_ids = self.sudo().with_context(active_test=False).search([('id', 'child_of', self.id)]).ids
        return bool(self.env['account.move.line'].sudo().search_count([('company_id', 'in', child_company_ids)], limit=1))

    def _get_legal_entity_company(self):
        """ Return the legal company of self.

        A branch without a Tax ID, or with the same one as its parent, is a logical branch: it has no legal existence
        of its own and operates under the legal entity of its parent. A branch with a Tax ID of its own is a legal
        branch, its own legal entity. Without any Tax ID in the hierarchy, the legal entity is the root company.

        Example::

            - main company ; vat = 123          -> main company
                - branch 1                      -> main company
                    - branch 1_1 ; vat = 123    -> main company
                - branch 2 ; vat = 456          -> branch 2
                    - branch 2_1                -> branch 2
        """
        self.ensure_one()
        companies = self.sudo().parent_ids[::-1]  # self first, up to the root
        # a single country for the whole hierarchy: a branch without a country, or in another one, normalizes the Tax ID
        # of its parent like its parent does
        country_code = next((company.country_code for company in companies if company.country_code), '')
        main_company, main_tax_id = self.env['res.company'], None
        for company in companies.filtered('has_vat'):
            # the compact number, whatever the formatting or the country prefix of the Tax ID
            tax_id = split_vat(company.vat, country_code)[1]
            if main_company and tax_id != main_tax_id:
                break
            main_company, main_tax_id = company, tax_id
        return main_company.with_env(self.env) or self.root_id

    def _chart_template_selection(self):
        return self.env['account.chart.template']._select_chart_template(self.country_id)

    @api.model
    def _action_check_hash_integrity(self):
        return self.env.ref('account.action_report_account_hash_integrity').report_action(self.id)

    def _check_hash_integrity(self):
        """Checks that all hashed moves have still the same data as when they were hashed
        and raises an error with the result.
        """
        if not self.env.user.has_group('account.group_account_user'):
            raise UserError(_('Please contact your accountant to print the Hash integrity result.'))

        journals = self.env['account.journal'].search(self.env['account.journal']._check_company_domain(self))
        results = []

        for journal in journals:
            restricted_by_hash_table_flag = 'V' if journal.restrict_mode_hash_table else 'X'
            # We need the `sudo()` to ensure that all the moves are searched, no matter the user's access rights.
            # This is required in order to generate consistent hashes.
            # It is not an issue, since the data is only used to compute a hash and not to return the actual values.
            query = self.env['account.move'].sudo()._search(
                domain=[
                    ('journal_id', '=', journal.id),
                    ('inalterable_hash', '!=', False),
                ],
                order="secure_sequence_number ASC NULLS LAST, sequence_prefix, sequence_number ASC",
            )
            prefix2result = defaultdict(lambda: {
                'first_move': self.env['account.move'],
                'last_move': self.env['account.move'],
                'corrupted_move': self.env['account.move'],
            })
            last_move = self.env['account.move']
            self.env.execute_query(SQL("DECLARE hashed_moves CURSOR FOR %s", query.select()))
            while move_ids := self.env.execute_query(SQL("FETCH %s FROM hashed_moves", INTEGRITY_HASH_BATCH_SIZE)):
                self.env.invalidate_all()
                moves = self.env['account.move'].browse(move_id[0] for move_id in move_ids)
                if not moves and not last_move:
                    results.append({
                        'journal_name': journal.name,
                        'restricted_by_hash_table': restricted_by_hash_table_flag,
                        'status': 'no_data',
                        'msg_cover': _('There is no journal entry flagged for accounting data inalterability yet.'),
                    })
                    continue

                current_hash_version = 1
                for move in moves:
                    prefix_result = prefix2result[move.sequence_prefix]
                    if prefix_result['corrupted_move']:
                        continue
                    previous_move = prefix_result['last_move'] if not move.secure_sequence_number else last_move
                    previous_hash = previous_move.inalterable_hash or ""
                    computed_hash = move.with_context(hash_version=current_hash_version)._calculate_hashes(previous_hash)[move]
                    while move.inalterable_hash != computed_hash and current_hash_version < MAX_HASH_VERSION:
                        current_hash_version += 1
                        computed_hash = move.with_context(hash_version=current_hash_version)._calculate_hashes(previous_hash)[move]
                    if move.inalterable_hash != computed_hash:
                        prefix_result['corrupted_move'] = move
                        continue
                    if not prefix_result['first_move']:
                        prefix_result['first_move'] = move
                    prefix_result['last_move'] = move
                    last_move = move

            self.env.execute_query(SQL("CLOSE hashed_moves"))

            for prefix, prefix_result in prefix2result.items():
                if corrupted_move := prefix_result['corrupted_move']:
                    results.append({
                        'restricted_by_hash_table': restricted_by_hash_table_flag,
                        'journal_name': f"{journal.name} ({prefix}...)",
                        'status': 'corrupted',
                        'msg_cover': _(
                            "Corrupted data on journal entry with id %(id)s (%(name)s).",
                            id=corrupted_move.id,
                            name=corrupted_move.name,
                        ),
                    })
                else:
                    results.append({
                        'restricted_by_hash_table': restricted_by_hash_table_flag,
                        'journal_name': f"{journal.name} ({prefix}...)",
                        'status': 'verified',
                        'msg_cover': _("Entries are correctly hashed"),
                        'first_move_name': prefix_result['first_move'].name,
                        'first_hash': prefix_result['first_move'].inalterable_hash,
                        'first_move_date': format_date(self.env, prefix_result['first_move'].date),
                        'last_move_name': prefix_result['last_move'].name,
                        'last_hash': prefix_result['last_move'].inalterable_hash,
                        'last_move_date': format_date(self.env, prefix_result['last_move'].date),
                    })

        return {
            'results': results,
            'printing_date': format_date(self.env, fields.Date.context_today(self)),
        }

    @api.model
    def _with_locked_records(self, records, allow_raising=True):
        """ To avoid sending the same records multiple times from different transactions,
        we use this generic method to lock the records passed as parameter.

        :param records: The records to lock.
        :return: Whether we have locked all records (if there were records to lock)
        """
        # TODO deprecate and use lock_for_update directly
        try:
            records.lock_for_update()
        except LockError:
            if not allow_raising:
                return False
            raise UserError(_("Some documents are being sent by another process already."))
        return True

    def compute_fiscalyear_dates(self, current_date):
        """
        Returns the dates of the fiscal year containing the provided date for this company.

        :return: ``{'date_from': ..., 'date_to': ...}``
        """
        self.ensure_one()
        date_from, date_to = date_utils.get_fiscal_year(current_date, day=self.fiscalyear_last_day, month=int(self.fiscalyear_last_month))
        return {'date_from': date_from, 'date_to': date_to}

    @api.depends('country_id', 'account_fiscal_country_id')
    def _compute_company_vat_placeholder(self):
        for company in self:
            expected_vat = ''
            if company.country_id or company.account_fiscal_country_id:
                expected_vat = _ref_vat.get(
                    (company.country_id.code or company.account_fiscal_country_id.code).lower()
                )

            company.company_vat_placeholder = self.env._(expected_vat or '')  # pylint: disable=E8502

    def action_close_stock_valuation(self, at_date=None, auto_post=False, raise_error_if_closed=True, include_accruals=False):
        self.ensure_one()
        at_date = fields.Date.to_date(at_date) or self._get_company_today()
        last_closing_date = self._get_last_closing_move().date
        if last_closing_date and at_date < last_closing_date:
            raise UserError(self.env._('It exists closing entries after the selected date. Cancel them before generate an entry prior to them'))

        accrual_moves = self.env['account.move']
        accrual_data = {}
        if include_accruals:
            accrual_data = self.with_context(tz=self._get_company_tz())._get_accrual_data(date=at_date)
            for vals in accrual_data.values():
                accrual_moves |= vals['move']

        aml_vals_list = self.with_context(allowed_company_ids=self.ids)._action_close_stock_valuation(
            at_date=at_date)

        if not aml_vals_list and not accrual_moves:
            # if we come from cron there might be no move to create for this company, but some for other companies
            if not raise_error_if_closed:
                return
            raise UserError(_("Everything is correctly closed"))

        closing_move = self.env['account.move']
        if aml_vals_list:
            if not self.account_stock_journal_id:
                raise UserError(self.env._("Please set the Journal for Inventory Valuation in the settings."))
            if not self.account_stock_valuation_id:
                raise UserError(self.env._("Please set the Valuation Account for Inventory Valuation in the settings."))

            moves_vals = {
                'journal_id': self.account_stock_journal_id.id,
                'date': at_date,
                'ref': _('Stock Closing as of %(date)s', date=format_date(self.env, at_date)),
                'inventory_closing': True,
                'line_ids': [Command.create(aml_vals) for aml_vals in aml_vals_list],
                'company_id': self.id,
                **self._get_closing_move_extra_vals(at_date),
            }
            closing_move = self.env['account.move'].create(moves_vals)
            if auto_post:
                closing_move.with_context(tz=self._get_company_tz())._post()

        list_view = self.env.ref('account.account_move_view_list_stock_closing', raise_if_not_found=False)
        return (closing_move | accrual_moves)._get_records_action(
            name=_("Journal Items"),
            views=[(list_view and list_view.id, "list"), (False, "form")],
        )

    def _get_accrual_candidate_lines(self, date=False):
        """ Hook overridden by purchase / sale.

        :return: a dict mapping each accrual section ('bill_to_receive', 'billed_not_received',
                 'invoice_to_be_issued', 'invoiced_not_delivered' — see `accrual_labels` in
                 `account.stock.valuation.report._format_accrual_data`, and `account.accrued.orders.wizard`'s
                 `accrual_type` selection) to its candidate order lines.
        """
        return {}

    def _get_accrual_data(self, date=False, post=True):
        """ Create (and post unless `post` is False) the accrual entry for every accrual
        section with something to accrue as of `date`.

        :return: dict mapping each accrual section to {'move', 'cogs_vals', 'inventory_vals', 'accrual_vals'}.
        """
        self.ensure_one()
        accrual_entry_date = date or fields.Date.context_today(self)
        accrual_data = {}
        for accrual_type, candidate_lines in self._get_accrual_candidate_lines(date=date).items():
            if not candidate_lines:
                continue
            wizard = self.env['account.accrued.orders.wizard'].with_context(
                active_model=candidate_lines._name,
                active_ids=candidate_lines.ids,
                accrual_entry_date=fields.Date.to_string(accrual_entry_date),
                accrual_allow_mixed_currencies=True,
            ).new({
                'company_id': self.id,
                'date': accrual_entry_date,
                'accrual_type': accrual_type,
            })
            if post:
                move_vals, __, __ = wizard._compute_move_vals()
                all_line_ids = move_vals['line_ids']
                if not all_line_ids or any(
                    not vals.get('account_id') for _, __, vals in all_line_ids
                ):
                    continue
            cogs_vals_list, cogs_counterpart_vals_list = wizard._get_accrual_pending_cogs_vals(
                candidate_lines, accrual_entry_date)

            def _balance_vals(vals_list):
                return [{'account_id': vals['account_id'], 'balance': vals['debit'] - vals['credit']} for vals in vals_list]

            entry = {
                'move': self.env['account.move'],
                'cogs_vals': _balance_vals(cogs_vals_list + cogs_counterpart_vals_list),
                'inventory_vals': _balance_vals(cogs_vals_list),
                'accrual_vals': _balance_vals(cogs_counterpart_vals_list),
            }
            if post:
                action = wizard.create_entries(auto_post=True)
                entry['move'] = self.env['account.move'].search(action['domain'])

            accrual_data[accrual_type] = entry
        return accrual_data

    def get_inventory_value(self, at_date=None):
        """ Current inventory value, i.e. what the products physically on hand are worth.

        Simple approximation used when the stock module isn't installed: quantity on hand
        times current (moving average) cost. When `at_date` is given, the quantity is
        reconstructed by undoing, from the current `qty_available`, the effect of every
        posted invoice/bill line dated after `at_date`.
        Overridden by `stock_account` to use the real valuation computed from stock moves/quants.
        """
        self.ensure_one()
        accounts_by_product = self.with_context(prefetch_fields=False)._get_accounts_by_product(at_date)

        qty_variation_by_product = defaultdict(float)
        if at_date:
            base_domain = [
                ('product_id', 'in', [product.id for product in accounts_by_product]),
                ('display_type', '=', 'product'),
                ('parent_state', '=', 'posted'),
                ('company_id', '=', self.id),
                ('date', '>', at_date),
            ]
            for move_types, sign in (
                (('out_invoice', 'in_refund'), -1),
                (('in_invoice', 'out_refund'), 1),
            ):
                groups = self.env['account.move.line']._read_group(
                    base_domain + [('move_type', 'in', move_types)],
                    ['product_id', 'product_uom_id'],
                    ['quantity:sum'],
                )
                for product, uom, quantity in groups:
                    qty = quantity if uom == product.uom_id else uom._compute_quantity(quantity, product.uom_id)
                    qty_variation_by_product[product] += sign * qty

        value_by_account = defaultdict(float)
        for product, accounts in accounts_by_product.items():
            account = accounts['valuation']
            if not account:
                continue
            qty = product.qty_available - qty_variation_by_product[product]
            value_by_account[account] += qty * product.standard_price
        return value_by_account

    def get_inventory_accounting_value(self, at_date=None):
        self.ensure_one()
        categ_accounts = self.env['product.category'].with_company(self).search_fetch(
            domain=[('property_stock_valuation_account_id', '!=', False)],
            field_names=['property_stock_valuation_account_id'],
        ).property_stock_valuation_account_id
        stock_valuation_accounts = self.account_stock_valuation_id | categ_accounts
        if not stock_valuation_accounts:
            return {}
        domain = Domain([
            ('account_id', 'in', stock_valuation_accounts.ids),
            ('company_id', '=', self.id),
            ('parent_state', '=', 'posted'),
        ])
        if at_date:
            domain &= Domain([('date', '<=', at_date)])
        return dict(self.env['account.move.line']._read_group(
            domain,
            ['account_id'],
            ['balance:sum'],
            having=[('balance:sum', '!=', 0.0)],
        ))

    def _action_close_stock_valuation(self, at_date=None):
        aml_vals_list = self._get_closing_move_extra_aml_vals(at_date)
        vals_list = self._get_stock_valuation_account_vals(at_date, aml_vals_list)
        if vals_list:
            aml_vals_list += vals_list

        vals_list = self._get_continental_realtime_variation_vals(at_date, aml_vals_list)
        if vals_list:
            aml_vals_list += vals_list
        return aml_vals_list

    @api.model
    def _cron_post_stock_valuation(self):
        companies = self.env['res.company'].search([
            ('inventory_period', 'in', ['daily', 'monthly']),
            ('inventory_valuation', '!=', 'real_time'),
        ])
        for company in companies:
            today = company._get_company_today()
            if company.inventory_period == 'monthly' and today != today + relativedelta(day=31):
                continue
            company.action_close_stock_valuation(auto_post=True, raise_error_if_closed=False)

    def _get_inventory_valuation_products_domain(self):
        return [('is_storable', '=', True)]

    def _get_inventory_valuation_products(self, date):
        """ Products holding inventory value, to include in the valuation report."""
        self.ensure_one()
        return self.env['product.product'].sudo().with_company(self).search(
            self._get_inventory_valuation_products_domain()
        )

    def _get_accounts_by_product(self, at_date=None):
        products = self._get_inventory_valuation_products(at_date)

        accounts_by_product = {}
        for product in products:
            accounts = product._get_product_accounts()
            accounts_by_product[product] = {
                'valuation': accounts['stock_valuation'],
                'variation': accounts.get('stock_variation'),
                'expense': accounts['expense'],
            }
        return accounts_by_product

    def _get_extra_balance(self, vals_list=None):
        extra_balance = defaultdict(float)
        if not vals_list:
            return extra_balance
        for vals in vals_list:
            extra_balance[vals['account_id']] += vals['balance']
        return extra_balance

    def _get_stock_valuation_account_vals(self, at_date=None, extra_aml_vals_list=None):
        extra_initial_balance = self._get_extra_balance(extra_aml_vals_list)

        if 'inventory_data' in self.env.context:
            inventory_data = self.env.context.get('inventory_data')
        else:
            inventory_data = self.get_inventory_value(at_date)
        accounting_data = self.get_inventory_accounting_value(at_date)

        amls_vals_list = []
        accounts = inventory_data.keys() | accounting_data.keys()
        for account in accounts:
            account_variation = account.account_stock_variation_id
            if not account_variation:
                account_variation = self.expense_account_id
            if not account_variation:
                continue
            balance = inventory_data.get(account, 0) - accounting_data.get(account, 0)
            balance -= extra_initial_balance.get(account.id, 0)

            if self.currency_id.is_zero(balance):
                continue

            amls_vals = self._prepare_inventory_aml_vals(
                account,
                account_variation,
                balance,
                _('Closing: Stock Variation Global for company [%(company)s]', company=self.display_name),
            )
            amls_vals_list += amls_vals

        return amls_vals_list

    def _get_continental_realtime_variation_vals(self, at_date=None, extra_aml_vals_list=None):
        """ In continental perpetual the inventory variation is never posted.
        This method compute the variation for a period and post it.
        """
        extra_balance = self._get_extra_balance(extra_aml_vals_list)

        fiscal_year_date_from = self.compute_fiscalyear_dates(self._get_company_today())['date_from']

        amls_vals_list = []
        accounting_data_today = self.get_inventory_accounting_value()
        accounting_data_last_period = self.get_inventory_accounting_value(at_date=fiscal_year_date_from)

        accounts = [
            account for account in accounting_data_today.keys() | accounting_data_last_period.keys()
            if account.account_stock_variation_id and account.account_stock_expense_id
        ]
        variation_accounts = self.env['account.account'].union([account.account_stock_variation_id for account in accounts])

        current_balance_domain = Domain([
            ('account_id', 'in', variation_accounts.ids),
            ('company_id', '=', self.id),
            ('parent_state', '=', 'posted'),
        ])
        if at_date:
            current_balance_domain &= Domain([('date', '<=', at_date)])
        existing_balance_by_account = dict(self.env['account.move.line']._read_group(
            current_balance_domain, ['account_id'], ['balance:sum'],
        ))

        for account in accounts:
            variation_acc = account.account_stock_variation_id
            expense_acc = account.account_stock_expense_id

            balance_today = accounting_data_today.get(account, 0) - extra_balance.get(account.id, 0)
            balance_last_period = accounting_data_last_period.get(account, 0)
            balance_over_period = balance_today - balance_last_period
            balance_over_period += existing_balance_by_account.get(variation_acc, 0)

            if self.currency_id.is_zero(balance_over_period):
                continue

            amls_vals = self._prepare_inventory_aml_vals(
                expense_acc,
                variation_acc,
                balance_over_period,
                _('Closing: Stock Variation Over Period'),
            )
            amls_vals_list += amls_vals

        return amls_vals_list

    def _prepare_inventory_aml_vals(self, debit_acc, credit_acc, balance, ref):
        return [{
            'account_id': credit_acc.id,
            'name': ref,
            'balance': -balance,
        }, {
            'account_id': debit_acc.id,
            'name': ref,
            'balance': balance,
        }]

    def use_stock_account(self):
        """ Whether real/physical stock valuation is available (independent of the accounting
        data). Not applicable without the stock module. Overridden by `stock_account`.
        """
        return False

    def _get_closing_move_extra_aml_vals(self, at_date):
        """ Extra debit/credit vals already accounted for elsewhere, to pass along to the stock
        variation computations so they aren't double-counted (e.g. location-to-location
        reclassification entries). Not applicable without the stock module. Overridden by
        `stock_account`. """
        return []

    def _get_closing_move_extra_vals(self, at_date):
        """ Extra values for the closing move. Not applicable without the stock module. Overridden
        by `stock_account`. """
        return {}

    def _get_closing_date_field(self):
        """ Name of the field on the closing move holding its date. Overridden by
        `stock_account`, which needs the exact instant (`closing_datetime`) rather than
        just the day (`date`). """
        return 'date'

    def _get_last_closing_move(self):
        self.ensure_one()
        date_field = self._get_closing_date_field()
        return self.env['account.move'].search_fetch([
            ('inventory_closing', '=', True),
            ('state', '=', 'posted'),
            ('company_id', '=', self.id),
        ], [date_field], limit=1, order=f'{date_field} desc, id desc')

    def _get_last_closing_date(self):
        # Approximated to the last moment of the day: comparing dates is enough here.
        closing = self._get_last_closing_move()
        if not closing:
            return False
        value = closing[self._get_closing_date_field()]
        if isinstance(value, datetime):
            return value
        return datetime.combine(value, time.max)

    def _get_or_create_chart_template_record(self, model, xmlid, chart_template_data=None):
        self.ensure_one()
        ChartTemplate = self.env['account.chart.template'].with_company(self)
        record = ChartTemplate.ref(xmlid, raise_if_not_found=False) or self.env[model]
        if record or not self.chart_template:
            return record
        if not chart_template_data:
            chart_template_data = ChartTemplate._get_chart_template_data(self.chart_template)
        record_data = chart_template_data[model].get(xmlid)
        if not record_data:
            return record
        created_records = ChartTemplate._load_data({model: {xmlid: record_data}}) or {}
        return created_records.get(model) or self.env[model]
