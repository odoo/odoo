from datetime import UTC

from odoo import api, models
from odoo.fields import Domain


class ResourceCalendarLeaves(models.Model):
    _inherit = 'resource.calendar.leaves'

    @api.model
    def _get_leave_intervals_domain(self):
        """Not the time off of the attendances: it is the attended time itself. Whatever the
        access rights on the time off (``not any!``): the users without them read the leaves
        too, e.g. to plan shifts."""
        return super()._get_leave_intervals_domain() + [Domain('holiday_id', 'not any!', [('attendance_id', '!=', False)])]

    def _get_time_rule_affected(self):
        """Return the employees affected by the public holidays of ``self``.

        A public holiday (leave without resource) affects the employees of its schedule, or
        else of its company.

        :return: ``[(employee, date_from, date_to)]``, aware UTC datetimes
        :rtype: list
        """
        public_holiday_leaves = self.filtered(lambda leave: not leave.resource_id and leave.date_from and leave.date_to)
        if not public_holiday_leaves:
            return []

        calendar_leaves, global_leaves = public_holiday_leaves.partitioned('calendar_id')

        domains = []
        if global_leaves:
            company_ids = global_leaves.company_id.ids
            domains.append(Domain('company_id', 'in', company_ids) if company_ids else Domain.TRUE)
        if calendar_leaves:
            domains.append(Domain('resource_calendar_id', 'in', calendar_leaves.calendar_id.ids))
        if not domains:
            return []

        all_employees = self.env['hr.employee'].sudo().search(Domain.OR(domains))
        if not all_employees:
            return []

        affected = []
        for leave in public_holiday_leaves:
            date_from = leave.date_from.replace(tzinfo=UTC)
            date_to = leave.date_to.replace(tzinfo=UTC)
            if leave.calendar_id:
                employees = all_employees.filtered(lambda employee, calendar=leave.calendar_id: employee.resource_calendar_id == calendar)
            elif leave.company_id:
                employees = all_employees.filtered(lambda employee, company_id=leave.company_id.id: employee.company_id.id == company_id)
            else:
                employees = all_employees
            affected.extend((employee, date_from, date_to) for employee in employees)
        return affected

    def _retrigger_time_rules(self):
        """Re-run the time rules on the attendances of the employees affected by the public
        holidays of ``self``; called on create, write (old and new values) and unlink."""
        affected = self._get_time_rule_affected()
        if affected:
            self.env['hr.attendance']._process_time_rules_for(affected)

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._retrigger_time_rules()
        return res

    def write(self, vals):
        affects_time_rules = bool({'date_from', 'date_to', 'resource_id', 'calendar_id'} & set(vals.keys()))
        old_affected = self._get_time_rule_affected() if affects_time_rules else []
        res = super().write(vals)
        if affects_time_rules:
            if old_affected:
                self.env['hr.attendance']._process_time_rules_for(old_affected)
            self._retrigger_time_rules()
        return res

    def unlink(self):
        affected = self._get_time_rule_affected()
        res = super().unlink()
        if affected:
            self.env['hr.attendance']._process_time_rules_for(affected)
        return res
