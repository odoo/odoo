# Part of Odoo. See LICENSE file for full copyright and licensing details.

from ast import literal_eval
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from itertools import pairwise
from typing import NamedTuple
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from dateutil.rrule import DAILY, rrule

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.date_utils import float_to_time, sum_intervals
from odoo.tools.float_utils import float_compare
from odoo.tools.intervals import Intervals, invert_intervals


# single interval shape used throughout the pipeline, excess, and output stages.
class _PipelineInterval(NamedTuple):
    start: object           # interval start(local naive datetime)
    end: object             # interval end (local naive datetime)
    work_entry_type: object  # current work entry type; updated as rules reclassify
    source: object = None   # originating time record. (hr.leave or hr.attendance)
    rule: object = None     # rule that last classified this interval; none = unclassified
    displaced_rules: frozenset = frozenset()  # overlapping rules displaced by rule.
    premium_pay_ids: frozenset = frozenset()  # premium pay category ids on this interval


def resolve_intervals_by_sequence(intervals):
    """For each non-overlapping sub-interval, pick the payload with the lowest sequence.

    intervals: iterable of (start, stop, payload) where payload has a .sequence attribute.
    Zero-duration slices are silently dropped.
    Returns a list of (start, stop, payload) with no overlaps.
    """
    valid = [(start, stop, payload) for start, stop, payload in intervals if stop > start]
    if not valid:
        return []
    boundaries = sorted({boundary for start, stop, _ in valid for boundary in (start, stop)})
    result = []
    for slice_start, slice_stop in pairwise(boundaries):
        best = min(
            (payload for start, stop, payload in valid if start <= slice_start and slice_stop <= stop),
            key=lambda payload: payload.sequence,
            default=None,
        )
        if best:
            result.append((slice_start, slice_stop, best))
    return result


def _naivify(intervals):
    """Strip tzinfo from an interval iterable, returning a new Intervals object."""
    return Intervals([(start.replace(tzinfo=None), stop.replace(tzinfo=None), records) for start, stop, records in intervals])


def _trim_hours_from_start(intervals, hours):
    """Remove `hours` worth of time from the beginning of an interval list."""
    remaining = hours
    result = []
    for start, stop, records in intervals:
        if remaining <= 0:
            result.append((start, stop, records))
            continue
        slot = (stop - start).total_seconds() / 3600
        if slot <= remaining:
            remaining -= slot
        else:
            result.append((start + timedelta(hours=remaining), stop, records))
            remaining = 0
    return result


def _trim_hours_from_end(intervals, hours):
    """Remove `hours` worth of time from the end of an interval list."""
    remaining = hours
    result = []
    for start, stop, records in reversed(intervals):
        if remaining <= 0:
            result.append((start, stop, records))
            continue
        slot = (stop - start).total_seconds() / 3600
        if slot <= remaining:
            remaining -= slot
        else:
            result.append((start, stop - timedelta(hours=remaining), records))
            remaining = 0
    result.reverse()
    return result


def _to_utc(local_datetime, tz):
    """Convert a naive local datetime to a naive UTC datetime."""
    return local_datetime.replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)


def _utc_seconds(start, end, tz):
    """Duration in seconds between two naive local datetimes, measured in UTC (DST-safe)."""
    return (_to_utc(end, tz) - _to_utc(start, tz)).total_seconds()


def _from_utc(utc_datetime, tz):
    """Convert a naive UTC datetime to a naive local datetime."""
    return utc_datetime.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)


def _split_by_window(intervals, window):
    """Partition _PipelineInterval pipeline intervals by a rule window.

    Returns (inside, outside): portions that fall within / outside window.
    The window is an Intervals object (sorted, non-overlapping segments).
    An interval without duration (e.g. the technical attendance of an absence) is inside when
    the window contains its start, so that the rules still evaluate its day.
    """
    inside = []
    outside = []
    window_segments = [(window_start, window_stop) for window_start, window_stop, _ in window]
    for interval in intervals:
        if interval.start == interval.end:
            is_inside = any(window_start <= interval.start < window_stop for window_start, window_stop in window_segments)
            (inside if is_inside else outside).append(interval)
            continue
        cursor = interval.start
        for window_start, window_stop in window_segments:
            clip_start = max(interval.start, window_start)
            clip_end = min(interval.end, window_stop)
            if clip_start < clip_end:
                if cursor < clip_start:
                    outside.append(interval._replace(start=cursor, end=clip_start))
                inside.append(interval._replace(start=clip_start, end=clip_end))
                cursor = clip_end
        if cursor < interval.end:
            outside.append(interval._replace(start=cursor, end=interval.end))
    return inside, outside


