from math import copysign

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import BinaryBytes, file_open, float_compare


class PosPaymentMethod(models.Model):
    _name = 'pos.payment.method'
    _description = "Point of Sale Payment Method"
    _order = "sequence, id"
    _inherit = ['pos.load.mixin']
    _check_company_auto = True

    def _default_sequence(self):
        return (self.search([], order="sequence desc", limit=1).sequence or 0) + 1

    def _get_terminal_provider_selection(self):
        return []

    def _get_external_qr_provider_selection(self):
        return []

    def _get_cash_machine_selection(self):
        return []

    def _get_provider_selection(self):
        return self._get_terminal_provider_selection() + self._get_external_qr_provider_selection() + self._get_cash_machine_selection()

    def _get_payment_method_type(self):
        selection = [
            ('none', self.env._('None required')),
            ('terminal', self.env._('Terminal')),
            ('external_qr', self.env._('Quick Pay (QR Code)')),
            ('cash_machine', self.env._("Cash Machine")),
        ]
        if self.env['res.partner.bank'].get_available_qr_methods_in_sequence():
            selection.append(('bank_qr_code', self.env._('Bank App (QR Code)')))
        return selection

    name = fields.Char(string="Method", required=True, translate=True, help='Defines the name of the payment method that will be displayed in the Point of Sale when the payments are selected.')
    sequence = fields.Integer(copy=False, default=_default_sequence)
    outstanding_account_id = fields.Many2one('account.account',
        string='Outstanding Account',
        check_company=True,
        ondelete='restrict',
        help='Account used as outstanding account when creating accounting payment records for bank payments.')
    receivable_account_id = fields.Many2one('account.account',
        string='Intermediary Account',
        ondelete='restrict',
        domain=[('account_type', '=', 'asset_receivable')],
        check_company=True,
        help="Leave empty to use the default account from the company setting.\n"
             "Overrides the company's receivable account (for Point of Sale) used in the journal entries.")
    journal_id = fields.Many2one('account.journal',
        string='Journal',
        domain=['|', '&', ('type', '=', 'cash'), ('pos_payment_method_ids', '=', False), ('type', '=', 'bank')],
        ondelete='restrict',
        index='btree_not_null',
        check_company=True,
        help="Leave empty to use the receivable account of customer.\n"
             "Defines the journal where to book the accumulated payments (or individual payment if Identify Customer is true) after closing the session.\n"
             "For cash journal, we directly write to the default account in the journal via bank transactions.\n"
             "For bank journal, we write to the outstanding account specified in this payment method.\n"
             "Only cash and bank journals are allowed.")
    split_transactions = fields.Boolean(
        string='Identify Customer',
        compute='_compute_split_transactions',
        store=True,
        readonly=False,
        help='Forces to set a customer when using this payment method and splits the journal entries for each customer. It could slow down the closing process.')
    account_bank_statement_id = fields.Many2one(
        'account.bank.statement',
        string='Cash Lines',
        readonly=True)
    open_session_ids = fields.Many2many('pos.session', string='Pos Sessions', compute='_compute_open_session_ids', help='Open PoS sessions that are using this payment method.')
    config_ids = fields.Many2many('pos.config', string='Point of Sale', check_company=True)
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
    )
    default_pos_receivable_account_name = fields.Char(related="company_id.account_default_pos_receivable_account_id.display_name", string="Default Receivable Account Name")
    active = fields.Boolean(default=True)
    type = fields.Selection(
        selection=[
            ('cash', 'Cash'),
            ('bank', 'Bank'),
            ('pay_later', 'Customer Account'),
        ],
        required=True)
    custom_image = fields.Image("Custom Image", max_width=90, max_height=90)
    image = fields.Image(max_width=90, max_height=90, compute="_compute_image", inverse="_inverse_image")
    payment_method_type = fields.Selection(selection=lambda self: self._get_payment_method_type(), string="Integration", default='none', required=True)
    all_providers_installed = fields.Boolean(compute="_compute_all_providers_installed")
    available_payment_method_types = fields.Json(compute='_compute_available_payment_method_types')
    default_qr = fields.Char(compute='_compute_qr')
    qr_code_method = fields.Selection(
        string='QR Code Format', copy=False,
        selection=lambda self: self.env['res.partner.bank'].get_available_qr_methods_in_sequence(),
        help='Type of QR-code to be generated for this payment method.',
    )
    hide_qr_code_method = fields.Boolean(compute='_compute_hide_qr_code_method')
    payment_provider = fields.Selection(selection=lambda self: self._get_provider_selection(), string='Payment Provider', help='Payment provider that will be used to process payments made with this payment method.')
    available_payment_providers = fields.Json(compute='_compute_available_payment_providers')
    currency_ids = fields.Many2many('res.currency', string="Currencies")

    @api.model
    def get_provider_status(self):
        providers = self.get_payment_providers()
        module_names = [provider["module"] for provider in providers]
        module_states = {m.name: {'state': m.state, 'id': m.id} for m in self.env['ir.module.module'].search_fetch([('name', 'in', module_names)], ['name', 'state'])}
        return [{**p, 'state': module_states[p['module']]['state'], 'id': module_states[p['module']]['id']} for p in providers if p['module'] in module_states]

    @api.model
    def get_payment_providers(self):
        return [
            {"type": "terminal", "provider": "worldline", "module": "pos_iot_worldline", "name": "Axepta BNP Paribas"},
            {"type": "terminal", "provider": "six_iot", "module": "pos_iot_six", "name": "SIX"},
            {"type": "terminal", "provider": "adyen", "module": "pos_adyen", "name": "Adyen"},
            {"type": "terminal", "provider": "mercado_pago", "module": "pos_mercado_pago", "name": "Mercado Pago"},
            {"type": "terminal", "provider": "razorpay", "module": "pos_razorpay", "name": "Razorpay"},
            {"type": "terminal", "provider": "stripe", "module": "pos_stripe", "name": "Stripe"},
            {"type": "terminal", "provider": "viva_com", "module": "pos_viva_com", "name": "Viva.com"},
            {"type": "terminal", "provider": "worldline", "module": "pos_iot_worldline", "name": "Worldline (Iot Box)"},
            {"type": "terminal", "provider": "worldline_api", "module": "pos_worldline", "name": "Worldline API"},
            {"type": "terminal", "provider": "tyro", "module": "pos_tyro", "name": "Tyro"},
            {"type": "terminal", "provider": "pine_labs", "module": "pos_pine_labs", "name": "Pine Labs"},
            {"type": "terminal", "provider": "qfpay", "module": "pos_qfpay", "name": "QFPay"},
            {"type": "terminal", "provider": "dpopay", "module": "pos_dpopay", "name": "DPO Pay"},
            {"type": "terminal", "provider": "mollie", "module": "pos_mollie", "name": "Mollie"},
            {"type": "terminal", "provider": "safaricom", "module": "pos_safaricom", "name": "Safaricom"},
            {"type": "terminal", "provider": "sumup", "module": "pos_sumup", "name": "SumUp"},
            {"type": "external_qr", "provider": "bancontact_pay", "module": "pos_bancontact_pay", "name": "Bancontact Pay"},
            {"type": "cash_machine", "provider": "glory", "module": "pos_glory_cash", "name": "Glory"},
            {"type": "cash_machine", "provider": "cashdro", "module": "pos_cashdro", "name": "Cashdro"},
            {"type": "cash_machine", "provider": "cashmatic", "module": "pos_cashmatic", "name": "Cashmatic"},
        ]

    @api.model
    def _load_pos_data_domain(self, data):
        return ['|', ('active', '=', False), ('active', '=', True)]

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'name', 'payment_provider', 'type', 'image', 'sequence', 'payment_method_type',
            'default_qr', 'currency_ids', 'split_transactions',
        ]

    @api.model
    def _load_pos_data_read(self, records, config):
        read_records = super()._load_pos_data_read(records, config)
        provider_names = dict(self._fields['payment_provider']._description_selection(self.env))
        for record in read_records:
            record['_payment_provider_name'] = provider_names.get(record.get('payment_provider'), False)
        return read_records

    @api.depends('payment_method_type')
    def _compute_hide_qr_code_method(self):
        for payment_method in self:
            payment_method.hide_qr_code_method = payment_method.payment_method_type != 'bank_qr_code' or len(self.env['res.partner.bank'].get_available_qr_methods_in_sequence()) == 1

    @api.onchange('payment_method_type')
    def _onchange_payment_method_type(self):
        # When changing the payment method type, ensure the payment provider is still valid
        for payment_method in self:
            if (payment_method.payment_provider not in (payment_method.available_payment_providers or [])) or \
                (payment_method.payment_method_type not in ('terminal', 'external_qr', 'cash_machine')):
                payment_method.payment_provider = False

        # We don't display the field if there is only one option and cannot set a default on it
        selection_options = self.env['res.partner.bank'].get_available_qr_methods_in_sequence()
        if len(selection_options) == 1:
            self.qr_code_method = selection_options[0][0]

    @api.onchange('payment_provider')
    def _onchange_payment_provider(self):
        terminal_selection = [pm[0] for pm in self._get_terminal_provider_selection()]
        external_qr_selection = [pm[0] for pm in self._get_external_qr_provider_selection()]
        cash_machine_selection = [pm[0] for pm in self._get_cash_machine_selection()]
        for payment_method in self:
            if payment_method.payment_provider in terminal_selection and payment_method.payment_method_type != 'terminal':
                payment_method.payment_method_type = 'terminal'
            elif payment_method.payment_provider in external_qr_selection and payment_method.payment_method_type != 'external_qr':
                payment_method.payment_method_type = 'external_qr'
            elif payment_method.payment_provider in cash_machine_selection and payment_method.payment_method_type != 'cash_machine':
                payment_method.payment_method_type = 'cash_machine'

    @api.depends('config_ids')
    def _compute_open_session_ids(self):
        for payment_method in self:
            payment_method.open_session_ids = self.env['pos.session'].search([('config_id', 'in', payment_method.config_ids.ids), ('state', '!=', 'closed')])

    @api.constrains('type', 'currency_ids')
    def _check_currency_ids(self):
        for pm in self:
            if pm.type not in ['cash', 'bank'] and len(pm.currency_ids) > 1:
                raise ValidationError(_("Non-cash and non-bank payment methods can only have the company currency."))

    @api.constrains('journal_id', 'type')
    def _constraint_journal_payment_method_type(self):
        for record in self:
            if record.type not in ['cash', 'bank']:
                continue

            if record.journal_id and record.type != record.journal_id.type:
                raise ValidationError(_("The type of the payment method must be the same as the type of the journal."))

    @api.depends('type')
    def _compute_split_transactions(self):
        for pm in self:
            pm.split_transactions = pm.type == 'pay_later'

    @api.depends('journal_id')
    def _compute_type(self):
        for pm in self:
            if pm.journal_id.type in {'cash', 'bank'}:
                pm.type = pm.journal_id.type
            else:
                pm.type = 'pay_later'

    @api.depends('type')
    def _compute_available_payment_method_types(self):
        all_types = [selection[0] for selection in self._get_payment_method_type()]
        for payment_method in self:
            if payment_method.type == "cash":
                payment_method.available_payment_method_types = [
                    payment_type for payment_type in all_types
                    if payment_type in {'cash_machine', 'none'}
                ]
            elif payment_method.type == "bank":
                payment_method.available_payment_method_types = [
                    payment_type for payment_type in all_types
                    if payment_type != 'cash_machine'
                ]
            else:
                payment_method.available_payment_method_types = []

    @api.depends('type', 'payment_method_type')
    def _compute_available_payment_providers(self):
        for payment_method in self:
            match payment_method.payment_method_type:
                case "cash_machine":
                    payment_method.available_payment_providers = [selection[0] for selection in self._get_cash_machine_selection()]
                case "terminal":
                    payment_method.available_payment_providers = [selection[0] for selection in self._get_terminal_provider_selection()]
                case "external_qr":
                    payment_method.available_payment_providers = [selection[0] for selection in self._get_external_qr_provider_selection()]
                case _:
                    payment_method.available_payment_providers = []

    @api.onchange('available_payment_method_types')
    def _onchange_available_payment_method_types(self):
        for payment_method in self:
            if payment_method.payment_method_type not in (payment_method.available_payment_method_types or []):
                payment_method.payment_method_type = 'none'

    @api.onchange('journal_id')
    def _onchange_journal_id(self):
        for pm in self:
            if pm.journal_id and pm.journal_id.type not in ['cash', 'bank']:
                raise UserError(_("Only journals of type 'Cash' or 'Bank' could be used with payment methods."))
            if pm.journal_id and pm.journal_id.type == 'bank':
                pm.outstanding_account_id = self._get_default_outstanding_account(pm.company_id or self.env.company)

    @api.model
    def _get_default_outstanding_account(self, company):
        chart_template = self.with_context(allowed_company_ids=company.root_id.ids).env['account.chart.template']
        return chart_template.ref('account_journal_payment_debit_account_id', raise_if_not_found=False) or company.transfer_account_id

    def _compute_all_providers_installed(self):
        providers_status = self.get_provider_status()
        if providers_status and all(status['state'] == 'installed' for status in providers_status):
            self.all_providers_installed = True
        else:
            self.all_providers_installed = False

    @api.depends('payment_provider', 'custom_image')
    def _compute_image(self):
        for record in self:
            if record.custom_image:
                record.image = record.custom_image
            elif record.payment_provider:
                path = f'point_of_sale/static/img/providers/{record.payment_provider}.png'
                try:
                    with file_open(path, 'rb') as image:
                        record.image = BinaryBytes(image.read())
                except OSError:
                    record.image = False

    def _inverse_image(self):
        for record in self:
            record.custom_image = record.image

    def _get_write_forbidden_fields(self):
        return {'type', 'journal_id', 'outstanding_account_id', 'receivable_account_id', 'currency_ids'}

    def _is_write_forbidden(self, fields):
        for pm in self.filtered('open_session_ids'):
            forbidden_fields = self._get_write_forbidden_fields()
            if pm.type in ('cash', 'bank') and not pm.journal_id:
                forbidden_fields -= {'journal_id', 'outstanding_account_id'}
            if not pm.outstanding_account_id:
                # Payments made without outstanding account have no journal entry, setting one cannot conflict with them
                forbidden_fields -= {'outstanding_account_id'}
            if fields & forbidden_fields:
                return True
        return False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('payment_method_type', False):
                self._force_payment_method_type_values(vals, vals['payment_method_type'])
            # Same default as the form, which only sets it for accounting users
            if vals.get('type') == 'bank' and not vals.get('outstanding_account_id'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['outstanding_account_id'] = self._get_default_outstanding_account(company).id
        return super().create(vals_list)

    def write(self, vals):
        if 'type' in vals and vals['type'] not in ['cash', 'bank']:
            vals['currency_ids'] = [Command.set(self.env.company.currency_id.ids)]

        if self._is_write_forbidden(set(vals.keys())):
            raise UserError(_('Please close and validate the following open PoS Sessions before modifying this payment method.\n'
                            'Open sessions: %s', (' '.join(self.open_session_ids.mapped('name')),)))

        if 'config_ids' in vals:
            for payment_method in self:
                new_ids = set(payment_method._fields['config_ids'].convert_to_cache(vals['config_ids'], payment_method))
                removed_ids = [config_id for config_id in payment_method.config_ids.ids if config_id not in new_ids]
                if not removed_ids:
                    continue
                blocking_sessions = payment_method.open_session_ids.filtered(lambda s: s.config_id.id in removed_ids)
                if blocking_sessions:
                    raise UserError(_(
                        "You cannot remove '%(pm)s' from %(configs)s while it has an open session.",
                        pm=payment_method.name,
                        configs=', '.join(blocking_sessions.config_id.mapped('name')),
                    ))

        if 'payment_method_type' in vals:
            self._force_payment_method_type_values(vals, vals['payment_method_type'])
            return super().write(vals)

        method_types = ('terminal', 'bank_qr_code', 'external_qr')
        *pmt_by_type, not_pmt = self.partitioned(*(
            Domain('payment_method_type', '=', method_type) for method_type in method_types
        ))

        res = True
        for method_type, pmt in zip(method_types, pmt_by_type):
            if pmt:
                forced_vals = vals.copy()
                self._force_payment_method_type_values(forced_vals, method_type, True)
                res = super(PosPaymentMethod, pmt).write(forced_vals) and res
        if not_pmt:
            res = super(PosPaymentMethod, not_pmt).write(vals) and res

        return res

    @staticmethod
    def _force_payment_method_type_values(vals, payment_method_type, if_present=False):
        if payment_method_type in ['terminal', 'external_qr', 'cash_machine']:
            disabled_fields_name = ['qr_code_method']
        elif payment_method_type == 'bank_qr_code':
            disabled_fields_name = ['payment_provider']
        else:
            disabled_fields_name = ['payment_provider', 'qr_code_method']
        if if_present:
            for name in disabled_fields_name:
                if name in vals:
                    vals[name] = False
        else:
            for name in disabled_fields_name:
                vals[name] = False

    def copy_data(self, default=None):
        default = dict(default or {}, config_ids=[(5, 0, 0)])
        vals_list = super().copy_data(default=default)

        for pm, vals in zip(self, vals_list):
            if vals.get('company_id', pm.company_id.id) != pm.company_id.id:
                # Accounts belong to the original company, create() sets the default of the new one
                vals['outstanding_account_id'] = False
            if pm.journal_id and pm.journal_id.type == 'cash':
                if ('journal_id' in default and default['journal_id'] == pm.journal_id.id) or ('journal_id' not in default):
                    vals['journal_id'] = False
        return vals_list

    @api.constrains('payment_method_type', 'journal_id', 'qr_code_method')
    def _check_payment_method(self):
        for rec in self:
            if rec.payment_method_type == "bank_qr_code":
                if (rec.journal_id.type != 'bank' or not rec.journal_id.bank_account_id):
                    raise ValidationError(_("At least one bank account must be defined on the journal to allow registering QR code payments with Bank apps."))
                if not rec.qr_code_method:
                    raise ValidationError(_("You must select a QR-code method to generate QR-codes for this payment method."))
                error_msg = rec.journal_id.bank_account_id._get_error_messages_for_qr(rec.qr_code_method, False, rec.company_id.currency_id)
                if error_msg:
                    raise ValidationError(error_msg)

    @api.constrains('config_ids')
    def _check_company_config(self):
        for payment in self:
            if self.env['pos.config'].search_count([('id', 'in', payment.config_ids.ids), ('company_id', '!=', payment.company_id.id)]):
                raise ValidationError(_("The points of sale for the payment method %s must belong to its company.", payment.name))

    @api.constrains('config_ids', 'type', 'journal_id')
    def _check_cash_method_single_shop(self):
        for method in self:
            is_cash = method.type == 'cash' or (method.journal_id and method.journal_id.type == 'cash')
            config_already_has_cash = any(m.type == 'cash' for m in method.config_ids.payment_method_ids if m.id != method.id)
            if is_cash and len(method.config_ids) > 1:
                raise ValidationError(_(
                    "Validation Error: You cannot assign the same Cash payment method to multiple POS Shops. "
                    "Please create a separate Cash payment method for each shop.",
                ))
            if method.type == 'cash' and config_already_has_cash:
                raise ValidationError(_(
                    "Validation Error: You cannot assign multiple Cash payment methods to the same POS Shop. "
                    "Please create a single Cash payment method for each shop.",
                ))

    @api.depends('payment_method_type', 'journal_id')
    def _compute_qr(self):
        for pm in self:
            if pm.payment_method_type != "bank_qr_code":
                pm.default_qr = False
                continue
            try:
                # Generate QR without amount that can then be used when the POS is offline
                pm.default_qr = pm.get_qr_code_value(False, '', '', pm.company_id.currency_id.id, False)
            except UserError:
                pm.default_qr = False

    @api.model
    def _allowed_actions_in_self_order(self):
        # This method is overridden by payment terminal modules to
        # allow their methods to be called from the Self Order Kiosk.
        # It is defined here rather than in `pos_self_order` so that
        # the payment terminal modules don't need to depend on it.
        return []

    def get_qr_code_value(self, amount, free_communication, structured_communication, currency, debtor_partner):
        """ Returns the payment payload to encode in the QR-code.

        The QR-code image itself is drawn by the POS client, so this must be the
        raw value the bank application expects (e.g. the EMV string), not the URL
        of a report rendering it.
        """
        self.ensure_one()
        if self.payment_method_type != "bank_qr_code" or not self.qr_code_method:
            raise UserError(_("This payment method is not configured to generate QR codes."))
        payment_bank = self.journal_id.bank_account_id
        debtor_partner = self.env['res.partner'].browse(debtor_partner)
        currency = self.env['res.currency'].browse(currency)

        return payment_bank.with_context(is_online_qr=True).build_qr_code_value(
            float(amount), free_communication, structured_communication, currency, debtor_partner, self.qr_code_method, silent_errors=False)

    ##############################################################
    #                 Accounting related methods                 #
    ##############################################################
    def _create_payment_line(self, session, amount, account=None, message=None, partner=None, foreign_currency=None, amount_currency=None):
        if self.type == 'cash':
            return self._create_cash_payment_line(session, amount, account, message, partner, foreign_currency, amount_currency)
        if self.type == 'bank':
            return self._create_bank_payment_line(session, amount, account, message, partner, foreign_currency, amount_currency)
        if self.type == 'pay_later':
            return self._create_pay_later_payment_line(session, amount, account, message, partner, foreign_currency, amount_currency)

        return self.env['account.move.line']

    def _create_pay_later_payment_line(self, session, amount, account=None, message=None, partner=None, foreign_currency=None, amount_currency=None):
        """
        Customer account payments are kept on the POS receivable in the
        session invoice, so the invoice only has one receivable account.
        This entry moves the amount from the POS receivable to the customer
        receivable, the POS receivable line is reconciled with the invoice
        and the customer receivable line stays open until the customer pays.
        """
        self.ensure_one()
        if not partner:
            raise UserError(_("A customer is required to use the payment method %s.", self.name))

        session_account = account or session._get_receivable_account()
        partner_account = partner.with_company(session.company_id).property_account_receivable_id
        if session_account == partner_account:
            # Already on the customer receivable (e.g. invoiced order), the
            # term line stays open until the customer pays.
            return self.env['account.move.line']

        move = self.env['account.move'].sudo().with_context(skip_invoice_sync=True).create({
            'move_type': 'entry',
            'company_id': session.company_id.id,
            'journal_id': session.config_id.closing_journal_id.id,
            'date': fields.Date.context_today(self),
            'ref': message or _(
                '%(payment_method)s POS session %(session)s',
                payment_method=self.name,
                session=session.name,
            ),
            'line_ids': [
                Command.create({
                    'name': self.name,
                    'account_id': partner_account.id,
                    'partner_id': partner.id,
                    'balance': amount,
                }),
                Command.create({
                    'name': self.name,
                    'account_id': session_account.id,
                    'partner_id': session.config_id.default_partner_id.id,
                    'balance': -amount,
                }),
            ],
        })
        move._post()
        return move.line_ids.filtered(
            lambda line: line.account_id == session_account,
        )

    def _create_bank_payment_line(self, session, amount, account=None, message=None, partner=None, foreign_currency=None, amount_currency=None):
        self.ensure_one()
        outstanding_account = self.outstanding_account_id
        pm_account = self.receivable_account_id
        session_account = session._get_receivable_account()
        destination_account = account or pm_account or session_account
        rounding = session.currency_id.rounding

        session_ref = _(
            '%(payment_method)s POS session %(session)s',
            payment_method=self.name,
            session=session.name,
        )
        payment_vals = {
            'amount': abs(amount),
            'journal_id': self.journal_id.id,
            'force_outstanding_account_id': outstanding_account.id,
            'destination_account_id': destination_account.id,
            'memo': message or session_ref,
            # 'payment_reference': message or session_ref,
            'pos_payment_method_id': self.id,
            'pos_session_id': session.id,
            'partner_id': partner.id if partner else None,
            'company_id': self.company_id.id,
        }

        if foreign_currency and amount_currency:
            # account.payment has no foreign currency counterpart: a payment received in
            # another currency is simply a payment expressed in that currency, which is
            # then converted to the company currency by the payment itself.
            payment_vals.update({
                'currency_id': foreign_currency,
                'amount': abs(amount_currency),
            })
        if not self.journal_id.inbound_payment_method_line_ids:
            raise ValidationError(_(
                "Journal '%(journal_name)s' has no incoming payment method, so the payments of POS method '%(payment_method)s' cannot be recorded. Add a line with the 'Manual Payment' method in the journal's 'Incoming Payments' tab.",
                journal_name=self.journal_id.name,
                payment_method=self.name,
            ))
        if float_compare(amount, 0, precision_rounding=rounding) < 0 and not self.journal_id.outbound_payment_method_line_ids:
            raise ValidationError(_(
                "Journal '%(journal_name)s' has no outgoing payment method, so the payments of POS method '%(payment_method)s' cannot be recorded. Add a line with the 'Manual Payment' method in the journal's 'Outgoing Payments' tab.",
                journal_name=self.journal_id.name,
                payment_method=self.name,
            ))
        account_payment = self.env['account.payment'].sudo().with_context(pos_payment=True).create(payment_vals)

        if float_compare(amount, 0, precision_rounding=rounding) < 0:
            # For refunds, only flip the payment direction don't swap accounts.
            # outstanding_account_id is computed from force_outstanding_account_id
            # and cannot be overridden by a direct write, so swapping via
            # outstanding_account_id silently fails and leaves both sides on the same account.
            account_payment.write({'payment_type': 'outbound'})

        # Without an outstanding account the payment gets no journal entry to reconcile
        if not account_payment.outstanding_account_id:
            raise UserError(_(
                "The payment method %(payment_method)s has no outstanding account, its payments cannot be posted.\n"
                "Set an outstanding account on it.",
                payment_method=self.name,
            ))

        account_payment.action_post()
        if float_compare(amount, 0, precision_rounding=rounding) < 0:
            # Outbound: receivable sits on the debit side.
            return account_payment.move_id.line_ids.filtered(
                lambda line: line.account_id == destination_account and line.debit > 0,
            )

        return account_payment.move_id.line_ids.filtered(
            lambda line: line.account_id == destination_account,
        )

    def _create_cash_payment_line(self, session, amount, account=None, message=None, partner=None, foreign_currency=None, amount_currency=None):
        """
        Use account.bank.statement.line for cash PMs.
        Pass counterpart_account_id to bypass the journal suspense account
        and land the counterpart directly on the POS receivable, so it
        can be reconciled with the out_receipt payment_term line below.
        """
        self.ensure_one()
        if self.type != 'cash':
            raise ValueError(_('Only cash payment methods can use cash payment lines.'))

        BankStatementLine = self.env['account.bank.statement.line'].with_context(
            no_retrieve_partner=True,
        )
        profit_account = self.journal_id.profit_account_id
        loss_account = self.journal_id.loss_account_id
        pm_account = profit_account if amount > 0 else loss_account
        destination_account = account or pm_account
        # The statement line stores both amounts, so they must agree on the sign.
        foreign_amount = copysign(amount_currency, amount) if foreign_currency and amount_currency else 0.0
        session_ref = message or _(
            '%(payment_method)s POS session %(session)s',
            payment_method=self.name,
            session=session.name,
        )
        statement_line = BankStatementLine.sudo().create({
            # Keep the sign: a negative amount is a refund, i.e. cash going out.
            'amount': amount,
            'amount_currency': foreign_amount,
            'foreign_currency_id': foreign_currency if foreign_amount else False,
            'company_id': session.company_id.id,
            'journal_id': self.journal_id.id,
            'date': fields.Date.context_today(self),
            'partner_id': partner.id if partner else None,
            'statement_id': session.bank_statement_id.id,
            'pos_session_id': session.id,
            'counterpart_account_id': destination_account.id,
            'payment_ref': session_ref,
        })
        statement_line.move_id.ref = session_ref
        return statement_line.move_id.line_ids.filtered(
            lambda line, acc=destination_account: line.account_id == acc,
        )
