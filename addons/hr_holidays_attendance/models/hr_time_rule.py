# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import fields, models
from odoo.tools.intervals import Intervals

from odoo.addons.hr_holidays_attendance.models.hr_attendance import _WORKING_TIME_LEAVE_CTX
from odoo.addons.hr_work_entry.models.hr_time_rule import _to_utc


class HrTimeRule(models.Model):
    _inherit = 'hr.time.rule'

    # Work of the company's country, else the generic one: the type the rules see attendances as
    condition_work_entry_type_ids = fields.Many2many(
        default=lambda self: self.env.company._get_default_attendance_work_entry_type(),
    )

    def _get_applicable_employees(self, employees):
        """Also drop the employees without schedule for the rules based on the employee
        schedule (``calendar_source = 'employee'``)."""
        result = super()._get_applicable_employees(employees)
        if self.calendar_source == 'employee':
            result = result.filtered('resource_calendar_id')
        return result

    def _apply_attendance_output(self, excess, deficit, active_iv=None):
        """Credit or deduct the allocations of the result of :meth:`_evaluate_rules` on attendances
        (:meth:`_apply_allocation_credits`), then write it as time off.

        The attendances are left untouched, and the part matching the schedule gives nothing:

        - Excess: each output interval of a rule with a type becomes a time off of that type.
        - Deficit: per period, only the lowest sequence rule is kept; the missing hours are
          placed as time off of the rule's type in the free slots from their start (not covered
          by other attendances), each slot once, as in :meth:`_apply_output`.

        Allocations are logged on the attendances. The employees who are not attendance based
        only get the allocations, no time off.

        :param dict excess: ``{employee: {attendance: [_Iv]}}``
        :param dict deficit: ``{employee: {attendance: [(start, stop, rule)]}}``
        :param dict active_iv: unused, the attendances are not split
        :return: the created ``hr.leave``
        """
        self._apply_allocation_credits(*self._get_attendance_allocation_credits(excess, deficit))
        create_vals = []
        dummy = self.env['resource.calendar']

        for employee, attendance, last_day, rule, intervals in self._get_attendance_deficit_by_period(deficit):
            if not rule.work_entry_type_id:
                continue
            tz = ZoneInfo(employee._get_tz())
            period_end = _to_utc(datetime.combine(last_day + timedelta(1), time.min), tz)
            # each free slot is used once: the missing hours occupied by other attendances
            # are placed after them, before the next missing hours
            first_start = _to_utc(intervals[0][0], tz)
            free = Intervals([(first_start, period_end, dummy)]) - attendance._get_time_rule_deficit_occupied(
                employee.id, first_start, period_end)
            for iv_start, iv_end in intervals:
                remaining = iv_end - iv_start
                for slot_s, slot_e, _dummy in free & Intervals([(_to_utc(iv_start, tz), period_end, dummy)]):
                    if not remaining:
                        break
                    slot_e = min(slot_e, slot_s + remaining)
                    remaining -= slot_e - slot_s
                    free -= Intervals([(slot_s, slot_e, dummy)])
                    create_vals.append(attendance._get_time_rule_output_vals(rule, slot_s, slot_e, rule._get_pp_frozenset()))

        for employee, by_source in excess.items():
            tz = ZoneInfo(employee._get_tz())
            for attendance, intervals in by_source.items():
                for iv in self._resolve_output_intervals(intervals):
                    if iv.rule.work_entry_type_id:
                        create_vals.append(attendance._get_time_rule_output_vals(iv.rule, _to_utc(iv.start, tz), _to_utc(iv.end, tz), iv.pp))

        attendances = self.env['hr.attendance'].browse({vals['attendance_id'] for vals in create_vals if vals})
        attendance_based = attendances.filtered(lambda a: a.employee_id._get_version(a.date).work_entry_source == 'attendance')
        Leave = self.env['hr.leave'].sudo().with_context(**_WORKING_TIME_LEAVE_CTX)
        return Leave.create([vals for vals in create_vals if vals and vals['attendance_id'] in attendance_based.ids])

    def _get_attendance_allocation_credits(self, excess, deficit):
        """Return the allocation credits of the result of :meth:`_evaluate_rules` on attendances,
        see :meth:`_apply_attendance_output`.

        :param dict excess: ``{employee: {attendance: [_Iv]}}``
        :param dict deficit: ``{employee: {attendance: [(start, stop, rule)]}}``
        :return: the rows of :meth:`_apply_allocation_credits` for the excess and the deficit
        :rtype: tuple(list, list)
        """
        excess_alloc = []   # [employee, rule, hours, source, log_source]
        deficit_alloc = []  # [employee, rule, hours, source, log_source]
        for employee, attendance, _last_day, rule, intervals in self._get_attendance_deficit_by_period(deficit):
            for iv_start, iv_end in intervals:
                deficit_alloc.append([employee, rule, (iv_end - iv_start).total_seconds() / 3600, attendance, attendance])

        for employee, by_source in excess.items():
            for attendance, intervals in by_source.items():
                # displaced rules still earn the allocation of the hours they claimed
                for iv in intervals:
                    if iv.end > iv.start:
                        for prev_rule in iv.acc:
                            excess_alloc.append([employee, prev_rule, (iv.end - iv.start).total_seconds() / 3600, attendance, attendance])
                for iv in self._resolve_output_intervals(intervals):
                    excess_alloc.append([employee, iv.rule, (iv.end - iv.start).total_seconds() / 3600, attendance, attendance])
        return excess_alloc, deficit_alloc

    def _get_attendance_deficit_by_period(self, deficit):
        """Yield the deficit of each attendance per period, of the lowest sequence rule only.

        :param dict deficit: ``{employee: {attendance: [(start, stop, rule)]}}``
        :return: ``(employee, attendance, last day of the period, rule, [(start, stop)])``
            tuples, the intervals sorted, in naive local times
        """
        for employee, by_source in deficit.items():
            for attendance, intervals in by_source.items():
                by_period = defaultdict(list)
                for iv_start, iv_end, rule in intervals:
                    if iv_end <= iv_start:
                        continue
                    # a daily and a weekly period ending on the same day are distinct
                    by_period[rule._get_period(iv_start.date())].append((iv_start, iv_end, rule))
                for (_first_day, last_day), period_ivs in by_period.items():
                    winning_rule = min(period_ivs, key=lambda t: t[2].sequence)[2]
                    rule_ivs = sorted((iv_start, iv_end) for iv_start, iv_end, rule in period_ivs if rule == winning_rule)
                    yield employee, attendance, last_day, winning_rule, rule_ivs