class HrTimeRule(models.Model):
    """Threshold rule reclassifying worked or absent time (overtime, undertime).

    A rule reads: when the time of the types ``condition_work_entry_type_ids`` within the
    timing window (weekdays, public holidays, ``timing_start``-``timing_stop``) exceeds
    (``threshold_operator = 'exceed'``) or is less than (``'less_than'``) the expected hours of
    the period (``quantity_period``: day or week, from the schedule or ``expected_hours``, see
    ``working_hours_mode``), the excess or the missing time gets the type
    ``work_entry_type_id``. ``employer_tolerance`` / ``employee_tolerance`` are the hours
    ignored before an excess / a deficit counts.

    Rules are evaluated by :meth:`_evaluate_rules` on ``hr.attendance`` and ``hr.leave``
    records (the sources, see ``hr.time.rule.source.mixin``) and their result is written back
    on the sources by :meth:`_apply_output`.
    """

    _name = 'hr.time.rule'
    _description = "Time Rule"
    _order = 'sequence, id'

    name = fields.Char(required=True)
    description = fields.Text()
    condition_label = fields.Char(compute='_compute_condition_label', string="Condition")
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)

    country_id = fields.Many2one('res.country', compute='_compute_country_id', store=True, readonly=False, index="btree_not_null")
    country_code = fields.Char(related='country_id.code')
    company_id = fields.Many2one('res.company')
    employee_domain = fields.Char(
        string="Employees",
        default='[]',
        help="The rule will automatically apply to all time entries for matching employees.",
    )

    threshold_operator = fields.Selection([
        ('exceed', 'Exceed'),
        ('less_than', 'Less than'),
    ], default='exceed', required=True)

    working_hours_mode = fields.Selection([
        ('schedule_day', 'the daily schedule'),
        ('schedule_week', 'the weekly schedule'),
        ('day', 'per day'),
        ('week', 'per week'),
    ], required=True, default='schedule_day', string="Working Hours Mode",
        help="Define a condition based on the quantity of work made by the employee on a specific period of time.",
    )

    calendar_source = fields.Selection([
        ('employee', 'Employee Schedule'),
        ('reference', 'Reference Schedule'),
    ], string="Calendar Source",
        help="Which schedule to use as the expected-hours baseline.",
        compute='_compute_calendar_source',
        store=True,
        readonly=False,
    )
    resource_calendar_id = fields.Many2one('resource.calendar', string="Schedule")
    expected_hours = fields.Float(
        string="Usual work hours",
        compute='_compute_expected_hours',
        store=True,
        readonly=False,
    )
    quantity_period = fields.Selection([
        ('day', 'Day'),
        ('week', 'Week'),
    ], compute='_compute_quantity_period', store=True)

    week_start = fields.Selection([
        ('0', 'Monday'),
        ('1', 'Tuesday'),
        ('2', 'Wednesday'),
        ('3', 'Thursday'),
        ('4', 'Friday'),
        ('5', 'Saturday'),
        ('6', 'Sunday'),
    ], string="Week Starts On", default='0')

    apply_monday = fields.Boolean(default=True, help="Define a condition based on the timing of the time entry.")
    apply_tuesday = fields.Boolean(default=True)
    apply_wednesday = fields.Boolean(default=True)
    apply_thursday = fields.Boolean(default=True)
    apply_friday = fields.Boolean(default=True)
    apply_saturday = fields.Boolean(default=True)
    apply_sunday = fields.Boolean(default=True)
    apply_on_public_holidays = fields.Boolean(default=True)

    timing_start = fields.Float("From", default=0)
    timing_stop = fields.Float("To", default=24)

    employee_tolerance = fields.Float()
    employer_tolerance = fields.Float()

    condition_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type',
        'hr_time_rule_condition_work_entry_type_rel',
        string="Time Type",
        ui_required=True,
        ui_domain="[('id', 'in', country_work_entry_type_ids)]",
        help="If set, only the selected types will be considered by this rule.",
    )

    work_entry_type_id = fields.Many2one(
        'hr.work.entry.type',
        string="Set Excess to",
        ui_domain="[('id', 'in', country_work_entry_type_ids)]",
        help="Define a time type that will be created to count the amount of time in excess or missing.",
        index="btree_not_null",
    )
    country_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type',
        'hr_time_rule_allowed_work_entry_type_rel',
        compute='_compute_country_work_entry_type_ids',
    )
    amount_rate = fields.Float(
        "Salary Rate",
        compute='_compute_amount_rate',
        store=True,
        readonly=False,
    )

    _timing_start_is_hour = models.Constraint(
        'CHECK(0 <= timing_start AND timing_start < 24)',
        "Timing Start is an hour of the day",
    )
    _timing_stop_is_hour = models.Constraint(
        'CHECK(0 <= timing_stop AND timing_stop <= 24)',
        "Timing Stop is an hour of the day",
    )
    _timing_start_less_than_timing_stop = models.Constraint(
        'CHECK(timing_start < timing_stop)',
        "Timing Start < Timing Stop",
    )
    _at_least_one_day = models.Constraint(
        'CHECK(apply_monday OR apply_tuesday OR apply_wednesday OR apply_thursday '
        'OR apply_friday OR apply_saturday OR apply_sunday OR apply_on_public_holidays)',
        "A time rule must apply on at least one day or on public holidays.",
    )

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        return [dict(vals, name=self.env._("%s (copy)", rule.name)) for rule, vals in zip(self, vals_list)]

    @api.constrains('employee_domain')
    def _check_employee_domain(self):
        for rule in self:
            if not rule.employee_domain or rule.employee_domain == '[]':
                continue
            try:
                literal_eval(rule.employee_domain)
            except Exception as error:  # noqa: BLE001
                raise ValidationError(self.env._(
                    "Rule '%(name)s': invalid employee domain %(domain)s — %(error)s",
                    name=rule.name,
                    domain=rule.employee_domain,
                    error=error,
                )) from error

    @api.depends('threshold_operator', 'working_hours_mode', 'expected_hours', 'timing_start', 'timing_stop')
    def _compute_condition_label(self):
        def _format_hour(hour):
            hours, minutes = divmod(round(hour * 60), 60)
            return f"{hours:02d}:{minutes:02d}"

        for rule in self:
            operator_symbol = '>' if rule.threshold_operator == 'exceed' else '<'
            mode = rule.working_hours_mode
            if mode in ('schedule_day', 'schedule_week'):
                period = self.env._('day') if mode == 'schedule_day' else self.env._('week')
                label = self.env._('%(op)s schedule/%(period)s', op=operator_symbol, period=period)
            else:
                period = self.env._('day') if mode == 'day' else self.env._('week')
                label = self.env._('%(op)s %(hours)gh/%(period)s', op=operator_symbol, hours=rule.expected_hours, period=period)
            if rule.timing_start != 0 or rule.timing_stop != 24:
                label += ' ' + self.env._('%(from)s-%(to)s', **{'from': _format_hour(rule.timing_start), 'to': _format_hour(rule.timing_stop)})
            rule.condition_label = label

    @api.depends('company_id')
    def _compute_country_id(self):
        for rule in self:
            if rule.company_id:
                rule.country_id = rule.company_id.country_id

    @api.depends('country_id', 'company_id')
    @api.depends_context('company')
    def _compute_country_work_entry_type_ids(self):
        rule_country = {rule: rule.country_id or rule.company_id.country_id or self.env.company.country_id for rule in self}
        all_country_ids = list({country.id for country in rule_country.values() if country})

        # which of those countries actually have localized work entry types
        countries_with_work_entry_types = {
            country.id
            for country, in self.env['hr.work.entry.type']._read_group(
                [('country_id', 'in', all_country_ids)],
                groupby=['country_id'],
            )
        }
        generic_work_entry_types = self.env['hr.work.entry.type'].search([('country_id', '=', False)])
        work_entry_types_by_country = self.env['hr.work.entry.type'].search(
            [('country_id', 'in', list(countries_with_work_entry_types))]
        ).grouped(lambda work_entry_type: work_entry_type.country_id.id)

        for rule in self:
            country = rule_country[rule]
            if country and country.id in countries_with_work_entry_types:
                rule.country_work_entry_type_ids = work_entry_types_by_country[country.id]
            else:
                rule.country_work_entry_type_ids = generic_work_entry_types

    @api.depends('work_entry_type_id.amount_rate')
    def _compute_amount_rate(self):
        for rule in self:
            rule.amount_rate = rule.work_entry_type_id.amount_rate if rule.work_entry_type_id else 1.0

    @api.depends('working_hours_mode')
    def _compute_calendar_source(self):
        for rule in self:
            if rule.working_hours_mode in ('schedule_day', 'schedule_week'):
                if not rule.calendar_source:
                    rule.calendar_source = 'employee'
            else:
                rule.calendar_source = False

    @api.depends('working_hours_mode')
    def _compute_quantity_period(self):
        for rule in self:
            mode = rule.working_hours_mode
            if mode in ('schedule_day', 'day'):
                rule.quantity_period = 'day'
            elif mode in ('schedule_week', 'week'):
                rule.quantity_period = 'week'
            else:
                rule.quantity_period = False

    @api.depends('working_hours_mode')
    def _compute_expected_hours(self):
        for rule in self:
            if rule.working_hours_mode in ('schedule_day', 'schedule_week'):
                rule.expected_hours = 0.0

    def _get_applicable_employees(self, employees):
        """Return the employees of ``employees`` the rule applies to.

        Filters on the rule's company (or else country), then on ``employee_domain`` (evaluated as
        superuser). ``hr_attendance`` also drops employees without calendar for rules based on the
        employee schedule.

        :param employees: ``hr.employee`` recordset
        :rtype: hr.employee
        :raise ValidationError: if ``employee_domain`` cannot be evaluated
        """
        self.ensure_one()
        if self.company_id:
            employees = employees.filtered(lambda employee: employee.company_id == self.company_id)
        elif self.country_id:
            employees = employees.filtered(lambda employee: employee.company_id.country_id == self.country_id)
        if not employees:
            return employees
        if not self.employee_domain or self.employee_domain == '[]':
            return employees
        try:
            domain = literal_eval(self.employee_domain)
            return employees.sudo().filtered_domain(domain)
        except Exception as error:  # noqa: BLE001
            raise ValidationError(self.env._(
                "Rule '%(name)s': invalid employee domain %(domain)s — %(error)s",
                name=self.name,
                domain=self.employee_domain,
                error=error,
            )) from error

    def _weekday_flags(self):
        self.ensure_one()
        return [
            self.apply_monday, self.apply_tuesday, self.apply_wednesday,
            self.apply_thursday, self.apply_friday, self.apply_saturday, self.apply_sunday,
        ]

    def _get_schedule_calendar(self):
        """Return the reference calendar of the rule.

        :return: ``resource_calendar_id``, else the company's or the current company's calendar
            when ``calendar_source`` is ``'reference'``; an empty recordset otherwise
        :rtype: resource.calendar
        """
        self.ensure_one()
        if self.calendar_source != 'reference':
            return self.env['resource.calendar']
        return (
            self.resource_calendar_id
            or self.company_id.resource_calendar_id
            or self.env.company.resource_calendar_id
        )

    def _build_work_intervals_by_calendar(self, employees, start_dt, end_dt):
        """Compute :meth:`_get_work_intervals` once per baseline calendar used by the rules of ``self``.

        :return: ``{calendar_id: work_intervals}``, key ``False`` for the employees' own schedules
        :rtype: dict
        """
        by_calendar = {}
        if self.filtered(lambda rule: rule.calendar_source != 'reference'):
            by_calendar[False] = self._get_work_intervals(employees, start_dt, end_dt)
        for rule in self.filtered(lambda rule: rule.calendar_source == 'reference'):
            calendar = rule._get_schedule_calendar()
            if calendar.id not in by_calendar:
                by_calendar[calendar.id] = rule._get_work_intervals(employees, start_dt, end_dt, schedule_calendar=calendar)
        return by_calendar

    def _get_work_intervals(self, employees, start_dt, end_dt, schedule_calendar=None):
        """Return the schedule data the rules compare worked time with, per employee.

        Computed per version period of each employee, with naive datetimes in the employee's
        timezone (as all the pipeline).

        :param employees: ``hr.employee`` recordset
        :param datetime start_dt: period start (only the date is used)
        :param datetime end_dt: period end (only the date is used)
        :param schedule_calendar: reference ``resource.calendar`` replacing the versions'
            calendars for the ``'schedule'`` and ``'public_leave'`` keys
        :return: ``{key: {employee: Intervals}}`` with keys ``'schedule'`` (planned attendances),
            ``'public_leave'`` (global leaves of the calendar), ``'leave'`` (absence leaves of the
            employee) and ``'fully_flexible'`` (version periods with a fully flexible calendar)
        :rtype: dict
        """
        version_periods_by_employee = employees.sudo()._get_version_periods(
            start_dt.date(), end_dt.date(),
        )
        result = {
            'schedule':       defaultdict(Intervals),
            'leave':          defaultdict(Intervals),
            'public_leave':   defaultdict(Intervals),
            'fully_flexible': defaultdict(Intervals),
        }
        empty_resource = self.env['resource.resource']
        schedule_cache = {}
        leave_requests = defaultdict(list)

        for employee, periods in version_periods_by_employee.items():
            tz = ZoneInfo(employee.tz or 'UTC')
            resource_id = employee.resource_id.id

            for period_start, period_stop, version in periods:
                period_start_dt = datetime.combine(period_start, time.min, tzinfo=tz)
                # the end of the period excluded, at the start of the day after its last day
                period_end_dt = datetime.combine(period_stop + timedelta(days=1), time.min, tzinfo=tz)
                period = Intervals([(period_start_dt.replace(tzinfo=None), period_end_dt.replace(tzinfo=None), version)])

                if version._is_fully_flexible():
                    # mark the employee as fully flexible for this period
                    result['fully_flexible'][employee] |= period
                    if not schedule_calendar:
                        # no reference calendar provided: the employee's own (absent)
                        # schedule would be the baseline -> nothing to compare against.
                        continue

                baseline_calendar = schedule_calendar or version.resource_calendar_id
                leave_calendar = version.resource_calendar_id

                key = (baseline_calendar.id, tz, period_start_dt, period_end_dt)
                if key not in schedule_cache:
                    empty_resource_per_tz = {tz: empty_resource}
                    attendance_start = period_start_dt
                    if baseline_calendar._is_flexible():
                        # the average days of a flexible schedule fill each 7 days from the start: start on a
                        # Monday, so that they are the first days of the week, whatever the days evaluated
                        attendance_start = datetime.combine(period_start - timedelta(days=period_start.weekday()), time.min, tzinfo=tz)
                    attendance_batch = baseline_calendar._attendance_intervals_batch(
                        attendance_start, period_end_dt, resources_per_tz=empty_resource_per_tz,
                    )
                    public_holiday_batch = baseline_calendar._leave_intervals_batch(
                        period_start_dt, period_end_dt, resources_per_tz=empty_resource_per_tz,
                        domain=[('resource_id', '=', False)],
                    )
                    schedule_cache[key] = (
                        _naivify(attendance_batch.get(False, [])),
                        _naivify(public_holiday_batch.get(False, [])),
                    )
                attendance_intervals, public_holiday_intervals = schedule_cache[key]
                result['schedule'][employee] |= attendance_intervals & period
                result['public_leave'][employee] |= public_holiday_intervals & period

                if leave_calendar:
                    leave_requests[leave_calendar.id, period_start_dt, period_end_dt].append(
                        (employee, resource_id, tz, leave_calendar, period)
                    )

        for (_, period_start_dt, period_end_dt), items in leave_requests.items():
            leave_calendar = items[0][3]
            resources_per_tz = {}
            for employee, _resource_id, tz, _, _ in items:
                if tz not in resources_per_tz:
                    resources_per_tz[tz] = employee.resource_id
                else:
                    resources_per_tz[tz] = resources_per_tz[tz] | employee.resource_id
            leave_batch = leave_calendar._leave_intervals_batch(
                period_start_dt, period_end_dt, resources_per_tz=resources_per_tz,
                domain=[('resource_id', '!=', False), ('count_as', '=', 'absence')],
            )
            for employee, resource_id, _, _, period in items:
                result['leave'][employee] |= _naivify(leave_batch.get(resource_id, [])) & period

        return result

    def _dates_to_day_intervals(self, intervals):
        """Return one whole-day interval (00:00 to 23:59:59.999999) per day touched by ``intervals``.

        :rtype: Intervals
        """
        dates = set()
        for interval in intervals:
            start_dt = interval[0]
            if start_dt.time() == datetime.max.time():
                start_dt += relativedelta(days=1)
            start_day = start_dt.date()
            stop_dt = interval[1]
            if stop_dt.time() == datetime.min.time():
                stop_dt -= relativedelta(days=1)
            stop_day = stop_dt.date()
            if stop_day < start_day:
                continue
            for day in rrule(
                freq=DAILY,
                dtstart=datetime.combine(start_day, datetime.min.time()),
                until=datetime.combine(stop_day, datetime.max.time()),
            ):
                dates.add(day.date())
        return Intervals([
            (
                datetime.combine(date, datetime.min.time()),
                datetime.combine(date, datetime.max.time()),
                self.env['resource.calendar'],
            )
            for date in dates
        ], keep_distinct=True)

    def _build_hour_window_intervals(self, employees, day_intervals_by_employee):
        """Restrict whole-day intervals to the rule's ``timing_start``-``timing_stop`` hours.

        :param day_intervals_by_employee: ``{employee: Intervals}`` of whole days
        :return: ``{employee: Intervals}`` of naive local datetimes
        :rtype: dict
        """
        self.ensure_one()
        result = defaultdict(Intervals)
        window_start = min(self.timing_start, self.timing_stop)
        window_stop = max(self.timing_start, self.timing_stop)
        for employee in employees:
            for interval in day_intervals_by_employee[employee]:
                day = interval[0].date()
                start_dt = datetime.combine(day, float_to_time(window_start))
                stop_dt = datetime.combine(day, float_to_time(window_stop))
                if self.timing_start > self.timing_stop:
                    day_start = datetime.combine(day, datetime.min.time())
                    day_end = datetime.combine(day, datetime.max.time())
                    window = Intervals([
                        (interval_start, interval_stop, self.env['resource.calendar'])
                        for interval_start, interval_stop in invert_intervals([(start_dt, stop_dt)], day_start, day_end)
                    ])
                else:
                    window = Intervals([(start_dt, stop_dt, self.env['resource.calendar'])])
                result[employee] |= window
        return result

    def _build_rule_day_intervals(self, min_date, max_date, employees, work_intervals_by_type):
        """Return the timing window of the rule, per employee.

        The days of ``[min_date, max_date]`` enabled by the ``apply_<weekday>`` flags, plus or
        minus the employee's public holidays (``apply_on_public_holidays``), restricted to the
        rule's hours (:meth:`_build_hour_window_intervals`).

        :param work_intervals_by_type: result of :meth:`_get_work_intervals`
        :return: ``{employee: Intervals}`` of naive local datetimes
        :rtype: dict
        """
        self.ensure_one()
        weekday_flags = self._weekday_flags()
        all_days = [
            day.date()
            for day in rrule(
                freq=DAILY,
                dtstart=datetime.combine(min_date, datetime.min.time()),
                until=datetime.combine(max_date, datetime.max.time()),
            )
            if weekday_flags[day.weekday()]
        ]
        if not all_days and not self.apply_on_public_holidays:
            return {employee: Intervals() for employee in employees}
        base_intervals = Intervals([
            (
                datetime.combine(day, datetime.min.time()),
                datetime.combine(day, datetime.max.time()),
                self.env['resource.calendar'],
            )
            for day in all_days
        ])
        result = {}
        for employee in employees:
            day_intervals = base_intervals
            public_leave = work_intervals_by_type['public_leave'][employee]
            public_holiday_days = self._dates_to_day_intervals(public_leave)
            if self.apply_on_public_holidays:
                day_intervals = day_intervals | public_holiday_days
            else:
                day_intervals = day_intervals - public_holiday_days
            result[employee] = self._build_hour_window_intervals(
                [employee], {employee: day_intervals},
            )[employee]
        return result

    def _get_record_interval_local(self, record):
        """Return the span of a source record as naive datetimes in the employee's timezone.

        :param record: an ``hr.time.rule.source.mixin`` record
        :return: ``(start, stop)``
        :rtype: tuple
        """
        tz = ZoneInfo(record.employee_id.sudo()._get_tz())
        start_field = record._time_rule_span_start_field
        end_field = record._time_rule_span_end_field
        start = _from_utc(record[start_field], tz)
        stop = _from_utc(record[end_field], tz)
        return start, stop

    def _get_pp_frozenset(self):
        """Return the premium pay ids attached to the intervals this rule classifies.

        Hook for localizations (``l10n_be``); default: empty.

        :rtype: frozenset
        """
        self.ensure_one()
        return frozenset()

    def _get_source_annotation_vals(self, accumulated_pp=frozenset()):
        """Return extra values written on a source record reused as the first output.

        When the output starts with the source, the source itself is reclassified (written)
        instead of creating a new record. Override to write the fields the
        ``_get_output_*_vals`` methods set on new output records (e.g.
        ``l10n_be_premium_pay_rule_ids``).

        :param frozenset accumulated_pp: premium pay ids of the output interval(s)
        :rtype: dict
        """
        return {}

    def _resolve_output_intervals(self, intervals):
        """Return the excess intervals of a source in their final output form.

        Sorts by start, drops empty intervals and intervals without type, sets
        ``work_entry_type`` to the rule's ``work_entry_type_id`` (else the current type) and
        ``premium_pay_ids`` to the premium pay ids of the classifying rule and of the rules it
        displaced (``displaced_rules``). ``hr_holidays`` also merges consecutive slices with the
        same output.

        :param list intervals: ``_PipelineInterval`` excess intervals of one source
        :rtype: list
        """
        result = []
        for interval in sorted(intervals, key=lambda interval: interval.start):
            work_entry_type = interval.rule.work_entry_type_id or interval.work_entry_type
            if not work_entry_type or interval.end <= interval.start:
                continue
            premium_pay_ids = frozenset().union(*(
                rule._get_pp_frozenset() for rule in interval.displaced_rules | {interval.rule}
            ))
            result.append(interval._replace(work_entry_type=work_entry_type, premium_pay_ids=premium_pay_ids))
        return result

    def _apply_output(self, excess, deficit, active_intervals=None):
        """Write the result of :meth:`_evaluate_rules` on the source records.

        Used by leaves (called by ``_apply_leave_output``). Writes use the source's ``_time_rule_write_ctx``, so they do not
        trigger the rules again.

        - Excess: if the first output interval starts with the source, the source itself is
          reclassified (type, ``time_rule_id``, end); otherwise the source is cut at the first
          output start. Each other output interval becomes a new record
          (``_get_time_rule_output_vals``) and the uncovered parts of the source a remainder
          record keeping the source type (``_get_time_rule_remainder_vals``). Rules without
          output type only annotate the source (:meth:`_get_source_annotation_vals`).
        - Deficit: per period, only the lowest sequence rule is kept; the missing hours are
          placed as new output records in the free slots after the deficit start (not
          covered by other records of the model), minus what earlier runs already created.

        :param dict excess: ``{employee: {source: [_PipelineInterval]}}``
        :param dict deficit: ``{employee: {source: [(start, stop, rule)]}}``
        :param dict active_intervals: ``{employee: {source: Intervals}}`` pipeline segments of the
            sources, used to compute the remainders
        :return: ``(new_records, all_source_ids, excess_alloc, deficit_alloc)``: created records,
            ids of the processed sources, and allocation rows
            ``[employee, rule, hours, source, log_source]`` (``log_source`` = record the credit is
            logged on, used by ``hr_holidays`` for compensatory allocations). Returns
            ``(None, frozenset(), [], [])`` when there is no source.
        :rtype: tuple
        """
        create_vals = []
        all_source_ids = set()
        dummy = self.env['resource.calendar']
        excess_alloc = []   # [employee, rule, hours, source, log_source]
        deficit_alloc = []  # [employee, rule, hours, source, log_source]
        # pending: (alloc_index, create_vals_index) pairs, log_source backfilled after create()
        pending_log_sources = []          # excess output records
        pending_deficit_log_sources = []  # deficit output records

        for employee, by_source in deficit.items():
            tz = ZoneInfo(employee._get_tz())
            for source, intervals in by_source.items():
                all_source_ids.add(source.id)
                # group by period, pick the lowest-sequence rule per period
                by_period = defaultdict(list)
                for deficit_start, deficit_stop, rule in intervals:
                    if deficit_stop <= deficit_start:
                        continue
                    if rule.quantity_period == 'week':
                        week_start = int(rule.week_start or '0')
                        days_to_end = ((week_start - 1) % 7 - deficit_start.weekday()) % 7
                        period_key = deficit_start.date() + timedelta(days=days_to_end)
                    else:
                        period_key = deficit_start.date()
                    by_period[period_key].append((deficit_start, deficit_stop, rule))
                for period_key, period_deficits in by_period.items():
                    winning_rule = min(period_deficits, key=lambda period_deficit: period_deficit[2].sequence)[2]
                    period_end_date = period_key + timedelta(1)
                    period_end = _to_utc(datetime.combine(period_end_date, time.min), tz)
                    for deficit_start, deficit_stop, rule in period_deficits:
                        if rule != winning_rule:
                            continue
                        deficit_hours = (deficit_stop - deficit_start).total_seconds() / 3600
                        if not rule.work_entry_type_id:
                            deficit_alloc.append([employee, rule, deficit_hours, source, source])
                            continue
                        premium_pay_ids = rule._get_pp_frozenset()
                        deficit_start_utc = _to_utc(deficit_start, tz)
                        occupied = source._get_time_rule_deficit_occupied(employee.id, deficit_start_utc, period_end)
                        already_covered = source._get_time_rule_deficit_already_covered(rule, deficit_start_utc, period_end)
                        remaining = max(0.0, deficit_hours - already_covered)
                        for slot_start, slot_stop, _ in Intervals([(deficit_start_utc, period_end, dummy)]) - occupied:
                            if remaining <= 1e-6:
                                break
                            slot_hours = (slot_stop - slot_start).total_seconds() / 3600
                            if slot_hours > remaining:
                                slot_stop = slot_start + timedelta(hours=remaining)
                                slot_hours = remaining
                            # log against the output record (resolved after create())
                            # so deleting the output precisely reverses its own allocation effect
                            pending_deficit_log_sources.append((len(deficit_alloc), len(create_vals)))
                            create_vals.append(source._get_time_rule_output_vals(rule, slot_start, slot_stop, premium_pay_ids))
                            deficit_alloc.append([employee, rule, slot_hours, source, None])
                            remaining -= slot_hours

        for employee, by_source in excess.items():
            tz = ZoneInfo(employee._get_tz())
            for source, intervals in by_source.items():
                all_source_ids.add(source.id)

                # credit displaced rules that had their classification overwritten.
                # they produced no output record but still earn allocation for the hours they claimed.
                for interval in intervals:
                    if interval.end > interval.start:
                        hours = (interval.end - interval.start).total_seconds() / 3600
                        for displaced_rule in interval.displaced_rules:
                            excess_alloc.append([employee, displaced_rule, hours, source, source])

                output_intervals = self._resolve_output_intervals(intervals)
                if not output_intervals:
                    continue

                # premium-pay-only rules (no rule work entry type): all intervals retain the source
                # work entry type. just accumulate the premium pays across all intervals and write
                # to source, no splitting.
                # still record excess hours so callers with allocation_type_id can allocate them.
                if all(not interval.rule.work_entry_type_id for interval in output_intervals):
                    all_premium_pay_ids = frozenset().union(*(interval.premium_pay_ids for interval in output_intervals))
                    # collect extra_vals from every distinct classifying rule so that
                    # future overrides of _get_source_annotation_vals that inspect
                    # self are all called, not just the first interval's rule.
                    extra_vals = {}
                    for rule in dict.fromkeys(interval.rule for interval in output_intervals):
                        extra_vals |= rule._get_source_annotation_vals(accumulated_pp=all_premium_pay_ids)
                    if extra_vals:
                        source.sudo().with_context(**source._time_rule_write_ctx).write(extra_vals)
                    for interval in output_intervals:
                        excess_alloc.append([employee, interval.rule, (interval.end - interval.start).total_seconds() / 3600, source, source])
                    continue

                start_field = source._time_rule_span_start_field
                source_start_local = _from_utc(source[start_field], tz)
                source_stop_local = _from_utc(source[source._time_rule_span_end_field], tz)
                source_work_entry_type_id = source.work_entry_type_id.id
                # capture before any write so proration uses the original span/break
                source_break_hours = source._get_time_rule_break_hours()
                source_span_seconds = (source[source._time_rule_span_end_field] - source[start_field]).total_seconds()

                output_union = Intervals([(start, stop, dummy) for start, stop, *_ in output_intervals], keep_distinct=True)
                source_intervals = (
                    active_intervals[employee][source]
                    if active_intervals and source in active_intervals.get(employee, {})
                    else Intervals([(source_start_local, source_stop_local, dummy)])
                )
                # filter out sub-second gaps that are artifacts of the pipeline splitting
                # intervals at datetime.max.time()
                remainder_segments = [
                    segment for segment in source_intervals - output_union
                    if (_to_utc(segment[1], tz) - _to_utc(segment[0], tz)).total_seconds() >= 1
                ]

                min_output_start_utc = min(_to_utc(interval.start, tz) for interval in output_intervals)
                source_start_utc = source[start_field]
                # we apply break proration across intervals matching the source time type and premium pays
                source_work_entry_type = source.work_entry_type_id
                source_premium_pay_ids = frozenset()
                if min_output_start_utc <= source_start_utc:
                    first = output_intervals[0]
                    first_end_utc = _to_utc(first.end, tz)
                    extra_vals = first.rule._get_source_annotation_vals(accumulated_pp=first.premium_pay_ids)
                    # source record is repurposed as the first output; all remainder segments need new records
                    # remainder: time between/after outputs that reverts to the original work type
                    remainder_seconds = sum(
                        _utc_seconds(segment_start, segment_stop, tz)
                        for segment_start, segment_stop, _ in remainder_segments
                    )
                    # eligible pool: remainder + output slices that keep the original type/premium pays
                    break_pool_seconds = remainder_seconds + sum(
                        _utc_seconds(interval.start, interval.end, tz)
                        for interval in ([first._replace(start=source_start_local)] + list(output_intervals[1:]))
                        if interval.work_entry_type == source_work_entry_type and interval.premium_pay_ids == source_premium_pay_ids
                    )
                    # zero out if the pool is too small to hold the break
                    if break_pool_seconds < source_break_hours * 3600:
                        break_pool_seconds = 0
                    break_span_seconds = break_pool_seconds or source_span_seconds
                    first_break_vals = {}
                    if source_break_hours:
                        # the source becomes the first output: it must always get its own
                        # share (possibly 0), never keep the original full break, else
                        # the break is counted twice (source + remainder records)
                        first_gets_break = not break_pool_seconds or (
                            first.work_entry_type == source_work_entry_type and first.premium_pay_ids == source_premium_pay_ids
                        )
                        first_break_vals['break_duration'] = (
                            (first_end_utc - source_start_utc).total_seconds() / break_span_seconds * source_break_hours
                            if first_gets_break and break_span_seconds else 0.0
                        )
                    if not (
                        source.work_entry_type_id == first.work_entry_type
                        and source.time_rule_id == first.rule
                        and source[source._time_rule_span_end_field] == first_end_utc
                    ):
                        source.sudo().with_context(**source._time_rule_write_ctx).write({
                            'work_entry_type_id': first.work_entry_type.id,
                            'time_rule_id': first.rule.id,
                            **source._get_time_rule_end_write_vals(first_end_utc, first.end),
                            **extra_vals,
                            **first_break_vals,
                        })
                    elif extra_vals or first_break_vals:
                        # main fields already match but premium pays or break may still need updating
                        source.sudo().with_context(**source._time_rule_write_ctx).write({
                            **extra_vals,
                            **first_break_vals,
                        })
                    # in-place: source record IS the output (its work entry type/time_rule_id were changed);
                    excess_alloc.append([employee, first.rule, (first.end - first.start).total_seconds() / 3600, source, source])
                    subsequent = output_intervals[1:]
                else:
                    min_output_start_local = min(interval.start for interval in output_intervals)
                    # source record is cut at the first output: it keeps all the remainder
                    # segments before it (several when absences are clipped to the schedule)
                    # eligible pool: all remainder segments + output slices
                    # that keep the original type/premium pays
                    break_pool_seconds = sum(
                        _utc_seconds(segment_start, segment_stop, tz)
                        for segment_start, segment_stop, _ in remainder_segments
                    ) + sum(
                        _utc_seconds(interval.start, interval.end, tz)
                        for interval in output_intervals
                        if interval.work_entry_type == source_work_entry_type and interval.premium_pay_ids == source_premium_pay_ids
                    )
                    # zero out if the pool is too small to hold the break
                    if break_pool_seconds < source_break_hours * 3600:
                        break_pool_seconds = 0
                    break_span_seconds = break_pool_seconds or source_span_seconds
                    write_vals = source._get_time_rule_end_write_vals(min_output_start_utc, min_output_start_local)
                    if source_break_hours and break_span_seconds:
                        write_vals['break_duration'] = (
                            (min_output_start_utc - source_start_utc).total_seconds() / break_span_seconds * source_break_hours
                        )
                    source.sudo().with_context(**source._time_rule_write_ctx).write(write_vals)
                    subsequent = output_intervals

                for segment_start, segment_stop, _ in remainder_segments:
                    if _to_utc(segment_stop, tz) <= min_output_start_utc:
                        continue
                    # snap a start that lands on the end-of-day boundary to midnight
                    if segment_start.time() == time.max:
                        segment_start = datetime.combine(segment_start.date() + timedelta(1), time.min)
                    segment_start_utc = _to_utc(segment_start, tz)
                    segment_end_utc = _to_utc(segment_stop, tz)
                    vals = source._get_time_rule_remainder_vals(segment_start_utc, segment_end_utc)
                    vals['work_entry_type_id'] = source_work_entry_type_id
                    if source_break_hours and break_span_seconds:
                        vals['break_duration'] = (
                            (segment_end_utc - segment_start_utc).total_seconds() / break_span_seconds * source_break_hours
                        )
                    create_vals.append(vals)

                for interval in subsequent:
                    interval_start_utc = _to_utc(interval.start, tz)
                    interval_end_utc = _to_utc(interval.end, tz)
                    # new output record being created; log_source resolved to it after create()
                    pending_log_sources.append((len(excess_alloc), len(create_vals)))
                    interval_gets_break = not break_pool_seconds or (
                        interval.work_entry_type == source_work_entry_type and interval.premium_pay_ids == source_premium_pay_ids
                    )
                    vals = source._get_time_rule_output_vals(interval.rule, interval_start_utc, interval_end_utc, interval.premium_pay_ids)
                    if interval_gets_break and source_break_hours and break_span_seconds:
                        vals['break_duration'] = (
                            (interval_end_utc - interval_start_utc).total_seconds() / break_span_seconds * source_break_hours
                        )
                    create_vals.append(vals)
                    excess_alloc.append([employee, interval.rule, (interval.end - interval.start).total_seconds() / 3600, source, None])

        any_source = next(
            (source for by_source in excess.values() for source in by_source),
            next((source for by_source in deficit.values() for source in by_source), None),
        )
        if any_source is None:
            return None, frozenset(), [], []
        new_records = self.env[any_source._name].sudo().with_context(**any_source._time_rule_write_ctx).create(create_vals)
        # resolve pending log_sources: output records now have IDs; backfill into excess/deficit alloc
        for alloc_idx, create_idx in pending_log_sources:
            excess_alloc[alloc_idx][4] = new_records[create_idx]
        for alloc_idx, create_idx in pending_deficit_log_sources:
            deficit_alloc[alloc_idx][4] = new_records[create_idx]
        return new_records, all_source_ids, excess_alloc, deficit_alloc

    def _evaluate_period(self, start, stop, record_intervals, schedule):
        """Compare the time worked in one period (day or week) with the rule's threshold.

        Expected hours: the schedule in the period if ``calendar_source`` is set, else
        ``expected_hours``. Worked hours: union of the source intervals minus their breaks
        (prorated to the part of the source in the period).

        - ``exceed``: when the excess is above ``employer_tolerance``, the expected hours are
          consumed in chronological order and what remains is the excess, taken from the end of
          the source intervals.
        - ``less_than``: when the deficit is above ``employee_tolerance``, the gaps of the schedule
          (or of the period) not covered by worked time form the deficit, all attached to the
          source ending last.

        :param datetime start: period start, naive local
        :param datetime stop: period end, naive local
        :param list record_intervals: ``(start, stop, source)`` tuples of the period
        :param Intervals schedule: schedule restricted to the rule window and the period
        :return: ``(excess_by_source, deficit_by_source)``, each ``{source: [(start, stop,
            rule)]}``; at most one of them is non-empty
        :rtype: tuple
        """
        self.ensure_one()
        period_window = Intervals([(start, stop, self.env['resource.calendar'])])
        intervals_by_source = defaultdict(Intervals)

        for record_start, record_stop, source in record_intervals:
            intervals_by_source[source] |= (
                Intervals([(record_start, record_stop, self.env['resource.calendar'])]) & period_window
            )

        if self.calendar_source:
            expected_duration = sum_intervals(schedule & period_window)
        else:
            expected_duration = self.expected_hours

        total_worked = Intervals()
        for source_intervals in intervals_by_source.values():
            total_worked |= source_intervals

        # prorate each source's break across the fraction of its span in this window.
        # e.g. a 2h break in an 8h attendance contributes 1h to a 4h timing window.
        # _apply_output then distributes the break over the split records.
        total_break = 0.0
        span_seconds_by_source = {}
        for source, source_intervals in intervals_by_source.items():
            break_hours = source._get_time_rule_break_hours()
            if not break_hours:
                continue
            source_start_utc = source[source._time_rule_span_start_field]
            source_end_utc = source[source._time_rule_span_end_field]
            span_seconds = (source_end_utc - source_start_utc).total_seconds()
            span_seconds_by_source[source] = span_seconds
            if span_seconds <= 0:
                continue
            for interval_start, interval_stop, _ in source_intervals:
                total_break += (interval_stop - interval_start).total_seconds() / span_seconds * break_hours

        effective_worked = sum_intervals(total_worked) - total_break
        excess_amount = effective_worked - expected_duration

        if self.threshold_operator == 'less_than':
            deficit_amount = -excess_amount
            tolerance = self.employee_tolerance
            if float_compare(deficit_amount, tolerance, 5) != 1:
                return {}, {}
            # a source without duration has no interval left, e.g. the technical attendance of an absence
            last_source = max(
                intervals_by_source.keys(),
                key=lambda source: max((interval_stop for _, interval_stop, _ in intervals_by_source[source]), default=datetime.min),
            )
            dummy = self.env['resource.calendar']
            schedule_calendar = next((attendance.calendar_id for _start, _stop, attendance in schedule), dummy)
            # the average days of a flexible schedule have no calendar and no hours either: as a duration
            if self.calendar_source and (not schedule_calendar or schedule_calendar._is_duration_based()) and total_worked:
                # place deficit after checkout, or before checkin if the day is too short
                last_end = max(worked_stop for _start, worked_stop, _ in total_worked)
                first_start = min(worked_start for worked_start, _stop, _ in total_worked)
                after_slot = Intervals([(last_end, stop, dummy)]) - total_worked
                if sum_intervals(after_slot) >= deficit_amount:
                    gap = _trim_hours_from_end(list(after_slot), sum_intervals(after_slot) - deficit_amount)
                else:
                    before_slot = Intervals([(start, first_start, dummy)]) - total_worked
                    gap = list(before_slot)
                    trim = sum_intervals(before_slot) - deficit_amount
                    if trim > 0:
                        gap = _trim_hours_from_start(gap, trim)
            elif self.calendar_source:
                gap = list((schedule & period_window) - total_worked)
                extra_outside = sum_intervals(total_worked) - sum_intervals(total_worked & schedule & period_window)
                if extra_outside > 0:
                    gap = _trim_hours_from_start(gap, extra_outside)
                # append a synthetic trailing interval for breaks.
                if total_break > 0:
                    absence_hours = sum((gap_stop - gap_start).total_seconds() / 3600 for gap_start, gap_stop, _ in gap)
                    break_deficit = deficit_amount - absence_hours
                    if break_deficit > 1e-6:
                        gap.append((stop - timedelta(hours=break_deficit), stop, dummy))
            else:
                available = schedule if schedule else period_window
                gap_intervals = available - total_worked
                gap = list(gap_intervals)
                trim = sum_intervals(gap_intervals) - deficit_amount
                if trim > 0:
                    gap = _trim_hours_from_start(gap, trim)
            return {}, {last_source: [(gap_start, gap_stop, self) for gap_start, gap_stop, _ in gap]}

        tolerance = self.employer_tolerance
        if float_compare(excess_amount, tolerance, 5) != 1:
            return {}, {}

        excess_by_source = defaultdict(list)
        remaining_expected = expected_duration
        remaining_excess = excess_amount
        sorted_sources = sorted(
            intervals_by_source.keys(),
            key=lambda source: min((interval_start for interval_start, _, _ in intervals_by_source[source]), default=datetime.max),
        )
        for source in sorted_sources:
            break_hours = source._get_time_rule_break_hours()
            span_seconds = span_seconds_by_source.get(source, 0)
            for interval_start, interval_stop, _ in intervals_by_source[source]:
                interval_seconds = (interval_stop - interval_start).total_seconds()
                # exclude prorated break from the threshold calculation
                prorated_break = interval_seconds / span_seconds * break_hours if span_seconds > 0 else 0.0
                effective_hours = interval_seconds / 3600 - prorated_break

                if effective_hours <= remaining_expected:
                    # interval fits entirely in expected time; consume and move on
                    remaining_expected -= effective_hours
                    continue

                # interval crosses into excess territory
                excess_duration = effective_hours - remaining_expected
                if remaining_expected:
                    # excess begins partway through interval
                    excess_start = interval_stop - timedelta(hours=excess_duration)
                else:
                    # entire interval is excess from the start
                    excess_start = interval_start
                remaining_expected = 0

                excess_by_source[source].append((excess_start, interval_stop, self))
                remaining_excess -= excess_duration
                if remaining_excess <= 0:
                    return excess_by_source, {}
        return excess_by_source, {}

    def _evaluate_rules(self, records, start_dt, end_dt):
        """Run the rules of ``self`` in sequence on source records; nothing is written.

        The sources are turned into a pipeline of ``_PipelineInterval`` (naive local datetimes, see
        ``_get_pipeline_intervals_local``, typed by ``_get_time_rule_work_entry_type``). Each
        applicable rule, in ``sequence, id`` order, takes the intervals whose current type is in
        its ``condition_work_entry_type_ids`` (a Work type, code ``002.00``, standing for the Work
        of every country) and inside its timing window, evaluates each period (:meth:`_evaluate_period`) and
        reclassifies the excess in the pipeline, so later rules see the output of earlier ones
        (e.g. a ``> 9h`` rule then a ``> 8h`` rule on the remaining attendance type). Rules
        without output type and without threshold just tag the matching intervals. Pass the
        result to :meth:`_apply_output`.

        :param records: source records (``hr.attendance`` or ``hr.leave``)
        :param datetime start_dt: evaluated period start (only the date is used, as a day of the
            employees' timezone)
        :param datetime end_dt: evaluated period end (only the date is used)
        :return: ``(excess, deficit, active_intervals)``: ``excess`` is ``{employee: {source:
            [_PipelineInterval]}}`` with the intervals classified by a rule (``premium_pay_ids``
            not filled yet), ``deficit`` is ``{employee: {source: [(start, stop, rule)]}}``,
            ``active_intervals`` is ``{employee: {source: Intervals}}`` of the pipeline segments
            of each source
        :rtype: tuple
        """
        excess = defaultdict(lambda: defaultdict(list))
        deficit = defaultdict(lambda: defaultdict(list))
        active_intervals = defaultdict(lambda: defaultdict(Intervals))  # for multi day leaves

        if not records:
            return excess, deficit, active_intervals

        employees = records.employee_id
        applicable_rules = self.filtered(lambda rule: bool(rule._get_applicable_employees(employees)))
        if not applicable_rules:
            return excess, deficit, active_intervals
        work_intervals_by_calendar = applicable_rules._build_work_intervals_by_calendar(employees, start_dt, end_dt)
        start_field = records._time_rule_span_start_field

        # base schedule for schedule-aware interval splitting (e.g. multi-day absence leaves).
        # mirrors _get_durations: by default compute_leaves=True subtracts public holidays,
        # but leave types with include_public_holidays_in_duration=True keep them.
        base_work = work_intervals_by_calendar.get(False) or next(iter(work_intervals_by_calendar.values()), {})
        base_raw_schedule = base_work.get('schedule', defaultdict(Intervals))
        base_public_leave = base_work.get('public_leave', defaultdict(Intervals))
        base_schedule_without_public_holidays = defaultdict(Intervals)
        for employee in employees:
            base_schedule_without_public_holidays[employee] = base_raw_schedule[employee] - base_public_leave[employee]

        # pipeline: _PipelineInterval(start, stop, work_entry_type, source, rule, displaced_rules)
        # rule=None means the interval is still in its original state.
        # displaced_rules is a frozenset of rules that previously classified this interval and were
        # later displaced by a higher-priority rule. Premium pays and allocation credit for an
        # interval are derived from the union of all displaced_rules plus the current rule at
        # extraction time.
        pipeline_by_employee = defaultdict(list)
        dummy = self.env['resource.calendar']
        for record in records.sorted(start_field):
            # include_public_holidays_in_duration=True: PH hours are part of leave duration → use raw schedule
            # default (False): PH not counted in duration → subtract them (compute_leaves=True equivalent)
            work_entry_type = record._get_time_rule_work_entry_type()
            include_public_holidays = (
                work_entry_type._fields.get('include_public_holidays_in_duration')
                and work_entry_type.include_public_holidays_in_duration
            )
            employee_schedule = (
                base_raw_schedule[record.employee_id]
                if include_public_holidays
                else base_schedule_without_public_holidays[record.employee_id]
            )
            segments = record._get_pipeline_intervals_local(employee_schedule)
            for segment_start, segment_stop in segments:
                active_intervals[record.employee_id][record] |= Intervals([(segment_start, segment_stop, dummy)])
                pipeline_by_employee[record.employee_id].append(
                    _PipelineInterval(segment_start, segment_stop, work_entry_type, record, None, frozenset())
                )

        # Work is Work whatever its country: a rule on the Work of a country takes them all
        work_types_of_all_countries = self.env['hr.work.entry.type'].search([('code', '=', '002.00')])
        for rule in applicable_rules:
            work_intervals = work_intervals_by_calendar[rule._get_schedule_calendar().id or False]
            rule_window_by_employee = rule._build_rule_day_intervals(start_dt, end_dt, employees, work_intervals)
            condition_work_entry_types = rule.condition_work_entry_type_ids
            if condition_work_entry_types & work_types_of_all_countries:
                condition_work_entry_types |= work_types_of_all_countries
            # true when threshold evaluation requires schedule data (calendar_source set or
            # explicit expected_hours > 0); false means any matching interval is implicitly
            # "excess" and we can skip _evaluate_period entirely for premium-pay/alloc-only rules.
            uses_schedule = bool(rule.calendar_source or rule.expected_hours)

            for employee in rule._get_applicable_employees(employees):
                employee_pipeline = pipeline_by_employee[employee]
                rule_window = rule_window_by_employee[employee]

                # filter by condition time type (single pass)
                matching, non_matching = [], []
                for interval in employee_pipeline:
                    (matching if interval.work_entry_type in condition_work_entry_types else non_matching).append(interval)
                if not matching:
                    continue

                # clip matching intervals to the rule's timing window
                inside, outside = _split_by_window(matching, rule_window)
                if not inside:
                    continue

                if not rule.work_entry_type_id and not uses_schedule:
                    # premium-pay/alloc-only rule with no schedule threshold: tag all matching
                    # intervals directly as excess without loading schedule data.
                    # stack any displaced rule into displaced_rules so its premium pays and
                    # allocation are credited.
                    pipeline_by_employee[employee] = non_matching + outside + [
                        interval._replace(
                            rule=rule,
                            displaced_rules=(
                                interval.displaced_rules if interval.rule is None
                                else interval.displaced_rules | {interval.rule}
                            ),
                        )
                        for interval in inside
                    ]
                    continue

                schedule = (
                    work_intervals['schedule'][employee]
                    - work_intervals['leave'][employee]
                    - work_intervals['public_leave'][employee]
                )
                fully_flexible = work_intervals['fully_flexible'][employee]
                period = rule.quantity_period or 'day'

                by_period = defaultdict(list)
                for interval in inside:
                    day = interval.start.date()
                    if period == 'week':
                        week_start_int = int(rule.week_start or '0')
                        end_weekday = (week_start_int - 1) % 7
                        days_to_end = (end_weekday - day.weekday()) % 7
                        period_key = day + relativedelta(days=days_to_end)
                    else:
                        period_key = day
                    by_period[period_key].append((interval.start, interval.end, interval.source))

                all_excess = defaultdict(list)
                for period_date, period_items in sorted(by_period.items()):
                    period_stop = datetime.combine(period_date, datetime.max.time())
                    period_start = (
                        datetime.combine(period_date, datetime.min.time()) - relativedelta(days=6)
                        if period == 'week' else
                        datetime.combine(period_date, datetime.min.time())
                    )
                    period_window = Intervals([(period_start, period_stop, self.env['resource.calendar'])])
                    if rule.calendar_source == 'employee' and not (period_window - fully_flexible):
                        continue
                    schedule_in_window = schedule & rule_window & period_window
                    period_excess, period_deficit = rule._evaluate_period(period_start, period_stop, period_items, schedule_in_window)
                    for source, items in period_deficit.items():
                        deficit[employee][source].extend(items)
                    for source, items in period_excess.items():
                        all_excess[source].extend(items)

                if not all_excess:
                    continue

                # split inside intervals at excess boundaries, reclassifying the excess portions
                new_inside = []
                for interval in inside:
                    if interval.source not in all_excess:
                        new_inside.append(interval)
                        continue
                    cursor = interval.start
                    for excess_start, excess_stop, excess_rule in all_excess[interval.source]:
                        if excess_start >= interval.end:
                            break
                        clip_start = max(cursor, excess_start)
                        clip_end = min(interval.end, excess_stop)
                        if cursor < clip_start:
                            new_inside.append(interval._replace(start=cursor, end=clip_start))
                        if clip_start < clip_end:
                            # preserve source work entry type when the rule has no output type (allocate-only rules)
                            new_work_entry_type = excess_rule.work_entry_type_id or interval.work_entry_type
                            # stack the displaced rule into displaced_rules: it contributes premium pays and alloc credit
                            new_displaced_rules = (
                                interval.displaced_rules if interval.rule is None
                                else interval.displaced_rules | {interval.rule}
                            )
                            new_inside.append(interval._replace(
                                start=clip_start,
                                end=clip_end,
                                work_entry_type=new_work_entry_type,
                                rule=excess_rule,
                                displaced_rules=new_displaced_rules,
                            ))
                        cursor = max(cursor, clip_end)
                    if cursor < interval.end:
                        new_inside.append(interval._replace(start=cursor))
                pipeline_by_employee[employee] = non_matching + outside + new_inside

        # extract final excess: pipeline intervals where a rule has classified them.
        for employee, employee_pipeline in pipeline_by_employee.items():
            for interval in employee_pipeline:
                if interval.rule is not None and interval.end > interval.start:
                    excess[employee][interval.source].append(interval)

        return excess, deficit, active_intervals
