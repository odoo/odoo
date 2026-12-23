# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from dateutil.rrule import DAILY, rrule

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.date_utils import float_to_time, sum_intervals
from odoo.tools.float_utils import float_compare
from odoo.tools.intervals import Intervals, _boundaries, invert_intervals


def _naive_utc(dt):
    return dt.astimezone(UTC).replace(tzinfo=None)


def _midnight(date):
    return datetime.combine(date, datetime.min.time())


def _replace_interval_records(intervals, records):
    return Intervals((start, end, records) for (start, end, _) in intervals)


def _record_overlap_intervals(intervals):
    boundaries = sorted(_boundaries(intervals, 'start', 'stop'))
    counts = {}
    interval_vals = []
    ids = set()
    start = None
    for (time, flag, records) in boundaries:
        for record in records:
            if (
                new_count := counts.get(record.id, 0) + {'start': 1, 'stop': -1}[flag]
            ):
                counts[record.id] = new_count
            else:
                del counts[record.id]
        new_ids = set(counts.keys())
        if ids != new_ids:
            if ids and start is not None:
                interval_vals.append((start, time, records.browse(ids)))
            if new_ids:
                start = time
        ids = new_ids
    return Intervals(interval_vals, keep_distinct=True)


def _time_delta_hours(td):
    return td.total_seconds() / 3600


def _last_hours_as_intervals(starting_intervals, hours):
    last_hours_intervals = []
    for (start, stop, record) in reversed(starting_intervals):
        duration = _time_delta_hours(stop - start)
        if hours >= duration:
            last_hours_intervals.append((start, stop, record))
            hours -= duration
        elif hours > 0:
            last_hours_intervals.append((stop - relativedelta(hours=hours), stop, record))
            break
        else:
            break
    return Intervals(last_hours_intervals)


