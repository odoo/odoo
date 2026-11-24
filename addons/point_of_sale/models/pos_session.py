# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
from collections import defaultdict
from datetime import timedelta

from markupsafe import Markup

from odoo import Command, _, api, fields, models
from odoo.fields import Domain
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_is_zero, format_datetime, plaintext2html

_logger = logging.getLogger(__name__)


class PosSession(models.Model):
    _name = 'pos.session'
    _order = 'id desc'
    _description = 'Point of Sale Session'
    _inherit = ['mail.thread', 'mail.activity.mixin', "pos.bus.mixin", 'pos.load.mixin']

    company_id = fields.Many2one(
        'res.company',
        related='config_id.company_id',
        string="Company",
        readonly=True,
    )
    config_id = fields.Many2one(
        'pos.config',
        string='Point of Sale',
        required=True,
        index=True,
    )
    user_id = fields.Many2one(
        'res.users', string='Opened By',
        required=True,
        index=True,
        readonly=False,
        default=lambda self: self.env.uid,
        ondelete='restrict')
    currency_id = fields.Many2one(
        'res.currency',
        related='config_id.currency_id',
        string="Currency",
        readonly=False,
    )
    name = fields.Char(string='Session ID', readonly=True, default='/')
    start_at = fields.Datetime(string='Opening Date', readonly=True)
    stop_at = fields.Datetime(string='Closing Date', readonly=True, copy=False)
    opening_notes = fields.Text(string="Opening Notes")
    closing_notes = fields.Text(string="Closing Notes")
    state = fields.Selection(
        [
            ('opening_control', 'Opening Control'),
            ('opened', 'In Progress'),
            ('closing_control', 'Closing Control'),
            ('closed', 'Closed & Posted'),
        ],
        string='Status',
        required=True,
        readonly=True,
        index=True,
        copy=False,
        default='opening_control',
    )

    # Cash control fields
    bank_statement_id = fields.Many2one(
        'account.bank.statement',
        string='Bank Statement',
        index='btree_not_null',
        readonly=True)
    bank_statement_line_ids = fields.One2many(
        'account.bank.statement.line',
        related='bank_statement_id.line_ids',
        string="Bank Transactions",
        readonly=True)
    opening_balance = fields.Monetary(
        string='Opening Balance',
        related='bank_statement_id.balance_start',
        readonly=True)
    closing_balance = fields.Monetary(
        string='Closing Balance',
        related='bank_statement_id.balance_end_real',
        readonly=True,
    )
    closing_difference = fields.Monetary(
        string='Closing Difference',
        compute='_compute_closing_difference',
    )
    sale_move_count = fields.Integer(
        string='Number of related sales journal entries',
        compute='_compute_account_move_count',
    )
    refund_move_count = fields.Integer(
        string='Number of related refunds journal entries',
        compute='_compute_account_move_count',
    )
    sale_move_ids = fields.One2many(
        'account.move',
        'pos_session_sales_id',
        string='Sales Entry',
    )
    refund_move_ids = fields.One2many(
        'account.move',
        'pos_session_refunds_id',
        string='Refunds Entry',
    )
    correction_move_ids = fields.One2many(
        'account.move',
        'pos_session_correction_id',
        string='Correction Entries',
    )
    move_ids = fields.Many2many(
        'account.move',
        string='Related Journal Entries',
        compute='_compute_move_ids',
        search='_search_move_ids',
    )
    account_move_count = fields.Integer(
        string='Number of related journal entries',
        compute='_compute_account_move_count',
    )
    order_ids = fields.One2many('pos.order', 'session_id', string='Orders')
    order_count = fields.Integer(compute='_compute_order_count')
    payment_method_ids = fields.Many2many(
        'pos.payment.method',
        related='config_id.payment_method_ids',
        string='Payment Methods',
    )
    total_payments_amount = fields.Float(
        compute='_compute_total_payments_amount',
        string='Total Payments Amount',
    )
    is_in_company_currency = fields.Boolean(
        'Is Using Company Currency',
        compute='_compute_is_in_company_currency',
    )

    @api.depends('closing_balance', 'opening_balance')
    def _compute_closing_difference(self):
        for record in self:
            record.closing_difference = record.closing_balance - record.opening_balance

    def write(self, vals):
        if vals.get('state') == 'closed':
            for record in self:
                record.config_id._notify(('CLOSING_SESSION', {
                    'device_identifier': self.env.context.get('device_identifier', False),
                    'session_id': record.id,
                }))
        return super().write(vals)

    @api.depends_context('display_start_at')
    def _compute_display_name(self):
        super()._compute_display_name()
        if not self.env.context.get('display_start_at'):
            return
        for rec in self:
            rec.display_name += f" - {format_datetime(self.env, rec.start_at, dt_format='short')}"

    @api.model
    def _load_pos_data_models(self, config):
        return [
            'pos.config', 'pos.preset', 'resource.calendar.attendance', 'pos.order',
            'pos.order.line', 'pos.payment', 'pos.payment.method', 'pos.printer',
            'pos.category', 'pos.bill', 'res.company', 'account.tax', 'account.tax.group',
            'product.template', 'product.product', 'product.attribute', 'product.attribute.custom.value',
            'product.template.attribute.line', 'product.template.attribute.value',
            'product.combo', 'product.combo.item', 'res.users', 'res.partner',
            'product.uom', 'decimal.precision', 'uom.uom', 'res.country', 'res.country.state',
            'res.lang', 'product.category', 'product.pricelist', 'product.pricelist.item',
            'account.cash.rounding', 'account.fiscal.position', 'res.currency', 'pos.note',
            'product.tag', 'account.move', 'account.account',
            'pos.snooze', 'pos.prep.order', 'pos.prep.line', 'ir.ui.view']

    @api.model
    def _load_pos_data_domain(self, data):
        return [('id', '=', self.id)]

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'name', 'user_id', 'config_id', 'start_at', 'stop_at',
            'payment_method_ids', 'state', 'access_token',
        ]

    def load_data(self, local_data={}):
        """
        Load POS data for the session, optionally scoped by what the client already holds.

        param local_data: dict with the following optional keys:

        - ``models`` (list): restrict the response to these model names only.
        - ``records`` (dict): per-model mapping of ``{id: write_date}`` already in the client cache;
          used to compute records that should be removed locally, or updated.
        - ``search_params`` (dict): per-model overrides for ``domain``, ``offset``, ``limit``, and ``context`` passed to ``_load_pos_metadata``.
        - ``only_records`` (bool): if ``True``, return ``{model: [records]}`` without metadata (fields, relations, etc.).

        :return: A dictionary where the keys are the model names and the values are list of records
         if ``only_records`` is ``True``, or a dictionary with the following keys:

        - ``records``: list of records
        - ``fields``: list of fields
        - ``relations``: list of relations
        - ``to_remove``: list of ids that should be removed from the client cache.
          Present only if local_data['records'] is not empty.
        """
        default_params = {
            'models': [],
            'records': {},
            'search_params': {},
            'only_records': False,
        }
        local_data = default_params | local_data
        models = self._load_pos_data_models(self.config_id)
        metadata = self._load_metadata(models, local_data['search_params'])
        to_read = metadata
        if local_data['models']:
            to_read = {model: data for model, data in metadata.items() if model in local_data['models']}
        data = self._read_from_metadata(to_read, local_data, self.config_id)
        if local_data['only_records']:
            return {model: d['records'] for model, d in data.items()}
        if local_data['records']:
            # Add data to remove from the indexedDB
            data_to_remove = self.filter_local_data({model: list(d.keys()) for model, d in local_data['records'].items()})
            for model, ids in data_to_remove.items():
                if model in data:
                    data[model]['to_remove'] = ids

        # If there are more models than last time, we need to add the metadata (especially fields and relations) to the response
        for model, d in metadata.items():
            if not model in data:
                data[model] = {
                    'records': [],
                }
            del d['records']
            data[model].update(d)
        return data

    def _load_metadata(self, models, search_params={}):
        records = {}
        self._load_pos_metadata(records, search_params.get('pos.session', {'limit': 1}))
        self.env['pos.config']._load_pos_metadata(records, search_params.get('pos.config', {'limit': 1}))
        for model in models:
            if model in ['pos.session', 'pos.config']:
                continue
            try:
                params = search_params.get(model, {})
                context = {**self.env.context, **params.get('context', {})}
                self.env[model].with_context(context)._load_pos_metadata(records, params)
            except AccessError as e:
                records[model] = {
                    **self.env[model]._load_pos_data_domain_and_dependencies(records),
                    'records': self.env[model],
                }
                if model != 'ir.ui.view':
                    # The model ir.ui.view can rarely be accessed so it will raise a warning
                    # almost every single time. We load it only to load the templates.
                    _logger.info("Could not load model %s due to AccessError: %s", model, e)
        return records

    @api.model
    def _read_from_metadata(self, server_data, local_data, config_id):
        response = {}
        for model, data in server_data.items():
            try:
                del data['domain']
                response[model] = self.env[model]._read_pos_data_from_metadata(data, local_data, config_id)
            except AccessError as e:
                response[model] = {
                    **data,
                    'records': [],
                }
                _logger.info("Could not load model %s due to AccessError: %s", model, e)

        return response

    def filter_local_data(self, models_to_filter):
        non_existent_and_inactive_ids = {}
        for model, ids in models_to_filter.items():
            ids = list(map(int, ids))
            if model not in self.env:
                # model no longer exists (ex: module uninstalled)
                non_existent_and_inactive_ids[model] = ids
                continue
            domain = [('id', 'in', ids)]
            if model == 'product.pricelist.item':
                # For product pricelist items, we only keep those whose pricelist is active
                domain = Domain.AND([domain, [('pricelist_id.active', '=', True)]])
            elif model == 'product.template.attribute.value':
                # Archived values are flagged by ptav_active, there is no active field
                domain = Domain.AND([domain, [('ptav_active', '=', True)]])
            try:
                existing_active_records = self.env[model].search_read(domain, ['id'])
            except AccessError:
                continue
            existing_active_records = [r['id'] for r in existing_active_records]

            non_existent_and_inactive_ids[model] = list(set(ids) - set(existing_active_records))

        return non_existent_and_inactive_ids

    def delete_opening_control_session(self):
        self.ensure_one()
        if not self.exists():
            return {
                'status': 'success',
            }
        if self.state != 'opening_control' or len(self.order_ids) > 0:
            raise UserError(_("You can only cancel a session that is in opening control state and has no orders."))
        self._delete_session()
        return {
            'status': 'success',
        }

    def _delete_session(self):
        self.sudo().unlink()

    @api.depends('currency_id', 'company_id.currency_id')
    def _compute_is_in_company_currency(self):
        for session in self:
            session.is_in_company_currency = session.currency_id == session.company_id.currency_id

    @api.depends('order_ids.payment_ids.amount')
    def _compute_total_payments_amount(self):
        result = self.env['pos.payment']._read_group(self._get_captured_payments_domain(), ['session_id'], ['amount:sum'])
        session_amount_map = {session.id: amount for session, amount in result}
        for session in self:
            session.total_payments_amount = session_amount_map.get(session.id) or 0

    def _search_move_ids(self, operator, value):
        moves = self.env['account.move'].search([('id', operator, value)])
        return [
            '|',
            ('sale_move_ids', 'in', moves.ids),
            ('refund_move_ids', 'in', moves.ids),
        ]

    @api.depends('sale_move_ids', 'refund_move_ids')
    def _compute_move_ids(self):
        for session in self:
            session.move_ids = session.sale_move_ids | session.refund_move_ids

    def _compute_order_count(self):
        orders_data = self.env['pos.order']._read_group([('session_id', 'in', self.ids)], ['session_id'], ['__count'])
        sessions_data = {session.id: count for session, count in orders_data}
        for session in self:
            session.order_count = sessions_data.get(session.id, 0)

    @api.constrains('config_id')
    def _check_pos_config(self):
        if self.env.context.get('onboarding_creation', False):
            return
        if self._read_group(
            [('state', '!=', 'closed'), ('config_id', 'in', self.config_id.ids)],
            ['config_id'],
            having=[('__count', '>', 1)],
        ):
            raise ValidationError(_("Another session is already opened for this point of sale."))

    @api.constrains('start_at')
    def _check_start_date(self):
        for record in self:
            journal = record.config_id.journal_id
            company = journal.company_id
            start_date = record.start_at.date()
            violated_lock_dates = company._get_violated_lock_dates(start_date, True, journal)
            if violated_lock_dates:
                raise ValidationError(_("You cannot create a session starting before: %(lock_date_info)s",
                                        lock_date_info=self.env['res.company']._format_lock_dates(violated_lock_dates)))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            config_id = vals.get('config_id') or self.env.context.get('default_config_id')
            if not config_id:
                raise UserError(_("You should assign a Point of Sale to your session."))

            # journal_id is not required on the pos_config because it does not
            # exists at the installation. If nothing is configured at the
            # installation we do the minimal configuration. Impossible to do in
            # the .xml files as the CoA is not yet installed.
            vals.update(self._get_default_session_vals(config_id))

        if self.env.user.has_group('point_of_sale.group_pos_user'):
            sessions = super(PosSession, self.sudo()).create(vals_list)
        else:
            sessions = super().create(vals_list)

        return sessions

    @api.model
    def _get_default_session_vals(self, config_id):
        return {'config_id': config_id}

    def get_session_orders(self):
        return self.env['pos.order'].search([
            ('session_id', '=', self.id),
            '|', ('preset_time', '=', False), ('preset_time', '<=', fields.Datetime.now())
        ])

    def get_order_count_by_preset(self):
        orders = self.order_ids.filtered(lambda o: o.state != 'cancel' and o.preset_id and o.preset_time and o.preset_time > fields.Datetime.now())
        orders_by_preset = {}
        for order in orders:
            if order.preset_id.id not in orders_by_preset:
                orders_by_preset[order.preset_id.id] = {
                    'id': order.preset_id.id,
                    'name': order.preset_id.name,
                    'count': 0,
                }
            orders_by_preset[order.preset_id.id]['count'] += 1
        return list(orders_by_preset.values())

    @api.model
    def _launch_cron_generate_invoice_period(self, additional_domain=[]):
        domain = [
            ('state', '!=', 'closed'),
            ('order_ids', '!=', False),
            ('config_id.session_closing_mode', '=', 'daily'),
        ]
        domain += additional_domain
        sessions = self.search(domain)
        for session in sessions:
            try:
                with self.env.cr.savepoint():
                    session.with_company(session.company_id)._validate_session_accounting()
            except UserError as e:
                _logger.warning("Failed to validate session accounting for session %s: %s", session.id, e)
            except Exception as e:  # noqa: BLE001
                # We don't block the cron if one session fails to validate, we log the error and continue with the next session
                # The savepoint ensures a failure here does not leave partial accounting entries behind
                _logger.error("Failed to validate session accounting for session %s: %s", session.id, e)

    @api.model
    def _cron_generate_invoice_period(self):
        """
        The cron runs every 10 minutes. A session matches only if its
        configured closing hour falls within the (now - 10min, now]
        window, so each session is processed at most once per day.
        """
        now = fields.Datetime.now()
        window_start_dt = now - timedelta(minutes=10)

        # float hours, 21:30 => 21.5
        window_end = now.hour + now.minute / 60.0 + now.second / 3600.0
        window_start = (window_start_dt.hour + window_start_dt.minute / 60.0 + window_start_dt.second / 3600.0)
        domain = []

        if window_start <= window_end:
            # normal case, (14.33, 14.5)
            domain += [
                ('config_id.session_closing_daily_hour', '>', window_start),
                ('config_id.session_closing_daily_hour', '<=', window_end),
            ]
        else:
            # window wraps midnight, (23.83, 0.0) => match > 23.83 or <= 0.0
            domain += [
                '|',
                ('config_id.session_closing_daily_hour', '>', window_start),
                ('config_id.session_closing_daily_hour', '<=', window_end),
            ]

        self._launch_cron_generate_invoice_period(domain)

    def close_session_from_ui(self, payment_method_closing={}, opening_notes=None, closing_notes=None):
        """
        Main entry point for closing a session from the UI. It will
        perform all necessary checks and operations to close the session
        """
        self.ensure_one()
        if any(order.state == 'draft' for order in self.get_session_orders()):
            return {
                'status': False,
                'type': 'draft_orders',
                'message': _("You cannot close the POS while there are still draft orders for the day."),
                'redirect': False,
            }

        if self.state == 'closed':
            return {
                'status': False,
                'type': 'session_already_closed',
                'message': _("This session is already closed."),
                'redirect': True,
            }

        self.config_id.close_session_snoozes()
        future_orders = self.order_ids.filtered_domain([
            ('preset_time', '!=', False),
            ('preset_time', '>', fields.Datetime.now()),
            ('state', '=', 'draft'),
        ])
        future_orders.session_id = False

        self.with_company(self.company_id)._validate_session_accounting()
        self._handle_bank_payment_method_difference(payment_method_closing)
        self._handle_cash_statement_entries(payment_method_closing)

        statement = self.sudo().bank_statement_id
        if statement:
            statement._compute_balance_end_real()

        if edited_orders := self.get_session_orders().filtered(lambda o: o.is_edited):
            order_links = Markup().join(
                Markup("<li>%s</li>") % order._get_html_link() for order in edited_orders
            )
            body = _(
                "Edited order(s) during the session:%s",
                Markup("<br/><ul>%s</ul>") % order_links,
            )
            self.message_post(body=body)

        self.post_close_register_message(opening_notes, closing_notes)

        self.write({
            'state': 'closed',
            'stop_at': self.stop_at or fields.Datetime.now(),
        })
        self.env['pos.snapshot']._enqueue(self)
        self._get_closed_orders().write({'state': 'done'})
        self.env.flush_all()  # ensure sale.report is up to date
        return {'status': True}

    def post_close_register_message(self, opening_notes=None, closing_notes=None):
        message = _('Register Closed\n')
        if closing_notes:
            message += _('Closing notes: %s\n', closing_notes)
            self.closing_notes = closing_notes
        if opening_notes and self.opening_notes != opening_notes:
            message += _('Opening notes: %s\n', opening_notes)
            self.opening_notes = opening_notes
        self.message_post(body=plaintext2html(message), author_id=self._get_message_author().id)

    def _get_message_author(self):
        return self.env.user.partner_id

    def get_cash_in_out_list(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("You don't have the access rights to get the cash in/out list."))
        cash_in_count = 0
        cash_out_count = 0
        cash_in_out_list = []
        for cash_move in self.sudo().bank_statement_line_ids.sorted('create_date'):
            if cash_move.amount > 0:
                cash_in_count += 1
                name = f'Cash in {cash_in_count}'
            else:
                cash_out_count += 1
                name = f'Cash out {cash_out_count}'
            cash_in_out_list.append({
                'name': cash_move.payment_ref or name,
                'amount': cash_move.amount,
                'id': cash_move.id,
                'date': cash_move.create_date,
                'cashier_name': self._get_cash_move_cashier_name(cash_move),
            })
        return cash_in_out_list

    def get_closing_control_data(self):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("You don't have the access rights to get the point of sale closing control data."))
        self.ensure_one()
        orders = self._get_order_for_session_closing()
        cash_pm = self.config_id._get_cash_payment_method()
        non_cash_payment_method_ids = self.payment_method_ids - cash_pm
        non_cash_payments_grouped_by_method_id = {pm: orders.payment_ids.filtered(lambda p: p.payment_method_id == pm) for pm in non_cash_payment_method_ids}
        cash_in_out_list = self.get_cash_in_out_list()
        opening_amount = self.config_id._get_opening_balance()

        return {
            'orders_details': {
                'quantity': len(orders),
                'amount': sum(orders.mapped('amount_total')),
            },
            'opening_notes': self.opening_notes or "",
            'default_cash_details': {
                'name': cash_pm.name,
                'amount': self._get_expected_cash(self._get_cash_moves()[self.id, cash_pm.journal_id.id]),
                'opening': opening_amount,
                'payment_amount': self._get_pending_cash_amount(),
                'moves': cash_in_out_list,
                'id': cash_pm.id,
                'editable': True,
                'is_default_cash': True,
            } if cash_pm else {},
            'non_cash_payment_methods': [{
                'name': pm.name,
                'amount': self.currency_id.round(amount),
                'number': len(non_cash_payments_grouped_by_method_id[pm]),
                'id': pm.id,
                'editable': pm.type == 'bank',
            } for pm in non_cash_payment_method_ids
            if (amount := sum(non_cash_payments_grouped_by_method_id[pm].mapped('amount')))],
            'is_manager': self.env.user.has_group("point_of_sale.group_pos_manager"),
            'amount_authorized_diff': self.config_id.amount_authorized_diff if self.config_id.set_maximum_difference else None,
        }

    def _get_payment_control_data(self):
        """Expected, counted and difference amounts per session and payment method, in the session currency."""
        payment_groups = self.env['pos.payment']._read_group(
            self._get_captured_payments_domain(),
            ['session_id', 'payment_method_id'],
            ['amount:sum'],
        )
        paid_amounts = {(session, method): amount for session, method, amount in payment_groups}
        # A session still has cash to count when no orders were paid in cash.
        for session in self:
            if cash_method := session.config_id._get_cash_payment_method():
                paid_amounts.setdefault((session, cash_method), 0.0)

        cash_moves_by_session = self._get_cash_moves()
        result = {}
        for (session, method), paid_amount in paid_amounts.items():
            cash_moves = cash_moves_by_session[session.id, method.journal_id.id]
            expected = session._get_expected_cash(cash_moves) if method.type == 'cash' else paid_amount
            difference = session._get_counting_difference(method, cash_moves)
            result[session, method] = {
                'expected': expected,
                'counted': None if difference is None else expected + difference,
                'difference': difference,
            }
        return result

    def _get_expected_cash(self, cash_moves):
        """Cash that should be in the drawer, before the counting difference."""
        self.ensure_one()
        if self.state == 'closed':
            cash_moves -= self._get_cash_difference_move(cash_moves)
            amount = self.opening_balance + sum(cash_moves.mapped('amount'))
        else:
            amount = self.sudo().bank_statement_id.balance_end + self._get_pending_cash_amount()
        return self.currency_id.round(amount)

    def _get_pending_cash_payments(self):
        """Cash payments added to the cash statement only at closing, unlike the invoiced ones."""
        self.ensure_one()
        cash_method = self.config_id._get_cash_payment_method()
        non_invoiced_orders, _invoiced_orders = self._get_invoiced_and_non_invoiced_orders()
        return non_invoiced_orders.payment_ids.filtered(lambda payment: payment.payment_method_id == cash_method)

    def _get_pending_cash_amount(self):
        return self.currency_id.round(sum(self._get_pending_cash_payments().mapped('amount')))

    def _get_cash_moves(self):
        """Cash moves per session and journal, including the one booking the counting difference."""
        # POS users can only read accounting entries linked to an order.
        cash_moves = self.env['account.bank.statement.line'].sudo().search_fetch(
            [('pos_session_id', 'in', self.ids)],
            ['amount', 'move_id', 'payment_ref', 'pos_session_id', 'journal_id'],
            order='id',
        )
        return defaultdict(
            cash_moves.browse,
            cash_moves.grouped(lambda move: (move.pos_session_id.id, move.journal_id.id)),
        )

    def _get_cash_difference_move(self, cash_moves):
        """Cash move booking the counting difference, always the last one of a closed session."""
        last_move = cash_moves[-1:]
        journal = last_move.journal_id
        difference_accounts = journal.profit_account_id | journal.loss_account_id
        is_difference = self.state == 'closed' and difference_accounts & last_move.move_id.line_ids.account_id
        return last_move if is_difference else last_move.browse()

    def _get_counting_difference(self, payment_method, cash_moves):
        """Difference booked at closing for a payment method, or None when nothing was counted."""
        self.ensure_one()
        # The cashier only counts cash and bank, when closing the session.
        if self.state != 'closed' or payment_method.type not in ('cash', 'bank'):
            return None
        if payment_method.type == 'cash':
            return self._get_cash_difference_move(cash_moves).amount

        # Correction moves have no link to their payment method, so match them by journal and method name.
        journal = payment_method.journal_id
        names = {payment_method.with_context(lang=lang).name for lang, _name in self.env['res.lang'].get_installed()}
        correction_move = self.sudo().correction_move_ids.filtered(
            lambda move: move.journal_id == journal and names.intersection(move.line_ids.mapped('name')),
        )[:1]
        is_loss = journal.loss_account_id in correction_move.line_ids.account_id
        return -correction_move.amount_total if is_loss else correction_move.amount_total

    def show_linked_account_move(self):
        self.ensure_one()
        all_related_moves = self._get_session_and_order_account_moves()
        return {
            'name': _('Invoices'),
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'domain': [('id', 'in', all_related_moves.ids)],
            'views': [
                (self.env.ref('account.view_move_tree').id, 'list'),
                (self.env.ref('account.view_move_form').id, 'form'),
            ],
        }

    @api.depends('sale_move_ids', 'refund_move_ids')
    def _compute_account_move_count(self):
        for record in self:
            record.account_move_count = len(record._get_session_and_order_account_moves())
            record.sale_move_count = len(record.sale_move_ids)
            record.refund_move_count = len(record.refund_move_ids)

    def _get_session_and_order_account_moves(self):
        return self.sale_move_ids | self.refund_move_ids | self.order_ids.mapped('account_move') | self.order_ids.reversed_move_ids

    def _get_related_account_moves(self):
        invoices = self._get_session_and_order_account_moves()
        invoice_payments = self.mapped('order_ids.payment_ids.account_move_id')
        cash_moves = self.bank_statement_line_ids.mapped('move_id')
        reversal_moves = self.mapped('order_ids.reversed_move_ids')
        return invoices |\
            invoice_payments |\
            self.correction_move_ids |\
            cash_moves |\
            reversal_moves

    def action_show_payments_list(self):
        return {
            'name': _('Payments'),
            'type': 'ir.actions.act_window',
            'res_model': 'pos.payment',
            'view_mode': 'list,form',
            'domain': self._get_captured_payments_domain(),
            'context': {'search_default_group_by_payment_method': 1},
        }

    def _get_captured_payments_domain(self):
        return [('session_id', 'in', self.ids), ('pos_order_id.state', 'in', ['paid', 'invoiced', 'done'])]

    def open_frontend_cb(self):
        """Open the pos interface with config_id as an extra argument.

        In vanilla PoS each user can only have one active session, therefore it was not needed to pass the config_id
        on opening a session. It is also possible to login to sessions created by other users.

        :returns: dict
        """
        if not self.ids:
            return {}
        return self.config_id.open_ui()

    def _set_opening_control_data(self, cashbox_value: int, notes: str):
        """
        Internal logic for opening the session.
        Inherit this method to add custom logic before the sequence is assigned.
        """
        self.state = 'opened'
        self.start_at = fields.Datetime.now()
        cash_pm = self.config_id._get_cash_payment_method()
        self._handle_cash_statement_entries({
            cash_pm.id: cashbox_value,
        })

        message = _('Register Opened')
        if notes:
            self.opening_notes = notes
            message += _('\nOpening Notes: %s', notes)
        self.message_post(body=plaintext2html(message), author_id=self._get_message_author().id)

    def set_opening_control(self, cashbox_value: int, notes: str):
        """
        Public method to open the session.
        This calls the internal logic and, if successful, assigns the sequence name.

        DO NOT INHERIT THIS METHOD. Inherit _set_opening_control_data instead.
        """
        if self.state != 'opening_control':
            return {
                'pos.session': self._load_pos_data_read(self, self.config_id)
            }

        sequence_ctx = self.env['ir.sequence'].with_context(
            company_id=self.config_id.company_id.id,
        )
        sequence = sequence_ctx.search([
            ('code', '=', 'pos.session'),
            ('company_id', 'in', [self.config_id.company_id.id, False]),
        ], order='company_id', limit=1)

        first = (self.config_id.name if sequence.prefix == '/' else '')
        second = sequence.next_by_code('pos.session')
        third = (self.name if self.name != '/' else '')
        self.name = first + second + third
        self._set_opening_control_data(cashbox_value, notes)
        return {
            'pos.session': self._load_pos_data_read(self, self.config_id)
        }

    def action_view_order(self):
        return {
            'name': _('Orders'),
            'res_model': 'pos.order',
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('point_of_sale.view_pos_order_tree_no_session_id').id, 'list'),
                (self.env.ref('point_of_sale.view_pos_pos_form').id, 'form'),
                ],
            'type': 'ir.actions.act_window',
            'domain': [('session_id', 'in', self.ids)],
        }

    @api.model
    def _alert_old_session(self):
        # If the session is open for more then one week,
        # log a next activity to close the session.
        sessions = self.sudo().search([('start_at', '<=', (fields.Datetime.now() - timedelta(days=7))), ('state', '!=', 'closed')])
        for session in sessions:
            if self.env['mail.activity'].search_count([('res_id', '=', session.id), ('res_model', '=', 'pos.session')]) == 0:
                session.activity_schedule(
                    'point_of_sale.mail_activity_old_session',
                    user_id=session.user_id.id,
                    note=_(
                        "Your PoS Session is open since %(date)s, we advise you to close it and to create a new one.",
                        date=session.start_at,
                    ),
                )

    def _get_cash_move_cashier_name(self, cash_move):
        return cash_move.create_uid.name

    def try_cash_in_out(self, _type, amount, reason, partner_id):
        if not self.env.user._has_cash_move_permission():
            raise AccessError(_("You don't have the access rights to perform a cash in/out."))

        sign = 1 if _type == 'in' else -1
        cash_pm = self.config_id._get_cash_payment_method()
        if not cash_pm:
            raise UserError(_("There is no cash payment method for this PoS Session"))

        message = f'{self.name}-{_type}-{reason}'
        signed_amount = amount * sign
        # partner_id is the cashier, not the counterpart of the cash move
        cash_pm._create_payment_line(
            self._get_cash_move_session(),
            signed_amount,
            cash_pm.journal_id.suspense_account_id,
            message,
        )

    def delete_cash_in_out(self, absl_id, partner_id):
        if not self.env.user._has_cash_delete_permission():
            raise AccessError(_("You don't have the access rights to delete a cash in/out."))
        absl = self.env['account.bank.statement.line'].browse(absl_id).sudo()
        if absl not in self.sudo().bank_statement_line_ids:
            raise AccessError(_("You cannot delete a cash move that is not linked to this session."))
        cashier_name = self._get_cash_move_cashier_name(absl)
        amount = absl.amount
        action = (cashier_name + ': ' if cashier_name else '') + str(amount)
        absl.unlink()
        self.log_partner_message(partner_id, action, "CASH_IN_OUT_UNLINK")

    def _get_cash_move_session(self):
        self.ensure_one()
        if self.state not in ('closing_control', 'closed'):
            return self
        open_session = self.search([
            ('state', '=', 'opened'),
            ('config_id', '=', self.config_id.id),
        ], limit=1)
        return open_session or self

    def log_partner_message(self, partner_id, action, message_type):
        if message_type == 'ACTION_CANCELLED':
            body = _('Action cancelled (%(ACTION)s)', ACTION=action)
        elif message_type == 'CASH_DRAWER_ACTION':
            body = _('Cash drawer opened (%(ACTION)s)', ACTION=action)
        elif message_type == 'CASH_IN_OUT_UNLINK':
            body = _('Cash move deleted: %s', action)
        self.message_post(body=body, author_id=partner_id)

    def _get_closed_orders(self):
        return self.order_ids.filtered(lambda o: o.state not in ['draft', 'cancel'])

    def _get_order_for_session_closing(self):
        return self._get_closed_orders()

    ##############################################################
    #                 Accounting related methods                 #
    ##############################################################
    def _handle_bank_payment_method_difference(self, payment_method_closing={}):
        """
        This method will create a new account.move after session closing
        for each bank payment method with a difference between the amount of
        the payments and the amount counted in the closing. This can happen
        when the cashier forget to enter an amount for a bank payment method
        in the closing, or when there is a difference between the amount entered
        and the amount of the payments
        """
        other_payment_methods = self.payment_method_ids.filtered_domain([
            ('type', '=', 'bank'),
        ])

        for pm in other_payment_methods:
            payments = self.order_ids.mapped('payment_ids').filtered(
                lambda p: p.payment_method_id == pm,
            )

            # If not provided skip the reconciliation of the payment method,
            # this can happen when the session is closed from the UI and not
            # all the payment methods are sent by the frontend
            if str(pm.id) not in payment_method_closing and pm.id not in payment_method_closing:
                continue

            counted = payment_method_closing.get(str(pm.id), 0)
            counted = counted or payment_method_closing.get(pm.id, 0)
            diff = sum(payments.mapped('amount')) - counted

            if float_is_zero(diff, precision_rounding=self.currency_id.rounding):
                continue

            journal = pm.journal_id
            if not journal:
                continue

            pm_account = pm.receivable_account_id or self._get_receivable_account()
            correction_account = journal.loss_account_id if diff > 0 else journal.profit_account_id

            if not correction_account:
                continue

            abs_difference = abs(diff)
            move_ctx = self.env['account.move'].sudo().with_context(
                linked_to_pos=True,
            )
            move = move_ctx.create({
                'journal_id': journal.id,
                'date': fields.Date.context_today(self),
                'ref': _(
                    'Bank difference for %(pm)s in %(session)s',
                    pm=pm.name,
                    session=self.name,
                ),
                'line_ids': [
                    Command.create({
                        'name': pm.name,
                        'account_id': pm_account.id,
                        'amount_currency': abs_difference if diff < 0 else -abs_difference,
                    }),
                    Command.create({
                        'name': pm.name,
                        'account_id': correction_account.id,
                        'amount_currency': -abs_difference if diff < 0 else abs_difference,
                    }),
                ],
            })
            move._post()
            self.correction_move_ids |= move

    def _handle_cash_statement_entries(self, payment_method_closing={}):
        """
        Called at the opening and closing of the session, this method
        will create the necessary account.bank.statement and account.bank.statement.line
        records to reflect the cash movements of the session in the cash
        statement linked to the session.
        """
        cash_pm = self.config_id._get_cash_payment_method()
        if not cash_pm:
            return False

        counted = payment_method_closing.get(str(cash_pm.id), 0)
        counted = counted or payment_method_closing.get(cash_pm.id, 0)
        if not self.bank_statement_id:
            last_balance = self.config_id._get_opening_balance()
            self.bank_statement_id = self.env['account.bank.statement'].sudo().create({
                'journal_id': cash_pm.journal_id.id,
                'balance_start': last_balance,
                'name': _(
                    'Cash Statement for %(method_name)s in %(session)s',
                    method_name=cash_pm.name,
                    session=self.name,
                ),
            })
            difference = counted - last_balance
        else:
            end = self.sudo().bank_statement_id.balance_end
            difference = counted - end

        rounding = self.currency_id.rounding
        if not float_is_zero(difference, precision_rounding=rounding):
            message = _(
                'Cash correction from %(session)s',
                session=self.name,
            )
            cash_pm._create_payment_line(
                self,
                difference,
                False,
                message,
            )

        return True

    def _get_receivable_account(self):
        """
        PoS session receivable account is now accessed through the linked
        default partner of the linked config.
        """
        self.config_id.ensure_one()
        return self.config_id.default_partner_id.property_account_receivable_id

    def _validate_session_accounting(self):
        """
        This method is the ONLY entry point for the session closing
        process, and should contain all the necessary logic to create
        the accounting entries of the session closing.
        """
        self.ensure_one()

        # Get all paid and invoiced orders of the session
        non_invoiced_orders, invoiced_orders = self._get_invoiced_and_non_invoiced_orders()
        self._check_invoiced_orders_are_posted(invoiced_orders)

        # Zero quantity orders are not considered for accounting, as they have no financial impact
        zero_quantity_orders = non_invoiced_orders.filtered(lambda order: all(line.qty == 0 for line in order.lines))
        non_invoiced_orders -= zero_quantity_orders

        # Build the out_receipt lines. Returns pm_data_list so we can
        # create the matching account.payment / statement line records after posting.
        sale_orders, refund_orders = non_invoiced_orders.partitioned(
            lambda order: not order.is_refund_or_negative() and order.amount_total >= 0,
        )
        sales_move = self._create_session_account_move(sale_orders)
        refunds_move = self._create_session_account_move(refund_orders)
        self.sudo().sale_move_ids |= sales_move
        self.sudo().refund_move_ids |= refunds_move

        # Ensure tracking of pos orders in the account moves
        sale_orders.account_move = sales_move
        refund_orders.account_move = refunds_move
        non_invoiced_orders.write({'state': 'done'})
        non_invoiced_orders._update_closing_qty_available()

    def _prepare_session_closing_extra_line_commands(self, orders, refund, payments=[]):
        """ Inherited in pos_stock """
        return []

    def _prepare_session_move_vals(self, orders):
        self.ensure_one()
        today = fields.Date.context_today(self)
        # All orders are refunds or not
        move_type = 'out_refund' if orders[0].is_refund_or_negative() else 'out_invoice'

        return {
            'move_type': move_type,
            'company_id': self.company_id.id,
            'journal_id': self.config_id.closing_journal_id.id,
            'currency_id': self.currency_id.id,
            'partner_id': self.config_id.default_partner_id.id,
            'date': today,
            'invoice_date_due': today,
            'pos_session_refunds_id' if move_type == 'out_refund' else 'pos_session_sales_id': self.id,
            'always_tax_exigible': True,
        }

    def _create_session_account_move(self, orders):
        """
        This method creates the receipt of the session closing, with all
        the details of the session accounting. This will only take into
        account the orders that were paid but not invoiced, as the ones
        that were invoiced already have their details in the invoice.

        We'll create following account.move.line:

        - One line per (revenue account + VAT rate) group with net amount + tax_ids
        - One tax line per (tax account + tax) combination
        - One line per payment method with the total amount
          (display_type='payment_term' on the POS receivable account,
          so it can be reconciled with account.payment)

        After posting, one account.payment is created per payment method
        and reconciled against the matching payment_term line, marking
        the receipt as fully paid via standard Odoo reconciliation.

        Returns the pm_data_list (list of dicts) for payment creation
        in _validate_session_accounting.
        """
        if not orders:
            return self.env['account.move']

        refund = orders[0].is_refund_or_negative()  # All orders are refunds or not
        AccountJournal = self.env['account.journal'].with_company(
            self.company_id,
        )
        journal = AccountJournal._ensure_company_account_journal()
        config_journal = self.config_id.journal_id
        if self.config_id.journal_id != journal and config_journal.type != 'sale':
            self.config_id.journal_id = journal

        payment_methods = orders.payment_ids.payment_method_id
        cash_payment_method = payment_methods.filtered(
            lambda pm: pm.type == 'cash',
        )

        if len(cash_payment_method) > 1:
            raise UserError(_(
                "Only one cash payment method can be used in a session.",
            ))

        # product_commands => invoice_line_ids (display_type=product, net price_unit)
        lines = orders.with_context(hide_combo_title=True)._prepare_account_move_line_data()
        lines_commands = [Command.create(line['account.move.line']) for line in lines]

        payments = [
            pm for pm in orders._prepare_account_move_line_data_for_payments()
            if not self.currency_id.is_zero(pm['metadata']['amount'])
        ]
        line_data = [pm['account.move.line'] for pm in payments]
        payment_commands = [Command.create(pm_data) for pm_data in line_data]
        extra_commands = self._prepare_session_closing_extra_line_commands(
            orders,
            refund,
            payments,
        )
        # Zero-amount product lines are dropped by the aggregation, e.g. fully discounted orders
        if not lines_commands and not payment_commands and not extra_commands:
            return self.env['account.move']

        # Ensure rounding method record is set on the invoice if needed
        rounding_method = self.config_id._get_rounding_method_for_invoice(orders)
        move_vals = self._prepare_session_move_vals(orders)
        move_vals.update({
            'invoice_line_ids': lines_commands,
            'line_ids': payment_commands,
            'invoice_cash_rounding_id': rounding_method.id,
        })
        move = self.env['account.move'].sudo().with_context(
            check_move_validity=False,
            linked_to_pos=True,
        ).create(move_vals)

        move_ctx = move.with_context(
            linked_to_pos=True,
            skip_invoice_sync=True,
        )

        if len(extra_commands) > 0:
            move_ctx.with_context(
                check_move_validity=False,
            ).write({'line_ids': extra_commands})

        payment_term_lines = move.line_ids.filtered(
            lambda line: line.display_type == 'payment_term',
        )

        with move_ctx._check_balanced({'records': move}):
            if rounding_method.exists():
                data = orders._prepare_account_move_line_data_for_rounding(move)
                move_ctx.line_ids = data

            # A rounded foreign-currency payment converts to a slightly different company-currency
            # total than the sum of individually converted product/tax balances. Absorb the diff.
            summary = sum(move.line_ids.mapped('balance'))
            balance_diff = self.company_id.currency_id.round(summary)
            if move.currency_id != self.company_id.currency_id and balance_diff:
                if balance_diff:
                    payment_term_lines = move.line_ids.filtered(
                        lambda line: line.display_type == 'payment_term',
                    )
                    if payment_term_lines:
                        payment_term_lines[0].balance -= balance_diff

        move_ctx.with_company(self.company_id).with_context(pos_closing_entry=True)._post()
        default_partner = self.config_id.default_partner_id
        receivable_account = self._get_receivable_account()

        # The payment_term lines are created in the same order as the
        # payments, pair them so each payment is reconciled with its own
        # term line. We cannot reconcile automatically all lines together
        # because sometime it create weird reconciliation with multiple payments
        for payment, term in zip(payments, payment_term_lines.sorted('id')):
            metadata = payment['metadata']
            pm = metadata['payment_method_id']
            payment_line = pm._create_payment_line(
                self,
                metadata['amount'],
                receivable_account,
                False,
                metadata['partner'] or default_partner,
                metadata['foreign_currency_id'].id,
                metadata['amount_currency'],
            )
            to_reconcile = (payment_line + term).filtered(
                lambda line: not line.reconciled,
            )
            if len(to_reconcile) > 1:
                to_reconcile.with_context(
                    skip_invoice_sync=True,
                    no_cash_basis=True,
                ).sudo().reconcile()

        return move

    def _get_invoiced_and_non_invoiced_orders(self):
        """ Return the paid orders of the session that are not invoiced. """
        self.ensure_one()
        orders = self._get_order_for_session_closing()
        invoiced_orders, non_invoiced_orders = orders.partitioned(lambda o: o.is_singly_invoiced or o.is_globally_invoiced)
        return non_invoiced_orders, invoiced_orders

    def _check_invoiced_orders_are_posted(self, invoiced_orders):
        account_move = invoiced_orders.account_move
        unposted = account_move.filtered(lambda move: move.state != 'posted')
        if unposted:
            invoices = '\n'.join(f'{invoice.name} - {invoice.state}' for invoice in unposted)
            raise UserError(_(
                'You cannot close the POS when invoices are not posted.\nInvoices: %(invoices)s',
                invoices=invoices,
            ))

    def _prepare_account_move_line_commands_for_reversal(self, order, original_move):
        """
        Reverse the product lines of this order only. The closing entry lines
        aggregate every order of the session, so they are rebuilt from the
        order with the same grouping as the closing entry.
        """
        company = order.company_id
        # Product lines balance is direction_sign * total excluded, reverse it
        sign = -original_move.direction_sign
        reverse_move_lines = []
        line_data = order.with_context(hide_combo_title=True)._prepare_account_move_line_data()
        for data in line_data:
            vals = data['account.move.line']
            if vals.get('display_type') != 'product':
                continue

            base_line = data['metadata'].get('base_line')
            balance = sign * base_line['tax_details']['total_excluded'] if base_line else 0.0
            reverse_move_lines.append(Command.create({
                'name': _("Reversal of %s", vals['name']),
                'product_id': vals.get('product_id'),
                'account_id': vals['account_id'],
                'partner_id': original_move.commercial_partner_id.id,
                'currency_id': company.currency_id.id,
                'amount_currency': balance,
                'balance': balance,
                'display_type': 'product',
                'tax_ids': vals['tax_ids'],
                'quantity': -vals['quantity'],
            }))
        return reverse_move_lines

    def _reconcile_partial_reversal_move(self, order, invoice, reversal_move):
        """
        Reconcile the reversal entry receivable lines:

        - Customer account payments: the customer debt was moved to the
          customer receivable by a transfer entry at the session closing.
          The reversal line settles that transfer line, so the debt now
          only lives on the new invoice, which stays open for that amount.
        - Other payments: the money was already received, the reversal
          line pays the new invoice.
        """
        self.ensure_one()
        receivable = invoice.partner_id.property_account_receivable_id
        commercial_partner = order.partner_id.commercial_partner_id
        original_term_lines = reversal_move.reversed_entry_id.line_ids.filtered(
            lambda line: line.display_type == 'payment_term',
        )
        counterparts = (
            original_term_lines.matched_debit_ids.debit_move_id
            | original_term_lines.matched_credit_ids.credit_move_id
        )
        transfer_lines = counterparts.move_id.line_ids.filtered(
            lambda line: line.account_id == receivable
            and line.partner_id.commercial_partner_id == commercial_partner
            and not line.reconciled,
        )

        reversal_lines = reversal_move.line_ids.filtered(
            lambda line: line.display_type == 'payment_term'
            and line.account_id == receivable,
        ).sorted('id')
        # Reversal lines are created in the same order as the payments
        payments = order._prepare_account_move_line_data_for_payments(order.partner_id)
        for line, payment_data in zip(reversal_lines, payments):
            pm = payment_data['metadata']['payment_method_id']
            if pm.type != 'pay_later':
                continue

            # The transfer line can hold the customer account amount of
            # several orders, the partial reconciliation only settles the
            # share of this order and leaves the rest open for the others.
            # Opposite sign only: a sale reverses a debit, a refund a credit
            open_transfer = transfer_lines.filtered(
                lambda t, line=line: not t.reconciled and t.balance * line.balance < 0,
            )
            if open_transfer:
                (line | open_transfer).with_context(
                    skip_invoice_sync=True,
                ).reconcile()

        # Whatever is left (other payments, or a customer account already
        # paid by the customer) pays the new invoice.
        to_reconcile = (reversal_lines | invoice.line_ids).filtered(
            lambda line: line.account_id == receivable and not line.reconciled,
        )
        if len(to_reconcile) > 1:
            to_reconcile.with_context(skip_invoice_sync=True).reconcile()

    def _create_partial_reversal_move_from_session_closing(self, orders):
        """
        Create a misc move to reverse POS orders and "remove" it from the
        POS closing entry. This is done by taking data from the orders
        and using it to somewhat replicate the resulting entry in orders
        to reverse partially the movements done in the POS closing entry.
        """
        self.ensure_one()
        orders.account_move.ensure_one()
        orders.partner_id.ensure_one()

        if any(not order.is_globally_invoiced for order in orders):
            raise UserError(_("Some orders are not globally invoiced."))

        original_move = orders.account_move
        reverse_move_lines = self._prepare_account_move_line_commands_for_reversal(
            orders,
            original_move,
        )

        company = orders.company_id
        for payment_data in orders._prepare_account_move_line_data_for_payments(orders.partner_id):
            # Converted at the closing entry date, like the line it reverses
            balance = orders.currency_id._convert(
                payment_data['metadata']['amount'],
                company.currency_id,
                company,
                original_move.date,
            )
            receivable_line = Command.create({
                'name': _("Payment reversal %s", payment_data['account.move.line']['name']),
                'account_id': orders.with_company(orders.company_id).partner_id.property_account_receivable_id.id,
                'partner_id': orders.partner_id.id,
                'currency_id': company.currency_id.id,
                'amount_currency': -balance,
                'balance': -balance,
                'display_type': 'payment_term',
            })
            reverse_move_lines.append(receivable_line)

        Move = self.env['account.move'].sudo().with_company(orders.company_id)
        move_ctx = Move.with_context(
            linked_to_pos=True,
        )

        reference = _("Partial reversal of %s for PoS Order invoicing", original_move.name)
        move = move_ctx.with_context(check_move_validity=False).create({
            'invoice_cash_rounding_id': original_move.invoice_cash_rounding_id.id,
            'date': fields.Date.today(),
            'ref': reference,
            'reversed_pos_order_id': orders.id if len(orders) == 1 else None,  # In case of invoice consolidation, order reversal isn't linked to a single order
            'line_ids': reverse_move_lines,
            'journal_id': original_move.journal_id.id,
            'reversed_entry_id': original_move.id,
            'pos_session_ids': [(4, self.id)],
            'always_tax_exigible': True,
        })

        # The cash rounding of the orders is what is left once their
        # products, taxes and payments are reversed.
        with move_ctx._check_balanced({'records': move}):
            rounding_line = original_move.line_ids.filtered(
                lambda line: line.display_type == 'rounding',
            )[:1]
            difference = sum(move.line_ids.mapped('balance'))
            if rounding_line and not company.currency_id.is_zero(difference):
                move.with_context(check_move_validity=False).line_ids = [Command.create({
                    'name': _("Rounding reversal: %s", rounding_line.name),
                    'account_id': rounding_line.account_id.id,
                    'partner_id': rounding_line.partner_id.id,
                    'currency_id': company.currency_id.id,
                    'amount_currency': -difference,
                    'balance': -difference,
                    'display_type': 'rounding',
                })]
        return move

    def action_pos_sales_detail_report(self):
        self.ensure_one()
        action = self.env['ir.actions.client']._for_xml_id('point_of_sale.action_pos_sales_detail')
        action['context'] = {
            'report_id': self.env.ref('point_of_sale.pos_sales_detail_report').id,
            'default_filters': {'session_id': self.id},
            'ignore_session': True,
            'hidden_filters': ['date_range', 'config_ids', 'session_id'],
        }
        return action
