# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import date, datetime, time, timedelta, UTC
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import api, models
from odoo.tools.date_utils import sum_intervals
from odoo.tools.intervals import Intervals


def _to_local_date(employee, value):
    """Return the date of ``value`` in the timezone of ``employee``.

    :param employee: ``hr.employee``
    :param value: a date (returned as is) or a datetime, naive UTC or aware
    :rtype: date
    """
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(ZoneInfo(employee.sudo()._get_tz())).date()


class HrTimeRuleSourceMixin(models.AbstractModel):
    """Make a model a source of the time rule pipeline (``hr.time.rule``).

    Inherited by ``hr.leave`` and ``hr.attendance`` (in ``hr_holidays_attendance``, where the
    outputs are written as time off). Creating a source, or writing its employee, span or the
    fields of :meth:`_get_write_source_extra_source_fields`, triggers the rules
    (:meth:`_trigger_time_rules`) unless the context has ``skip_time_rules``. The rules then
    reclassify the source in place and/or create output records of the same model, linked to
    the source.

    The inheriting model must have ``employee_id`` and ``time_rule_id`` fields, and
    ``work_entry_type_id`` unless it overrides :meth:`_get_time_rule_work_entry_type`, set the
    class attributes below and implement the hooks raising ``NotImplementedError``:

    - ``_time_rule_source_field``: many2one from an output record to its source
      (``source_leave_id``);
    - ``_time_rule_output_field``: the inverse one2many (``output_leave_ids``);
    - ``_time_rule_span_start_field`` / ``_time_rule_span_end_field``: datetime fields (UTC)
      holding the span (``check_in``/``check_out``, ``date_from``/``date_to``);
    - ``_time_rule_write_ctx``: context used for the pipeline's own writes.
    """

    _name = 'hr.time.rule.source.mixin'
    _description = 'Time Rule Source Mixin'

    # subclasses declare these
    _time_rule_source_field = ''           # m2o from output to source
    _time_rule_output_field = ''           # o2m from source to output
    _time_rule_span_start_field = ''       # span start field name
    _time_rule_span_end_field = ''         # span end field name
    _time_rule_write_ctx = {'skip_time_rules': True, 'tracking_disable': True}

    def _apply_record_output(self, rules, excess, deficit, active_intervals=None):
        """Write the pipeline result on the records; must be implemented.

        Implementations delegate to a ``hr.time.rule`` method (``_apply_leave_output``, built on
        ``hr.time.rule._apply_output``, or ``_apply_attendance_output``), adding model specific
        effects such as allocations.

        :param rules: the ``hr.time.rule`` records that were evaluated
        :param dict excess: ``{employee: {source: [_PipelineInterval]}}``
        :param dict deficit: ``{employee: {source: [(start, stop, rule)]}}``
        :param dict active_intervals: ``{employee: {source: Intervals}}``
        """
        raise NotImplementedError

    def _on_sources_collected(self, sources):
        """Hook called with the sources of a batch before the rules are evaluated on them.

        ``hr_holidays`` reverses the allocation credits previously logged on these sources, so the
        evaluation starts from a clean state.

        :param sources: records of this model
        """
        # overriden in hr_holidays
        pass

    def _get_pipeline_intervals_local(self, schedule):
        """Return the segments of the record that enter the pipeline.

        Default: the whole span. ``hr.leave`` clips absence leaves to the schedule, so nights,
        breaks and days off of a leave do not count.

        :param Intervals schedule: schedule of the employee (naive local)
        :return: list of ``(start, stop)`` naive datetimes in the employee's timezone
        :rtype: list
        """
        self.ensure_one()
        tz = ZoneInfo(self.employee_id.sudo()._get_tz())
        start = self[self._time_rule_span_start_field].replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        stop = self[self._time_rule_span_end_field].replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        return [(start, stop)]

    def _get_source_extra_fields_domain(self):
        """Return the domain a record must match to be a source, e.g. being validated.

        :rtype: list
        """
        return []

    def _get_write_source_extra_source_fields(self):
        """Return the fields, besides the employee and the span, whose write triggers the rules.

        :rtype: set[str]
        """
        return set()

    def _get_time_rule_work_entry_type(self):
        """Return the type the rules see the record as: its ``work_entry_type_id``.

        :rtype: hr.work.entry.type
        """
        return self.work_entry_type_id

    def _get_time_rule_break_hours(self):
        """Return the break hours of the record, not counted as worked time by the rules.

        :rtype: float
        """
        return 0.0

    def _get_time_rule_end_write_vals(self, end_utc, stop_local):
        """Return the values to write to move the end of the record.

        ``hr.leave`` also writes ``request_date_to`` and the request hours.

        :param datetime end_utc: new end, naive UTC
        :param datetime stop_local: the same instant, naive in the employee's timezone
        :rtype: dict
        """
        return {self._time_rule_span_end_field: end_utc}

    def _get_time_rule_deficit_occupied(self, employee_id, start_utc, period_end_utc):
        """Return the time already occupied by records of the employee; must be implemented.

        Deficit outputs are only placed in the free slots of ``[start_utc, period_end_utc]``.

        :param int employee_id: employee id
        :param datetime start_utc: naive UTC
        :param datetime period_end_utc: naive UTC
        :return: intervals of naive UTC datetimes
        :rtype: Intervals
        """
        raise NotImplementedError

    def _get_time_rule_deficit_already_covered(self, rule, start_utc, end_utc):
        """Return the hours already covered by outputs of the rule's type in ``[start_utc, end_utc]``.

        Makes deficit outputs idempotent: the hours placed by a previous run are deducted, so
        no duplicate records are created.

        :param rule: the ``hr.time.rule``
        :param datetime start_utc: naive UTC
        :param datetime end_utc: naive UTC
        :rtype: float
        """
        if not rule.work_entry_type_id:
            return 0.0
        dummy = self.env['resource.calendar']
        domain = [
            ('employee_id', '=', self.employee_id.id),
            ('work_entry_type_id', '=', rule.work_entry_type_id.id),
            ('time_rule_id', '!=', False),
            (self._time_rule_span_start_field, '<', end_utc),
            (self._time_rule_span_end_field, '>', start_utc),
        ]
        domain.extend(self._get_source_extra_fields_domain())
        existing = self.env[self._name].sudo().search(domain)
        if not existing:
            return 0.0
        window = Intervals([(start_utc, end_utc, dummy)])
        existing_intervals = Intervals([
            (record[self._time_rule_span_start_field], record[self._time_rule_span_end_field], dummy)
            for record in existing
        ])
        return sum_intervals(existing_intervals & window)

    def _get_time_rule_output_vals(self, rule, date_from, date_to, premium_pay_ids):
        """Return the creation values of an output record of ``rule``; must be implemented.

        :param rule: the ``hr.time.rule`` producing the output
        :param datetime date_from: start, naive UTC
        :param datetime date_to: end, naive UTC
        :param frozenset premium_pay_ids: premium pay ids
        :return: values with at least the employee, the span, the rule's type, ``time_rule_id``
            and the link to the source
        :rtype: dict
        """
        raise NotImplementedError

    def _get_time_rule_remainder_vals(self, date_from, date_to):
        """Return the creation values of a remainder record; must be implemented.

        A remainder is a part of the source not covered by any output, when the source is cut.
        ``work_entry_type_id`` must be left out: the caller sets the source's original type.

        :param datetime date_from: start, naive UTC
        :param datetime date_to: end, naive UTC
        :rtype: dict
        """
        raise NotImplementedError

    def _get_source_records_for_time_rules(self, start_dt, end_dt, employees=None, check_end=False):
        """Return the source records (as superuser) overlapping a period.

        :param datetime start_dt: period start, UTC (tzinfo is dropped)
        :param datetime end_dt: period end, UTC (tzinfo is dropped), excluded for the overlapping records
        :param employees: restrict to these ``hr.employee``
        :param bool check_end: select the records ending in the period instead of overlapping it
        :rtype: recordset of this model
        """
        domain = [
            (self._time_rule_span_end_field, '>=', start_dt.replace(tzinfo=None)),
            (self._time_rule_span_end_field, '!=', False),
        ]
        domain.extend(self._get_source_extra_fields_domain())
        if check_end:
            domain.append(
                (self._time_rule_span_end_field, '<=', end_dt.replace(tzinfo=None)))
        else:
            domain.append(
                (self._time_rule_span_start_field, '<', end_dt.replace(tzinfo=None)))
        if employees:
            assert 'employee_id' in self._fields
            domain.append(('employee_id', 'in', employees.ids))
        return self.sudo().search(domain)

    def _merge_rule_outputs(self, first_outputs, second_outputs):
        merged = defaultdict(lambda: defaultdict(list))
        for outputs in (first_outputs, second_outputs):
            for employee, by_record in outputs.items():
                for record, items in by_record.items():
                    merged[employee][record].extend(items)
        return merged

    def _merge_active_intervals(self, first_active_intervals, second_active_intervals):
        merged = defaultdict(lambda: defaultdict(Intervals))
        for active_intervals in (first_active_intervals, second_active_intervals):
            for employee, intervals_by_source in active_intervals.items():
                for source, intervals in intervals_by_source.items():
                    merged[employee][source] |= intervals
        return merged

    def _collect_time_rule_outputs(self, rules, ranges_by_employee):
        """Evaluate ``rules`` on the sources of each employee's date range; nothing is written.

        Employees sharing the same range are evaluated in one ``_evaluate_rules`` call, after
        :meth:`_on_sources_collected`.

        :param rules: ``hr.time.rule`` records
        :param dict ranges_by_employee: ``{employee: (date_from, date_to)}``, dates in the
            employee's timezone
        :return: merged ``(excess, deficit, active_intervals)``, see ``hr.time.rule._evaluate_rules``
        :rtype: tuple
        """
        all_excess = defaultdict(lambda: defaultdict(list))
        all_deficit = defaultdict(lambda: defaultdict(list))
        all_active_intervals = defaultdict(lambda: defaultdict(Intervals))
        if not rules:
            return all_excess, all_deficit, all_active_intervals

        by_range = defaultdict(list)
        for employee, (date_from, date_to) in ranges_by_employee.items():
            by_range[date_from, date_to].append(employee)

        for (date_from, date_to), employees in by_range.items():
            # naive local bounds of the evaluated days, the end excluded
            start_dt = datetime.combine(date_from, time.min)
            end_dt = datetime.combine(date_to + timedelta(days=1), time.min)
            employee_records = self.env['hr.employee'].browse([employee.id for employee in employees])
            sources = self.sudo().browse()
            for tz, tz_employees in employee_records.grouped(lambda employee: employee.sudo()._get_tz()).items():
                tzinfo = ZoneInfo(tz)
                sources |= self._get_source_records_for_time_rules(
                    start_dt.replace(tzinfo=tzinfo).astimezone(UTC),
                    end_dt.replace(tzinfo=tzinfo).astimezone(UTC),
                    tz_employees,
                )
            if not sources:
                continue

            self._on_sources_collected(sources)
            excess, deficit, active_intervals = rules._evaluate_rules(sources, start_dt, datetime.combine(date_to, time.min))

            for employee, items_by_source in excess.items():
                for source, items in items_by_source.items():
                    all_excess[employee][source].extend(items)
            for employee, items_by_source in deficit.items():
                for source, items in items_by_source.items():
                    all_deficit[employee][source].extend(items)
            for employee, intervals_by_source in active_intervals.items():
                for source, intervals in intervals_by_source.items():
                    all_active_intervals[employee][source] |= intervals

        return all_excess, all_deficit, all_active_intervals

    @api.model
    def _cron_process_day_undertime_rules(self):
        """Cron: evaluate the daily ``less_than`` (undertime) rules on yesterday's records.

        Undertime of the current day cannot be known while the day runs, so it is not
        evaluated on write. A day without any source record produces no deficit.
        """
        assert 'employee_id' in self._fields
        yesterday = date.today() - timedelta(days=1)
        start = datetime.combine(yesterday, time.min)
        end = datetime.combine(yesterday, time.max)
        sources = self._get_source_records_for_time_rules(start, end, check_end=True)
        if not sources:
            return
        affected = [
            (source.employee_id, source[source._time_rule_span_start_field], source[source._time_rule_span_end_field])
            for source in sources
        ]
        self._process_time_rules_for(affected, rule_period='day', rule_operator='less_than')

    @api.model
    def _cron_process_week_time_rules(self):
        """Cron: evaluate the weekly rules (both operators) on the week that ended yesterday.

        On day X, yesterday was the last day of every week starting on X: only the rules whose
        ``week_start`` is X are processed, on the records ending in ``[X-7, X-1]``. This assumes a
        daily run.
        """
        assert 'employee_id' in self._fields
        today = date.today()
        yesterday = today - timedelta(days=1)
        week_start_key = str(today.weekday())   # '0'=Mon … '6'=Sun
        week_end = yesterday
        week_start_date = week_end - timedelta(days=6)
        start = datetime.combine(week_start_date, time.min)
        end = datetime.combine(week_end, time.max)
        sources = self._get_source_records_for_time_rules(start, end, check_end=True)
        if not sources:
            return
        affected = [
            (source.employee_id, source[source._time_rule_span_start_field], source[source._time_rule_span_end_field])
            for source in sources
        ]
        self._process_time_rules_for(affected, rule_period='week', rule_week_start=week_start_key)

    def _process_time_rules_for(self, affected, rule_period=None, rule_operator=None, rule_week_start=None):
        """Evaluate and apply the active rules for the given employees and periods.

        Rules are those of the current companies (or without company), filtered by
        ``rule_operator`` and period. Daily rules are evaluated on each employee's covering date
        range, weekly rules on that range widened to whole weeks; both results are applied
        together through :meth:`_apply_record_output`.

        :param list affected: ``(employee, date_from, date_to)`` tuples: dates in the employee's
            timezone, or UTC datetimes (naive or aware), evaluated on their dates in the
            employee's timezone
        :param str rule_period: ``'day'`` or ``'week'`` to only process that kind of rule;
            both if ``None``
        :param str rule_operator: ``'exceed'`` or ``'less_than'`` to only process that operator
        :param str rule_week_start: only process the weekly rules with this ``week_start``
        """
        if not affected:
            return

        rules = self.env['hr.time.rule'].sudo().search([
            ('active', '=', True),
            '|',
                ('company_id', '=', False),
                ('company_id', 'in', self.env.companies.ids),
        ])
        if not rules:
            return

        if rule_operator:
            rules = rules.filtered(lambda rule: rule.threshold_operator == rule_operator)

        if rule_period == 'day':
            day_rules = rules.filtered(lambda rule: rule.quantity_period != 'week')
            week_rules = rules.browse()
        elif rule_period == 'week':
            day_rules = rules.browse()
            week_rules = rules.filtered(lambda rule: rule.quantity_period == 'week')
        else:
            day_rules = rules.filtered(lambda rule: rule.quantity_period != 'week')
            week_rules = rules.filtered(lambda rule: rule.quantity_period == 'week')

        if rule_week_start is not None:
            week_rules = week_rules.filtered(lambda rule: (rule.week_start or '0') == rule_week_start)

        if not day_rules and not week_rules:
            return

        day_rules_ranges = defaultdict(lambda: [None, None])
        for employee, date_from, date_to in affected:
            local_date_from = _to_local_date(employee, date_from)
            local_date_to = _to_local_date(employee, date_to)
            date_range = day_rules_ranges[employee]
            date_range[0] = local_date_from if date_range[0] is None else min(date_range[0], local_date_from)
            date_range[1] = local_date_to if date_range[1] is None else max(date_range[1], local_date_to)

        weekly_starts = {int(rule.week_start or '0') for rule in week_rules}
        week_rules_ranges = {}
        if weekly_starts:
            for employee, (date_from, date_to) in day_rules_ranges.items():
                week_date_from, week_date_to = date_from, date_to
                for week_start in weekly_starts:
                    days_since_week_start = (week_date_from.weekday() - week_start) % 7
                    days_to_week_end = (week_start - 1 - week_date_to.weekday()) % 7
                    week_date_from = min(week_date_from, week_date_from - relativedelta(days=days_since_week_start))
                    week_date_to = max(week_date_to, week_date_to + relativedelta(days=days_to_week_end))
                week_rules_ranges[employee] = (week_date_from, week_date_to)

        day_excess, day_deficit, day_active_intervals = self._collect_time_rule_outputs(day_rules, day_rules_ranges)
        week_excess, week_deficit, week_active_intervals = self._collect_time_rule_outputs(week_rules, week_rules_ranges)

        merged_excess = self._merge_rule_outputs(day_excess, week_excess)
        merged_deficit = self._merge_rule_outputs(day_deficit, week_deficit)
        merged_active_intervals = self._merge_active_intervals(day_active_intervals, week_active_intervals)
        self._apply_record_output(day_rules | week_rules, merged_excess, merged_deficit, merged_active_intervals)

    def _trigger_time_rules(self):
        """Run the rules for the records of ``self`` that are valid sources.

        Called on create and on write of a trigger field. Records without span or not matching
        :meth:`_get_source_extra_fields_domain` are ignored. See
        :meth:`_trigger_time_rules_for_affected` for which rules run.
        """
        domain = [
            (self._time_rule_span_start_field, '!=', False),
            (self._time_rule_span_end_field, '!=', False),
        ]
        domain.extend(self._get_source_extra_fields_domain())
        validated = self.filtered_domain(domain)
        if not validated:
            return
        assert 'employee_id' in self._fields
        names = [record.sudo().display_name for record in validated[:3]]
        if len(validated) > 3:
            names.append(self.env._('… and %d more', len(validated) - 3))
        self.with_context(
            time_rule_trigger_model=self._name,
            time_rule_trigger_desc=', '.join(names),
        )._trigger_time_rules_for_affected([
            (record.employee_id, record[record._time_rule_span_start_field], record[record._time_rule_span_end_field])
            for record in validated
        ])

    def _trigger_time_rules_for_affected(self, affected):
        """Run the rules that can already be decided for the given periods.

        - periods ending before today: all daily rules;
        - periods ending today or later: daily ``exceed`` rules only;
        - periods ending before the current week (started on the earliest ``week_start`` of the
          active weekly rules): weekly ``exceed`` rules.

        Weekly undertime only runs from :meth:`_cron_process_week_time_rules`. The end of a
        period is its date in the employee's timezone; today is the server's (UTC) date, as
        for the crons.

        :param list affected: ``(employee, date_from, date_to)`` tuples
        """
        if not affected:
            return
        today = date.today()

        # find the earliest active week-rule week-start to use as the current-week boundary;
        # using min across all rules ensures a record inside ANY rule's current week is deferred
        week_rules = self.env['hr.time.rule'].sudo().search([
            ('active', '=', True),
            ('quantity_period', '=', 'week'),
            '|', ('company_id', '=', False), ('company_id', 'in', self.env.companies.ids),
        ])
        if week_rules:
            week_starts = {int(rule.week_start or '0') for rule in week_rules}
            latest_week_start = min(
                today - timedelta(days=(today.weekday() - week_start) % 7)
                for week_start in week_starts
            )
        else:
            latest_week_start = today - timedelta(days=today.weekday())

        end_dates = [_to_local_date(employee, date_to) for employee, _date_from, date_to in affected]
        past_day = [period for period, end in zip(affected, end_dates) if end < today]
        today_list = [period for period, end in zip(affected, end_dates) if end >= today]
        past_week = [period for period, end in zip(affected, end_dates) if end < latest_week_start]
        # shared set so _on_sources_collected reverses each source at most once
        records = self.with_context(time_rule_reversed_ids=set())
        records._process_time_rules_for(past_day, rule_period='day')
        records._process_time_rules_for(today_list, rule_period='day', rule_operator='exceed')
        # weekly undertime is cron-only: triggering it on every record write would create
        # spurious outputs while the user is still entering a past week's data.
        records._process_time_rules_for(past_week, rule_period='week', rule_operator='exceed')

    def write(self, vals):
        assert 'employee_id' in self._fields
        res = super().write(vals)
        trigger_fields = {'employee_id', self._time_rule_span_start_field, self._time_rule_span_end_field} | self._get_write_source_extra_source_fields()
        if not self.env.context.get('skip_time_rules') and trigger_fields.intersection(vals):
            self._trigger_time_rules()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        if not self.env.context.get('skip_time_rules'):
            res._trigger_time_rules()
        return res
