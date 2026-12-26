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
class _Iv(NamedTuple):
    start: object           # interval start(local naive datetime)
    end: object             # interval end (local naive datetime)
    wet: object             # current work entry type; updated as rules reclassify
    source: object = None   # originating time record. (hr.leave or hr.attendance)
    rule: object = None     # rule that last classified this interval; none = unclassified
    acc: frozenset = frozenset()  # accumulator of rules: overlapping rules displaced by rule.
    pp: frozenset = frozenset()   # premium pay category ids on this interval


def resolve_intervals_by_sequence(intervals):
    """For each non-overlapping sub-interval, pick the payload with the lowest sequence.

    intervals: iterable of (start, stop, payload) where payload has a .sequence attribute.
    Zero-duration slices are silently dropped.
    Returns a list of (start, stop, payload) with no overlaps.
    """
    valid = [(s, e, p) for s, e, p in intervals if e > s]
    if not valid:
        return []
    times = sorted({t for s, e, _ in valid for t in (s, e)})
    result = []
    for t0, t1 in pairwise(times):
        best = min(
            (p for s, e, p in valid if s <= t0 and t1 <= e),
            key=lambda r: r.sequence,
            default=None,
        )
        if best:
            result.append((t0, t1, best))
    return result


def _naivify(intervals):
    """Strip tzinfo from an interval iterable, returning a new Intervals object."""
    return Intervals([(s.replace(tzinfo=None), e.replace(tzinfo=None), r) for s, e, r in intervals])


def _trim_hours_from_start(intervals, hours):
    """Remove `hours` worth of time from the beginning of an interval list."""
    remaining = hours
    result = []
    for s, e, r in intervals:
        if remaining <= 0:
            result.append((s, e, r))
            continue
        slot = (e - s).total_seconds() / 3600
        if slot <= remaining:
            remaining -= slot
        else:
            result.append((s + timedelta(hours=remaining), e, r))
            remaining = 0
    return result


def _trim_hours_from_end(intervals, hours):
    """Remove `hours` worth of time from the end of an interval list."""
    remaining = hours
    result = []
    for s, e, r in reversed(intervals):
        if remaining <= 0:
            result.append((s, e, r))
            continue
        slot = (e - s).total_seconds() / 3600
        if slot <= remaining:
            remaining -= slot
        else:
            result.append((s, e - timedelta(hours=remaining), r))
            remaining = 0
    result.reverse()
    return result


def _to_utc(dt, tz):
    """Convert a naive local datetime to a naive UTC datetime."""
    return dt.replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)


def _utc_seconds(start, end, tz):
    """Duration in seconds between two naive local datetimes, measured in UTC (DST-safe)."""
    return (_to_utc(end, tz) - _to_utc(start, tz)).total_seconds()


def _from_utc(dt, tz):
    """Convert a naive UTC datetime to a naive local datetime."""
    return dt.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)


