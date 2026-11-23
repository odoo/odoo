# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class HrLeave(models.Model):
    _inherit = 'hr.leave'

<<<<<<< c0f07bd0f273a622acc319918c56a1f56adf03fa
    def _compute_display_name(self):
        """Name the time off produced by a time rule ``<type> <duration>``, e.g.
        ``Overtime 1h30``."""
        super()._compute_display_name()
        for leave in self.filtered('time_rule_id'):
            if not (leave.date_from and leave.date_to):
                continue
            total_seconds = (leave.date_to - leave.date_from).total_seconds()
            h, rem = divmod(int(total_seconds), 3600)
            m = rem // 60
            duration = f'{h}h{m:02d}' if m else f'{h}h'
            leave.display_name = f'{leave.work_entry_type_id.name} {duration}'.strip()
||||||| 7b881ca3e268562c8b1fb417ec5018e6ccdcb660
    employee_overtime = fields.Float(compute='_compute_employee_overtime', groups='base.group_user')
    overtime_deductible = fields.Boolean(compute='_compute_overtime_deductible')

    @api.depends('work_entry_type_id')
    def _compute_overtime_deductible(self):
        for leave in self:
            leave.overtime_deductible = leave.work_entry_type_id.overtime_deductible and not leave.work_entry_type_id.requires_allocation

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        self._check_overtime_deductible(res)
        return res

    def write(self, vals):
        res = super().write(vals)
        fields_to_check = {'number_of_days', 'request_date_from', 'request_date_to', 'state', 'employee_id', 'work_entry_type_id'}
        if not any(field for field in fields_to_check if field in vals):
            return res
        self._check_overtime_deductible(self)
        return res

    @api.depends('number_of_hours', 'employee_id', 'work_entry_type_id')
    def _compute_employee_overtime(self):
        diff_by_employee = self.employee_id._get_deductible_employee_overtime()
        for leave in self:
            leave.employee_overtime = diff_by_employee[leave.employee_id]

    def _check_overtime_deductible(self, leaves):
        # If the type of leave is overtime deductible, we have to check that the employee has enough extra hours
        hours = leaves.employee_id._get_deductible_employee_overtime()
        for leave in leaves.filtered('overtime_deductible'):
            if hours[leave.employee_id] < 0:
                if leave.employee_id.user_id == self.env.user:
                    raise ValidationError(_('You do not have enough extra hours to request this leave'))
                raise ValidationError(_('The employee does not have enough extra hours to request this leave.'))

    def action_reset_confirm(self):
        self._check_overtime_deductible(self)
        res = super().action_reset_confirm()
        return res

    def action_approve(self, check_state=True):
        res = super().action_approve(check_state)
        self._check_overtime_deductible(self)
        return res

    def _update_leaves_overtime(self):  # TODO: Remove in master, since its no longer used.
        date_from, date_to = self.mapped('date_from'), self.mapped('date_to')
        if date_from and date_to:
            self.env['hr.attendance'].sudo().search([
                ('check_in', '<=', max(date_to)),
                ('check_out', '>=', min(date_from)),
                ('employee_id', 'in', self.employee_id.ids),
            ])._update_overtime()

    def _force_cancel(self, *args, **kwargs):
        super()._force_cancel(*args, **kwargs)
=======
    employee_overtime = fields.Float(compute='_compute_employee_overtime', groups='base.group_user')
    overtime_deductible = fields.Boolean(compute='_compute_overtime_deductible')

    @api.depends('work_entry_type_id')
    def _compute_overtime_deductible(self):
        for leave in self:
            leave.overtime_deductible = leave.work_entry_type_id.overtime_deductible and not leave.work_entry_type_id.requires_allocation

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        self._check_overtime_deductible(res)
        return res

    def write(self, vals):
        res = super().write(vals)
        fields_to_check = {'number_of_days', 'request_date_from', 'request_date_to', 'state', 'employee_id', 'work_entry_type_id'}
        if not any(field for field in fields_to_check if field in vals) or vals.get('state') in ['refuse']:
            return res
        self._check_overtime_deductible(self)
        return res

    @api.depends('number_of_hours', 'employee_id', 'work_entry_type_id')
    def _compute_employee_overtime(self):
        diff_by_employee = self.employee_id._get_deductible_employee_overtime()
        for leave in self:
            leave.employee_overtime = diff_by_employee[leave.employee_id]

    def _check_overtime_deductible(self, leaves):
        # If the type of leave is overtime deductible, we have to check that the employee has enough extra hours
        hours = leaves.employee_id._get_deductible_employee_overtime()
        for leave in leaves.filtered('overtime_deductible'):
            if hours[leave.employee_id] < 0:
                if leave.employee_id.user_id == self.env.user:
                    raise ValidationError(_('You do not have enough extra hours to request this leave'))
                raise ValidationError(_('The employee does not have enough extra hours to request this leave.'))

    def action_reset_confirm(self):
        self._check_overtime_deductible(self)
        res = super().action_reset_confirm()
        return res

    def action_approve(self, check_state=True):
        res = super().action_approve(check_state)
        self._check_overtime_deductible(self)
        return res

    def _update_leaves_overtime(self):  # TODO: Remove in master, since its no longer used.
        date_from, date_to = self.mapped('date_from'), self.mapped('date_to')
        if date_from and date_to:
            self.env['hr.attendance'].sudo().search([
                ('check_in', '<=', max(date_to)),
                ('check_out', '>=', min(date_from)),
                ('employee_id', 'in', self.employee_id.ids),
            ])._update_overtime()

    def _force_cancel(self, *args, **kwargs):
        super()._force_cancel(*args, **kwargs)
>>>>>>> 09cc239f24f452b17ac3612c58c7c5ec70e89ab1
