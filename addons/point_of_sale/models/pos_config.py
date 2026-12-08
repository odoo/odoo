# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from collections import defaultdict
from datetime import datetime, timedelta
from uuid import uuid4

from babel.dates import format_date

import odoo.release
from odoo import SUPERUSER_ID, Command, _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain
from odoo.http import request
from odoo.http.session import STORED_SESSION_BYTES
from odoo.tools import SQL, convert
from odoo.tools.misc import get_lang

# WebRTC signaling
WEBRTC_MAX_SIGNAL_SIZE = 64 * 1024
WEBRTC_MAX_MESSAGE_SIZE = 1024 * 1024
WEBRTC_MAX_CANDIDATES = 20
WEBRTC_CANDIDATE_KEYS = {"candidate", "sdpMid", "sdpMLineIndex", "usernameFragment"}
WEBRTC_MAX_EXCLUDED = 100
WEBRTC_MAX_ID_LENGTH = 64

DEFAULT_LIMIT_LOAD_PRODUCT = 5000
DEFAULT_LIMIT_LOAD_PARTNER = 100


class PosConfig(models.Model):
    _name = 'pos.config'
    _inherit = ['pos.bus.mixin', 'pos.load.mixin']
    _description = 'Point of Sale Configuration'
    _check_company_auto = True

    def _default_sale_journal(self):
        return self.env['account.journal']._ensure_company_account_journal()

    def _default_closing_journal(self):
        return self.env['account.journal']._ensure_company_closing_journal()

    def _default_invoice_journal(self):
        return self.env['account.journal'].search([
            *self.env['account.journal']._check_company_domain(self.env.company),
            ('type', '=', 'sale'),
        ], limit=1)

    def _default_payment_methods(self):
        """ Should only default to payment methods that are compatible to this config's company and currency.
        """
        domain = [
            *self.env['pos.payment.method']._check_company_domain(self.env.company),
            ('type', 'in', ['cash', 'bank']),
            '|',
                ('journal_id', '=', False),
                ('journal_id.currency_id', 'in', (False, self.env.company.currency_id.id)),
        ]
        non_cash_pm = self.env['pos.payment.method'].search(domain + [('type', '!=', 'cash')])
        available_cash_pm = self.env['pos.payment.method'].search(domain + [('type', '=', 'cash'),
                                                                            ('config_ids', '=', False)], limit=1)
        if not (non_cash_pm or available_cash_pm):
            _dummy, payment_methods = self._create_journal_and_payment_methods()
            return self.env['pos.payment.method'].browse(payment_methods)
        return non_cash_pm | available_cash_pm

    def _get_group_pos_manager(self):
        return self.env.ref('point_of_sale.group_pos_manager')

    def _get_group_pos_user(self):
        return self.env.ref('point_of_sale.group_pos_user')

    def _get_default_tip_product(self):
        tip_product_id = self.env.ref("point_of_sale.product_product_tip", raise_if_not_found=False)
        if not tip_product_id or (tip_product_id.sudo().company_id and tip_product_id.sudo().company_id != self.env.company):
            tip_product_id = self.env['product.product'].search([('default_code', '=', 'TIPS')], limit=1)
        return tip_product_id

    def _default_partner(self):
        return self.sudo()._get_or_create_default_partner()

    name = fields.Char(string='Point of Sale', required=True, translate=True, help="An internal identification of the point of sale.")
    preparation_printer_ids = fields.Many2many('pos.printer', 'pos_config_printer_rel', 'config_id', 'printer_id', string="Preparation Printers", domain=[('use_type', '=', 'preparation')])
    receipt_printer_ids = fields.Many2many('pos.printer', 'pos_config_receipt_printer_rel', 'config_id', 'printer_id', string="Receipt Printers", domain=[('use_type', '=', 'receipt')])
    use_order_printer = fields.Boolean('Order Printer')
    is_installed_account_accountant = fields.Boolean(string="Is the Full Accounting Installed",
        compute="_compute_is_installed_account_accountant")
    journal_id = fields.Many2one(
        'account.journal', string='Point of Sale Journal',
        domain=[('type', '=', 'sale')],
        check_company=True,
        help="Journal used for customer invoices and refunds credit notes. ",
        default=_default_sale_journal,
        ondelete='restrict')
    closing_journal_id = fields.Many2one(
        'account.journal', string='Closing Journal',
        domain=[('type', '=', 'sale')],
        required=True,
        check_company=True,
        help="Journal used specifically for PoS session closing and reverse entries",
        compute='_compute_closing_journal_id', store=True, readonly=False, precompute=True,
        ondelete='restrict')
    default_partner_id = fields.Many2one(
        'res.partner',
        string='Default Customer',
        help="The default customer used in PoS session closing",
        required=True,
        default=_default_partner,
        check_company=True)
    session_closing_mode = fields.Selection(
        [('daily', 'Daily'), ('closing', 'At closing')],
        string='Closing Mode',
        default='daily',
        readonly=True,
    )
    session_closing_daily_hour = fields.Float(
        string='Daily Closing Hour',
        default=4.0,
        help="The hour at which the session will be automatically closed when the closing mode is set to 'Daily'.",
    )
    currency_id = fields.Many2one('res.currency', compute='_compute_currency', store=True, compute_sudo=True, string="Currency")
    order_seq_id = fields.Many2one('ir.sequence', string='Order Sequence', readonly=True, copy=False)
    order_backend_seq_id = fields.Many2one('ir.sequence', string='Order Backend Sequence', readonly=True, copy=False)
    order_line_seq_id = fields.Many2one('ir.sequence', string='Order Line Sequence', readonly=True, copy=False)
    device_seq_id = fields.Many2one('ir.sequence', string='Device Sequence', readonly=True, copy=False)
    iface_big_scrollbars = fields.Boolean('Large Scrollbars', help='For imprecise industrial touchscreens.')
    iface_group_by_categ = fields.Boolean("Group products by categories", help='Display products grouped by categories.')
    iface_print_auto = fields.Boolean(string='Automatic Receipt Printing', default=False,
        help='The receipt will automatically be printed at the end of each order.')
    iface_tax_included = fields.Selection([('subtotal', 'Tax-Excluded Price'), ('total', 'Tax-Included Price')], string="Tax Display", default='total', required=True)
    iface_available_categ_ids = fields.Many2many('pos.category', string='Available PoS Product Categories',
        help='The point of sale will only display products which are within one of the selected category trees. If no category is specified, all available products will be shown')
    customer_display_bg_img = fields.Image(string='Background Image', max_width=1920, max_height=1920)
    customer_display_bg_img_name = fields.Char(string='Background Image Name')
    restrict_price_control = fields.Boolean(string='Restrict Price Modifications to Managers',
        help="Only users with Manager access rights for PoS app can modify the product prices on orders.")
    is_margins_costs_accessible_to_every_user = fields.Boolean(string='Margins & Costs', default=False,
        help='When disabled, only PoS manager can view the margin and cost of product among the Product info.')
    cash_control = fields.Boolean(string='Advanced Cash Control', compute='_compute_cash_control', help="Check the amount of the cashbox at opening and closing.")
    set_maximum_difference = fields.Boolean('Set Maximum Difference', help="Set a maximum difference allowed between the expected and counted money during the closing of the session.")
    receipt_header = fields.Text(string='Receipt Header', help="A short text that will be inserted as a header in the printed receipt.")
    receipt_footer = fields.Text(string='Receipt Footer', help="A short text that will be inserted as a footer in the printed receipt.")
    basic_receipt = fields.Boolean(string='Gift Receipt', help="Print gift ticket without prices. Can be used for gifts.")
    active = fields.Boolean(default=True)
    uuid = fields.Char(readonly=True, default=lambda self: str(uuid4()), copy=False,
        help='A globally unique identifier for this pos configuration, used to prevent conflicts in client-generated data.')
    session_ids = fields.One2many('pos.session', 'config_id', string='Sessions')
    current_session_id = fields.Many2one('pos.session', compute='_compute_current_session', string="Current Session", search='_search_current_session')
    current_session_state = fields.Char(compute='_compute_current_session')
    current_cash_register_balance = fields.Float(compute='_compute_current_cash_register_balance', string="Cash Register")
    last_session_closing_date = fields.Date(compute='_compute_last_session')
    pos_session_username = fields.Char(compute='_compute_current_session_user')
    pos_session_state = fields.Char(compute='_compute_current_session_user')
    pos_session_duration = fields.Char(compute='_compute_current_session_user')
    pricelist_id = fields.Many2one('product.pricelist', string='Default Pricelist',
        help="The pricelist used if no customer is selected or if the customer has no Sale Pricelist configured if any.")
    available_pricelist_ids = fields.Many2many('product.pricelist', string='Available Pricelists',
        help="Make several pricelists available in the Point of Sale. You can also apply a pricelist to specific customers from their contact form (in Sales tab). To be valid, this pricelist must be listed here as an available pricelist. Otherwise the default pricelist will apply.")
    company_id = fields.Many2one('res.company', string='Company', required=True, index=True, default=lambda self: self.env.company)
    group_pos_manager_id = fields.Many2one('res.groups', string='Point of Sale Manager Group', default=_get_group_pos_manager,
        help='This field is there to pass the id of the pos manager group to the point of sale client.')
    group_pos_user_id = fields.Many2one('res.groups', string='Point of Sale User Group', default=_get_group_pos_user,
        help='This field is there to pass the id of the pos user group to the point of sale client.')
    iface_tipproduct = fields.Boolean(string="Product tips")
    tip_product_id = fields.Many2one('product.product', string='Tip Product', default=_get_default_tip_product, help="This product is used as reference on customer receipts.")
    set_tip_after_payment = fields.Boolean('Set Tip After Payment', help="Adjust the amount authorized by payment terminals to add a tip after the customers left or at the end of the day.")
    tip_percentage_1 = fields.Integer(string='Tip Percentage 1', default=15)
    tip_percentage_2 = fields.Integer(string='Tip Percentage 2', default=20)
    tip_percentage_3 = fields.Integer(string='Tip Percentage 3', default=25)
    fiscal_position_ids = fields.Many2many('account.fiscal.position', string='Fiscal Positions', help='This is useful for restaurants with onsite and take-away services that imply specific tax rates.')
    default_fiscal_position_id = fields.Many2one('account.fiscal.position', string='Default Fiscal Position')
    default_bill_ids = fields.Many2many('pos.bill', string="Coins/Bills")
    use_pricelist = fields.Boolean("Use a pricelist.")
    use_presets = fields.Boolean("Use Presets")
    default_preset_id = fields.Many2one('pos.preset', string='Default Preset')
    available_preset_ids = fields.Many2many('pos.preset', string='Available Presets')
    tax_regime_selection = fields.Boolean("Tax Regime Selection value")
    limit_categories = fields.Boolean("Restrict Categories")
    module_pos_restaurant = fields.Boolean("Is a Bar/Restaurant")
    module_pos_avatax = fields.Boolean("AvaTax PoS Integration", help="Use automatic taxes mapping with Avatax in PoS")
    module_pos_discount = fields.Boolean("Global Discounts")
    module_pos_appointment = fields.Boolean("Online Booking")
    module_pos_deposit = fields.Boolean("Deposit Management")
    use_header_or_footer = fields.Boolean("Custom Header & Footer")
    module_pos_hr = fields.Boolean(help="Show employee login screen")
    amount_authorized_diff = fields.Float('Amount Authorized Difference',
        help="This field depicts the maximum difference allowed between the ending balance and the theoretical cash when "
             "closing a session, for non-POS managers. If this maximum is reached, the user will have an error message at "
             "the closing of his session saying that he needs to contact his manager.")
    payment_method_ids = fields.Many2many(
        comodel_name='pos.payment.method',
        string='Payment Methods',
        bypass_search_access=True,
        default=lambda self: self._default_payment_methods(),
        check_company=True,
        copy=False,
    )
    company_has_template = fields.Boolean(string="Company has chart of accounts", compute="_compute_company_has_template")
    current_user_id = fields.Many2one('res.users', string='Current Session Responsible', compute='_compute_current_session_user')
    rounding_method = fields.Many2one('account.cash.rounding', string="Rounding Method")
    cash_rounding = fields.Boolean(string="Total Rounding")
    only_round_cash_method = fields.Boolean(string="Only apply rounding on cash")
    has_active_session = fields.Boolean(compute='_compute_current_session')
    manual_discount = fields.Boolean(string="Line Discounts", default=True)
    auto_validate_electronic_payment = fields.Boolean(default=True, help="Automatically validates orders paid with an electronic payment (terminals, qr codes, ...).")
    trusted_config_ids = fields.Many2many("pos.config", relation="pos_config_trust_relation", column1="is_trusting",
                                          column2="is_trusted", string="Trusted Point of Sale Configurations",
                                          ui_domain="[('company_id', '=', company_id)]")
    access_token = fields.Char("Access Token", default=lambda self: uuid4().hex[:16])
    show_product_images = fields.Boolean(string="Show Product Images", help="Show product images in the Point of Sale interface.", default=True)
    show_category_images = fields.Boolean(string="Show Category Images", help="Show category images in the Point of Sale interface.", default=True)
    note_ids = fields.Many2many('pos.note', string='Note Models', help='The predefined notes of this point of sale.')
    module_pos_sms = fields.Boolean(string="SMS Enabled", help="Activate SMS feature for point_of_sale")
    use_closing_entry_by_product = fields.Boolean(
        string='Closing Entry by product',
        help="Display the breakdown of sales lines by product in the automatically generated closing entry.")
    last_data_change = fields.Datetime(string='Last Write Date', readonly=True, compute='_compute_local_data_integrity', store=True)
    fallback_nomenclature_id = fields.Many2one('barcode.nomenclature', string="Fallback Nomenclature")
    use_custom_receipt_info = fields.Boolean(string="Customize info", default=False, help="Fill in if your shop does not have the same info as your company")
    custom_email = fields.Char(string="Email", readonly=False)
    email = fields.Char(string="Receipt email", compute="_compute_custom_info", store=True, readonly=False)
    custom_website = fields.Char(string="Website", readonly=False)
    website = fields.Char(string="Receipt website", compute="_compute_custom_info", store=True, readonly=False)
    custom_receipt_address = fields.Char(string="Address", readonly=False)
    receipt_address = fields.Char(string="Receipt address", compute="_compute_custom_info", store=True, readonly=False)
    custom_logo_name = fields.Char(string='Logo Name')
    custom_logo = fields.Image(string="Logo", readonly=False)
    logo = fields.Image(string="Receipt logo", compute="_compute_custom_info", store=True, readonly=False)
    custom_phone = fields.Char(string="Phone Nb", readonly=False)
    phone = fields.Char(string="Receipt phone", compute="_compute_custom_info", store=True, readonly=False)
    use_fast_payment = fields.Boolean('Fast Payment Validation', help="Enable fast payment methods to validate orders on the product screen.")
    fast_payment_method_ids = fields.Many2many(
        'pos.payment.method', string='Fast Payment Methods', compute="_compute_fast_payment_method_ids", relation='pos_payment_method_config_fast_validation_relation',
        store=True, help="These payment methods will be available for fast payment", readonly=False)
    statistics_for_current_session = fields.Json(string="Session Statistics", compute="_compute_statistics_for_session")
    kanban_dashboard_graph = fields.Text(compute='_kanban_dashboard_graph')
    iface_printbill = fields.Boolean(string='Bill Printing', help="Allows to print the Bill before payment.")
    pos_snooze_ids = fields.One2many('pos.snooze', 'pos_config_id', string='Snoozed Records')
    use_download_invoice = fields.Boolean(
        string='Download Invoice',
        help="Automatically download the invoice PDF when an order is invoiced.",
    )
    welcome_message = fields.Char(string='Customer Message', help="Set the message that will be displayed on the PoS customer display")

    def _get_next_order_refs(self, device_identifier='0'):
        next_number = self.order_backend_seq_id._next()
        year_2_digits = str(datetime.now().year)[-2:]
        return f"{year_2_digits}{device_identifier}-{self.id}-{next_number}", False

    def notify_synchronisation(self, session_id, device_identifier, records={}):
        self._notify_synchronisation(session_id, device_identifier, records)

    def _notify_synchronisation(self, session_id, device_identifier, records={}, deleted_record_ids=None):
        self.ensure_one()
        models = []
        search_params = {}

        for model, ids in records.items():
            models.append(model)
            search_params[model] = {
                'domain': [('id', 'in', ids)],
            }

        if len(models) == 0:
            self._notify('SYNCHRONISATION', {
                'static_records': {},
                'deleted_record_ids': deleted_record_ids,
                'session_id': session_id,
                'device_identifier': device_identifier,
                'records': records,
            })
            return

        static_records = self.current_session_id.load_data({
            'models': models,
            'records': {},
            'search_params': search_params,
            'only_records': True,
        })

        self._notify('SYNCHRONISATION', {
            'static_records': static_records,
            'deleted_record_ids': deleted_record_ids,
            'session_id': session_id,
            'device_identifier': device_identifier,
            'records': records,
        })

        for config in self.trusted_config_ids:
            config._notify('SYNCHRONISATION', {
                'static_records': static_records,
                'session_id': config.current_session_id.id,
                'login_number': 0,
                'records': records,
            })

    def _get_paid_orders_config_domain(self):
        """Domain on pos.order matching configs whose paid orders are visible from this config."""
        self.ensure_one()
        return Domain('config_id', 'in', (self | self.trusted_config_ids).ids)

    def read_config_open_orders(self, domain, record_ids=[]):
        delete_record_ids = {}
        dynamic_records = {}

        for model, dom in domain.items():
            ids = record_ids.get(model, [])
            browsed = self.env[model].browse(ids)

            dynamic_records[model] = self.env[model].search(dom)
            delete_record_ids[model] = browsed.filtered(lambda r: not r.exists()).ids
            # Cancelled orders must be forced deleted from the user interface.
            if model == "pos.order":
                delete_record_ids[model] += browsed.exists().filtered(lambda r: r.state == "cancel").ids

        pos_order_data = dynamic_records.get('pos.order') or self.env['pos.order']
        data = pos_order_data.read_pos_data([], self)

        for key, records in dynamic_records.items():
            fields = self.env[key]._load_pos_data_fields(self)
            ids = list(set(records.ids + [record['id'] for record in data.get(key, [])]))
            dynamic_records[key] = self.env[key].browse(ids).read(fields, load=False)

        for key, value in data.items():
            if key not in dynamic_records:
                dynamic_records[key] = value

        return {
            'dynamic_records': dynamic_records,
            'deleted_record_ids': delete_record_ids,
        }

    @api.model
    def load_pos_data_force_loading(self):
        return True

    @api.model
    def _load_pos_data_domain(self, data):
        return [('id', '=', data['pos.session'].config_id.id)]

    @api.model
    def _load_pos_data_read(self, records, config):
        read_records = super()._load_pos_data_read(records, config)
        if not read_records:
            return read_records

        record = read_records[0]
        record['_server_version'] = {
            'server_version': odoo.release.version,
            'server_version_info': odoo.release.version_info,
            'server_serie': odoo.release.serie,
        }
        record['_base_url'] = config.get_base_url()
        record['_data_server_date'] = self.env.context.get('pos_last_server_date') or self.env.cr.now()
        record['_has_cash_move_perm'] = self.env.user._has_cash_move_permission()
        record['_has_cash_delete_perm'] = self.env.user._has_cash_delete_permission()
        record["_unit_uom_id"] = self.env.ref('uom.product_uom_unit').id
        record['_limited_partner_count'] = config._get_limited_partner_count()

        session = config.current_session_id
        last_opening = config._get_opening_balance() if session else 0.0
        record['_last_opening_balance'] = last_opening

        # Add custom fields for 'formula' taxes.
        # We can ignore data for _load_pos_data_domain since isn't needed in the domain computation of account.tax
        taxes = self.env['account.tax'].search(self.env['account.tax']._load_pos_data_domain({'pos.config': config}))
        product_fields = taxes._eval_taxes_computation_prepare_product_fields()
        record['_product_default_values'] = \
            self.env['account.tax']._eval_taxes_computation_prepare_product_default_values(product_fields)

        if not record['use_pricelist']:
            record['pricelist_id'] = False
        record['_IS_VAT'] = self.env.company.country_id.id in self.env.ref("base.europe").country_ids.ids
        return read_records

    @api.depends('custom_logo', 'custom_phone', 'custom_receipt_address', 'custom_email', 'custom_website', 'company_id', 'use_custom_receipt_info',
                 'company_id.logo', 'company_id.phone', 'company_id.street', 'company_id.city', 'company_id.state_id', 'company_id.zip', 'company_id.email', 'company_id.website')
    def _compute_custom_info(self):
        fields = ['logo', 'phone', 'receipt_address', 'email', 'website']
        for config in self:
            for field in fields:
                config[field] = config[f'custom_{field}'] if config.use_custom_receipt_info and config[f'custom_{field}'] else config.company_id[field]

    @api.depends('payment_method_ids')
    def _compute_fast_payment_method_ids(self):
        for config in self:
            config.fast_payment_method_ids = config.fast_payment_method_ids.filtered(lambda pm: pm.id in config.payment_method_ids.ids)
            if not config.fast_payment_method_ids:
                config.use_fast_payment = False

    @api.depends('payment_method_ids')
    def _compute_cash_control(self):
        for config in self:
            config.cash_control = bool(config.payment_method_ids.filtered(lambda pm: pm.type == 'cash'))

    @api.depends('company_id')
    def _compute_company_has_template(self):
        for config in self:
            config.company_has_template = config.company_id.root_id.sudo()._existing_accounting() or config.company_id.chart_template

    def _compute_is_installed_account_accountant(self):
        account_accountant = self.env['ir.module.module'].sudo().search([('name', '=', 'account_accountant'), ('state', '=', 'installed')])
        for pos_config in self:
            pos_config.is_installed_account_accountant = account_accountant and account_accountant.id

    @api.depends('company_id')
    def _compute_closing_journal_id(self):
        for config in self:
            if not config.closing_journal_id:
                config.closing_journal_id = config.with_company(
                    config.company_id,
                )._default_closing_journal()

    @api.depends('journal_id.currency_id', 'journal_id.company_id.currency_id', 'company_id', 'company_id.currency_id')
    def _compute_currency(self):
        for pos_config in self:
            if pos_config.journal_id:
                pos_config.currency_id = pos_config.journal_id.currency_id.id or pos_config.journal_id.company_id.sudo().currency_id.id
            else:
                pos_config.currency_id = pos_config.company_id.sudo().currency_id.id

    @api.depends('session_ids', 'session_ids.state')
    def _compute_current_session(self):
        """If there is an open session, store it to current_session_id / current_session_State.
        """
        self.session_ids.fetch(["state"])
        for pos_config in self:
            opened_sessions = pos_config.session_ids.filtered(lambda s: s.state != 'closed')
            session = pos_config.session_ids.filtered(lambda s: s.state != 'closed')
            # sessions ordered by id desc
            pos_config.has_active_session = bool(opened_sessions.filtered(lambda s: s.state != 'opening_control')) or False
            pos_config.current_session_id = (session and session[0].id) or False
            pos_config.current_session_state = (session and session[0].state) or False

    def _search_current_session(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return Domain('session_ids', operator, value)

    def _compute_statistics_for_session(self):
        for config in self:
            session = config.session_ids.filtered(lambda s: s.state != 'closed')
            session_record = session[0] if session else None
            if not session_record or not session_record.exists():
                config.statistics_for_current_session = False
                continue
            config.statistics_for_current_session = config.get_statistics_for_session(session_record)

    def _kanban_dashboard_graph(self):
        graph_datas = self._get_pos_graph_data()
        for config in self:
            config.kanban_dashboard_graph = json.dumps(graph_datas[config.id])

    def _get_pos_graph_data(self):
        """Computes the data used to display the graph for POS configs in the dashboard"""
        def build_graph_data(date, amount, currency):
            name = format_date(date, 'd LLLL Y', locale=locale)
            short_name = format_date(date, 'd MMM', locale=locale)
            return {'x': short_name, 'y': currency.round(amount), 'name': name}

        locale = get_lang(self.env).code

        self.env.cr.execute("""
            SELECT o.config_id,
                   DATE(o.date_order AT TIME ZONE 'UTC') AS order_date,
                   SUM(o.amount_total) AS total
              FROM pos_order o
             WHERE o.config_id = ANY(%s)
               AND o.state IN ('done', 'paid', 'invoiced')
               AND DATE(o.date_order AT TIME ZONE 'UTC') >= (CURRENT_DATE - INTERVAL '6 days')
          GROUP BY o.config_id, order_date
        """, (self.ids,))
        rows = {}
        for config_id, order_date, total in self.env.cr.fetchall():
            rows.setdefault(config_id, {})[order_date] = total

        today = datetime.utcnow().date()
        result = {}
        for config in self:
            currency = config.currency_id
            config_rows = rows.get(config.id, {})
            data = [
                build_graph_data(day, config_rows.get(day, 0), currency)
                for day in (today - timedelta(days=i) for i in range(6, -1, -1))
            ]
            is_sample_data = not any(pt['y'] for pt in data)
            result[config.id] = [{'values': data, 'key': _('Sales Last 7 Days'), 'is_sample_data': is_sample_data}]
        return result

    def get_statistics_for_session(self, session):
        self.ensure_one()
        currency = self.currency_id
        opening_cash = self._get_opening_balance()
        statistics = {
            'cash': {
                'raw_opening_cash': opening_cash,
                'opening_cash': currency.format(opening_cash),
            },
            'date': {
                'is_started': bool(session.start_at),
                'start_date': session.start_at.astimezone(self.env.tz).strftime('%b %d') if session.start_at else False,
            },
            'orders': {
                'paid': False,
                'draft': False,
            },
        }

        all_paid_orders = session.order_ids.filtered(lambda o: o.state in ['paid', 'done'])
        refund_orders, non_refund_orders = all_paid_orders.partitioned(lambda o: o.is_refund_or_negative())
        draft_orders = session.order_ids.filtered(lambda o: o.state == 'draft')

        # calculate total refunded amount per original order for refund count check
        refund_totals = defaultdict(float)
        for refund in refund_orders:
            if refund.refunded_order_id:
                refund_totals[refund.refunded_order_id.id] += abs(refund.amount_total)

        # count paid orders that are not completely refunded
        paid_order_count = sum(
            1 for order in non_refund_orders
            if refund_totals.get(order.id, 0.0) != order.amount_total
        )

        if paid_order_count:
            total_paid = sum(all_paid_orders.mapped('amount_total'))
            statistics['orders']['paid'] = {
                'amount': total_paid,
                'count': paid_order_count,
                'display': f"{currency.format(total_paid)} ({paid_order_count} {self.env._('order') if paid_order_count == 1 else self.env._('orders')})",
            }

        if draft_orders:
            total_draft = sum(draft_orders.mapped('amount_total'))
            count_draft = len(draft_orders)
            statistics['orders']['draft'] = {
                'amount': total_draft,
                'count': count_draft,
                'display': f"{currency.format(total_draft)} ({count_draft} {self.env._('order') if count_draft == 1 else self.env._('orders')})",
            }

        return statistics

    @api.depends('session_ids')
    def _compute_last_session(self):
        PosSession = self.env['pos.session']
        for pos_config in self:
            session = PosSession.search_read(
                [('config_id', '=', pos_config.id), ('state', '=', 'closed')],
                ['stop_at'],
                order="stop_at desc", limit=1)
            if session:
                timezone = self.env.tz
                pos_config.last_session_closing_date = session[0]['stop_at'].astimezone(timezone).date()
            else:
                pos_config.last_session_closing_date = False

    def action_cash_bank_statement(self):
        self.ensure_one()
        cash_method = self.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        statement = cash_method.account_bank_statement_id
        if not statement:
            raise UserError(_("The cash payment method must have a linked bank statement to open the cash control."))
        return {
            'name': _('Cash Control - %s', self.name),
            'type': 'ir.actions.act_window',
            'res_model': 'account.bank.statement',
            'view_mode': 'form',
            'res_id': statement.id,
            'target': 'current',
        }

    @api.constrains('payment_method_ids')
    def _check_payment_methods(self):
        for config in self:
            cash_methods = config.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
            if len(cash_methods) > 1:
                raise ValidationError(_("You cannot have more than one cash payment method on a point of sale configuration."))

    @api.depends('payment_method_ids.account_bank_statement_id.balance_end')
    def _compute_current_cash_register_balance(self):
        for pos_config in self:
            cash_method = pos_config.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
            if cash_method:
                balance = cash_method.journal_id.current_statement_balance
                pos_config.current_cash_register_balance = balance
            else:
                pos_config.current_cash_register_balance = 0

    @api.depends('session_ids')
    def _compute_current_session_user(self):
        for pos_config in self:
            session = pos_config.session_ids.filtered(lambda s: s.state in ['opening_control', 'opened', 'closing_control'])
            if session:
                pos_config.pos_session_username = session[0].user_id.sudo().name
                pos_config.pos_session_state = session[0].state
                pos_config.pos_session_duration = (
                    datetime.now() - session[0].start_at
                ).days if session[0].start_at else 0
                pos_config.current_user_id = session[0].user_id
            else:
                pos_config.pos_session_username = False
                pos_config.pos_session_state = False
                pos_config.pos_session_duration = 0
                pos_config.current_user_id = False

    @api.constrains('rounding_method')
    def _check_rounding_method_strategy(self):
        for config in self:
            if config.cash_rounding and config.rounding_method.strategy != 'add_invoice_line':
                selection_value = "Add a rounding line"
                for key, val in self.env["account.cash.rounding"]._fields["strategy"]._description_selection(config.env):
                    if key == "add_invoice_line":
                        selection_value = val
                        break
                raise ValidationError(_(
                    "The rounding strategy of the point of sale %(pos)s must be: '%(value)s'",
                    pos=config.name,
                    value=selection_value,
                ))

    def _check_profit_loss_cash_journal(self):
        if self.cash_control and self.payment_method_ids:
            for method in self.payment_method_ids:
                if method.type == 'cash' and (not method.journal_id.loss_account_id or not method.journal_id.profit_account_id):
                    raise ValidationError(_("You need a loss and profit account on your cash journal."))

    @api.constrains('pricelist_id', 'use_pricelist', 'available_pricelist_ids', 'journal_id', 'payment_method_ids')
    def _check_currencies(self):
        for config in self:
            if config.use_pricelist and config.pricelist_id and config.pricelist_id not in config.available_pricelist_ids:
                raise ValidationError(_("The default pricelist must be included in the available pricelists."))

            # Check if the config's payment methods are compatible with its currency
            for pm in config.payment_method_ids:
                if pm.journal_id and pm.journal_id.currency_id and pm.journal_id.currency_id != config.currency_id:
                    raise ValidationError(_("All payment methods must be in the same currency as the Sales Journal or the company currency if that is not set."))

            if config.use_pricelist and any(config.available_pricelist_ids.mapped(lambda pricelist: pricelist.currency_id != config.currency_id)):
                raise ValidationError(_("All available pricelists must be in the same currency as the company or"
                                        " as the Sales Journal set on this point of sale if you use"
                                        " the Accounting application."))

    def _check_payment_method_ids(self):
        self.ensure_one()
        if not self.payment_method_ids:
            raise ValidationError(
                _("You must have at least one payment method configured to launch a session."),
            )

    @api.constrains('pricelist_id', 'available_pricelist_ids')
    def _check_pricelists(self):
        self._check_companies()
        self_sudo = self.sudo()
        if self_sudo.pricelist_id.company_id and self_sudo.pricelist_id.company_id != self_sudo.company_id:
            raise ValidationError(
                _("The default pricelist must belong to no company or the company of the point of sale."))

    @api.constrains('company_id', 'available_pricelist_ids')
    def _check_companies(self):
        for config in self:
            if any(pricelist.company_id.id not in [False, config.company_id.id] for pricelist in config.available_pricelist_ids):
                raise ValidationError(_("The selected pricelists must belong to no company or the company of the point of sale."))

    def _check_company_has_template(self):
        self.ensure_one()
        if not self.company_has_template:
            raise ValidationError(_("No chart of account configured, go to the \"configuration / settings\" menu, and "
                                    "install one from the Invoicing tab."))

    @api.constrains('payment_method_ids')
    def _check_payment_method_ids_journal(self):
        for config in self:
            for cash_method in config.payment_method_ids.filtered(lambda m: m.journal_id.type == 'cash'):
                if not config._can_use_cash_payment_method(cash_method):
                    raise ValidationError(_("This cash payment method is already used in another Point of Sale.\n"
                                            "A new cash payment method should be created for this Point of Sale."))
                if len(cash_method.journal_id.pos_payment_method_ids) > 1:
                    raise ValidationError(_("You cannot use the same journal on multiples cash payment methods."))

    @api.constrains('trusted_config_ids')
    def _check_trusted_config_ids_currency(self):
        for config in self:
            for trusted_config in config.trusted_config_ids:
                if trusted_config.currency_id != config.currency_id:
                    raise ValidationError(_("You cannot share open orders with configuration that does not use the same currency."))

    def _check_header_footer(self, values):
        if not (self.env.su or self.env.user._is_admin()) and {'use_header_or_footer', 'receipt_header', 'receipt_footer'} & values.keys():
            raise AccessError(_('Only administrators can edit receipt headers and footers'))

    def _check_company_has_fiscal_country(self):
        self.ensure_one()
        if not self.company_id.account_fiscal_country_id:
            raise ValidationError(_("The company must have a fiscal country set."))

    def _get_or_create_default_partner(self):
        """Get or create the default PoS partner for the current company."""
        partner = self.env.ref('point_of_sale.default_session_closing_partner', raise_if_not_found=False)
        default_receivable = self.env.company.account_default_pos_receivable_account_id
        # The closing invoice puts its payment_term lines on this account, so it must be receivable
        if default_receivable.account_type != 'asset_receivable':
            default_receivable = self.env.company.receivable_account_id

        if not partner:
            partner = self.env['res.partner'].create({
                'name': 'Odoo POS',
                'is_company': False,
                'active': False,
                'company_id': self.env.company.id,
                'property_account_receivable_id': default_receivable.id,
            })
        else:
            partner.property_account_receivable_id = default_receivable

        return partner

    @api.model_create_multi
    def create(self, vals_list):
        service_fee_product = self.env.ref('point_of_sale.product_product_service_fee', raise_if_not_found=False).product_tmpl_id
        if not service_fee_product.active:
            service_fee_product.active = True
        for vals in vals_list:
            if not vals.get('iface_tipproduct', False):
                vals['tip_product_id'] = False
                vals['set_tip_after_payment'] = False

            self._check_header_footer(vals)

        pos_configs = super().create(vals_list)
        pos_configs._create_sequences()
        pos_configs._check_modules_to_install()
        pos_configs._check_groups_implied()
        pos_configs._update_preparation_printers_menuitem_visibility()
        # If you plan to add something after this, use a new environment. The one above is no longer valid after the modules install.
        return pos_configs

    def _create_sequences(self):
        for pos_config in self:
            sequence_vals = {
                'padding': 6,
                'code': "pos.order",
                'company_id': pos_config.company_id.id,
                'implementation': 'no_gap',
            }

            # Create sequences for all orders
            pos_config.order_seq_id = self.env['ir.sequence'].sudo().create({
                **sequence_vals,
                'name': _('POS order from config #%s', pos_config.id),
            })

            # Create sequences for order that are created from self ore backend
            pos_config.order_backend_seq_id = self.env['ir.sequence'].sudo().create({
                **sequence_vals,
                'name': _('POS order backend from config #%s', pos_config.id),
            })

            # Create sequences for all order lines
            pos_config.order_line_seq_id = self.env['ir.sequence'].sudo().create({
                **sequence_vals,
                'name': _('POS order line from config #%s', pos_config.id),
            })

            # Create sequences for devices
            pos_config.device_seq_id = self.env['ir.sequence'].sudo().create({
                **sequence_vals,
                'name': _('POS device from config #%s', pos_config.id),
                'padding': 0,
            })

    def register_new_device_identifier(self):
        self.ensure_one()
        identifier = self.device_seq_id._next()
        return {
            'device_identifier': identifier,
        }

    def _reset_default_on_vals(self, vals):
        if 'tip_product_id' in vals and not vals['tip_product_id'] and 'iface_tipproduct' in vals and vals['iface_tipproduct']:
            default_product = self.env.ref('point_of_sale.product_product_tip', False)
            if default_product:
                vals['tip_product_id'] = default_product.id
            else:
                raise UserError(_('The default tip product is missing. Please manually specify the tip product. (See Tips field.)'))

    def _update_preparation_printers_menuitem_visibility(self):
        prepa_printers_menuitem = self.sudo().env.ref('point_of_sale.menu_pos_preparation_printer', raise_if_not_found=False)
        if prepa_printers_menuitem:
            prepa_printers_menuitem.active = self.sudo().env['pos.config'].search_count([('use_order_printer', '=', True)], limit=1) > 0

    def _can_use_cash_payment_method(self, cash_method):
        self.ensure_one()
        return not cash_method.config_ids.filtered(lambda config: config != self)

    @api.depends('use_pricelist', 'pricelist_id', 'available_pricelist_ids', 'payment_method_ids', 'limit_categories',
        'iface_available_categ_ids', 'module_pos_hr', 'module_pos_discount', 'module_pos_deposit', 'iface_tipproduct', 'default_preset_id',
        'module_pos_appointment', 'set_tip_after_payment', 'cash_rounding', 'rounding_method', 'only_round_cash_method')
    def _compute_local_data_integrity(self):
        self.last_data_change = self.env.cr.now()

    def write(self, vals):
        if 'iface_tipproduct' in vals and not vals['iface_tipproduct']:
            vals['tip_product_id'] = False
            vals['set_tip_after_payment'] = False
        else:
            product = self.env.ref('point_of_sale.product_product_tip', raise_if_not_found=False).product_tmpl_id
            if vals.get('iface_tipproduct') and not product.active:
                product.active = True
            if 'tip_product_id' not in vals \
                    and not all(config.tip_product_id for config in self) \
                    and (default_tip := self._get_default_tip_product()):
                vals['tip_product_id'] = default_tip.id

        self._check_header_footer(vals)
        self._reset_default_on_vals(vals)
        if ('use_order_printer' in vals and not vals['use_order_printer']):
            vals['preparation_printer_ids'] = [fields.Command.clear()]

        self._preprocess_x2many_vals_from_settings_view(vals)
        vals = self._keep_new_vals(vals)

        if 'payment_method_ids' in vals:
            for config in self:
                opened_session = config.session_ids.filtered(lambda s: s.state != 'closed')
                if not opened_session:
                    continue
                new_ids = set(config._fields['payment_method_ids'].convert_to_cache(vals['payment_method_ids'], config))
                removed_pms = config.payment_method_ids.filtered(lambda pm: pm.id not in new_ids)
                if removed_pms:
                    raise UserError(_(
                        "You cannot remove %(pms)s from %(config)s while it has an open session.",
                        pms=', '.join(removed_pms.mapped('name')),
                        config=config.name,
                    ))

        opened_session = self.mapped('session_ids').filtered(lambda s: s.state != 'closed')
        if opened_session:
            forbidden_fields = []
            for key in self._get_forbidden_change_fields():
                if key in vals:
                    # Allow activating a pos config even if it has an open session, but don't allow deactivating it.
                    if key == 'active' and vals['active']:
                        continue
                    field_name = self._fields[key].get_description(self.env)["string"]
                    forbidden_fields.append(field_name)

            if len(forbidden_fields) > 0:
                raise UserError(_(
                    "Unable to modify this PoS Configuration because you can't modify %s while a session is open.",
                    ", ".join(forbidden_fields),
                ))

        result = super().write(vals)

        for config in self:
            if config.use_presets and config.default_preset_id and config.default_preset_id.id not in config.available_preset_ids.ids:
                config.available_preset_ids |= config.default_preset_id

        self._set_fiscal_position()
        self._check_modules_to_install()
        self._check_groups_implied()
        if 'use_order_printer' in vals:
            self._update_preparation_printers_menuitem_visibility()
        return result

    def link_category_form_pos(self, category):
        self.ensure_one()
        category = self.env['pos.category'].browse(category.id).exists()
        if not category:
            return

        if self.iface_available_categ_ids and category not in self.iface_available_categ_ids.ids:
            self.sudo().write({
                'iface_available_categ_ids': [(4, category.id)],
            })
            return

    def _preprocess_x2many_vals_from_settings_view(self, vals):
        """ From the res.config.settings view, changes in the x2many fields always result to an array of link commands or a single set command.
            - As a result, the items that should be unlinked are not properly unlinked.
            - So before doing the write, we inspect the commands to determine which records should be unlinked.
            - We only care about the link command.
            - We can consider set command as absolute as it will replace all.
        """
        from_settings_view = self.env.context.get('from_settings_view')
        if not from_settings_view:
            # If vals is not from the settings view, we don't need to preprocess.
            return

        # Only ensure one when write is from settings view.
        self.ensure_one()

        fields_to_preprocess = []
        for f in self.fields_get([]).values():
            if f['type'] in ['many2many', 'one2many']:
                fields_to_preprocess.append(f['name'])

        for x2many_field in fields_to_preprocess:
            if x2many_field in vals:
                linked_ids = set(self[x2many_field].ids)

                for command in vals[x2many_field]:
                    if command[0] == 4:
                        id = command[1]
                        if id in linked_ids:
                            linked_ids.remove(id)

                # Remaining items in linked_ids should be unlinked.
                unlink_commands = [Command.unlink(id) for id in linked_ids]

                vals[x2many_field] = unlink_commands + vals[x2many_field]

    def _keep_new_vals(self, vals):
        """ Keep values in vals that are different than
        self's values.
        """
        from_settings_view = self.env.context.get('from_settings_view')
        if not from_settings_view:
            return vals
        new_vals = {}
        for field, val in vals.items():
            config_field = self._fields.get(field)
            if config_field:
                cache_value = config_field.convert_to_cache(val, self)
                record_value = config_field.convert_to_record(cache_value, self)
                if record_value != self[field]:
                    new_vals[field] = val
        return new_vals

    def _get_forbidden_change_fields(self):
        return ['module_pos_restaurant', 'active']

    @api.ondelete(at_uninstall=True)
    def _unlink_sequences(self):
        # Delete the pos.config records first then delete the sequences linked to them
        return (self.order_line_seq_id | self.device_seq_id).unlink

    def _check_pos_manager_access(self):
        if not (self.env.su or self.env.user._is_admin() or self.env.user.has_group('point_of_sale.group_pos_manager')):
            raise AccessError(_("Only Point of Sale managers can modify a Point of Sale configuration."))

    # TODO-JCB: Maybe we can move this logic in `_reset_default_on_vals`
    def _set_fiscal_position(self):
        for config in self:
            if config.tax_regime_selection and config.default_fiscal_position_id and (config.default_fiscal_position_id.id not in config.fiscal_position_ids.ids):
                self._check_pos_manager_access()
                config.sudo().fiscal_position_ids = [(4, config.default_fiscal_position_id.id)]
            elif not config.tax_regime_selection and config.fiscal_position_ids.ids:
                self._check_pos_manager_access()
                config.sudo().fiscal_position_ids = [(5, 0, 0)]

    def _check_modules_to_install(self):
        # determine modules to install
        expected = [
            fname[7:]           # 'module_account' -> 'account'
            for fname in self._fields
            if fname.startswith('module_')
            if any(pos_config[fname] for pos_config in self)
        ]
        if expected:
            STATES = ('installed', 'to install', 'to upgrade')
            modules = self.env['ir.module.module'].sudo().search([('name', 'in', expected)])
            modules = modules.filtered(lambda module: module.state not in STATES)
            if modules:
                self._check_pos_manager_access()
                modules.button_immediate_install()
                # just in case we want to do something if we install a module. (like a refresh ...)
                return True
        return False

    def _check_groups_implied(self):
        for pos_config in self:
            for field_name in [f for f in pos_config._fields if f.startswith('group_')]:
                field = pos_config._fields[field_name]
                if field.type in ('boolean', 'selection') and hasattr(field, 'implied_group'):
                    field_group_xmlids = getattr(field, 'group', 'base.group_user').split(',')
                    field_groups = self.env['res.groups'].concat(self.env.ref(it) for it in field_group_xmlids)
                    implied_group = self.env.ref(field.implied_group)
                    field_groups = field_groups.filtered(lambda group: implied_group not in group.implied_ids)
                    if field_groups:
                        self._check_pos_manager_access()
                        field_groups.sudo().write({'implied_ids': [(4, implied_group.id)]})

    def execute(self):
        return {
             'type': 'ir.actions.client',
             'tag': 'reload',
         }

    # Methods to open the POS
    def _action_to_open_ui(self):
        if not self.current_session_id:
            self.env['pos.session'].create({'user_id': self.env.uid, 'config_id': self.id})
        pos_url = '/pos/ui/%d?from_backend=True' % self.id
        debug = request and request.session.debug
        if debug:
            pos_url += '&debug=%s' % debug
        return {
            'type': 'ir.actions.act_url',
            'url': pos_url,
            'target': 'self',
        }

    def _get_url_to_cache(self, debug):
        url_to_cache = [
            f"/pos/ui/{self.id}?from_backend=True",
            f"/pos/ui/{self.id}",
        ]
        return self.env["ir.qweb"]._get_asset_links("point_of_sale.assets_prod", debug=debug) + url_to_cache

    def action_open_ui(self):
        self.ensure_one()
        if self.company_id.root_id._existing_accounting() or self.env["pos.session"].search_count([('company_id', '=', self.company_id.id)], limit=1) > 0:
            return self.open_ui()
        return {
            "type": "ir.actions.act_window",
            "name": _("How do you want to display prices?"),
            "res_model": "pos.price.inclusion.wizard",
            "views": [(self.env.ref("point_of_sale.view_pos_price_inclusion_wizard_form").id, "form")],
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_config_id": self.id,
            },
        }

    def _check_before_creating_new_session(self):
        self._check_company_has_template()
        self._check_pricelists()
        self._check_currencies()
        self._check_profit_loss_cash_journal()
        self._check_payment_method_ids()

    def open_session_if_not_opened(self):
        if not self.current_session_id:
            # Acquire an row-level lock on the pos_config record to prevent race conditions
            # This prevents multiple concurrent processes from creating duplicate POS sessions
            self.lock_for_update()
            self.open_ui()

    def open_ui(self):
        """Open the pos interface with config_id as an extra argument.

        In vanilla PoS each user can only have one active session, therefore it was not needed to pass the config_id
        on opening a session. It is also possible to login to sessions created by other users.

        :returns: dict
        """
        self.ensure_one()
        # In case of test environment, don't create the pdf
        if self.env.uid == SUPERUSER_ID and not tools.config['test_enable']:
            raise UserError(_("You do not have permission to open a POS session. Please try opening a session with a different user"))

        if not self.current_session_id:
            res = self._check_before_creating_new_session()
            if res:
                return res
        self._validate_fields(self._fields)

        self._check_company_has_fiscal_country()
        return self._action_to_open_ui()

    def close_session_snoozes(self):
        """
        Unlink all snoozes that don't have an end_time when the session is closed
        """
        snoozes = self.pos_snooze_ids.search([
            '|',
            ('end_time', '=', False),
            ('end_time', '<', datetime.now()),
        ])

        snoozes.unlink()

        return snoozes

    def close_ui(self):
        return self.open_ui()

    def open_existing_session_cb(self):
        """ close session button

        access session form to validate entries
        """
        self.ensure_one()
        return self._open_session(self.current_session_id.id)

    def _open_session(self, session_id):
        self._check_pricelists()  # The pricelist company might have changed after the first opening of the session
        return {
            'name': _('Session'),
            'view_mode': 'form,list',
            'res_model': 'pos.session',
            'res_id': session_id,
            'view_id': False,
            'type': 'ir.actions.act_window',
        }

    def _get_limited_product_count(self):
        return self.env['ir.config_parameter'].sudo().get_int('point_of_sale.limited_product_count') or DEFAULT_LIMIT_LOAD_PRODUCT

    def _get_limited_partner_count(self):
        return self.env['ir.config_parameter'].sudo().get_int('point_of_sale.limited_customer_count') or DEFAULT_LIMIT_LOAD_PARTNER

    def get_limited_partners_loading(self, offset=0):
        return self.env.execute_query(SQL("""
            WITH pm AS
            (
                     SELECT   partner_id,
                              Count(partner_id) order_count
                     FROM     pos_order
                     GROUP BY partner_id)
            SELECT    id
            FROM      res_partner AS partner
            LEFT JOIN pm
            ON        (
                                partner.id = pm.partner_id)
            WHERE (
                partner.company_id=%s OR partner.company_id IS NULL
            )
            AND partner.active
            ORDER BY  COALESCE(pm.order_count, 0) DESC,
                      NAME, partner.id limit %s offset %s;
        """, self.company_id.id, self._get_limited_partner_count(), offset))

    def action_pos_config_modal_edit(self):
        return {
            'view_mode': 'form',
            'res_model': 'pos.config',
            'type': 'ir.actions.act_window',
            'target': 'new',
            'res_id': self.id,
            'context': {'pos_config_open_modal': True},
        }

    def _add_trusted_config_id(self, config_id):
        self.trusted_config_ids += config_id

    def _remove_trusted_config_id(self, config_id):
        self.trusted_config_ids -= config_id

    def _get_payment_method(self, payment_type):
        for pm in self.payment_method_ids:
            if pm.type == payment_type:
                return pm
        return False

    def _get_special_products(self):
        default_tip = self.env.ref('point_of_sale.product_product_tip', raise_if_not_found=False) or self.env['product.product']
        default_fee = self.env.ref('point_of_sale.product_product_service_fee', raise_if_not_found=False) or self.env['product.product']
        fee_products = self.env['pos.preset'].search([('service_fee', '=', True)]).mapped('service_fee_product_id')
        return default_tip | default_fee | fee_products

    def _get_customer_display_data(self):
        self.ensure_one()
        return {
            'config_id': self.id,
            'access_token': self.access_token,
            'has_bg_img': bool(self.customer_display_bg_img),
            'company_id': self.company_id.id,
            'welcome_message': self.welcome_message,
        }

    @api.model
    def _create_cash_payment_method(self, cash_journal_vals=None):
        if cash_journal_vals is None:
            cash_journal_vals = {}
        journal_vals = {
            'name': _('Cash'),
            'type': 'cash',
            'company_id': self.env.company.id,
            **cash_journal_vals,
        }

        default_cash_account = self.env['account.account'].with_context(lang='en_US').search([
            ('account_type', '=', 'asset_cash'),
            ('name', '=', 'Cash'),
            ('company_ids', 'in', self.env.company.root_id.id),
        ], limit=1)

        if default_cash_account:
            journal_vals['default_account_id'] = default_cash_account.id

        cash_journal = self.env['account.journal'].create(journal_vals)
        return self.env['pos.payment.method'].create({
            'name': _('Cash'),
            'type': 'cash',
            'journal_id': cash_journal.id,
            'company_id': self.env.company.id,
            'sequence': 1,
        })

    def _create_journal_and_payment_methods(self, cash_ref=None, cash_journal_vals=None):
        """This should only be called at creation of a new pos.config."""

        journal = self.env['account.journal']._ensure_company_account_journal()
        payment_methods = self.env['pos.payment.method']

        # create cash payment method per config
        cash_pm_from_ref = cash_ref and self.env.ref(cash_ref, raise_if_not_found=False)
        if cash_pm_from_ref:
            try:
                cash_pm_from_ref.check_access('read')
                cash_pm = cash_pm_from_ref
            except AccessError:
                cash_pm = self._create_cash_payment_method(cash_journal_vals)
        else:
            cash_pm = self._create_cash_payment_method(cash_journal_vals)

        if cash_ref and cash_pm != cash_pm_from_ref:
            self.env['ir.model.data']._update_xmlids([{
                'xml_id': cash_ref,
                'record': cash_pm,
                'noupdate': True,
            }])

        payment_methods |= cash_pm

        # only create bank and customer account payment methods per company
        journal_domain = [
            *self.env['account.journal']._check_company_domain(self.env.company),
            ('type', '=', 'bank'),
            ('currency_id', 'in', [False, self.env.company.currency_id.id]),
        ]
        bank_pm = self.env['pos.payment.method'].search([
            *self.env['pos.payment.method']._check_company_domain(self.env.company),
            ('journal_id', 'any', journal_domain),
        ])
        if not bank_pm:
            bank_journal = self.env['account.journal'].search(journal_domain, limit=1)
            if not bank_journal:
                raise UserError(_('Ensure that there is an existing bank journal. Check if chart of accounts is installed in your company.'))
            chart_template = self.with_context(allowed_company_ids=self.env.company.root_id.ids).env['account.chart.template']
            outstanding_account = chart_template.ref('account_journal_payment_debit_account_id', raise_if_not_found=False) or self.env.company.transfer_account_id
            bank_pm = self.env['pos.payment.method'].create({
                'name': _('Card'),
                'type': 'bank',
                'journal_id': bank_journal.id,
                'outstanding_account_id': outstanding_account.id if outstanding_account else False,
                'company_id': self.env.company.id,
                'sequence': 2,
            })

        payment_methods |= bank_pm

        pay_later_pm = self.env['pos.payment.method'].search([
            *self.env['pos.payment.method']._check_company_domain(self.env.company),
            ('journal_id', '=', False),
            ('type', '=', 'pay_later'),
        ])
        if not pay_later_pm:
            pay_later_pm = self.env['pos.payment.method'].create({
                'name': _('Customer Account'),
                'company_id': self.env.company.id,
                'type': 'pay_later',
                'sequence': 4,
            })

        payment_methods |= pay_later_pm

        return journal, payment_methods.ids

    def get_record_by_ref(self, recordRefs):
        # filters out unavailable external id
        return [self.env.ref(record).id for record in recordRefs if self.env.ref(record, raise_if_not_found=False)]

    def _load_product_demo_data(self, files):
        """Load the given (file, check_xmlid) product demo data pairs, skipping
        any file whose check record already exists (loaded by product's own demo
        data, or by a previous onboarding scenario)."""
        for file, check_xmlid in files:
            if not self.env.ref(check_xmlid, raise_if_not_found=False):
                convert.convert_file(self._env_with_clean_context(), 'product', file, idref=None, mode='init', noupdate=True)

    def load_demo_data(self):
        self_ctx = self.with_context(bypass_categories_forbidden_change=True)
        xml_id = self_ctx.get_external_id().get(self_ctx.id) or self_ctx._get_default_demo_data_xml_id()
        loaders = self_ctx._get_demo_data_loader_methods()
        for prefix, loader in loaders.items():
            if xml_id.startswith(prefix):
                return loader(True)
        return loaders.get(self_ctx._get_default_demo_data_xml_id(), self_ctx._load_onboarding_furniture_demo_data)(True)

    def _get_demo_data_loader_methods(self):
        return {
            'point_of_sale.pos_config_clothes': self._load_onboarding_clothes_demo_data,
            'point_of_sale.pos_config_bakery': self._load_onboarding_bakery_demo_data,
            'point_of_sale.pos_config_main': self._load_onboarding_furniture_demo_data,
        }

    def _get_default_demo_data_xml_id(self):
        return 'point_of_sale.pos_config_main'

    @api.model
    def load_onboarding_clothes_scenario(self, with_demo_data=True):
        journal, payment_methods_ids = self._create_journal_and_payment_methods(
            cash_journal_vals={'name': _('Cash Clothes Shop'), 'show_on_dashboard': False})
        config = self.env['pos.config'].create([{
            'name': _('Clothes Shop'),
            'company_id': self.env.company.id,
            'journal_id': journal.id,
            'payment_method_ids': payment_methods_ids,
        }])
        self.env['ir.model.data']._update_xmlids([{
            'xml_id': self._get_suffixed_ref_name('point_of_sale.pos_config_clothes'),
            'record': config,
            'noupdate': True,
        }])
        config._load_onboarding_clothes_demo_data(with_demo_data)
        return {'config_id': config.id}

    def _load_onboarding_clothes_demo_data(self, with_demo_data=True):
        self.ensure_one()
        convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/scenarios/clothes_category_data.xml', idref=None, mode='init', noupdate=True)
        if with_demo_data:
            self._load_product_demo_data([
                ('data/product_attribute_data.xml', 'product.pa_sides'),
                ('data/product_attribute_demo.xml', 'product.pav_brand_adidas'),
            ])
            convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/scenarios/clothes_data.xml', idref=None, mode='init', noupdate=True)
        clothes_categories = self.get_record_by_ref([
            'point_of_sale.pos_category_upper',
            'point_of_sale.pos_category_lower',
            'point_of_sale.pos_category_others',
        ])
        if clothes_categories:
            self.limit_categories = True
            self.iface_available_categ_ids = clothes_categories

    @api.model
    def load_onboarding_bakery_scenario(self, with_demo_data=True):
        journal, payment_methods_ids = self._create_journal_and_payment_methods(
            cash_journal_vals={'name': _('Cash Bakery'), 'show_on_dashboard': False})
        config = self.env['pos.config'].create({
            'name': _('Bakery Shop'),
            'company_id': self.env.company.id,
            'journal_id': journal.id,
            'payment_method_ids': payment_methods_ids,
        })
        self.env['ir.model.data']._update_xmlids([{
            'xml_id': self._get_suffixed_ref_name('point_of_sale.pos_config_bakery'),
            'record': config,
            'noupdate': True,
        }])
        config._load_onboarding_bakery_demo_data(with_demo_data)
        return {'config_id': config.id}

    def _load_onboarding_bakery_demo_data(self, with_demo_data=True):
        self.ensure_one()
        convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/scenarios/bakery_category_data.xml', idref=None, mode='init', noupdate=True)
        if with_demo_data:
            convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/scenarios/bakery_data.xml', idref=None, mode='init', noupdate=True)

        bakery_categories = self.get_record_by_ref([
            'point_of_sale.pos_category_breads',
            'point_of_sale.pos_category_pastries',
        ])
        if bakery_categories:
            self.limit_categories = True
            self.iface_available_categ_ids = bakery_categories

    @api.model
    def load_onboarding_furniture_scenario(self, with_demo_data=True):
        journal, payment_methods_ids = self._create_journal_and_payment_methods(
            cash_ref='point_of_sale.cash_payment_method_furniture',
            cash_journal_vals={'name': _("Cash Furn. Shop"), 'show_on_dashboard': False},
        )
        config = self.env['pos.config'].create([{
            'name': _('Furniture Shop'),
            'company_id': self.env.company.id,
            'journal_id': journal.id,
            'payment_method_ids': payment_methods_ids,
        }])
        self.env['ir.model.data']._update_xmlids([{
            'xml_id': self._get_suffixed_ref_name('point_of_sale.pos_config_main'),
            'record': config,
            'noupdate': True,
        }])
        config._load_onboarding_furniture_demo_data(with_demo_data)
        existing_session = self.env.ref('point_of_sale.pos_closed_session_2', raise_if_not_found=False)
        if with_demo_data and self.env.company.id == self.env.ref('base.main_company').id and not existing_session:
            convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/orders_demo.xml', idref=None, mode='init', noupdate=True)
        return {'config_id': config.id}

    def _load_onboarding_furniture_demo_data(self, with_demo_data=False):
        self.ensure_one()
        convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/scenarios/furniture_category_data.xml', idref=None, mode='init', noupdate=True)
        if with_demo_data:
            self._load_product_demo_data([
                ('data/product_category_demo.xml', 'product.product_category_furniture'),
                ('data/product_attribute_data.xml', 'product.pa_sides'),
                ('data/product_attribute_demo.xml', 'product.pav_brand_adidas'),
                ('data/product_demo.xml', 'product.desk_organizer'),
            ])
            convert.convert_file(self._env_with_clean_context(), 'point_of_sale', 'data/scenarios/furniture_data.xml', idref=None, mode='init', noupdate=True)

        furniture_categories = self.get_record_by_ref([
            'point_of_sale.pos_category_miscellaneous',
            'point_of_sale.pos_category_desks',
            'point_of_sale.pos_category_chairs',
        ])
        if furniture_categories:
            self.limit_categories = True
            self.iface_available_categ_ids = furniture_categories

    @api.model
    def load_onboarding_retail_scenario(self, with_demo_data=False):
        journal, payment_methods_ids = self._create_journal_and_payment_methods(
            cash_journal_vals={'name': _("Cash %s", self.env.company.name), 'show_on_dashboard': False},
        )
        config = self.env['pos.config'].create([{
            'name': self.env.company.name,
            'company_id': self.env.company.id,
            'journal_id': journal.id,
            'payment_method_ids': payment_methods_ids,
        }])
        self.env['ir.model.data']._update_xmlids([{
            'xml_id': self._get_suffixed_ref_name('point_of_sale.pos_config_retail'),
            'record': config,
            'noupdate': True,
        }])
        return {'config_id': config.id}

    def _get_suffixed_ref_name(self, ref_name):
        """Suffix the given ref_name with the id of the current company if it's not the main company."""
        main_company = self.env.ref('base.main_company', raise_if_not_found=False)
        if main_company and self.env.company.id == main_company.id:
            return ref_name
        return f"{ref_name}_{self.env.company.id}"

    @api.model
    def get_pos_kanban_view_state(self):
        has_pos_config = bool(self.env['pos.config'].search_count(
            self._check_company_domain(self.env.company),
        ))
        has_chart_template = bool(self.env.company.chart_template)
        main_company = self.env.ref('base.main_company', raise_if_not_found=False)
        return {
            "has_pos_config": has_pos_config,
            "has_chart_template": has_chart_template,
            "is_restaurant_installed": bool(self.env['ir.module.module'].search_count([('name', '=', 'pos_restaurant'), ('state', '=', 'installed')])),
            "is_main_company": (main_company and self.env.company.id == main_company.id) or False,
        }

    @api.model
    def install_pos_restaurant(self):
        pos_restaurant_module = self.env['ir.module.module'].search([('name', '=', 'pos_restaurant')])
        pos_restaurant_module.button_immediate_install()
        return {'installed_with_demo': pos_restaurant_module.demo}

    def _get_available_pricelists(self):
        self.ensure_one()
        return self.available_pricelist_ids + self.pricelist_id if self.use_pricelist else self.pricelist_id

    def _env_with_clean_context(self):
        safe_context = {}
        if 'allowed_company_ids' in self.env.context:
            safe_context['allowed_company_ids'] = self.env.context['allowed_company_ids']
        return self.env(context=safe_context)

    @api.model
    def _set_default_pos_load_limit(self):
        param_model = self.env["ir.config_parameter"]
        if not param_model.get_int("point_of_sale.limited_product_count"):
            param_model.set_int("point_of_sale.limited_product_count", DEFAULT_LIMIT_LOAD_PRODUCT)

        if not param_model.get_int("point_of_sale.limited_customer_count"):
            param_model.set_int("point_of_sale.limited_customer_count", DEFAULT_LIMIT_LOAD_PARTNER)

    def _is_quantities_set(self):
        return self.use_closing_entry_by_product

    def _get_opening_balance(self):
        self.ensure_one()
        cash_pm = self.sudo()._get_cash_payment_method()
        if not cash_pm:
            return 0
        amount = cash_pm.journal_id.current_statement_balance
        return amount or 0

    def _get_cash_payment_method(self):
        self.ensure_one()
        cash_pm = self.payment_method_ids.filtered(
            lambda pm: pm.type == 'cash',
        )
        if len(cash_pm) > 1:
            raise UserError(_(
                "There is more than one cash payment method for this PoS Config. Please correct your configuration.",
            ))
        return cash_pm

    def _get_rounding_method_for_invoice(self, orders):
        self.ensure_one()
        # Ensure rounding method record is set on the invoice if needed
        rounding_method = self.env['account.cash.rounding']
        domain = Domain([('pos_order_id.amount_difference', '!=', 0)])
        if self.only_round_cash_method:
            domain = Domain.AND([domain, [('payment_method_id.type', 'in', ['cash'])]])
        if self.cash_rounding and orders.payment_ids.filtered_domain(domain):
            rounding_method = self.rounding_method

        return rounding_method

    def _webrtc_signal(self, message, sender_tag):
        """ Relay a WebRTC signaling message to the devices of the config, through the bus.

        :param sender_tag: tag of the sender's session (see `_get_webrtc_session_tag`)
        """
        self.ensure_one()
        if not self._is_valid_webrtc_signal(message):
            raise ValidationError(self.env._("Invalid WebRTC signaling message."))
        if not message["from"].endswith(f".{sender_tag}"):
            raise AccessError(self.env._("This WebRTC device id belongs to another session."))

        self._webrtc_sendone("WEBRTC_SIGNAL", message)

    def _webrtc_relay(self, sender, message, exclude, sender_tag):
        """ Relay a message between devices to the devices of the config, through the bus.
        The devices in `exclude` already received it over WebRTC and ignore it. """
        self.ensure_one()
        if not self._is_valid_webrtc_relay(sender, message, exclude):
            raise ValidationError(self.env._("Invalid WebRTC relay message."))
        if not sender.endswith(f".{sender_tag}"):
            raise AccessError(self.env._("This WebRTC device id belongs to another session."))

        self._webrtc_sendone("WEBRTC_RELAY", {"from": sender, "message": message, "exclude": exclude})

    def _webrtc_customer_display_signal(self, identifier, message, role, sender_tag=None):
        """ Relay a WebRTC signaling message between the terminal `identifier` and its customer
        displays, on the bus channel of the access token.

        :param role: "terminal" or "customer_display", given by the route of the sender
        :param sender_tag: tag of a terminal's session (see `_get_webrtc_session_tag`)
        """
        self.ensure_one()
        if not self._is_webrtc_device_id(identifier) or not self._is_valid_webrtc_signal(message):
            raise ValidationError(self.env._("Invalid WebRTC signaling message."))
        if sender_tag and not message["from"].endswith(f".{sender_tag}"):
            raise AccessError(self.env._("This WebRTC device id belongs to another session."))

        self._notify(f"CUSTOMER_DISPLAY_WEBRTC_SIGNAL-{identifier}", {**message, "role": role})

    def _webrtc_customer_display_relay(self, identifier, sender, message, exclude, sender_tag):
        """ Relay a message from the terminal `identifier` to its customer displays not in
        `exclude`, on the bus channel of the access token.

        :param sender_tag: tag of the terminal's session (see `_get_webrtc_session_tag`)
        """
        self.ensure_one()
        if not self._is_webrtc_device_id(identifier) or not self._is_valid_webrtc_relay(sender, message, exclude):
            raise ValidationError(self.env._("Invalid WebRTC relay message."))
        if not sender.endswith(f".{sender_tag}"):
            raise AccessError(self.env._("This WebRTC device id belongs to another session."))

        self._notify(f"CUSTOMER_DISPLAY_WEBRTC_RELAY-{identifier}", {"from": sender, "message": message, "exclude": exclude})

    def _webrtc_sendone(self, notification_type, payload):
        """ Send `payload` to the devices of the config on its WebRTC bus channel. """
        self.ensure_one()
        self.env["bus.bus"]._sendone((self, "webrtc"), f"{notification_type}-{self.id}", payload)

    @api.model
    def _is_valid_webrtc_relay(self, sender, message, exclude):
        """ Whether a relayed message is valid: it is relayed as is to the devices. """
        return (
            self._is_webrtc_device_id(sender)  # valid sender
            and isinstance(message, dict) and isinstance(message.get("type"), str) and message["type"]  # valid type
            and isinstance(exclude, list) and len(exclude) <= WEBRTC_MAX_EXCLUDED  # valid exclusion list
            and all(self._is_webrtc_device_id(device_id) for device_id in exclude)  # valid excluded ids
            and len(json.dumps(message).encode()) <= WEBRTC_MAX_MESSAGE_SIZE  # not too big
        )

    @api.model
    def _is_webrtc_device_id(self, value):
        return isinstance(value, str) and 0 < len(value) <= WEBRTC_MAX_ID_LENGTH

    @api.model
    def _get_webrtc_session_tag(self, sid):
        """ The tag ending the WebRTC device ids of the session `sid`, stable across rotations. """
        return tools.hmac(self.env(su=True), "pos-webrtc-session", sid[:STORED_SESSION_BYTES])[:16]

    @api.model
    def _is_valid_webrtc_signal(self, message):
        """ Whether `message` is a valid signaling message: it is relayed as is to the devices. """
        def is_int(value):
            return isinstance(value, int) and not isinstance(value, bool)  # a bool is an int in python

        def is_attempt(value):
            return is_int(value) and value > 0

        def is_candidate(value):
            return (
                isinstance(value, dict) and set(value) == WEBRTC_CANDIDATE_KEYS  # no missing or extra key
                and isinstance(value["candidate"], str) and value["candidate"]  # non-empty candidate
                and (value["sdpMid"] is None or isinstance(value["sdpMid"], str))  # valid media id
                and (value["sdpMLineIndex"] is None or (is_int(value["sdpMLineIndex"]) and value["sdpMLineIndex"] >= 0))  # valid media index
                and (value["usernameFragment"] is None or isinstance(value["usernameFragment"], str))  # valid ICE username
            )

        if not isinstance(message, dict) or not self._is_webrtc_device_id(message.get("from")):  # invalid structure or sender
            return False

        # Expected keys of each type (an announce without `to` is for all).
        if message.get("type") == "announce":
            keys = {"type", "from", "to"} if "to" in message else {"type", "from"}
        elif message.get("type") in ("offer", "answer"):
            keys = {"type", "from", "to", "attempt", "sdp"}
            # An offer for an ICE restart of the existing connection.
            if message.get("type") == "offer" and "restart" in message:
                if message["restart"] is not True:  # only set when true
                    return False
                keys.add("restart")
            sdp = message.get("sdp")
            if (
                not is_attempt(message.get("attempt"))  # invalid attempt number
                or not isinstance(sdp, dict) or set(sdp) != {"type", "sdp"}  # invalid sdp structure
                or sdp["type"] != message["type"] or not isinstance(sdp["sdp"], str)  # invalid sdp content
            ):
                return False
        elif message.get("type") == "candidates":
            keys = {"type", "from", "to", "attempt", "candidates"}
            candidates = message.get("candidates")
            if (
                not is_attempt(message.get("attempt"))  # invalid attempt number
                or not isinstance(candidates, list) or not 0 < len(candidates) <= WEBRTC_MAX_CANDIDATES  # invalid candidates list
                or not all(is_candidate(candidate) for candidate in candidates)  # invalid candidate
            ):
                return False
        else:  # unknown type
            return False
        return (
            set(message) == keys  # no missing or extra key
            and ("to" not in message or (self._is_webrtc_device_id(message["to"]) and message["to"] != message["from"]))  # valid recipient, not the sender
            and len(json.dumps(message).encode()) <= WEBRTC_MAX_SIGNAL_SIZE  # not too big
        )
