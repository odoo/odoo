# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict
from datetime import UTC
from zoneinfo import ZoneInfo

from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def _compute_hours_last_month(self):
        """Recompute ``hours_last_month_overtime`` from the time rule outputs overlapping the
        current month until now."""
        super()._compute_hours_last_month()
        now = fields.Datetime.now()
        now_utc = now.replace(tzinfo=UTC)
        for timezone, employees in self.grouped('tz').items():
            tz = ZoneInfo(timezone or 'UTC')
            now_tz = now_utc.astimezone(tz)
            start_tz = now_tz.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            start_naive = start_tz.astimezone(UTC).replace(tzinfo=None)
            end_naive = now_tz.astimezone(UTC).replace(tzinfo=None)

            overtime_by_employee = defaultdict(float)
            for employee, time_rule, worked_hours in self.env['hr.attendance']._read_group(
                domain=[
                    ('time_rule_id', '!=', False),
                    ('employee_id', 'in', employees.ids),
                    ('check_in', '<', end_naive),
                    ('check_out', '>', start_naive),
                ],
                groupby=['employee_id', 'time_rule_id'],
                aggregates=['worked_hours:sum'],
            ):
                # sudo: employees may not have read access to hr.time.rule
                sign = -1 if time_rule.sudo().threshold_operator == 'less_than' else 1
                overtime_by_employee[employee] += sign * worked_hours
            for employee in employees:
                employee.hours_last_month_overtime = round(
                    overtime_by_employee[employee], 2
                )

    def get_attendance_data_by_employee(self, date_start, date_stop):
        """Set ``overtime_hours`` to the sum of the time rule outputs overlapping the period."""
        attendance_data = super().get_attendance_data_by_employee(date_start, date_stop)

        overtime_atts = self.env['hr.attendance']._read_group(
            domain=[
                ('time_rule_id', '!=', False),
                ('employee_id', 'in', self.ids),
                ('check_in', '<', date_stop),
                ('check_out', '>', date_start),
            ],
            groupby=['employee_id', 'time_rule_id'],
            aggregates=['worked_hours:sum'],
        )
        overtime_by_employee = defaultdict(float)
        for employee, time_rule, overtime_hours in overtime_atts:
            # sudo: employees may not have read access to hr.time.rule
            sign = -1 if time_rule.sudo().threshold_operator == 'less_than' else 1
            overtime_by_employee[employee.id] += sign * overtime_hours
        for employee_id, overtime_hours in overtime_by_employee.items():
            attendance_data[employee_id]['overtime_hours'] = overtime_hours

        return attendance_data
