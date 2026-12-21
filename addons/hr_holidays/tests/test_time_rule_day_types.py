# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from contextlib import closing
from datetime import date, datetime

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'time_rule_day_types', 'time_rule_pipeline')
class TestTimeRuleDayTypes(TransactionCase):
    """Pipeline tests for time rules operating on day and half-day leave types.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')
        cls.calendar = cls.env['resource.calendar'].create({
            'name': '40h/week UTC',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                for wd in ['0', '1', '2', '3', '4']
                for h in [8, 13]
            ],
        })
        cls.env.company.resource_calendar_id = cls.calendar

        # source (condition) time type
        cls.day_wet = cls.env['hr.work.entry.type'].create({
            'name': 'Test Day Type',
            'code': 'TESTDAY',
            'request_unit': 'day',
            'requires_allocation': False,
            'count_as': 'absence',
        })
        # target (output) time type after reclassification
        cls.other_day_wet = cls.env['hr.work.entry.type'].create({
            'name': 'Reclassified Day Type',
            'code': 'TESTDAY2',
            'request_unit': 'day',
            'requires_allocation': False,
            'count_as': 'absence',
        })

        cls.comp_wet = cls.env['hr.work.entry.type'].create({
            'name': 'Compensatory Leave',
            'code': 'COMPDAY',
            'request_unit': 'day',
            'requires_allocation': True,
            'count_as': 'absence',
        })

        cls.employee = cls.env['hr.employee'].create({
            'name': 'Test Employee',
            'tz': 'UTC',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
        })

    def setUp(self):
        super().setUp()
        # disable any pre-existing time rules and create a fresh one per test
        self.env['hr.time.rule'].search([]).write({'active': False})
        self.time_rule = self.env['hr.time.rule'].create({
            'name': 'Reclassify day leave',
            'condition_work_entry_type_ids': [(4, self.day_wet.id)],
            'work_entry_type_id': self.other_day_wet.id,
            # 'day' mode = fixed threshold (not schedule-based); 0.0 means any leave > 0h fires
            'working_hours_mode': 'day',
            'expected_hours': 0.0,
        })

    def _make_day_leave(self, date_from, date_to, wet=None, employee=None):
        """Create a validated day-unit leave with exact timestamps."""
        wet = wet or self.day_wet
        employee = employee or self.employee
        return self.env['hr.leave'].with_context(
            tracking_disable=True,
            mail_activity_automation_skip=True,
            leave_skip_date_check=True,
            leave_fast_create=True,
            leave_skip_state_check=True,
            leave_skip_date_from_to_computation=True,
        ).sudo().create({
            'employee_id': employee.id,
            'work_entry_type_id': wet.id,
            'date_from': date_from,
            'date_to': date_to,
            'request_date_from': date_from.date(),
            'request_date_to': date_to.date(),
            'state': 'validate',
        })

    def test_day_leave_reclassified_in_place(self):
        """A day-unit leave spanning the lunch break is reclassified to the output WET.
        """
        # Jan 3 2022 = Monday; 8:00-16:00 spans the 12:00-13:00 lunch gap
        df = datetime(2022, 1, 3, 8, 0)
        dt = datetime(2022, 1, 3, 16, 0)
        source = self._make_day_leave(df, dt)

        self.assertEqual(
            source.work_entry_type_id, self.other_day_wet,
            "Source leave must be reclassified to the rule's output WET",
        )
        self.assertEqual(
            source.time_rule_id, self.time_rule,
            "Source leave must reference the firing rule",
        )
        self.assertTrue(
            source.time_rule_id,
            "time_rule_id must be set after in-place reclassification",
        )
        self.assertEqual(source.date_from, df, "date_from must be unchanged")
        self.assertEqual(
            source.date_to, datetime(2022, 1, 3, 12, 0),
            "source trimmed to end of morning block (lunch gap excluded)",
        )

        # afternoon block reclassified as a separate output record
        afternoon_output = self.env['hr.leave'].search([
            ('source_leave_id', '=', source.id),
            ('work_entry_type_id', '=', self.other_day_wet.id),
        ])
        self.assertEqual(len(afternoon_output), 1, "One afternoon output record must exist")
        self.assertEqual(afternoon_output.date_from, datetime(2022, 1, 3, 13, 0),
                         "Afternoon output starts after lunch gap")
        self.assertEqual(afternoon_output.date_to, dt,
                         "Afternoon output ends at original leave end")

    def test_day_leave_grants_allocation(self):
        """A day leave fires a rule that also grants a compensatory allocation.

        One 8h working-day leave with rate=1.0 should produce exactly 1 compensatory day.
        The calendar has 08:00-12:00 + 13:00-17:00 = 8 scheduled hours, so the leave must
        span the full wall-clock day (08:00-17:00, including the lunch gap) to capture all
        8 scheduled hours after the pipeline clips to work intervals.
        """
        self.time_rule.write({
            'leave_compensation_rate': 1.0,
            'allocation_type_id': self.comp_wet.id,
        })

        # full wall-clock day: 08:00-17:00 clips to 08:00-12:00 + 13:00-17:00 = 8 scheduled hours
        self._make_day_leave(
            datetime(2022, 1, 3, 8, 0),
            datetime(2022, 1, 3, 17, 0),
        )

        alloc = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', self.employee.id),
            ('work_entry_type_id', '=', self.comp_wet.id),
        ], limit=1)
        self.assertTrue(alloc, "A compensatory allocation must be created")
        self.assertAlmostEqual(
            alloc.number_of_days, 1.0, places=5,
            msg="Exactly 1 compensatory day should be granted for one working day",
        )

    def test_half_day_leave_reclassified_in_full(self):
        """A half-day leave is reclassified atomically — the full 4h span, not a slice.

        The pipeline must treat the half-day as an atomic unit and not attempt
        any sub-day splitting.
        """
        half_day_wet = self.env['hr.work.entry.type'].create({
            'name': 'Test Half-Day Type',
            'code': 'TESTHALF',
            'request_unit': 'half_day',
            'requires_allocation': False,
            'count_as': 'absence',
        })
        out_wet = self.env['hr.work.entry.type'].create({
            'name': 'Reclassified Half-Day',
            'code': 'TESTHALF2',
            'request_unit': 'half_day',
            'requires_allocation': False,
            'count_as': 'absence',
        })
        self.env['hr.time.rule'].create({
            'name': 'Reclassify half-day leave',
            'condition_work_entry_type_ids': [(4, half_day_wet.id)],
            'work_entry_type_id': out_wet.id,
            'working_hours_mode': 'day',
            'expected_hours': 0.0,
        })

        # morning half-day: 8:00-12:00 = 4h
        df = datetime(2022, 1, 3, 8, 0)
        dt = datetime(2022, 1, 3, 12, 0)
        source = self._make_day_leave(df, dt, wet=half_day_wet)

        self.assertEqual(
            source.work_entry_type_id, out_wet,
            "Half-day leave must be reclassified to the output WET",
        )
        self.assertTrue(source.time_rule_id)
        self.assertAlmostEqual(
            (source.date_to - source.date_from).total_seconds() / 3600,
            4.0, places=5,
            msg="Full 4h half-day span must be reclassified; no sub-day splitting",
        )
        self.assertEqual(source.date_from, df, "date_from must be unchanged")
        self.assertEqual(source.date_to, dt, "date_to must be unchanged")

    def test_weekly_rule_multi_day_leave_no_duplicate_remainder(self):
        """A week-long leave cut by a weekly rule is not duplicated by remainders.

        Mon-Fri leave of 5 x 8h, the rule fires above 16h per week: the source keeps Monday and
        Tuesday, Wednesday to Friday become outputs of 8h each. As absences are clipped to the
        schedule, Monday and Tuesday are two segments, both kept by the source: no remainder
        may be created for Tuesday.
        """
        calendar = self.env['resource.calendar'].create({
            'name': '40h/week UTC continuous',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': 8, 'hour_to': 16})
                for wd in ['0', '1', '2', '3', '4']
            ],
        })
        self.employee.resource_calendar_id = calendar
        self.day_wet.request_unit = 'half_day'
        self.other_day_wet.request_unit = 'half_day'
        self.time_rule.write({
            'working_hours_mode': 'week',
            'expected_hours': 16.0,
        })
        source = self.env['hr.leave'].with_context(
            tracking_disable=True,
            mail_activity_automation_skip=True,
            leave_skip_date_check=True,
        ).create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.day_wet.id,
            'request_date_from': '2022-01-03',
            'request_date_to': '2022-01-07',
        })
        source.action_approve()

        self.assertEqual(source.work_entry_type_id, self.day_wet)
        self.assertEqual(source.date_from, datetime(2022, 1, 3, 8, 0))
        self.assertEqual(source.date_to, datetime(2022, 1, 5, 8, 0))
        self.assertAlmostEqual(source.number_of_hours, 16.0)
        self.assertAlmostEqual(source.number_of_days, 2.0)
        outputs = source.output_leave_ids.sorted('date_from')
        self.assertFalse(
            outputs.filtered(lambda leave: not leave.time_rule_id),
            "Monday and Tuesday are covered by the source, no remainder expected",
        )
        self.assertEqual(len(outputs), 3)
        self.assertEqual(outputs.work_entry_type_id, self.other_day_wet)
        self.assertEqual(outputs.mapped('date_from'), [
            datetime(2022, 1, 5, 8, 0), datetime(2022, 1, 6, 8, 0), datetime(2022, 1, 7, 8, 0),
        ])
        for output in outputs:
            self.assertAlmostEqual(output.number_of_hours, 8.0)
            self.assertAlmostEqual(output.number_of_days, 1.0)

    def test_output_duration_ignores_source_resource_leave(self):
        """The duration of a time rule output does not deduct the resource leave of its source.

        The outputs are created while the resource leave of the source still spans its original
        dates (it is only recreated afterwards), their duration must not depend on when it is
        computed.
        """
        self.time_rule.active = False
        source = self._make_day_leave(datetime(2022, 1, 3, 8, 0), datetime(2022, 1, 7, 17, 0))
        source._create_resource_leave()
        Leave = self.env['hr.leave'].sudo().with_context(**self.env['hr.leave']._time_rule_write_ctx)
        output = Leave.create(self.time_rule._get_output_leave_vals(
            self.employee, self.time_rule, datetime(2022, 1, 5, 8, 0), datetime(2022, 1, 5, 17, 0), source,
        ))
        self.assertAlmostEqual(output.number_of_hours, 8.0)
        self.assertAlmostEqual(output.number_of_days, 1.0)

    def test_leave_dates_change_computes_credits_again(self):
        """Changing the dates of a validated leave credits it for its new dates.

        This holds even when the rule that made the leave gives it back as it is.
        """
        # the output is a leave of the condition type, so the rule takes it again on each run
        self.time_rule.write({
            'work_entry_type_id': self.day_wet.id,
            'leave_compensation_rate': 1.0,
            'allocation_type_id': self.comp_wet.id,
        })
        # Monday morning: 4 scheduled hours
        leave = self._make_day_leave(datetime(2022, 1, 3, 8, 0), datetime(2022, 1, 3, 12, 0))
        alloc = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', self.employee.id),
            ('work_entry_type_id', '=', self.comp_wet.id),
        ])
        self.assertAlmostEqual(alloc.number_of_days, 0.5, places=5, msg="4h / 8h")

        leave.with_context(leave_skip_state_check=True, leave_skip_date_check=True).write({
            'date_to': datetime(2022, 1, 3, 17, 0),
        })
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 1.0, places=5, msg="8h / 8h")

    def _credits(self, employee):
        """Return the days allocated to ``employee``, by code of time type."""
        self.env.invalidate_all()
        days = defaultdict(float)
        for allocation in self.env['hr.leave.allocation'].sudo().search([('employee_id', '=', employee.id)]):
            days[allocation.work_entry_type_id.code] += allocation.number_of_days
        return {code: round(total, 5) for code, total in days.items() if round(total, 5)}

    def test_reevaluation_matches_first_evaluation(self):
        """Running the rules again on a day, or with another leave of the day, gives the credits of a first
        evaluation.

        The credits only depend on the leaves of the day, not on how many times the rules ran.
        """
        self.time_rule.active = False
        Rule = self.env['hr.time.rule']
        WorkEntryType = self.env['hr.work.entry.type']
        over_wet = WorkEntryType.create({
            'name': 'Over Time', 'code': 'OVERDAY',
            'request_unit': 'day', 'requires_allocation': False, 'count_as': 'absence',
        })
        second_wet = WorkEntryType.create({
            'name': 'Second Time', 'code': 'SECDAY',
            'request_unit': 'day', 'requires_allocation': False, 'count_as': 'absence',
        })
        second_comp_wet = WorkEntryType.create({
            'name': 'Second Rest', 'code': 'SCOMPDAY',
            'request_unit': 'day', 'requires_allocation': True, 'count_as': 'absence',
        })

        def make_over_time_rule(**vals):
            # the leave hours beyond 4h a day become over time
            Rule.create({
                'name': 'Over Time Rule',
                'sequence': 10,
                'working_hours_mode': 'day',
                'expected_hours': 4,
                'condition_work_entry_type_ids': [self.day_wet.id],
                'work_entry_type_id': over_wet.id,
                'leave_compensation_rate': 1.0,
                'allocation_type_id': self.comp_wet.id,
                **vals,
            })

        def make_credited_over_time_rule(sequence, allocation_type):
            # its condition is its output type: it takes the over time of the earlier rules again
            Rule.create({
                'name': 'Credited Over Time Rule',
                'sequence': sequence,
                'working_hours_mode': 'day',
                'expected_hours': 0,
                'condition_work_entry_type_ids': [over_wet.id],
                'work_entry_type_id': over_wet.id,
                'leave_compensation_rate': 1.0,
                'allocation_type_id': allocation_type.id,
            })

        def make_second_time_rule(sequence, expected_hours, allocation_type=None):
            credit_vals = {'leave_compensation_rate': 1.0, 'allocation_type_id': allocation_type.id} if allocation_type else {}
            Rule.create({
                'name': 'Second Time Rule',
                'sequence': sequence,
                'working_hours_mode': 'day',
                'expected_hours': expected_hours,
                'condition_work_entry_type_ids': [over_wet.id],
                'work_entry_type_id': second_wet.id,
                **credit_vals,
            })

        def chained_rules():
            make_over_time_rule()
            # the over time beyond 1h a day becomes second time, with a credit of its own
            make_second_time_rule(20, 1, second_comp_wet)

        def rule_matching_its_output():
            # only the first hour of over time a day is credited
            make_over_time_rule(allocation_type_id=False)
            make_second_time_rule(20, 1)
            make_credited_over_time_rule(30, self.comp_wet)

        def rule_without_type_before_rule_matching_its_output():
            make_over_time_rule()
            Rule.create({
                'name': 'Rule Without Type',
                'sequence': 15,
                'working_hours_mode': 'day',
                'expected_hours': 0,
                'condition_work_entry_type_ids': [over_wet.id],
                'leave_compensation_rate': 1.0,
                'allocation_type_id': second_comp_wet.id,
            })
            make_credited_over_time_rule(20, second_comp_wet)

        def later_rule_taking_over_rule_matching_its_output():
            make_over_time_rule(allocation_type_id=False)
            make_credited_over_time_rule(20, self.comp_wet)
            # the over time beyond 2h a day becomes second time
            make_second_time_rule(30, 2)

        rule_cases = {
            'chained rules': chained_rules,
            'rule matching its output': rule_matching_its_output,
            'rule without type before a rule matching its output': rule_without_type_before_rule_matching_its_output,
            'later rule taking over a rule matching its output': later_rule_taking_over_rule_matching_its_output,
        }
        # Monday: 8 scheduled hours of leave
        day_start, day_end = datetime(2022, 1, 3, 8, 0), datetime(2022, 1, 3, 17, 0)
        for rule_case, make_rules in rule_cases.items():
            for change in ('run again', 'second leave'):
                with self.subTest(rules=rule_case, change=change), closing(self.env.cr.savepoint()):
                    make_rules()
                    if change == 'run again':
                        self._make_day_leave(day_start, day_end)
                        # as when another record of the day changes
                        self.env['hr.leave']._process_time_rules_for(
                            [(self.employee, date(2022, 1, 3), date(2022, 1, 3))], rule_period='day',
                        )
                    else:
                        self._make_day_leave(day_start, datetime(2022, 1, 3, 12, 0))
                        self._make_day_leave(datetime(2022, 1, 3, 13, 0), day_end)

                    first_employee = self.env['hr.employee'].create({
                        'name': 'First Evaluation Employee',
                        'tz': 'UTC',
                        'date_version': '2020-01-01',
                        'contract_date_start': '2020-01-01',
                    })
                    self._make_day_leave(day_start, day_end, employee=first_employee)
                    self.assertEqual(self._credits(self.employee), self._credits(first_employee))
