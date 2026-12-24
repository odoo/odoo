# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.tools import plaintext2html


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

    def _set_opening_control_data(self, cashbox_value: int, notes: str):
        super()._set_opening_control_data(cashbox_value, notes)
        if self.employee_id:
            self.message_post(body=plaintext2html(_('Opened register')), author_id=self._get_message_author().id)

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

    def _aggregate_moves_by_employee(self):
        moves_per_employee = {}
        for employee, moves in self._get_cash_in_out_lines().grouped('employee_id').items():
            moves_per_employee[employee.id] = {
                'id': employee.id,
                'name': employee.name,
                'amount': sum(moves.mapped('amount')),
            }

        return sorted(moves_per_employee.values(), key=lambda p: -p['amount'])

    def get_closing_control_data(self):
        data = super().get_closing_control_data()

        orders = self._get_closed_orders()
        payments = orders.payment_ids.filtered(lambda p: p.payment_method_id.type != "pay_later")
        cash_payment_method_ids = self.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        default_cash_payment_method_id = cash_payment_method_ids[0] if cash_payment_method_ids else None
        default_cash_payments = payments.filtered(
            lambda p: p.payment_method_id == default_cash_payment_method_id,
        ) if default_cash_payment_method_id else self.env['pos.payment']
        non_cash_payment_method_ids = self.payment_method_ids - default_cash_payment_method_id if default_cash_payment_method_id else self.payment_method_ids
        non_cash_payments_grouped_by_method_id = {pm.id: orders.payment_ids.filtered(lambda p: p.payment_method_id == pm) for pm in non_cash_payment_method_ids}

        cash_details = data['default_cash_details']
        cash_per_employee = self._aggregate_payments_amounts_by_employee(default_cash_payments)
        # Customer deposits are paid without an order, so without a cashier
        deposits = cash_details.get('payment_amount', 0) - sum(p['amount'] for p in cash_per_employee)
        if not self.currency_id.is_zero(deposits):
            if not cash_per_employee or cash_per_employee[-1]['id'] != 'others':
                cash_per_employee.append({'id': 'others', 'name': _('Others'), 'amount': 0})
            cash_per_employee[-1]['amount'] += deposits
        cash_details['amount_per_employee'] = cash_per_employee
        for payment_method in data['non_cash_payment_methods']:
            payment_method['amount_per_employee'] = self._aggregate_payments_amounts_by_employee(non_cash_payments_grouped_by_method_id[payment_method['id']])

        data['default_cash_details']['moves_per_employee'] = self._aggregate_moves_by_employee()

        return data

    def try_cash_in_out(self, _type, amount, reason, partner_id, **kwargs):
        super().try_cash_in_out(_type, amount, reason, partner_id)
        if employee_id := kwargs.get('employee_id', False):
            last_line = self.bank_statement_line_ids[:1]
            last_line.employee_id = employee_id

    def _get_cash_move_cashier_name(self, cash_move):
        return cash_move.employee_id.name or super()._get_cash_move_cashier_name(cash_move)