def _split_by_window(intervals, window):
    """Partition _Iv pipeline intervals by a rule window.

    Returns (inside, outside): portions that fall within / outside window.
    The window is an Intervals object (sorted, non-overlapping segments).
    """
    inside = []
    outside = []
    win_segs = [(ws, we) for ws, we, _ in window]
    for iv in intervals:
        prev = iv.start
        for ws, we in win_segs:
            cs = max(iv.start, ws)
            ce = min(iv.end, we)
            if cs < ce:
                if prev < cs:
                    outside.append(iv._replace(start=prev, end=cs))
                inside.append(iv._replace(start=cs, end=ce))
                prev = ce
        if prev < iv.end:
            outside.append(iv._replace(start=prev, end=iv.end))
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
        required=True,
        domain="[('id', 'in', country_work_entry_type_ids)]",
        help="If set, only the selected types will be considered by this rule.",
    )

    work_entry_type_id = fields.Many2one(
        'hr.work.entry.type',
        string="Set Excess to",
        domain="[('id', 'in', country_work_entry_type_ids)]",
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
            except Exception as e:  # noqa: BLE001
                raise ValidationError(self.env._(
                    "Rule '%(name)s': invalid employee domain %(domain)s — %(error)s",
                    name=rule.name,
                    domain=rule.employee_domain,
                    error=e,
                )) from e

    @api.depends('threshold_operator', 'working_hours_mode', 'expected_hours', 'timing_start', 'timing_stop')
    def _compute_condition_label(self):
        def _fmt_hour(h):
            hh, mm = divmod(round(h * 60), 60)
            return f"{hh:02d}:{mm:02d}"

        for rule in self:
            op = '>' if rule.threshold_operator == 'exceed' else '<'
            mode = rule.working_hours_mode
            if mode in ('schedule_day', 'schedule_week'):
                period = self.env._('day') if mode == 'schedule_day' else self.env._('week')
                label = self.env._('%(op)s schedule/%(period)s', op=op, period=period)
            else:
                period = self.env._('day') if mode == 'day' else self.env._('week')
                label = self.env._('%(op)s %(hours)gh/%(period)s', op=op, hours=rule.expected_hours, period=period)
            if rule.timing_start != 0 or rule.timing_stop != 24:
                label += ' ' + self.env._('%(from)s-%(to)s', **{'from': _fmt_hour(rule.timing_start), 'to': _fmt_hour(rule.timing_stop)})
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
        all_country_ids = list({c.id for c in rule_country.values() if c})

        # which of those countries actually have localized WETs
        countries_with_wets = {
            country.id
            for country, in self.env['hr.work.entry.type']._read_group(
                [('country_id', 'in', all_country_ids)],
                groupby=['country_id'],
            )
        }
        generic_wets = self.env['hr.work.entry.type'].search([('country_id', '=', False)])
        wets_by_country = self.env['hr.work.entry.type'].search(
            [('country_id', 'in', list(countries_with_wets))]
        ).grouped(lambda w: w.country_id.id)

        for rule in self:
            country = rule_country[rule]
            if country and country.id in countries_with_wets:
                rule.country_work_entry_type_ids = wets_by_country[country.id]
            else:
                rule.country_work_entry_type_ids = generic_wets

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
            employees = employees.filtered(lambda e: e.company_id == self.company_id)
        elif self.country_id:
            employees = employees.filtered(lambda e: e.company_id.country_id == self.country_id)
        if not employees:
            return employees
        if not self.employee_domain or self.employee_domain == '[]':
            return employees
        try:
            domain = literal_eval(self.employee_domain)
            return employees.sudo().filtered_domain(domain)
        except Exception as e:  # noqa: BLE001
            raise ValidationError(self.env._(
                "Rule '%(name)s': invalid employee domain %(domain)s — %(error)s",
                name=self.name,
                domain=self.employee_domain,
                error=e,
            )) from e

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
        if self.filtered(lambda r: r.calendar_source != 'reference'):
            by_calendar[False] = self._get_work_intervals(employees, start_dt, end_dt)
        for rule in self.filtered(lambda r: r.calendar_source == 'reference'):
            cal = rule._get_schedule_calendar()
            if cal.id not in by_calendar:
                by_calendar[cal.id] = rule._get_work_intervals(employees, start_dt, end_dt, schedule_calendar=cal)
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
        sched_cache = {}
        leave_requests = defaultdict(list)

        for emp, periods in version_periods_by_employee.items():
            tz = ZoneInfo(emp.tz or 'UTC')
            rid = emp.resource_id.id

            for p_start, p_stop, version in periods:
                p_dt_start = datetime.combine(p_start, time.min, tzinfo=tz)
                # the end of the period excluded, at the start of the day after its last day
                p_dt_end = datetime.combine(p_stop + timedelta(days=1), time.min, tzinfo=tz)
                period = Intervals([(p_dt_start.replace(tzinfo=None), p_dt_end.replace(tzinfo=None), version)])

                if version._is_fully_flexible():
                    # mark the employee as fully flexible for this period
                    result['fully_flexible'][emp] |= period
                    if not schedule_calendar:
                        # no reference calendar provided: the employee's own (absent)
                        # schedule would be the baseline -> nothing to compare against.
                        continue

                sched_cal = schedule_calendar or version.resource_calendar_id
                leave_cal = version.resource_calendar_id

                company = version.company_id
                key = (sched_cal.id, company.id, tz, p_dt_start, p_dt_end)
                if key not in sched_cache:
                    tz_empty = {tz: empty_resource}
                    att_batch = sched_cal._attendance_intervals_batch(p_dt_start, p_dt_end, resources_per_tz=tz_empty)
                    ph_batch = sched_cal._leave_intervals_batch(
                        p_dt_start, p_dt_end, resources_per_tz=tz_empty,
                        domain=[('resource_id', '=', False), ('company_id', 'in', (company.id, False))],
                    )
                    sched_cache[key] = (
                        _naivify(att_batch.get(False, [])),
                        _naivify(ph_batch.get(False, [])),
                    )
                att_intervals, ph_intervals = sched_cache[key]
                result['schedule'][emp] |= att_intervals & period
                result['public_leave'][emp] |= ph_intervals & period

                if leave_cal:
                    leave_requests[leave_cal.id, p_dt_start, p_dt_end].append(
                        (emp, rid, tz, leave_cal, period)
                    )

        for (_, p_dt_start, p_dt_end), items in leave_requests.items():
            leave_cal = items[0][3]
            resources_per_tz = {}
            for emp, _rid, tz, _, _ in items:
                if tz not in resources_per_tz:
                    resources_per_tz[tz] = emp.resource_id
                else:
                    resources_per_tz[tz] = resources_per_tz[tz] | emp.resource_id
            leave_batch = leave_cal._leave_intervals_batch(
                p_dt_start, p_dt_end, resources_per_tz=resources_per_tz,
                domain=[('resource_id', '!=', False), ('count_as', '=', 'absence')],
            )
            for emp, rid, _, _, period in items:
                result['leave'][emp] |= _naivify(leave_batch.get(rid, [])) & period

        return result

    def _get_threshold_work_entry_types(self):
        """Return the work entry types of the absences counted toward the fixed threshold of the rule.

        The scheduled hours of these absences (time off, public holidays) count toward the threshold without
        being reclassified, e.g. the paid leave for the French weekly overtime. None by default: a localisation
        can extend it.

        :rtype: hr.work.entry.type recordset
        """
        self.ensure_one()
        return self.env['hr.work.entry.type']

    def _get_counted_absence_intervals(self, employees, start_dt, end_dt, work_intervals):
        """Return the scheduled time of the absences counted toward the threshold, per employee.

        The time off of the types :meth:`_get_threshold_work_entry_types` (without the public holidays and
        the employee's leaves of other types they cover) and the public holidays of these types,
        restricted to the schedule of the employee.
        Nothing for the rules based on a schedule (``calendar_source``): their expected hours already
        leave out the time off and the public holidays.

        :param employees: ``hr.employee`` recordset
        :param datetime start_dt: period start (only the date is used)
        :param datetime end_dt: period end (only the date is used)
        :param dict work_intervals: result of :meth:`_get_work_intervals` for the rule's schedule
        :return: ``{employee: Intervals}`` of naive local datetimes
        :rtype: dict
        """
        self.ensure_one()
        result = defaultdict(Intervals)
        types = self.sudo()._get_threshold_work_entry_types()
        if not types or self.calendar_source:
            return result
        version_periods_by_employee = employees.sudo()._get_version_periods(start_dt.date(), end_dt.date())
        for emp, periods in version_periods_by_employee.items():
            tz = ZoneInfo(emp.tz or 'UTC')
            leaves = Intervals()
            other_leaves = Intervals()
            for p_start, p_stop, version in periods:
                calendar = version.resource_calendar_id
                if not calendar:
                    continue
                p_dt_start = datetime.combine(p_start, time.min, tzinfo=tz)
                p_dt_end = datetime.combine(p_stop + timedelta(days=1), time.min, tzinfo=tz)
                leave_batch = calendar._leave_intervals_batch(
                    p_dt_start, p_dt_end, resources_per_tz={tz: emp.resource_id},
                    domain=[('resource_id', '!=', False), ('work_entry_type_id', 'in', types.ids)],
                )
                leaves |= _naivify(leave_batch.get(emp.resource_id.id, []))
                # the employee's own leaves of the other types (e.g. a local public holiday given to the
                # employee) are not part of the counted time off they overlap
                other_batch = calendar._leave_intervals_batch(
                    p_dt_start, p_dt_end, resources_per_tz={tz: emp.resource_id},
                    domain=[('resource_id', '!=', False), ('work_entry_type_id', 'not in', types.ids)],
                )
                other_leaves |= _naivify(other_batch.get(emp.resource_id.id, []))
            public_leave = work_intervals['public_leave'][emp]
            counted_public_leave = Intervals([
                (start, stop, leave) for start, stop, leave in public_leave
                if leave.sudo().work_entry_type_id & types
            ])
            result[emp] = ((leaves - public_leave - other_leaves) | counted_public_leave) & work_intervals['schedule'][emp]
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
                        (i_start, i_stop, self.env['resource.calendar'])
                        for i_start, i_stop in invert_intervals([(start_dt, stop_dt)], day_start, day_end)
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
            return {emp: Intervals() for emp in employees}
        base_intervals = Intervals([
            (
                datetime.combine(d, datetime.min.time()),
                datetime.combine(d, datetime.max.time()),
                self.env['resource.calendar'],
            )
            for d in all_days
        ])
        result = {}
        for employee in employees:
            day_intervals = base_intervals
            public_leave = work_intervals_by_type['public_leave'][employee]
            ph_days = self._dates_to_day_intervals(public_leave)
            if self.apply_on_public_holidays:
                day_intervals = day_intervals | ph_days
            else:
                day_intervals = day_intervals - ph_days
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

    def _get_period(self, day):
        """Return the first and last days of the rule's period holding ``day``.

        :param date day: a day in the employee's timezone
        :rtype: tuple(date, date)
        """
        self.ensure_one()
        if self.quantity_period != 'week':
            return day, day
        first_day = day - timedelta(days=(day.weekday() - int(self.week_start or '0')) % 7)
        return first_day, first_day + timedelta(days=6)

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

        Sorts by start, drops empty intervals and intervals without type, sets ``wet`` to the
        rule's ``work_entry_type_id`` (else the current type) and ``pp`` to the premium pay ids of
        the classifying rule and of the rules it displaced (``acc``). ``hr_holidays`` also merges
        consecutive slices with the same output.

        :param list intervals: ``_Iv`` excess intervals of one source
        :rtype: list
        """
        result = []
        for iv in sorted(intervals, key=lambda iv: iv.start):
            effective_wet = iv.rule.work_entry_type_id or iv.wet
            if not effective_wet or iv.end <= iv.start:
                continue
            pp = frozenset().union(*(rule._get_pp_frozenset() for rule in iv.acc | {iv.rule}))
            result.append(iv._replace(wet=effective_wet, pp=pp))
        return result

    def _apply_output(self, excess, deficit, active_iv=None):
        """Write the result of :meth:`_evaluate_rules` on the source records.

        Shared by attendances and leaves (called by ``_apply_attendance_output`` /
        ``_apply_leave_output``). Writes use the source's ``_time_rule_write_ctx``, so they do not
        trigger the rules again.

        - Excess: if the first output interval starts with the source, the source itself is
          reclassified (type, ``time_rule_id``, end); otherwise the source is cut at the first
          output start. Each other output interval becomes a new record
          (``_get_time_rule_output_vals``) and the uncovered parts of the source a remainder
          record keeping the source type (``_get_time_rule_remainder_vals``). Rules without
          output type only annotate the source (:meth:`_get_source_annotation_vals`).
        - Deficit: per period, only the lowest sequence rule is kept. The hours of the deficit
          that no output of the rule covers are placed as new output records in the free slots
          from their start (not covered by other records of the model), each slot once.
          The outputs of earlier runs of the rule are credited again for the hours of the
          deficit they cover, first those they overlap, and are marked for a review
          (``_mark_time_rule_outputs_stale``) when they cover more than the deficit.

        :param dict excess: ``{employee: {source: [_Iv]}}``
        :param dict deficit: ``{employee: {source: [(start, stop, rule)]}}``
        :param dict active_iv: ``{employee: {source: Intervals}}`` pipeline segments of the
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
                start_field, end_field = source._time_rule_span_start_field, source._time_rule_span_end_field
                # group by period, pick the lowest-sequence rule per period
                by_period = defaultdict(list)
                for iv_start, iv_end, rule in intervals:
                    if iv_end <= iv_start:
                        continue
                    by_period[rule._get_period(iv_start.date())].append((iv_start, iv_end, rule))
                for (first_day, last_day), period_ivs in by_period.items():
                    rule = min(period_ivs, key=lambda t: t[2].sequence)[2]
                    rule_ivs = sorted((iv_start, iv_end) for iv_start, iv_end, iv_rule in period_ivs if iv_rule == rule)
                    if not rule.work_entry_type_id:
                        for iv_start, iv_end in rule_ivs:
                            deficit_hours = (iv_end - iv_start).total_seconds() / 3600
                            deficit_alloc.append([employee, rule, deficit_hours, source, source])
                        continue
                    period_start = _to_utc(datetime.combine(first_day, time.min), tz)
                    period_end = _to_utc(datetime.combine(last_day + timedelta(1), time.min), tz)
                    period = Intervals([(period_start, period_end, dummy)])
                    deficit_iv = Intervals([
                        (_to_utc(iv_start, tz), _to_utc(iv_end, tz), dummy) for iv_start, iv_end in rule_ivs
                    ])
                    deficit_hours = sum_intervals(deficit_iv)

                    # the outputs of earlier runs cover the deficit, each hour once. An output
                    # inside the deficit covers its own hours. The others, placed later because
                    # the deficit was occupied, cover the first hours still missing.
                    outputs = source._get_time_rule_deficit_outputs(rule, period_start, period_end)
                    output_ivs = {
                        output: period & Intervals([(output[start_field], output[end_field], dummy)])
                        for output in outputs
                    }
                    covered_iv = Intervals([iv for ivs in output_ivs.values() for iv in ivs])
                    covered = sum_intervals(covered_iv)
                    covered_inside = sum_intervals(covered_iv & deficit_iv)
                    if covered - deficit_hours > 1e-6:
                        outputs._mark_time_rule_outputs_stale()

                    # their credits were reversed with those of the sources, so they are credited
                    # again, first for the hours of the deficit they overlap
                    covered_elsewhere = min(deficit_hours, covered) - covered_inside
                    for output, ivs in output_ivs.items():
                        inside = sum_intervals(ivs & deficit_iv)
                        elsewhere = max(0.0, min(covered_elsewhere, sum_intervals(ivs) - inside))
                        covered_elsewhere -= elsewhere
                        if inside + elsewhere > 1e-6:
                            deficit_alloc.append([employee, rule, inside + elsewhere, source, output])

                    missing = _trim_hours_from_start(list(deficit_iv - covered_iv), covered - covered_inside)
                    if not missing:
                        continue
                    pp = rule._get_pp_frozenset()
                    first_start = missing[0][0]
                    occupied = source._get_time_rule_deficit_occupied(employee.id, first_start, period_end)
                    free = Intervals([(first_start, period_end, dummy)]) - occupied
                    for missing_start, missing_end, _ in missing:
                        remaining = (missing_end - missing_start).total_seconds() / 3600
                        for slot_s, slot_e, _ in free & Intervals([(missing_start, period_end, dummy)]):
                            if remaining <= 1e-6:
                                break
                            slot_e = min(slot_e, slot_s + timedelta(hours=remaining))
                            slot_hours = (slot_e - slot_s).total_seconds() / 3600
                            free -= Intervals([(slot_s, slot_e, dummy)])
                            # log against the output record (resolved after create())
                            # so deleting the output precisely reverses its own allocation effect
                            pending_deficit_log_sources.append((len(deficit_alloc), len(create_vals)))
                            create_vals.append(source._get_time_rule_output_vals(rule, slot_s, slot_e, pp))
                            deficit_alloc.append([employee, rule, slot_hours, source, None])
                            remaining -= slot_hours

        for employee, by_source in excess.items():
            tz = ZoneInfo(employee._get_tz())
            for source, intervals in by_source.items():
                all_source_ids.add(source.id)

                # credit displaced rules (acc) that had their classification overwritten.
                # they produced no output record but still earn allocation for the hours they claimed.
                acc_credits = []  # (alloc index, interval), logged on the output holding the interval
                for iv in intervals:
                    if iv.end > iv.start:
                        hours = (iv.end - iv.start).total_seconds() / 3600
                        for prev_rule in iv.acc:
                            acc_credits.append((len(excess_alloc), iv))
                            excess_alloc.append([employee, prev_rule, hours, source, source])

                output_intervals = self._resolve_output_intervals(intervals)
                if not output_intervals:
                    continue

                # pp-only rules (no rule WET): all intervals retain the source WET.
                # just accumulate pp across all intervals and write to source, no splitting.
                # still record excess hours so callers with allocation_type_id can allocate them.
                if all(not iv.rule.work_entry_type_id for iv in output_intervals):
                    all_pp = frozenset().union(*(iv.pp for iv in output_intervals))
                    # collect extra_vals from every distinct classifying rule so that
                    # future overrides of _get_source_annotation_vals that inspect
                    # self are all called, not just the first interval's rule.
                    extra_vals = {}
                    for rule in dict.fromkeys(iv.rule for iv in output_intervals):
                        extra_vals |= rule._get_source_annotation_vals(accumulated_pp=all_pp)
                    if extra_vals:
                        source.sudo().with_context(**source._time_rule_write_ctx).write(extra_vals)
                    for iv in output_intervals:
                        excess_alloc.append([employee, iv.rule, (iv.end - iv.start).total_seconds() / 3600, source, source])
                    continue

                start_field = source._time_rule_span_start_field
                src_start_local = _from_utc(source[start_field], tz)
                src_stop_local = _from_utc(source[source._time_rule_span_end_field], tz)
                source_wet_id = source.work_entry_type_id.id
                # capture before any write so proration uses the original span/break
                src_break_h = source._get_time_rule_break_hours()
                src_span_secs = (source[source._time_rule_span_end_field] - source[start_field]).total_seconds()

                out_union = Intervals([(s, e, dummy) for s, e, *_ in output_intervals], keep_distinct=True)
                src_iv = (
                    active_iv[employee][source]
                    if active_iv and source in active_iv.get(employee, {})
                    else Intervals([(src_start_local, src_stop_local, dummy)])
                )
                # filter out sub-second gaps that are artifacts of the pipeline splitting
                # intervals at datetime.max.time()
                remainder_segments = [
                    seg for seg in src_iv - out_union
                    if (_to_utc(seg[1], tz) - _to_utc(seg[0], tz)).total_seconds() >= 1
                ]

                min_out_start_utc = min(_to_utc(iv.start, tz) for iv in output_intervals)
                src_start_utc = source[start_field]
                # we apply break proration across intervals matching the source time type and pp
                src_wet = source.work_entry_type_id
                src_pp = frozenset()
                if min_out_start_utc <= src_start_utc:
                    first = output_intervals[0]
                    first_end_utc = _to_utc(first.end, tz)
                    extra_vals = first.rule._get_source_annotation_vals(accumulated_pp=first.pp)
                    # source record is repurposed as the first output; all remainder segments need new records
                    # remainder: time between/after outputs that reverts to the original work type
                    remainder_secs = sum(
                        _utc_seconds(seg_s, seg_e, tz)
                        for seg_s, seg_e, _ in remainder_segments
                    )
                    # eligible pool: remainder + output slices that keep the original type/pp
                    break_pool_secs = remainder_secs + sum(
                        _utc_seconds(iv.start, iv.end, tz)
                        for iv in ([first._replace(start=src_start_local)] + list(output_intervals[1:]))
                        if iv.wet == src_wet and iv.pp == src_pp
                    )
                    # zero out if the pool is too small to hold the break
                    if break_pool_secs < src_break_h * 3600:
                        break_pool_secs = 0
                    break_span_secs = break_pool_secs or src_span_secs
                    first_break_vals = {}
                    if src_break_h:
                        # the source becomes the first output: it must always get its own
                        # share (possibly 0), never keep the original full break, else
                        # the break is counted twice (source + remainder records)
                        first_gets_break = not break_pool_secs or (first.wet == src_wet and first.pp == src_pp)
                        first_break_vals['break_duration'] = (
                            (first_end_utc - src_start_utc).total_seconds() / break_span_secs * src_break_h
                            if first_gets_break and break_span_secs else 0.0
                        )
                    if not (
                        source.work_entry_type_id == first.wet
                        and source.time_rule_id == first.rule
                        and source[source._time_rule_span_end_field] == first_end_utc
                    ):
                        source.sudo().with_context(**source._time_rule_write_ctx).write({
                            'work_entry_type_id': first.wet.id,
                            'time_rule_id': first.rule.id,
                            **source._get_time_rule_end_write_vals(first_end_utc, first.end),
                            **extra_vals,
                            **first_break_vals,
                        })
                    elif extra_vals or first_break_vals:
                        # main fields already match but pp or break may still need updating
                        source.sudo().with_context(**source._time_rule_write_ctx).write({
                            **extra_vals,
                            **first_break_vals,
                        })
                    # in-place: source record IS the output (its WET/time_rule_id were changed);
                    excess_alloc.append([employee, first.rule, (first.end - first.start).total_seconds() / 3600, source, source])
                    subsequent = output_intervals[1:]
                else:
                    min_out_start_local = min(iv.start for iv in output_intervals)
                    # source record is cut at the first output: it keeps all the remainder
                    # segments before it (several when absences are clipped to the schedule)
                    # eligible pool: all remainder segments + output slices
                    # that keep the original type/pp
                    break_pool_secs = sum(
                        _utc_seconds(seg_s, seg_e, tz)
                        for seg_s, seg_e, _ in remainder_segments
                    ) + sum(
                        _utc_seconds(iv.start, iv.end, tz)
                        for iv in output_intervals
                        if iv.wet == src_wet and iv.pp == src_pp
                    )
                    # zero out if the pool is too small to hold the break
                    if break_pool_secs < src_break_h * 3600:
                        break_pool_secs = 0
                    break_span_secs = break_pool_secs or src_span_secs
                    write_vals = source._get_time_rule_end_write_vals(min_out_start_utc, min_out_start_local)
                    if src_break_h and break_span_secs:
                        write_vals['break_duration'] = (min_out_start_utc - src_start_utc).total_seconds() / break_span_secs * src_break_h
                    source.sudo().with_context(**source._time_rule_write_ctx).write(write_vals)
                    subsequent = output_intervals

                for seg_s, seg_e, _ in remainder_segments:
                    if _to_utc(seg_e, tz) <= min_out_start_utc:
                        continue
                    # snap a start that lands on the end-of-day boundary to midnight
                    if seg_s.time() == time.max:
                        seg_s = datetime.combine(seg_s.date() + timedelta(1), time.min)
                    seg_start_utc = _to_utc(seg_s, tz)
                    seg_end_utc = _to_utc(seg_e, tz)
                    vals = source._get_time_rule_remainder_vals(seg_start_utc, seg_end_utc)
                    vals['work_entry_type_id'] = source_wet_id
                    if src_break_h and break_span_secs:
                        vals['break_duration'] = (seg_end_utc - seg_start_utc).total_seconds() / break_span_secs * src_break_h
                    create_vals.append(vals)

                for iv in subsequent:
                    iv_start_utc = _to_utc(iv.start, tz)
                    iv_end_utc = _to_utc(iv.end, tz)
                    # new output record being created; log_source resolved to it after create()
                    pending_log_sources.append((len(excess_alloc), len(create_vals)))
                    # the credits of the rules it displaced go on it too, so the source keeps only its own
                    pending_log_sources.extend(
                        (alloc_idx, len(create_vals)) for alloc_idx, acc_iv in acc_credits
                        if iv.start <= acc_iv.start and acc_iv.end <= iv.end
                    )
                    iv_gets_break = not break_pool_secs or (iv.wet == src_wet and iv.pp == src_pp)
                    vals = source._get_time_rule_output_vals(iv.rule, iv_start_utc, iv_end_utc, iv.pp)
                    if iv_gets_break and src_break_h and break_span_secs:
                        vals['break_duration'] = (iv_end_utc - iv_start_utc).total_seconds() / break_span_secs * src_break_h
                    create_vals.append(vals)
                    excess_alloc.append([employee, iv.rule, (iv.end - iv.start).total_seconds() / 3600, source, None])

        any_source = next(
            (src for by_source in excess.values() for src in by_source),
            next((src for by_source in deficit.values() for src in by_source), None),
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

    def _evaluate_period(self, start, stop, record_intervals, schedule, counted_hours=0.0):
        """Compare the time worked in one period (day or week) with the rule's threshold.

        Expected hours: the schedule in the period if ``calendar_source`` is set, else
        ``expected_hours``. Worked hours: union of the source intervals minus their breaks
        (prorated to the part of the source in the period), plus ``counted_hours`` (absences
        counted toward the threshold, see :meth:`_get_counted_absence_intervals`), which consume
        the expected hours first and are never part of the excess.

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
        :param float counted_hours: hours of the absences counted toward the threshold
        :return: ``(excess_by_source, deficit_by_source)``, each ``{source: [(start, stop,
            rule)]}``; at most one of them is non-empty
        :rtype: tuple
        """
        self.ensure_one()
        period_window = Intervals([(start, stop, self.env['resource.calendar'])])
        intervals_by_source = defaultdict(Intervals)

        for r_start, r_stop, source in record_intervals:
            intervals_by_source[source] |= (
                Intervals([(r_start, r_stop, self.env['resource.calendar'])]) & period_window
            )

        if self.calendar_source:
            expected_duration = sum_intervals(schedule & period_window)
        else:
            expected_duration = self.expected_hours

        total_worked = Intervals()
        for src_intervals in intervals_by_source.values():
            total_worked |= src_intervals

        # prorate each source's break across the fraction of its span in this window.
        # e.g. a 2h break in an 8h attendance contributes 1h to a 4h timing window.
        # _apply_output then distributes the break over the split records.
        total_break = 0.0
        src_span_secs_cache = {}
        for source, src_intervals in intervals_by_source.items():
            break_hours = source._get_time_rule_break_hours()
            if not break_hours:
                continue
            start_f = source._time_rule_span_start_field
            end_f = source._time_rule_span_end_field
            src_start_utc = source[start_f]
            src_end_utc = source[end_f]
            span_secs = (src_end_utc - src_start_utc).total_seconds()
            src_span_secs_cache[source] = span_secs
            if span_secs <= 0:
                continue
            for iv_s, iv_e, _ in src_intervals:
                total_break += (iv_e - iv_s).total_seconds() / span_secs * break_hours

        effective_worked = sum_intervals(total_worked) - total_break
        excess_amount = effective_worked + counted_hours - expected_duration

        if self.threshold_operator == 'less_than':
            deficit_amount = -excess_amount
            tolerance = self.employee_tolerance
            if float_compare(deficit_amount, tolerance, 5) != 1:
                return {}, {}
            last_source = max(
                intervals_by_source.keys(),
                key=lambda r: max(e for _, e, _ in intervals_by_source[r]),
            )
            dummy = self.env['resource.calendar']
            sched_cal = next((att.calendar_id for _s, _e, att in schedule), dummy)
            if self.calendar_source and sched_cal._is_duration_based() and total_worked:
                # place deficit after checkout, or before checkin if the day is too short
                last_end = max(e for _s, e, _ in total_worked)
                first_start = min(s for s, _e, _ in total_worked)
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
                    absence_hours = sum((e - s).total_seconds() / 3600 for s, e, _ in gap)
                    break_deficit = deficit_amount - absence_hours
                    if break_deficit > 1e-6:
                        gap.append((stop - timedelta(hours=break_deficit), stop, dummy))
            else:
                available = schedule if schedule else period_window
                gap_iv = available - total_worked
                gap = list(gap_iv)
                trim = sum_intervals(gap_iv) - deficit_amount
                if trim > 0:
                    gap = _trim_hours_from_start(gap, trim)
            return {}, {last_source: [(s, e, self) for s, e, _ in gap]}

        tolerance = self.employer_tolerance
        if float_compare(excess_amount, tolerance, 5) != 1:
            return {}, {}

        excess_by_source = defaultdict(list)
        remaining_expected = max(expected_duration - counted_hours, 0.0)
        remaining_excess = excess_amount
        sorted_sources = sorted(
            intervals_by_source.keys(),
            key=lambda r: min(s for s, _, _ in intervals_by_source[r]),
        )
        for source in sorted_sources:
            break_hours = source._get_time_rule_break_hours()
            span_secs = src_span_secs_cache.get(source, 0)
            for r_start, r_stop, _ in intervals_by_source[source]:
                iv_secs = (r_stop - r_start).total_seconds()
                # exclude prorated break from the threshold calculation
                prorated_break = iv_secs / span_secs * break_hours if span_secs > 0 else 0.0
                effective_iv = iv_secs / 3600 - prorated_break

                if effective_iv <= remaining_expected:
                    # interval fits entirely in expected time; consume and move on
                    remaining_expected -= effective_iv
                    continue

                # interval crosses into excess territory
                excess_duration = effective_iv - remaining_expected
                if remaining_expected:
                    # excess begins partway through interval
                    excess_start = r_stop - timedelta(hours=excess_duration)
                else:
                    # entire interval is excess from the start
                    excess_start = r_start
                remaining_expected = 0

                excess_by_source[source].append((excess_start, r_stop, self))
                remaining_excess -= excess_duration
                if remaining_excess <= 0:
                    return excess_by_source, {}
        return excess_by_source, {}

    def _evaluate_rules(self, records, start_dt, end_dt):
        """Run the rules of ``self`` in sequence on source records; nothing is written.

        The sources are turned into a pipeline of ``_Iv`` intervals (naive local datetimes, see
        ``_get_pipeline_intervals_local``). Each applicable rule, in ``sequence, id`` order,
        takes the intervals whose current type is in its ``condition_work_entry_type_ids`` and
        inside its timing window, evaluates each period (:meth:`_evaluate_period`) and
        reclassifies the excess in the pipeline, so later rules see the output of earlier ones
        (e.g. a ``> 9h`` rule then a ``> 8h`` rule on the remaining attendance type). Rules
        without output type and without threshold just tag the matching intervals. Pass the
        result to :meth:`_apply_output`.

        :param records: source records (``hr.attendance`` or ``hr.leave``)
        :param datetime start_dt: evaluated period start (only the date is used, as a day of the
            employees' timezone)
        :param datetime end_dt: evaluated period end (only the date is used)
        :return: ``(excess, deficit, active_iv)``: ``excess`` is ``{employee: {source:
            [_Iv]}}`` with the intervals classified by a rule (``pp`` not filled yet),
            ``deficit`` is ``{employee: {source: [(start, stop, rule)]}}``, ``active_iv`` is
            ``{employee: {source: Intervals}}`` of the pipeline segments of each source
        :rtype: tuple
        """
        excess = defaultdict(lambda: defaultdict(list))
        deficit = defaultdict(lambda: defaultdict(list))
        active_iv = defaultdict(lambda: defaultdict(Intervals))  # for multi day leaves

        if not records:
            return excess, deficit, active_iv

        employees = records.employee_id
        applicable_rules = self.filtered(lambda r: bool(r._get_applicable_employees(employees)))
        if not applicable_rules:
            return excess, deficit, active_iv
        work_intervals_by_calendar = applicable_rules._build_work_intervals_by_calendar(employees, start_dt, end_dt)
        start_field = records._time_rule_span_start_field

        # base schedule for schedule-aware interval splitting (e.g. multi-day absence leaves).
        # mirrors _get_durations: by default compute_leaves=True subtracts public holidays,
        # but leave types with include_public_holidays_in_duration=True keep them.
        base_work = work_intervals_by_calendar.get(False) or next(iter(work_intervals_by_calendar.values()), {})
        base_raw_sched = base_work.get('schedule', defaultdict(Intervals))
        base_public_leave = base_work.get('public_leave', defaultdict(Intervals))
        base_sched_no_ph = defaultdict(Intervals)
        for emp in employees:
            base_sched_no_ph[emp] = base_raw_sched[emp] - base_public_leave[emp]

        # pipeline: (start, stop, current_wet, source, classifying_rule, alloc_acc)
        # classifying_rule=None means the interval is still in its original state.
        # alloc_acc is a frozenset of rules that previously classified this interval and were later
        # displaced by a higher-priority rule.  pp and allocation credit for an interval are derived
        # from the union of all rules in alloc_acc plus the current classifying_rule at extraction time.
        pipeline_by_emp = defaultdict(list)
        dummy = self.env['resource.calendar']
        for record in records.sorted(start_field):
            # include_public_holidays_in_duration=True: PH hours are part of leave duration → use raw schedule
            # default (False): PH not counted in duration → subtract them (compute_leaves=True equivalent)
            wet = record.work_entry_type_id
            include_ph = wet._fields.get('include_public_holidays_in_duration') and wet.include_public_holidays_in_duration
            emp_schedule = base_raw_sched[record.employee_id] if include_ph else base_sched_no_ph[record.employee_id]
            segs = record._get_pipeline_intervals_local(emp_schedule)
            for seg_start, seg_stop in segs:
                active_iv[record.employee_id][record] |= Intervals([(seg_start, seg_stop, dummy)])
                pipeline_by_emp[record.employee_id].append(
                    _Iv(seg_start, seg_stop, record.work_entry_type_id, record, None, frozenset())
                )

        for rule in applicable_rules:
            work_intervals = work_intervals_by_calendar[rule._get_schedule_calendar().id or False]
            rule_window_by_emp = rule._build_rule_day_intervals(start_dt, end_dt, employees, work_intervals)
            condition_wets = rule.condition_work_entry_type_ids
            # true when threshold evaluation requires schedule data (calendar_source set or
            # explicit expected_hours > 0); false means any matching interval is implicitly
            # "excess" and we can skip _evaluate_period entirely for pp/alloc-only rules.
            uses_schedule = bool(rule.calendar_source or rule.expected_hours)
            counted_by_emp = rule._get_counted_absence_intervals(employees, start_dt, end_dt, work_intervals)

            for employee in rule._get_applicable_employees(employees):
                emp_pipeline = pipeline_by_emp[employee]
                rule_window = rule_window_by_emp[employee]

                # filter by condition time type (single pass)
                matching, non_matching = [], []
                for iv in emp_pipeline:
                    (matching if iv.wet in condition_wets else non_matching).append(iv)
                if not matching:
                    continue

                # clip matching intervals to the rule's timing window
                inside, outside = _split_by_window(matching, rule_window)
                if not inside:
                    continue

                if not rule.work_entry_type_id and not uses_schedule:
                    # pp/alloc-only rule with no schedule threshold: tag all matching intervals
                    # directly as excess without loading schedule data.
                    # stack any displaced rule into acc so its pp and allocation are credited.
                    pipeline_by_emp[employee] = non_matching + outside + [
                        iv._replace(rule=rule, acc=iv.acc if iv.rule is None else iv.acc | {iv.rule})
                        for iv in inside
                    ]
                    continue

                schedule = (
                    work_intervals['schedule'][employee]
                    - work_intervals['leave'][employee]
                    - work_intervals['public_leave'][employee]
                )
                fully_flex = work_intervals['fully_flexible'][employee]

                by_period = defaultdict(list)
                for iv in inside:
                    by_period[rule._get_period(iv.start.date())].append((iv.start, iv.end, iv.source))

                all_excess = defaultdict(list)
                for (first_day, last_day), period_items in sorted(by_period.items()):
                    period_start = datetime.combine(first_day, datetime.min.time())
                    period_stop = datetime.combine(last_day, datetime.max.time())
                    period_window_iv = Intervals([(period_start, period_stop, self.env['resource.calendar'])])
                    if rule.calendar_source == 'employee' and not (period_window_iv - fully_flex):
                        continue
                    schedule_in_window = schedule & rule_window & period_window_iv
                    counted_hours = sum_intervals(counted_by_emp[employee] & rule_window & period_window_iv)
                    ex, df = rule._evaluate_period(
                        period_start, period_stop, period_items, schedule_in_window, counted_hours=counted_hours,
                    )
                    for source, items in df.items():
                        deficit[employee][source].extend(items)
                    for source, items in ex.items():
                        all_excess[source].extend(items)

                if not all_excess:
                    continue

                # split inside intervals at excess boundaries, reclassifying the excess portions
                new_inside = []
                for iv in inside:
                    if iv.source not in all_excess:
                        new_inside.append(iv)
                        continue
                    cursor = iv.start
                    for exc_start, exc_end, exc_rule in all_excess[iv.source]:
                        if exc_start >= iv.end:
                            break
                        clip_start = max(cursor, exc_start)
                        clip_end = min(iv.end, exc_end)
                        if cursor < clip_start:
                            new_inside.append(iv._replace(start=cursor, end=clip_start))
                        if clip_start < clip_end:
                            # preserve source WET when the rule has no output type (allocate-only rules)
                            new_wet = exc_rule.work_entry_type_id or iv.wet
                            # stack the displaced rule into acc: it contributes pp and alloc credit
                            new_acc = iv.acc if iv.rule is None else iv.acc | {iv.rule}
                            new_inside.append(iv._replace(start=clip_start, end=clip_end, wet=new_wet, rule=exc_rule, acc=new_acc))
                        cursor = max(cursor, clip_end)
                    if cursor < iv.end:
                        new_inside.append(iv._replace(start=cursor))
                pipeline_by_emp[employee] = non_matching + outside + new_inside

        # extract final excess: pipeline intervals where a rule has classified them.
        for employee, emp_pipeline in pipeline_by_emp.items():
            for iv in emp_pipeline:
                if iv.rule is not None and iv.end > iv.start:
                    excess[employee][iv.source].append(iv)

        return excess, deficit, active_iv
