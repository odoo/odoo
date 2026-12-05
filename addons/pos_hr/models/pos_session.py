# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models


class PosSession(models.Model):
    _inherit = 'pos.session'
    employee_id = fields.Many2one(
        "hr.employee",
        string="Cashier",
        help="The employee who currently uses the cash register",
        tracking=True,
    )
    logged_employee_ids = fields.Many2many(
        'hr.employee',
        string="Logged In Cashiers",
        store=True,
        compute='_compute_logged_employee_ids',
        help="All employees who have logged into this session",
    )

    @api.depends('employee_id')
    def _compute_logged_employee_ids(self):
        for session in self:
            employee = session.employee_id
            if employee and employee.id not in session.logged_employee_ids.ids:
                session.logged_employee_ids |= employee

    @api.model
    def _load_pos_data_models(self, config):
        data = super()._load_pos_data_models(config)
        if config.module_pos_hr:
            data += ['hr.employee']
        return data

    def _get_message_author(self):
        if self.employee_id:
            if related_partners := self.employee_id._get_related_partners():
                return related_partners[0]

        return super()._get_message_author()

    def _aggregate_payments_amounts_by_employee(self, all_payments):
        payments_by_employee = []

        for employee, payments_group in all_payments.grouped('employee_id').items():
            payments_by_employee.append({
                'id': employee.id if employee else 'others',
                'name': employee.name if employee else _('Others'),
                'amount': sum(payments_group.mapped('amount')),
            })

        # Sort such that "Others" is always the last item
        return sorted(
            payments_by_employee,
            key=lambda p: (p['id'] == 'others', p['name'])
        )

    def get_closing_control_data(self):
        data = super().get_closing_control_data()
        if not self.config_id.module_pos_hr or not data['default_cash_details']:
            return data

        orders = self._get_closed_orders()
        payments = orders.payment_ids.filtered(lambda p: p.payment_method_id.type != "pay_later")
<<<<<<< 3b950ea766b67d52961f4e861888e3c5da8790ae
        default_cash_payment_method_id = data['default_cash_details']['id']
        default_cash_payments = payments.filtered(lambda p: p.payment_method_id.id == default_cash_payment_method_id)
||||||| 263e2b803bf7dfab8a812c07ae557e86991c9caf
        cash_payment_method_ids = self.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        default_cash_payment_method_id = cash_payment_method_ids[0] if cash_payment_method_ids else None
        default_cash_payments = payments.filtered(lambda p: p.payment_method_id == default_cash_payment_method_id) if default_cash_payment_method_id else self.env['pos.payment']
        non_cash_payment_method_ids = self.payment_method_ids - default_cash_payment_method_id if default_cash_payment_method_id else self.payment_method_ids
        non_cash_payments_grouped_by_method_id = {pm.id: orders.payment_ids.filtered(lambda p: p.payment_method_id == pm) for pm in non_cash_payment_method_ids}

=======
        cash_payment_method_ids = self.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        default_cash_payment_method_id = cash_payment_method_ids[0] if cash_payment_method_ids else None
        default_cash_payments = payments.filtered(
            lambda p: p.payment_method_id == default_cash_payment_method_id
            and not p.pos_order_id.is_singly_invoiced
            and not p.pos_order_id.is_globally_invoiced,
        ) if default_cash_payment_method_id else self.env['pos.payment']
        non_cash_payment_method_ids = self.payment_method_ids - default_cash_payment_method_id if default_cash_payment_method_id else self.payment_method_ids
        non_cash_payments_grouped_by_method_id = {pm.id: orders.payment_ids.filtered(lambda p: p.payment_method_id == pm) for pm in non_cash_payment_method_ids}

>>>>>>> a8e47097c507517f7ebf1b9377183d693ac5351a
        data['default_cash_details']['amount_per_employee'] = self._aggregate_payments_amounts_by_employee(default_cash_payments)
        return data

    def try_cash_in_out(self, _type, amount, reason, partner_id, **kwargs):
        super().try_cash_in_out(_type, amount, reason, partner_id)
        if employee_id := kwargs.get('employee_id', False):
            last_line = self.bank_statement_line_ids[:1]
            last_line.employee_id = employee_id

    def _get_cash_move_cashier_name(self, cash_move):
        return cash_move.employee_id.name or super()._get_cash_move_cashier_name(cash_move)
