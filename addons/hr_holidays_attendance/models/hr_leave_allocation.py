# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo import models
from odoo.tools.date_utils import sum_intervals
from odoo.tools.intervals import Intervals


class HrLeaveAllocation(models.Model):
    _inherit = 'hr.leave.allocation'

<<<<<<< 177e0061783dabd115bce8b083248b3e577f68df
||||||| 2a9b8e147c806f87a1aea7f670db5c874b9c775e
    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if 'work_entry_type_id' in fields and self.env.context.get('deduct_extra_hours'):
            domain = Domain('overtime_deductible', '=', True) & Domain('requires_allocation', '=', True)
            if self.env.context.get('deduct_extra_hours_employee_request', False):
                # Prevent loading manager allocated time type in self request contexts
                domain &= Domain('employee_requests', '=', True)
            work_entry_type = self.env['hr.work.entry.type'].search(domain, limit=1)
            res['work_entry_type_id'] = work_entry_type.id
        return res

    overtime_deductible = fields.Boolean(compute='_compute_overtime_deductible')
    employee_overtime = fields.Float(compute='_compute_employee_overtime', groups='base.group_user')

    @api.depends('work_entry_type_id')
    def _compute_overtime_deductible(self):
        for allocation in self:
            allocation.overtime_deductible = allocation.work_entry_type_id.overtime_deductible

    @api.depends('employee_id')
    def _compute_employee_overtime(self):
        diff_by_employee = self.employee_id._get_deductible_employee_overtime()
        for allocation in self:
            allocation.employee_overtime = diff_by_employee.get(allocation.employee_id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._check_employee_overtime_balance()
        return res

    def write(self, vals):
        res = super().write(vals)
        if 'number_of_days' not in vals and 'work_entry_type_id' not in vals:
            return res
        if not self.env.user.has_group("hr_holidays.group_hr_holidays_user") and any(allocation.state not in ('draft', 'confirm') for allocation in self):
            raise ValidationError(_('Only an Officer or Administrator is allowed to edit the allocation duration in this status.'))
        self._check_employee_overtime_balance()
        return res

    def action_refuse(self):
        res = super().action_refuse()
        return res

    def _check_employee_overtime_balance(self):
        for allocation in self:
            if not allocation.overtime_deductible:
                continue
            deductible = allocation.employee_id._get_deductible_employee_overtime()
            if deductible[allocation.employee_id] < 0:
                raise ValidationError(_('The employee does not have enough overtime hours to request this leave.'))

=======
    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if 'work_entry_type_id' in fields and self.env.context.get('deduct_extra_hours'):
            company = self.env['hr.employee'].browse(res.get('employee_id')).company_id
            domain = Domain('overtime_deductible', '=', True) & Domain('requires_allocation', '=', True)
            domain &= Domain('id', 'in', company.allowed_work_entry_type_ids.ids)
            if self.env.context.get('deduct_extra_hours_employee_request', False):
                # Prevent loading manager allocated time type in self request contexts
                domain &= Domain('employee_requests', '=', True)
            work_entry_type = self.env['hr.work.entry.type'].search(domain, limit=1)
            res['work_entry_type_id'] = work_entry_type.id
        return res

    overtime_deductible = fields.Boolean(compute='_compute_overtime_deductible')
    employee_overtime = fields.Float(compute='_compute_employee_overtime', groups='base.group_user')

    @api.depends('work_entry_type_id')
    def _compute_overtime_deductible(self):
        for allocation in self:
            allocation.overtime_deductible = allocation.work_entry_type_id.overtime_deductible

    @api.depends('employee_id')
    def _compute_employee_overtime(self):
        diff_by_employee = self.employee_id._get_deductible_employee_overtime()
        for allocation in self:
            allocation.employee_overtime = diff_by_employee.get(allocation.employee_id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._check_employee_overtime_balance()
        return res

    def write(self, vals):
        res = super().write(vals)
        if 'number_of_days' not in vals and 'work_entry_type_id' not in vals:
            return res
        if not self.env.user.has_group("hr_holidays.group_hr_holidays_user") and any(allocation.state not in ('draft', 'confirm') for allocation in self):
            raise ValidationError(_('Only an Officer or Administrator is allowed to edit the allocation duration in this status.'))
        self._check_employee_overtime_balance()
        return res

    def action_refuse(self):
        res = super().action_refuse()
        return res

    def _check_employee_overtime_balance(self):
        for allocation in self:
            if not allocation.overtime_deductible:
                continue
            deductible = allocation.employee_id._get_deductible_employee_overtime()
            if deductible[allocation.employee_id] < 0:
                raise ValidationError(_('The employee does not have enough overtime hours to request this leave.'))

>>>>>>> ed8c5ee1ed225c66ec8f596cf3ad3b4daa0c218d
    def _get_accrual_plan_level_work_entry_prorata(self, level, start_period, start_date, end_period, end_date):
        """For ``worked_hours`` levels, return the hours of the validated attendances of the
        employee between ``start_date`` and ``end_date``.

        The attendance spans are united and clipped to the period; breaks are not deducted.

        :rtype: float
        """
        self.ensure_one()
        if level.frequency != 'worked_hours':
            return super()._get_accrual_plan_level_work_entry_prorata(level, start_period, start_date, end_period, end_date)
        datetime_min_time = datetime.min.time()
        start_dt = datetime.combine(start_date, datetime_min_time)
        end_dt = datetime.combine(end_date, datetime_min_time)

        attendances = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', self.employee_id.id),
            ('check_in', '<', end_dt),
            ('check_out', '>', start_dt),
            ('state', '=', 'validated'),
        ])

        attendance_intervals = []
        for att in attendances:
            attendance_intervals.append((att.check_in, att.check_out, att))

        worked_interval = Intervals(attendance_intervals) & Intervals([(start_dt, end_dt, self.env['hr.attendance'])])
        return sum_intervals(worked_interval)