class HrAttendanceOvertimeRule(models.Model):
    _name = 'hr.attendance.overtime.rule'
    _description = "Overtime Rule"

    name = fields.Char(required=True)
    description = fields.Html()
    base_off = fields.Selection([
            ('quantity', "Quantity"),
            ('timing', "Timing"),
        ],
        string="Based Off",
        required=True,
        default='quantity',
        help=(
            "Base for overtime calculation.\n"
            "Use 'Quantity' when overtime hours are those in excess of a certain amount per day/week.\n"
            "Use 'Timing' when overtime hours happen on specific days or at specific times"
        ),
    )

    timing_type = fields.Selection([
        ('work_days', "On any working day"),
        ('non_work_days', "On any non-working day"),
        ('leave', "When employee is off"),
        ('schedule', "Outside of a specific schedule"),
        # ('employee', "Outside the employee's working schedule"),
        # ('off_time', "When employee is off"),  # TODO in ..._holidays
        # ('public_leave', "On a holiday"), ......
    ], default='work_days')
    timing_start = fields.Float("From", default=0)
    timing_stop = fields.Float("To", default=24)
    expected_hours_from_contract = fields.Boolean(
        "Hours from employee schedule",
        default=True,
        help="The attendance can go into negative extra hours to represent the missing hours compared to what is expected if the Absence Management setting is enabled.",
    )

    resource_calendar_id = fields.Many2one(
        'resource.calendar',
        string="Schedule",
    )

    expected_hours = fields.Float(string="Usual work hours")
    quantity_period = fields.Selection([
            ('day', 'Day'),
            ('week', 'Week')
        ],
        default='day',
    )
    sequence = fields.Integer(default=10)

    ruleset_id = fields.Many2one('hr.attendance.overtime.ruleset', required=True, index=True)
    company_id = fields.Many2one(related='ruleset_id.company_id')

    paid = fields.Boolean("Pay Extra Hours")
    amount_rate = fields.Float("Rate", default=1.0)

    employee_tolerance = fields.Float()
    employer_tolerance = fields.Float()

    information_display = fields.Char("Information", compute='_compute_information_display')

    _timing_start_is_hour = models.Constraint(
        'CHECK(0 <= timing_start AND timing_start < 24)',
        "Timing Start is an hour of the day",
    )
    _timing_stop_is_hour = models.Constraint(
        'CHECK(0 <= timing_stop AND timing_stop <= 24)',
        "Timing Stop is an hour of the day",
    )

    # Quantity rule well defined
    @api.constrains('base_off', 'expected_hours', 'quantity_period')
    def _check_expected_hours(self):
        for rule in self:
            if (
                rule.base_off == 'quantity'
                and not rule.expected_hours_from_contract
                and not rule.expected_hours
            ):
                raise ValidationError(self.env._("Rule '%(name)s' is based off quantity, but the usual amount of work hours is not specified", name=rule.name))

            if rule.base_off == 'quantity' and not rule.quantity_period:
                raise ValidationError(self.env._("Rule '%(name)s' is based off quantity, but the period is not specified", name=rule.name))

    # Timing rule well defined
    @api.constrains('base_off', 'timing_type', 'resource_calendar_id')
    def _check_work_schedule(self):
        for rule in self:
            if (
                rule.base_off == 'timing'
                and rule.timing_type == 'schedule'
                and not rule.resource_calendar_id
            ):
                raise ValidationError(self.env._("Rule '%(name)s' is based off timing, but the work schedule is not specified", name=rule.name))

    def _get_local_time_start(self, date, tz):
        self.ensure_one()
        ret = _midnight(date) + relativedelta(hours=self.timing_start)
        return _naive_utc(ret.replace(tzinfo=tz))

    def _get_local_time_stop(self, date, tz):
        self.ensure_one()
        if self.timing_stop == 24:
            ret = datetime.combine(date, datetime.max.time())
            return _naive_utc(ret.replace(tzinfo=tz))
        ret = _midnight(date) + relativedelta(hours=self.timing_stop)
        return _naive_utc(ret.replace(tzinfo=tz))

    def _get1_timing_overtime_intervals(self, attendances, version_map):
        self.ensure_one()
        attendances.employee_id.ensure_one()
        assert self.base_off == 'timing'

        employee = attendances.employee_id
        start_dt = min(attendances.mapped('check_in'))
        end_dt = max(attendances.mapped('check_out'))

        if self.timing_type in ['work_days', 'non_work_days']:
            company = self.company_id or employee.company_id
            unusual_days = company.resource_calendar_id._get_unusual_days(start_dt, end_dt, company_id=company)

            attendance_intervals = []
            for date, day_attendances in attendances.filtered(
                lambda att: unusual_days.get(att.date.strftime('%Y-%m-%d'), None) == (self.timing_type == 'non_work_days')
            ).grouped('date').items():
                tz = ZoneInfo(version_map[employee][date]._get_tz())
                time_start = self._get_local_time_start(date, tz)
                time_stop = self._get_local_time_stop(date, tz)

                attendance_intervals.extend([(
                        max(time_start, attendance.check_in),
                        min(time_stop, attendance.check_out),
                        attendance,
                    ) for attendance in day_attendances
                    if time_start <= attendance.check_out and attendance.check_in <= time_stop
                ])

            overtime_intervals = Intervals(attendance_intervals, keep_distinct=True)
        else:
            attendance_intervals = [
                (att.check_in, att.check_out, att)
                for att in attendances
            ]
            resource = attendances.employee_id.resource_id
            resources_per_tz = attendances.employee_id._get_resources_per_tz(start_dt)
            # Just use last version for now
            last_version = version_map[employee][max(attendances.mapped('date'))]
            tz = ZoneInfo(last_version._get_tz())
            if self.timing_type == 'schedule':
                work_schedule = self.resource_calendar_id
                work_intervals = Intervals(
                    (_naive_utc(start), _naive_utc(end), records)
                    for (start, end, records)
                    in work_schedule._attendance_intervals_batch(
                        start_dt.replace(tzinfo=UTC),
                        end_dt.replace(tzinfo=UTC),
                        resources_per_tz,
                    )[resource.id]
                )
                overtime_intervals = Intervals(attendance_intervals, keep_distinct=True) - work_intervals
            elif self.timing_type == 'leave':
                # TODO: completely untested
                leave_intervals = last_version.resource_calendar_id._leave_intervals_batch(
                    start_dt.replace(tzinfo=UTC),
                    end_dt.replace(tzinfo=UTC),
                    resources_per_tz,
                )[resource.id]
                overtime_intervals = Intervals(attendance_intervals, keep_distinct=True) & leave_intervals

        if self.employer_tolerance:
            overtime_intervals = Intervals((
                    ot for ot in overtime_intervals
                    if _time_delta_hours(ot[1] - ot[0]) >= self.employer_tolerance
                ),
                keep_distinct=True,
            )
        return overtime_intervals

    @api.model
    def _get_periods(self):
        return [name for (name, _) in self._fields['quantity_period'].selection]

    @api.model
    def _get_period_keys(self, date):
        return {
            'day': date,
            # use sunday as key for whole week;
            # also determines which version we use for the whole week
            'week': date + relativedelta(days=6 - date.weekday()),
        }

    def _get_expected_hours_from_contract(self, date, version, period='day'):
        # todo : improve performance with batch on mapped versions
        date_start = date
        date_end = date
        if period == 'week':
            date_start = date_start - relativedelta(days=date_start.weekday())  # Set to Monday
            date_end = date_start + relativedelta(days=6)  # Set to Sunday
        date_start = datetime.combine(date_start, datetime.min.time())
        date_end = datetime.combine(date_end, datetime.max.time())
        tz = ZoneInfo(version.tz)
        expected_work_time = version.employee_id._get_expected_attendances(
            date_start.replace(tzinfo=tz),
            date_end.replace(tzinfo=tz)
        )
        delta = sum((i[1] - i[0]).total_seconds() for i in expected_work_time)
        expected_hours = delta / 3600.0

        if version.is_flexible:
            # Leaves inside the virtual attendance are already deducted, the ones outside of it reduce their day down to 0
            emp = version.employee_id
            calendar = version.resource_calendar_id or version.company_id.resource_calendar_id
            resources_per_tz = version._get_resources_per_tz()
            period_start, period_end = date_start.replace(tzinfo=tz), date_end.replace(tzinfo=tz)
            leave_intervals = calendar._leave_intervals_batch(
                period_start,
                period_end,
                resources_per_tz=resources_per_tz,
                domain=[('company_id', 'in', [False, emp.company_id.id]), ('count_as', '=', 'absence')])[emp.resource_id.id]
            virtual_attendance_intervals = calendar._attendance_intervals_batch(
                period_start, period_end, resources_per_tz=resources_per_tz)[emp.resource_id.id]
            leaves_outside = leave_intervals - virtual_attendance_intervals
            expected_hours = 0.0
            for day in rrule(freq=DAILY, dtstart=date_start, until=date_end):
                day_start = day.replace(tzinfo=tz)
                day_interval = Intervals([(day_start, day_start + timedelta(days=1), self.env['resource.calendar'])])
                day_expected_hours = sum_intervals(expected_work_time & day_interval)
                expected_hours += max(0.0, day_expected_hours - sum_intervals(leaves_outside & day_interval))

        return expected_hours

    def _get_daterange_overtime_intervals_for_quantity_rule(self, start, stop, attendance_intervals, schedule):  # TODO: TO REMOVE IN MASTER
        self.ensure_one()
        expected_duration = self.expected_hours
        attendances_interval = []
        intervals_attendance_by_attendance = defaultdict(Intervals)
        attendances = self.env['hr.attendance']
        for (a_start, a_stop, attendance) in attendance_intervals:
            attendances += attendance
            intervals_attendance_by_attendance[attendance] = Intervals([(a_start, a_stop, self.env['resource.calendar'])]) &\
                Intervals([(start, stop, self.env['resource.calendar'])])
            attendances_interval.extend(intervals_attendance_by_attendance[attendance]._items)

        if self.expected_hours_from_contract:
            period_schedule = schedule & Intervals([(start, stop, self.env['resource.calendar'])])
            expected_duration = sum_intervals(period_schedule)

        overtime_amount = sum_intervals(Intervals(attendances_interval)) - expected_duration
        if float_compare(overtime_amount, self.employer_tolerance, precision_digits=5) != 1:
            return dict()

        overtime_intervals = defaultdict(list)
        remaining_duration = expected_duration
        remanining_overtime_amount = overtime_amount
        # Attendances are sorted by check_in asc
        for attendance in attendances.sorted('check_in'):
            for start, stop, _cal in intervals_attendance_by_attendance[attendance]:
                interval_duration = (stop - start).total_seconds() / 3600
                if remaining_duration >= interval_duration:
                    remaining_duration -= interval_duration
                    continue
                interval_overtime_duration = interval_duration
                if remaining_duration != 0:
                    interval_overtime_duration = interval_duration - remaining_duration
                new_start = stop - timedelta(hours=interval_overtime_duration)
                remaining_duration = 0
                overtime_intervals[attendance].append((new_start, stop, self))
                remanining_overtime_amount = remanining_overtime_amount - interval_overtime_duration
                if remanining_overtime_amount <= 0:
                    return overtime_intervals
        return overtime_intervals

    def _get_daterange_overtime_undertime_intervals_for_quantity_rule(self, start, stop, attendance_intervals, schedule):
        self.ensure_one()
        context_expected_duration = 'hr_attendance_expected_duration' in self.env.context
        expected_duration = self.env.context.get('hr_attendance_expected_duration', self.expected_hours)
        attendances_interval = []
        intervals_attendance_by_attendance = defaultdict(Intervals)
        attendances = self.env['hr.attendance']
        for (a_start, a_stop, attendance) in attendance_intervals:
            attendances += attendance
            intervals_attendance_by_attendance[attendance] = Intervals([(a_start, a_stop, self.env['resource.calendar'])]) &\
                Intervals([(start, stop, self.env['resource.calendar'])])
            attendances_interval.extend(intervals_attendance_by_attendance[attendance]._items)

        employee = attendances.employee_id
        # The version of the period (its last day, as in _get_period_keys), not the current one
        version = employee.sudo()._get_version(stop.date()) if employee else self.env['hr.version']
        if self.expected_hours_from_contract and not context_expected_duration:
            if version.is_flexible:
                expected_duration = self._get_expected_hours_from_contract(start.date(), version, self.quantity_period)
            else:
                period_schedule = schedule & Intervals([(start, stop, self.env['resource.calendar'])])
                expected_duration = sum_intervals(period_schedule)

        if (not self.expected_hours_from_contract
                and self.quantity_period == 'day'
                and version.resource_calendar_id
                and not version.resource_calendar_id._works_on_date(start.date())
        ):
            expected_duration = 0

        overtime_amount = sum_intervals(Intervals(attendances_interval)) - expected_duration
        company = self.company_id or employee.company_id
        if company.absence_management and float_compare(overtime_amount, -self.employee_tolerance, 5) == -1:
            if not intervals_attendance_by_attendance:
                return {}, {}
            last_attendance = sorted(intervals_attendance_by_attendance.keys(), key=lambda att: att.check_out)[-1]
            return {}, {last_attendance: [(overtime_amount, self)]}

        if float_compare(overtime_amount, self.employer_tolerance, 5) != 1:
            return {}, {}

        overtime_intervals = defaultdict(list)
        remaining_duration = expected_duration
        remanining_overtime_amount = overtime_amount
        # Attendances are sorted by check_in asc
        for attendance in attendances.sorted('check_in'):
            for start, stop, _cal in intervals_attendance_by_attendance[attendance]:
                interval_duration = (stop - start).total_seconds() / 3600
                if remaining_duration >= interval_duration:
                    remaining_duration -= interval_duration
                    continue
                interval_overtime_duration = interval_duration
                if remaining_duration != 0:
                    interval_overtime_duration = interval_duration - remaining_duration
                new_start = stop - timedelta(hours=interval_overtime_duration)
                remaining_duration = 0
                overtime_intervals[attendance].append((new_start, stop, self))
                remanining_overtime_amount = remanining_overtime_amount - interval_overtime_duration
                if remanining_overtime_amount <= 0:
                    return overtime_intervals, {}
        return overtime_intervals, {}

    def _get_all_overtime_intervals_for_quantity_rule(self, attendances_by_periods_by_employee, schedule_by_employee):  # TODO: TO REMOVE IN MASTER
        def _merge_overtime_dict(d1, d2):
            for attendance, overtime_list in d2.items():
                d1[attendance].extend(overtime_list)

        overtime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))
        for employee, duration_and_amount_by_periods in attendances_by_periods_by_employee.items():
            schedule = schedule_by_employee['schedule'][employee]
            fully_flex_schedule = schedule_by_employee['fully_flexible'][employee]
            for day, attendance_interval in duration_and_amount_by_periods.items():
                for rule in self:
                    start = datetime.combine(day, datetime.min.time())
                    if rule.quantity_period == 'week':
                        start -= relativedelta(days=6)
                    stop = datetime.combine(day, datetime.max.time())
                    if not (Intervals([(start, stop, self.env['resource.calendar'])]) - fully_flex_schedule):  # employee is fully flexible
                        continue
                    rule_overtime_list_by_attendance = rule._get_daterange_overtime_intervals_for_quantity_rule(
                        start, stop, attendance_interval, schedule)
                    _merge_overtime_dict(overtime_by_employee_by_attendance[employee], rule_overtime_list_by_attendance)
        return overtime_by_employee_by_attendance

    def _get_all_overtime_undertime_intervals_for_quantity_rule(self, attendances_by_periods_by_employee, schedule_by_employee):
        def _merge_overtime_dict(d1, d2):
            for attendance, overtime_list in d2.items():
                d1[attendance].extend(overtime_list)

        overtime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))
        undertime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))
        for employee, duration_and_amount_by_periods in attendances_by_periods_by_employee.items():
            schedule = schedule_by_employee['schedule'][employee] - schedule_by_employee['leave'][employee]
            fully_flex_schedule = schedule_by_employee['fully_flexible'][employee]
            weekly_expected_duration = defaultdict(float)
            weekly_expected_duration_limit = {}
            version_by_date = {}
            for day, attendance_interval in sorted(duration_and_amount_by_periods.items()):
                for rule in self:
                    day_date = day.date() if isinstance(day, datetime) else day
                    start = datetime.combine(day, datetime.min.time())
                    if rule.quantity_period == 'week':
                        start -= relativedelta(days=6)
                    stop = datetime.combine(day, datetime.max.time())
                    if not (Intervals([(start, stop, self.env['resource.calendar'])]) - fully_flex_schedule):  # employee is fully flexible
                        continue
                    expected_duration = None
                    version = None
                    if rule.expected_hours_from_contract and rule.quantity_period == 'day':
                        if day_date not in version_by_date:
                            version_by_date[day_date] = employee.sudo()._get_version(day_date)
                        version = version_by_date[day_date]
                    if (
                        rule.expected_hours_from_contract
                        and rule.quantity_period == 'day'
                        and version.is_flexible
                        and version.hours_per_week
                    ):
                        week_key = day_date + relativedelta(days=6 - day_date.weekday())
                        duration_key = (rule.id, week_key)
                        if duration_key not in weekly_expected_duration_limit:
                            weekly_expected_duration_limit[duration_key] = rule._get_expected_hours_from_contract(
                                day_date, version, period='week'
                            )
                        expected_duration = min(
                            rule._get_expected_hours_from_contract(day_date, version, period='day'),
                            max(0.0, weekly_expected_duration_limit[duration_key] - weekly_expected_duration[duration_key]),
                        )
                        weekly_expected_duration[duration_key] += expected_duration
                    if expected_duration is not None:
                        rule = rule.with_context(hr_attendance_expected_duration=expected_duration)
                    rule_overtime_list_by_attendance, rule_undertime_list_by_attendance = rule._get_daterange_overtime_undertime_intervals_for_quantity_rule(
                        start,
                        stop,
                        attendance_interval,
                        schedule & Intervals([(start, stop, self.env['resource.calendar'])]),
                    )
                    _merge_overtime_dict(overtime_by_employee_by_attendance[employee], rule_overtime_list_by_attendance)
                    _merge_overtime_dict(undertime_by_employee_by_attendance[employee], rule_undertime_list_by_attendance)
        return overtime_by_employee_by_attendance, undertime_by_employee_by_attendance

    def _get_rules_intervals_by_timing_type(self, min_check_in, max_check_out, employees, schedules_intervals_by_employee):

        def _generate_days_intervals(intervals):
            days_intervals = []
            dates = set()
            for interval in intervals:
                start_datetime = interval[0]
                if start_datetime.time() == datetime.max.time():
                    start_datetime += relativedelta(days=1)
                start_day = start_datetime.date()
                stop_datetime = interval[1]
                if stop_datetime.time() == datetime.min.time():
                    stop_datetime -= relativedelta(days=1)
                stop_day = stop_datetime.date()
                if stop_day < start_day:
                    continue
                start = datetime.combine(start_day, datetime.min.time())
                stop = datetime.combine(stop_day, datetime.max.time())
                for day in rrule(freq=DAILY, dtstart=start, until=stop):
                    dates.add(day.date())
            for date in dates:
                days_intervals.append(
                    (
                        datetime.combine(date, datetime.min.time()),
                        datetime.combine(date, datetime.max.time()),
                        self.env['resource.calendar']
                    )
                )
            return Intervals(days_intervals, keep_distinct=True)

        def _invert_intervals(intervals, first_start, last_stop):
            # Redefintion of the method to return an interval
            items = []
            prev_stop = first_start
            if not intervals:
                return Intervals([(first_start, last_stop, self.env['resource.calendar'])])
            for start, stop, record in sorted(intervals):
                if prev_stop and prev_stop < start and (float_compare((last_stop - start).total_seconds(), 0, precision_digits=1) >= 0):
                    items.append((prev_stop, start, record))
                prev_stop = max(prev_stop, stop)
            if last_stop and prev_stop < last_stop:
                items.append((prev_stop, last_stop, record))
            return Intervals(items, keep_distinct=True)

        timing_rule_by_timing_type = self.grouped('timing_type')
        timing_type_set = set(timing_rule_by_timing_type.keys())

        intervals_by_timing_type = {
            'leave': defaultdict(Intervals),
            'schedule': defaultdict(lambda: defaultdict(Intervals)),
            'work_days': defaultdict(),
            'non_work_days': defaultdict()
        }

        for employee in employees:
            if 'leave' in timing_type_set:
                # The breaks are the gaps inside each scheduled day, they are not worked so they never count as extra hours
                employee_schedule = schedules_intervals_by_employee['schedule'][employee]
                day_bounds = defaultdict(list)
                for start, stop, _record in employee_schedule:
                    day_bounds[start.date()] += [start, stop]
                employee_days = Intervals([(min(bounds), max(bounds), self.env['resource.calendar']) for bounds in day_bounds.values()])
                intervals_by_timing_type['leave'][employee] = schedules_intervals_by_employee['leave'][employee] - (employee_days - employee_schedule)
            if {'work_days', 'non_work_days'} & timing_type_set:
                employee_sudo = employee.sudo()
                if employee_sudo.is_flexible:
                    intervals_by_timing_type['work_days'][employee] = _generate_days_intervals(
                        Intervals([(
                            datetime.combine(min_check_in, datetime.min.time()),
                            datetime.combine(max_check_out, datetime.max.time()),
                            self.env['resource.calendar'],
                        )]) - schedules_intervals_by_employee['leave'][employee]
                    )
                else:
                    intervals_by_timing_type['work_days'][employee] = _generate_days_intervals(
                        schedules_intervals_by_employee['schedule'][employee] - schedules_intervals_by_employee['leave'][employee]
                    )
            if 'non_work_days' in timing_type_set:
                intervals_by_timing_type['non_work_days'][employee] = _generate_days_intervals(
                    _invert_intervals(
                        intervals_by_timing_type['work_days'][employee],
                        datetime.combine(min_check_in, datetime.min.time()),
                        datetime.combine(max_check_out, datetime.max.time())
                    )
                )
        if 'schedule' in timing_type_set:
            for calendar in timing_rule_by_timing_type['schedule'].resource_calendar_id:
                start_datetime = datetime.combine(min_check_in, datetime.min.time()).replace(tzinfo=UTC) - relativedelta(days=1)  # to avoid timezone shift
                stop_datetime = datetime.combine(max_check_out, datetime.max.time()).replace(tzinfo=UTC) + relativedelta(days=1)  # to avoid timezone shift
                interval = calendar._attendance_intervals_batch(start_datetime, stop_datetime)[False]
                naive_interval = Intervals([(
                    i_start.replace(tzinfo=None),
                    i_stop.replace(tzinfo=None),
                    i_model
                ) for i_start, i_stop, i_model in interval._items])
                calendar_intervals = _invert_intervals(
                    naive_interval,
                    start_datetime.replace(tzinfo=None),
                    stop_datetime.replace(tzinfo=None)
                )
                intervals_by_timing_type['schedule'][calendar.id].update(
                    {employee: calendar_intervals for employee in employees}
                )
        return intervals_by_timing_type

    def _get_all_overtime_intervals_for_timing_rule(self, min_check_in, max_check_out, attendances, schedules_intervals_by_employee):

        def _fill_overtime(employees, rules, intervals, attendances_intervals):
            if not intervals:
                return
            for employee in employees:
                intersetion_interval_for_attendance = attendances_intervals[employee] & intervals[employee]
                overtime_interval_list = defaultdict(list)
                total_hours_by_attendance = defaultdict(float)
                for (start, stop, attendance) in intersetion_interval_for_attendance:
                    overtime_interval_list[attendance].append((start, stop, rules))
                    total_hours_by_attendance[attendance] += _time_delta_hours(stop - start)
                for attendance, attendance_intervals_list in overtime_interval_list.items():
                    if float_compare(total_hours_by_attendance[attendance], rules.employer_tolerance, precision_digits=5) != 1:
                        continue
                    overtime_by_employee_by_attendance[employee][attendance].extend(attendance_intervals_list)

        def _build_day_rule_intervals(employees, rule, intervals):
            timing_intervals_by_employee = defaultdict(Intervals)
            start = min(rule.timing_start, rule.timing_stop)
            stop = max(rule.timing_start, rule.timing_stop)
            for employee in employees:
                for interval in intervals[employee]:
                    start_datetime = datetime.combine(interval[0].date(), float_to_time(start))
                    stop_datetime = datetime.combine(interval[0].date(), float_to_time(stop))
                    timing_intervals = Intervals([(start_datetime, stop_datetime, self.env['resource.calendar'])])
                    if rule.timing_start > rule.timing_stop:
                        day_start = datetime.combine(interval[0].date(), datetime.min.time())
                        day_end = datetime.combine(interval[0].date(), datetime.max.time())
                        timing_intervals = Intervals([
                            (i_start, i_stop, self.env['resource.calendar'])
                        for i_start, i_stop in invert_intervals([(start_datetime, stop_datetime)], day_start, day_end)])
                    timing_intervals_by_employee[employee] |= timing_intervals
            return timing_intervals_by_employee

        employees = attendances.employee_id
        intervals_by_timing_type = self._get_rules_intervals_by_timing_type(
            min_check_in,
            max_check_out,
            employees,
            schedules_intervals_by_employee
        )
        attendances_intervals_by_employee = defaultdict()
        overtime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))

        attendances_by_employee = attendances.grouped('employee_id')
        for employee, emp_attendance in attendances_by_employee.items():
            attendances_intervals_by_employee[employee] = Intervals([
                (*(attendance._get_localized_times()), attendance)
            for attendance in emp_attendance], keep_distinct=True)

        for timing_type, rules in self.grouped('timing_type').items():
            if timing_type == 'leave':
                _fill_overtime(employees, rules, intervals_by_timing_type['leave'], attendances_intervals_by_employee)

            elif timing_type == 'schedule':
                for calendar, rules in rules.grouped('resource_calendar_id').items():
                    outside_calendar_intervals = intervals_by_timing_type['schedule'][calendar.id]
                    _fill_overtime(employees, rules, outside_calendar_intervals, attendances_intervals_by_employee)
            else:
                for rule in rules:
                    timing_intervals_by_employee = _build_day_rule_intervals(employees, rule, intervals_by_timing_type[timing_type])
                    _fill_overtime(employees, rule, timing_intervals_by_employee, attendances_intervals_by_employee)
        return overtime_by_employee_by_attendance

    def _get_overtime_intervals_by_employee_by_attendance(self, min_check_in, max_check_out, attendances, schedules_intervals_by_employee):  # TODO: TO REMOVE IN MASTER

        def _merge_overtime_dict(d1, d2):
            for employee, overtime_interval_list in d2.items():
                for attendance, overtime_list in overtime_interval_list.items():
                    d1[employee][attendance].extend(overtime_list)

        overtime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))

        quantity_rules = self.filtered_domain([('base_off', '=', 'quantity')])
        if quantity_rules:
            attendances_by_periods_by_employee = attendances._get_attendance_by_periods_by_employee()
            quantity_rule_by_periods = quantity_rules.grouped('quantity_period')
            for period, rules in quantity_rule_by_periods.items():
                _merge_overtime_dict(
                    overtime_by_employee_by_attendance,
                    rules._get_all_overtime_intervals_for_quantity_rule(
                        attendances_by_periods_by_employee[period], schedules_intervals_by_employee
                    )
                )

        timing_rules = (self - quantity_rules)
        if not timing_rules:
            return overtime_by_employee_by_attendance

        _merge_overtime_dict(
            overtime_by_employee_by_attendance,
            timing_rules._get_all_overtime_intervals_for_timing_rule(
                min_check_in,
                max_check_out,
                attendances,
                schedules_intervals_by_employee
            )
        )
        return overtime_by_employee_by_attendance

    def _get_overtime_undertime_intervals_by_employee_by_attendance(self, min_check_in, max_check_out, attendances, schedules_intervals_by_employee):

        def _merge_overtime_dict(d1, d2):
            for employee, overtime_interval_list in d2.items():
                for attendance, overtime_list in overtime_interval_list.items():
                    d1[employee][attendance].extend(overtime_list)

        overtime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))
        undertime_by_employee_by_attendance = defaultdict(lambda: defaultdict(list))

        quantity_rules = self.filtered_domain([('base_off', '=', 'quantity')])
        if quantity_rules:
            attendances_by_periods_by_employee = attendances.sudo()._get_attendance_by_periods_by_employee()
            quantity_rule_by_periods = quantity_rules.grouped('quantity_period')
            for period, rules in quantity_rule_by_periods.items():
                quantity_overtime_by_employee_by_attendance, quantity_undertime_by_employee_by_attendance = rules._get_all_overtime_undertime_intervals_for_quantity_rule(attendances_by_periods_by_employee[period], schedules_intervals_by_employee)
                _merge_overtime_dict(overtime_by_employee_by_attendance, quantity_overtime_by_employee_by_attendance)
                _merge_overtime_dict(undertime_by_employee_by_attendance, quantity_undertime_by_employee_by_attendance)

        timing_rules = (self - quantity_rules)
        if not timing_rules:
            return overtime_by_employee_by_attendance, undertime_by_employee_by_attendance

        _merge_overtime_dict(
            overtime_by_employee_by_attendance,
            timing_rules._get_all_overtime_intervals_for_timing_rule(
                min_check_in,
                max_check_out,
                attendances,
                schedules_intervals_by_employee
            )
        )
        return overtime_by_employee_by_attendance, undertime_by_employee_by_attendance

    def _get_overtime_intervals_by_date(self, attendances, version_map):  # TO REMOVE IN MASTER
        """ return all overtime over the attendances (all of the SAME employee)
            as a list of `Intervals` sets with the rule as the recordset
            generated by `timing` rules in self
        """
        attendances.employee_id.ensure_one()
        employee = attendances.employee_id
        if not attendances:
            return [Intervals(keep_distinct=True)]

        # Timing based
        timing_intervals_by_date = defaultdict(list)
        all_timing_overtime_intervals = Intervals(keep_distinct=True)
        for rule in self.filtered(lambda r: r.base_off == 'timing'):
            new_intervals = rule._get1_timing_overtime_intervals(attendances, version_map)
            all_timing_overtime_intervals |= new_intervals
            for start, end, attendance in new_intervals:
                timing_intervals_by_date[attendance.date].append((start, end, rule))
            # timing_intervals_list.append(
            #     Intervals((start, end, (rule, attendance.date)) for (start, end, attendance) in intervals)
            # )
            # timing_intervals_list.append(
            #     _replace_interval_records(new_intervals, rule)
            # )

        # Quantity Based
        periods = self._get_periods()

        work_hours_by = {period: defaultdict(lambda: 0) for period in periods}
        attendances_by = {period: defaultdict(list) for period in periods}
        overtime_hours_by = {period: defaultdict(lambda: 0) for period in periods}
        overtimes_by = {period: defaultdict(list) for period in periods}
        for attendance in attendances:
            for period, key_date in self._get_period_keys(attendance.date).items():
                work_hours_by[period][key_date] += attendance.worked_hours
                attendances_by[period][key_date].append(
                    (attendance.check_in, attendance.check_out, attendance)
                )
        for start, end, attendance in all_timing_overtime_intervals:
            for period, key_date in self._get_period_keys(attendance.date).items():
                overtime_hours_by[period][key_date] += _time_delta_hours(end - start)
                overtimes_by[period][key_date].append((start, end, attendance))

        # list -> Intervals
        for period in periods:
            overtimes_by[period] = defaultdict(
                lambda: Intervals(keep_distinct=True),
                {
                    date: Intervals(ots, keep_distinct=True)
                    for date, ots in overtimes_by[period].items()
                }
            )
            # non overtime attendances
            attendances_by[period] = defaultdict(
                lambda: Intervals(keep_distinct=True),
                {
                    date: Intervals(atts, keep_distinct=True) - overtimes_by[period][date]
                    for date, atts in attendances_by[period].items()
                }
            )

        quantity_intervals_by_date = defaultdict(list)
        for rule in self.filtered(lambda r: r.base_off == 'quantity').sorted(
            lambda r: {p: i for i, p in enumerate(periods)}[r.quantity_period]
        ):
            period = rule.quantity_period
            for date in attendances_by[period]:
                if rule.expected_hours_from_contract:
                    expected_hours = self._get_expected_hours_from_contract(date, version_map[employee][date], period)
                else:
                    expected_hours = rule.expected_hours

                overtime_quantity = work_hours_by[period][date] - expected_hours
                # if overtime_quantity <= -rule.employee_tolerance and rule.undertime: make negative adjustment
                if overtime_quantity <= 0 or overtime_quantity <= rule.employer_tolerance:
                    continue
                if overtime_quantity < overtime_hours_by[period][date]:
                    for start, end, attendance in _last_hours_as_intervals(
                        starting_intervals=overtimes_by[period][date],
                        hours=overtime_quantity,
                    ):
                        quantity_intervals_by_date[attendance.date].append((start, end, rule))
                else:
                    new_intervals = _last_hours_as_intervals(
                        starting_intervals=attendances_by[period][date],
                        hours=overtime_quantity - overtime_hours_by[period][date],
                    )

                    # Uncommenting this changes the logic of how rules for different periods will interact.
                    # Would make it so weekly overtimes try to overlap daily overtimes as much as possible
                    # for outer_period, key_date in self._get_period_keys(date).items():
                    #     overtimes_by[outer_period][key_date] |= new_intervals
                    #     attendances_by[outer_period][key_date] -= new_intervals
                    #     overtime_hours_by[outer_period][key_date] += sum(
                    #         (end - start).seconds / 3600
                    #         for (start, end, _) in new_intervals
                    #     )

                    for start, end, attendance in (
                        new_intervals | overtimes_by[period][date]
                    ):
                        date = attendance[0].date
                        quantity_intervals_by_date[date].append((start, end, rule))
        intervals_by_date = {}
        for date in quantity_intervals_by_date.keys() | timing_intervals_by_date.keys():
            intervals_by_date[date] = _record_overlap_intervals([
                *timing_intervals_by_date[date],
                *quantity_intervals_by_date[date],
            ])
        return intervals_by_date

    def _generate_overtime_vals(self, employee, attendances, version_map):  # TO REMOVE IN MASTER
        vals = []
        for date, intervals in self._get_overtime_intervals_by_date(attendances, version_map).items():
            vals.extend([
                {
                    'time_start': start,
                    'time_stop': stop,
                    'duration': _time_delta_hours(stop - start),
                    'employee_id': employee.id,
                    'date': date,
                    'rule_ids': rules.ids,
                    **rules._extra_overtime_vals(),
                }
                for start, stop, rules in intervals
            ])
        return vals

    def _generate_overtime_vals_v2(self, min_check_in, max_check_out, attendances, schedules_intervals_by_employee):  # SHOULD BE RENAME IN MASTER
        vals = []

        def _add_overtime_val(attendance, duration_by_day_by_rules):
            for day, duration_by_rules in duration_by_day_by_rules.items():
                for rules, duration in duration_by_rules.items():
                    vals.append({
                        'time_start': attendance.check_in,
                        'time_stop': attendance.check_out,
                        'duration': round(duration, 4),
                        'employee_id': employee.id,
                        'date': day,
                        'rule_ids': rules.ids,
                        **rules._extra_overtime_vals(),
                    })

        overtimes, undertimes = self._get_overtime_undertime_intervals_by_employee_by_attendance(min_check_in, max_check_out, attendances, schedules_intervals_by_employee)
        for employee, intervals_by_attendance in overtimes.items():
            for attendance, intervals in intervals_by_attendance.items():
                duration_by_day_by_rules = defaultdict(lambda: defaultdict(float))
                record_overlap_intervals = _record_overlap_intervals(intervals)
                for start, stop, rules in record_overlap_intervals:
                    duration_by_day_by_rules[start.date()][rules] += (stop - start).total_seconds() / 3600
                _add_overtime_val(attendance, duration_by_day_by_rules)

        for employee, intervals_by_attendance in undertimes.items():
            tz = ZoneInfo(employee._get_tz())
            for attendance, intervals in intervals_by_attendance.items():
                date = attendance.check_in.astimezone(tz).date()
                duration_by_day_by_rules = defaultdict(lambda: defaultdict(float))

                # An attendance accross days can have several undertimes for the same rule
                total_undertime_by_rule = {}
                for undertime, rule in intervals:
                    total_undertime_by_rule[rule] = total_undertime_by_rule.get(rule, 0) + undertime
                rule, duration = max(total_undertime_by_rule.items(), key=lambda x: x[1])

                duration_by_day_by_rules[date][rule] += duration
                _add_overtime_val(attendance, duration_by_day_by_rules)
        return vals

    def _extra_overtime_vals(self):
        paid_rules = self.filtered('paid')
        if not paid_rules:
            return {'amount_rate': 0.0}

        max_rate_rule = max(paid_rules, key=lambda r: (r.amount_rate, r.sequence))
        if self.ruleset_id.rate_combination_mode == 'max':
            combined_rate = max_rate_rule.amount_rate
        if self.ruleset_id.rate_combination_mode == 'sum':
            combined_rate = sum((r.amount_rate - 1. for r in paid_rules), start=1.)

        return {
            'amount_rate': combined_rate,
        }

    def _compute_information_display(self):
        timing_types = dict(self._fields['timing_type']._description_selection(self.env))
        for rule in self:
            if rule.base_off == 'quantity':
                if rule.expected_hours_from_contract:
                    rule.information_display = self.env._("From Employee")
                    continue
                rule.information_display = self.env._(
                    "%(nb_hours)d h / %(period)s",
                    nb_hours=rule.expected_hours,
                    period={
                        'day': self.env._('day'),
                        'week': self.env._('week'),
                    }[rule.quantity_period],
                )
            else:
                if rule.timing_type == 'schedule':
                    rule.information_display = self.env._(
                        "Outside Schedule: %(schedule_name)s",
                        schedule_name=rule.resource_calendar_id.name,
                    )
                    continue
                rule.information_display = timing_types[rule.timing_type]
