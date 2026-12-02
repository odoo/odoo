# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models, _


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    mo_analytic_account_line_ids = fields.Many2many('account.analytic.line', 'mrp_workorder_mo_analytic_rel', copy=False)
    wc_analytic_account_line_ids = fields.Many2many('account.analytic.line', 'mrp_workorder_wc_analytic_rel', copy=False)

    def _compute_duration(self):
        res = super()._compute_duration()
        self._create_or_update_analytic_entry()
        return res

    def _set_duration(self, employee_id=None, employee_duration=None):
        res = super()._set_duration(employee_id, employee_duration)
        self._create_or_update_analytic_entry()
        return res

    def action_cancel(self):
        sudo_self = self.sudo()
        (sudo_self.mo_analytic_account_line_ids | sudo_self.wc_analytic_account_line_ids).unlink()
        return super().action_cancel()

    def _get_analytic_line_name(self):
        self.ensure_one()
        return _("[WC] %(production)s - %(workcenter)s", production=self.production_id.name, workcenter=self.workcenter_id.name)

    def _update_analytic_lines_name(self):
        for workorder in self:
            (workorder.mo_analytic_account_line_ids | workorder.wc_analytic_account_line_ids).write({
                'name': workorder._get_analytic_line_name(),
                'ref': workorder.production_id.name,
            })

    def _prepare_analytic_line_values(self, account_field_values, amount, unit_amount):
        self.ensure_one()
        values = {
            'name': self._get_analytic_line_name(),
            'amount': amount,
            **account_field_values,
            'unit_amount': unit_amount,
            'product_id': self.product_id.id,
            'product_uom_id': self.env.ref('uom.product_uom_hour').id,
            'company_id': self.company_id.id,
            'ref': self.production_id.name,
            'category': 'manufacturing_order',
        }
        if self.production_id.state == 'done' and self.production_id.date_finished:
            values['date'] = fields.Date.context_today(self.production_id, timestamp=self.production_id.date_finished)
        return values

    def _create_or_update_analytic_entry(self):
        for wo in self.sudo():
            if not wo.id:
                continue
            hours = wo.duration / 60.0
            value = -hours * wo.workcenter_id.costs_hour
            wo._create_or_update_analytic_entry_for_record(value, hours)

    def _create_or_update_analytic_entry_for_record(self, value, hours):
        self.ensure_one()
        if self.workcenter_id.analytic_distribution or self.wc_analytic_account_line_ids:
            wc_analytic_line_vals = self.env['account.analytic.account']._perform_analytic_distribution(self.workcenter_id.analytic_distribution, value, hours, self.wc_analytic_account_line_ids, self)
            if wc_analytic_line_vals:
                self.sudo().wc_analytic_account_line_ids += self.env['account.analytic.line'].sudo().create(wc_analytic_line_vals)

    def _clear_journal_entries(self):
        account_moves = self.sudo().time_ids.account_move_line_id.move_id
        account_moves.button_draft()
        account_moves.unlink()

    def _action_reset_to_progress(self):
        self._clear_journal_entries()
        super()._action_reset_to_progress()

    def _action_reset_to_draft(self):
        self._clear_journal_entries()
        super()._action_reset_to_draft()

    def unlink(self):
        sudo_self = self.sudo()
        (sudo_self.mo_analytic_account_line_ids | sudo_self.wc_analytic_account_line_ids).unlink()
        return super().unlink()
