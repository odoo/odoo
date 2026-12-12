# Part of Odoo. See LICENSE file for full copyright and licensing details.

import unittest
from datetime import date, datetime, timedelta

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, freeze_time


@tagged('-at_install', 'post_install', 'work_entry_pipeline', 'time_rule_pipeline')
class TestTimeRulePipeline(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')

        cls.calendar = cls.env['resource.calendar'].create({
            'name': '40h/week',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                for wd in ['0', '1', '2', '3', '4']
                for h in [8, 13]
            ],
        })
        cls.env.company.resource_calendar_id = cls.calendar
        cls.flex_calendar = cls.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })
        # the time rules see the attendances as Work
        cls.att_type = cls.env.ref('hr_work_entry.generic_work_entry_type_attendance')
        cls.overtime_type = cls.env.ref('hr_work_entry.l10n_us_work_entry_type_overtime')

        # Disable all data-file time rules so tests are self-contained.
        cls.env['hr.time.rule'].search([]).write({'active': False})
        cls.time_rule = cls.env['hr.time.rule'].create({
            'name': 'Test Schedule Rule',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'work_entry_type_id': cls.overtime_type.id,
            'condition_work_entry_type_ids': [cls.att_type.id],
        })

        # paid from the schedule and the time off written by the time rules on the attendances
        cls.cal_emp = cls.env['hr.employee'].create({
            'name': 'Cal Employee',
            'tz': 'UTC',
            'work_entry_source': 'attendance',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3500,
        })
        cls.cal_version = cls.cal_emp.version_id

        cls.flex_emp = cls.env['hr.employee'].create({
            'name': 'Flex Employee',
            'tz': 'UTC',
            'work_entry_source': 'attendance',
            'resource_calendar_id': cls.flex_calendar.id,
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3000,
        })
        cls.flex_version = cls.flex_emp.version_id

    def _check_work_entries(self, entries, expected):
        entries = sorted(entries, key=lambda v: (v['date'], v['work_entry_type_id'].code))
        expected = sorted(expected, key=lambda e: (e[0], e[2].code))
        self.assertEqual(len(entries), len(expected),
                         f"Expected {len(expected)} entries, got {len(entries)}: "
                         f"{[(v['date'], v['duration'], v['work_entry_type_id'].code) for v in entries]}")
        for entry, (exp_date, exp_dur, exp_type) in zip(entries, expected):
            self.assertEqual(entry['date'], exp_date)
            self.assertAlmostEqual(entry['duration'], exp_dur, places=5)
            self.assertEqual(entry['work_entry_type_id'].code, exp_type.code)

    def _leaves_hours(self, leaves):
        return sum((leave.date_to - leave.date_from).total_seconds() / 3600 for leave in leaves)


    # Public holiday interaction TODO: public holiday cases needs a second look
    def _make_public_holiday(self, date_from, date_to, work_entry_type):
        """Create a global resource.calendar.leaves (no resource, no calendar) absence leave."""
        return self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'calendar_id': False,
            'company_id': self.env.company.id,
            'resource_id': False,
            'date_from': date_from,
            'date_to': date_to,
            'count_as': 'absence',
            'work_entry_type_id': work_entry_type.id,
        })

    def test_no_overtime_public_holiday(self):

        public_type = self.env['hr.work.entry.type'].create({
            'name': 'Public Holiday', 'code': 'PUBTEST', 'count_as': 'absence',
        })
        # Monday 2022-12-26, full UTC day
        self._make_public_holiday(
            datetime(2022, 12, 26, 0, 0, 0), datetime(2022, 12, 26, 23, 59, 59), public_type,
        )
        vals = self.cal_version.generate_work_entries(date(2022, 12, 26), date(2022, 12, 26))
        self._check_work_entries(vals, [
            (date(2022, 12, 26), 8, public_type),
        ])


    def test_public_holiday_intuitive_with_timing_rule(self):
        """No-threshold timing rule scoped only to public holidays captures all 14h attendance as PH-worked type."""
        ph_worked_type = self.env['hr.work.entry.type'].create({
            'name': 'Public Holiday Worked', 'code': 'PHWORK', 'requires_allocation': False,
        })
        # disable the main time rule on public holidays so it does not also fire.
        self.time_rule.apply_on_public_holidays = False
        self.env['hr.time.rule'].create({
            'name': 'Public Holiday Timing',
            'working_hours_mode': 'day',
            'expected_hours': 0.0,
            'timing_start': 0.0,
            'timing_stop': 24.0,
            'apply_monday': False,
            'apply_tuesday': False,
            'apply_wednesday': False,
            'apply_thursday': False,
            'apply_friday': False,
            'apply_saturday': False,
            'apply_sunday': False,
            'apply_on_public_holidays': True,
            'work_entry_type_id': ph_worked_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })
        public_type = self.env['hr.work.entry.type'].create({
            'name': 'Public Holiday', 'code': 'PUBTEST', 'count_as': 'absence',
        })
        self._make_public_holiday(
            datetime(2022, 12, 26, 0, 0, 0), datetime(2022, 12, 26, 23, 59, 59), public_type,
        )
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 26, 6),
            'check_out': datetime(2022, 12, 26, 20),  # 14h
        })
        vals = self.cal_version.generate_work_entries(date(2022, 12, 26), date(2022, 12, 26))

        # all 14h captured as PH-worked.
        self._check_work_entries(vals, [
            (date(2022, 12, 26), 14, ph_worked_type),
        ])


    def test_output_attendance_counts_in_overtime(self):

        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),
        })
        start = datetime(2022, 12, 12, 0, 0)
        stop = datetime(2022, 12, 12, 23, 59, 59)
        data = self.cal_emp.get_attendance_data_by_employee(start, stop)
        self.assertAlmostEqual(data[self.cal_emp.id]['overtime_hours'], 6.0, places=5,
                               msg="6h excess should show in overtime_hours")


    # Rule with no work_entry_type_id : detect excess but produce no output
    def test_no_output_when_rule_has_no_work_entry_type(self):

        self.time_rule.work_entry_type_id = False
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),  # 14h, 6h excess vs 8h schedule
        })
        vals = self.cal_version.generate_work_entries(date(2022, 12, 12), date(2022, 12, 12))
        # No work_entry_type_id -> no output; only the schedule gives the 8h
        self._check_work_entries(vals, [
            (date(2022, 12, 12), 8, self.att_type),
        ])


    def test_deficit_rule_break(self):
        """The rules see the break at the end of the attendance: 08:00-17:00 with a 2h break on an
        8h day misses 16:00-17:00, in the schedule, so that payroll deducts it."""
        gap_type = self.env['hr.work.entry.type'].create({
            'name': 'Under Time', 'code': 'DEFTEST', 'count_as': 'absence', 'requires_allocation': False,
        })
        self.time_rule.write({
            'threshold_operator': 'less_than',
            'work_entry_type_id': gap_type.id,
        })
        att = self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 17),
            'break_duration': 2,
        })
        output = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertRecordValues(output, [{
            'work_entry_type_id': gap_type.id,
            'attendance_id': att.id,
            'date_from': datetime(2022, 12, 12, 16),
            'date_to': datetime(2022, 12, 12, 17),
        }])
        vals = self.cal_version.generate_work_entries(date(2022, 12, 12), date(2022, 12, 12))
        self._check_work_entries(vals, [
            (date(2022, 12, 12), 7, self.att_type),
            (date(2022, 12, 12), 1, gap_type),
        ])

    def test_deficit_rule_absence_day(self):
        """The technical attendance of a day without attendance (absence cron) has no duration:
        the deficit rule still evaluates its day and writes the expected hours as time off."""
        gap_type = self.env['hr.work.entry.type'].create({
            'name': 'Under Time', 'code': 'DEFTEST', 'count_as': 'absence', 'requires_allocation': False,
        })
        self.time_rule.write({
            'threshold_operator': 'less_than',
            'work_entry_type_id': gap_type.id,
        })
        # as created by hr.attendance._cron_absence_detection, at the start of the first shift
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 8),
            'in_mode': 'technical',
            'out_mode': 'technical',
            'state': 'validated',
        })
        outputs = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertAlmostEqual(self._leaves_hours(outputs), 8.0, places=5,
                               msg="The deficit covers the 8 expected hours of the day")
        self.assertEqual(outputs.work_entry_type_id, gap_type)

    def test_deficit_rule_flexible_with_hours_target(self):
        """A flexible schedule with hours targets expects its average day, without hours: 4h worked
        out of 7.6h, the 3.6h missing follow the check out, as on a schedule by duration."""
        gap_type = self.env['hr.work.entry.type'].create({
            'name': 'Under Time', 'code': 'DEFTEST', 'count_as': 'absence', 'requires_allocation': False,
        })
        self.time_rule.write({
            'threshold_operator': 'less_than',
            'work_entry_type_id': gap_type.id,
        })
        self.flex_calendar.write({'hours_per_day': 7.6, 'hours_per_week': 38})
        att = self.env['hr.attendance'].create({
            'employee_id': self.flex_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 12),
        })
        output = self.env['hr.leave'].search([
            ('employee_id', '=', self.flex_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertRecordValues(output, [{
            'work_entry_type_id': gap_type.id,
            'attendance_id': att.id,
            'date_from': datetime(2022, 12, 12, 12),
        }])
        self.assertAlmostEqual(self._leaves_hours(output), 3.6, places=4)


    def test_weekly_aggregate_overtime(self):

        self.time_rule.active = False
        weekly_rule = self.env['hr.time.rule'].create({
            'name': 'Weekly OT',
            'working_hours_mode': 'week',
            'expected_hours': 16.0,  # expect 16h/week
            'work_entry_type_id': self.overtime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })

        # Two days x 9h = 18h total for the week -> 2h overtime
        self.env['hr.attendance'].create([
            {
                'employee_id': self.cal_emp.id,
                'check_in': datetime(2022, 12, 12, 8),   # Monday
                'check_out': datetime(2022, 12, 12, 17),  # 9h
            },
            {
                'employee_id': self.cal_emp.id,
                'check_in': datetime(2022, 12, 13, 8),   # Tuesday
                'check_out': datetime(2022, 12, 13, 17),  # 9h
            },
        ])
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
            ('time_rule_id', '=', weekly_rule.id),
        ])
        self.assertEqual(len(output_atts), 1)
        self.assertAlmostEqual(self._leaves_hours(output_atts), 2.0, places=5,
                               msg="2h excess over the 16h weekly limit")


    def test_apply_attendance_output_returns_result(self):
        """Applying the output returns the created time off."""
        att = self.env['hr.attendance'].with_context(skip_time_rules=True).create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),
        })
        excess, deficit, active_iv = self.time_rule._evaluate_rules(
            att, datetime(2022, 12, 12), datetime(2022, 12, 12, 23, 59, 59))
        result = self.time_rule._apply_attendance_output(excess, deficit, active_iv=active_iv)
        self.assertEqual(result._name, 'hr.leave')
        self.assertEqual(len(result), 1)
        self.assertEqual(result.attendance_id, att)
        self.assertEqual(result.time_rule_id, self.time_rule)
        self.assertEqual(result.work_entry_type_id, self.overtime_type)

    def test_refuse_attendance_refuses_outputs_and_reverses_credits(self):
        """Refusing a source attendance deletes its outputs and reverses their credits."""
        comp_type = self.env['hr.work.entry.type'].create({
            'name': 'Compensatory Rest',
            'code': 'COMPREFUSE',
            'requires_allocation': True,
            'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })
        self.time_rule.write({
            'leave_compensation_rate': 0.5,
            'allocation_type_id': comp_type.id,
        })
        # 14h on an 8h day: the 6h excess (14:00-20:00) is an output time off
        att = self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),
        })
        outputs = att.related_leave_ids
        self.assertEqual(outputs.work_entry_type_id, self.overtime_type)
        allocation = self.env['hr.leave.allocation'].sudo().search([
            ('employee_id', '=', self.cal_emp.id),
            ('work_entry_type_id', '=', comp_type.id),
        ])
        self.assertAlmostEqual(allocation.number_of_days, 0.375, places=5)
        self.assertAlmostEqual(self.cal_emp.total_overtime, 6, places=5)

        att.action_refuse()

        self.assertFalse(outputs.exists())
        self.assertFalse(att.related_leave_ids)
        self.assertAlmostEqual(allocation.number_of_days, 0, places=5)
        self.cal_emp.invalidate_recordset(['total_overtime'])
        self.assertAlmostEqual(self.cal_emp.total_overtime, 0, places=5)
        vals = self.cal_version.generate_work_entries(date(2022, 12, 12), date(2022, 12, 12))
        self.assertNotIn(self.overtime_type, [v['work_entry_type_id'] for v in vals])


    def test_reference_calendar_fires_for_fully_flexible_employee(self):
        """calendar_source='reference' must fire even for employees with no own schedule.
        """
        ref_calendar = self.env['resource.calendar'].create({
            'name': '8h Reference',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                for wd in ['0', '1', '2', '3', '4']
                for h in [8, 13]
            ],
        })
        self.time_rule.active = False
        ot_type = self.env['hr.work.entry.type'].create({
            'name': 'Flex OT', 'code': 'FLXOT',
        })
        self.env['hr.time.rule'].create({
            'name': 'Reference Rule for Flex Emp',
            'calendar_source': 'reference',
            'resource_calendar_id': ref_calendar.id,
            'quantity_period': 'day',
            'work_entry_type_id': ot_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })
        # flex_emp has no own schedule; works 10h - 2h above the 8h reference baseline.
        self.env['hr.attendance'].create({
            'employee_id': self.flex_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 18),  # 10h
        })
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.flex_emp.id),
            ('work_entry_type_id', '=', ot_type.id),
        ])
        self.assertTrue(output_atts,
                        "reference-calendar rule must fire for fully-flexible employee")
        total_ot = self._leaves_hours(output_atts)
        self.assertAlmostEqual(total_ot, 2.0, places=4,
                               msg="2h excess above 8h reference baseline expected")


    def test_sequential_r2_targets_r1_excess(self):
        """R2 (condition=[OT]) fires on R1's 6h OT output, reclassifying the top 3h as DoubleOT."""
        double_ot_type = self.env['hr.work.entry.type'].create({
            'name': 'Double Overtime', 'code': 'DBLOT2',
        })
        self.env['hr.time.rule'].create({
            'name': 'Double OT Rule',
            'sequence': self.time_rule.sequence + 10,
            'working_hours_mode': 'day',
            'expected_hours': 3.0,
            'work_entry_type_id': double_ot_type.id,
            'condition_work_entry_type_ids': [self.overtime_type.id],
        })
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),  # 14h -> 6h OT -> top 3h DoubleOT
        })
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ], order='date_from')
        self.assertEqual(len(output_atts), 2, "R1 produces OT(3h); R2 reclassifies the top 3h as DoubleOT")
        ot_att = output_atts.filtered(lambda a: a.work_entry_type_id == self.overtime_type)
        dbl_att = output_atts.filtered(lambda a: a.work_entry_type_id == double_ot_type)
        self.assertTrue(ot_att, "R1 must produce an OT output record")
        self.assertTrue(dbl_att, "R2 must produce a DoubleOT output record")
        ot_hours = self._leaves_hours(ot_att)
        dbl_hours = self._leaves_hours(dbl_att)
        self.assertAlmostEqual(ot_hours, 3.0, places=4, msg="OT output must be 3h (6h excess - 3h threshold)")
        self.assertAlmostEqual(dbl_hours, 3.0, places=4, msg="DoubleOT output must be 3h (top 3h of the 6h excess)")


    def test_employer_tolerance_expected_hours(self):
        """employer_tolerance applies to expected_hours rules (no calendar_source).
        """
        self.time_rule.active = False
        ot_type = self.env['hr.work.entry.type'].create({
            'name': 'OT Tol EH', 'code': 'OTTOLEH',
        })
        rule = self.env['hr.time.rule'].create({
            'name': 'Expected Hours Tolerance Exceed',
            'working_hours_mode': 'day',
            'expected_hours': 8.0,
            'employer_tolerance': 0.5,
            'work_entry_type_id': ot_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })

        def _ot_atts(check_in, check_out):
            return self.env['hr.attendance'].create({
                'employee_id': self.cal_emp.id,
                'check_in': check_in,
                'check_out': check_out,
            })

        # 8.3h worked: 0.3h excess < 0.5h employer_tolerance → no overtime
        att1 = _ot_atts(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 16, 18))
        output1 = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('work_entry_type_id', '=', ot_type.id),
        ])
        self.assertFalse(output1, "0.3h excess < 0.5h employer_tolerance → no overtime")

        att1.with_context(skip_time_rules=True).unlink()

        # 9h worked: 1h excess > 0.5h employer_tolerance → overtime created
        _ot_atts(datetime(2022, 12, 19, 8), datetime(2022, 12, 19, 17))
        output2 = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('work_entry_type_id', '=', ot_type.id),
        ])
        self.assertTrue(output2, "1h excess > 0.5h employer_tolerance → overtime expected")
        rule.active = False


    def test_pure_timing_window_no_threshold(self):

        self.time_rule.active = False
        self.env['hr.time.rule'].create({
            'name': 'Night Shift Premium',
            'working_hours_mode': 'day',
            'expected_hours': 0.0,  # has_threshold=False: skip comparison, all windowed = excess
            'timing_start': 0.0,
            'timing_stop': 6.0,
            'work_entry_type_id': self.overtime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })
        # Mon 22:00 -> Tue 04:00 (6h total): Tue window [00:00-06:00] captures [00:00-04:00] = 4h
        self.env['hr.attendance'].create({
            'employee_id': self.flex_emp.id,
            'check_in': datetime(2022, 12, 12, 22),
            'check_out': datetime(2022, 12, 13, 4),
        })
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.flex_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertEqual(len(output_atts), 1)
        self.assertAlmostEqual(self._leaves_hours(output_atts), 4.0, places=5,
                               msg="4h in [Tue 00:00-04:00] is excess with no threshold check")


    def test_deficit_no_wet_still_deducts_allocation(self):
        """undertime rule without output WET still deducts from an existing allocation."""
        comp_type = self.env['hr.work.entry.type'].create({
            'name': 'Flexi No WET', 'code': 'FLEXNOWET',
            'requires_allocation': True,
            'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })
        allocation = self.env['hr.leave.allocation'].sudo().create({
            'employee_id': self.cal_emp.id,
            'work_entry_type_id': comp_type.id,
            'number_of_days': 10.0,
            'state': 'confirm',
        })
        allocation.action_approve()
        self.time_rule.write({
            'threshold_operator': 'less_than',
            'work_entry_type_id': False,
            'leave_compensation_rate': 1.0,
            'allocation_type_id': comp_type.id,
        })
        # 4h worked on an 8h day -> 4h deficit -> 4h / 8h_per_day = 0.5 days deducted
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 12),
        })
        allocation.invalidate_recordset()
        self.assertAlmostEqual(
            allocation.number_of_days, 9.5, places=5,
            msg="10 - 0.5 (4h deficit / 8h per day) = 9.5 days remaining",
        )


    def test_multiple_deficit_rules_least_consequent_wins(self):
        """Two deficit rules: lowest-sequence (3h deficit) wins; second rule (5h deficit) is suppressed."""
        gap_type_a = self.env['hr.work.entry.type'].create({
            'name': 'Undertime A', 'code': 'DEFA', 'count_as': 'absence', 'requires_allocation': False,
        })
        gap_type_b = self.env['hr.work.entry.type'].create({
            'name': 'Undertime B', 'code': 'DEFB', 'count_as': 'absence', 'requires_allocation': False,
        })
        self.time_rule.write({
            'threshold_operator': 'less_than',
            'work_entry_type_id': gap_type_a.id,
            'sequence': 10,
        })
        self.env['hr.time.rule'].create({
            'name': 'Deficit B',
            'threshold_operator': 'less_than',
            'working_hours_mode': 'day',
            'expected_hours': 10.0,
            'work_entry_type_id': gap_type_b.id,
            'condition_work_entry_type_ids': [self.att_type.id],
            'sequence': 20,
        })
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 13),  # 5h
        })
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertEqual(len(output_atts), 1,
                         "Only the lowest-sequence deficit rule should produce an output")
        self.assertEqual(output_atts.work_entry_type_id, gap_type_a)
        self.assertAlmostEqual(self._leaves_hours(output_atts), 3.0, places=5)


    def _make_working_time_leave(self, date_from, date_to):
        wt_type = self.env['hr.work.entry.type'].create({
            'name': 'Training Day', 'code': f'TRAIN{date_from.day}', 'requires_allocation': False,
            'count_as': 'working_time',
            'request_unit': 'hour',
            'sequence': 10,  # beats source/remainder rcls (default seq=25)
        })
        leave = self.env['hr.leave'].with_context(
            leave_fast_create=True,
            leave_skip_date_from_to_computation=True,
            leave_skip_state_check=True,
        ).sudo().create({
            'employee_id': self.cal_emp.id,
            'work_entry_type_id': wt_type.id,
            'date_from': date_from,
            'date_to': date_to,
            'request_date_from': date_from.date(),
            'request_date_to': date_to.date(),
            'state': 'validate',
        })
        return leave, wt_type

    def test_working_time_leave_before_attendance_overlapping(self):
        _, wt_type = self._make_working_time_leave(
            datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 17),
        )

        # must not raise despite overlapping working_time leave already existing.
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),  # 14h
        })
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ])
        ot_duration = self._leaves_hours(output_atts)
        self.assertAlmostEqual(ot_duration, 6.0, places=5,
                               msg="working_time leave does not reduce the time rule's expected hours")

        vals = self.cal_version.generate_work_entries(date(2022, 12, 12), date(2022, 12, 12))

        # the working time leave replaces the schedule and wins over the 14:00-17:00 of the OT output
        self._check_work_entries(vals, [
            (date(2022, 12, 12), 9, wt_type),
            (date(2022, 12, 12), 3, self.overtime_type),
        ])

    def _ot_hours_on_day(self, employee, day):
        """Sum of output time off hours whose date_from falls on `day` (datetime.date)."""
        day_start = datetime.combine(day, datetime.min.time())
        day_end = day_start + timedelta(days=1)
        atts = self.env['hr.leave'].search([
            ('employee_id', '=', employee.id),
            ('time_rule_id', '!=', False),
            ('date_from', '>=', day_start),
            ('date_from', '<', day_end),
        ])
        return self._leaves_hours(atts)


    def test_public_holiday_update_after_time_rule_output(self):
        """Regression: updating a PH when OT output attendances exist must not crash."""
        public_type = self.env['hr.work.entry.type'].create({
            'name': 'Public Holiday', 'code': 'PHUPDATE', 'count_as': 'absence',
        })
        # Monday 2022-12-12: employee works 14h -> 6h overtime output leave created
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 6),
            'check_out': datetime(2022, 12, 12, 20),
        })
        output_before = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertEqual(len(output_before), 1,
                         "Overtime output time off should exist before PH update")

        # Create a public holiday on that same day, then update it
        ph = self._make_public_holiday(
            datetime(2022, 12, 12, 0, 0, 0), datetime(2022, 12, 12, 23, 59, 59), public_type,
        )
        ph.write({'name': 'Updated Holiday'})   # this must not raise


    def test_overtime_duration_precision(self):
        # 5-second overtime must not be truncated by pipeline or generate_work_entries.
        self.time_rule.write({'active': False})
        self.env['hr.time.rule'].create({
            'name': 'Precision Rule 9h',
            'working_hours_mode': 'day',
            'expected_hours': 9.0,
            'work_entry_type_id': self.overtime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })

        att = self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 1, 3, 8, 0, 0),
            'check_out': datetime(2022, 1, 3, 17, 0, 5),
        })

        expected_ot_hours = 5 / 3600  # 0.001388..

        # pipeline output: the attendance is unchanged; the OT time off holds the 5-second tail
        ot_atts = att.related_leave_ids.filtered(
            lambda a: a.work_entry_type_id == self.overtime_type
        )
        self.assertAlmostEqual(
            self._leaves_hours(ot_atts), expected_ot_hours, places=5,
            msg="5-second OT must survive the pipeline without being rounded to zero",
        )

        # payslip path: generate_work_entries must also carry the 5-second OT entry
        vals = self.cal_version.generate_work_entries(date(2022, 1, 3), date(2022, 1, 3))
        ot_total = sum(v['duration'] for v in vals if v['work_entry_type_id'] == self.overtime_type)
        self.assertAlmostEqual(
            ot_total, expected_ot_hours, places=5,
            msg="generate_work_entries must not truncate 5-second OT to zero",
        )
        # sanity: the schedule work entries must carry exactly 8 h (the OT replaces the 5 seconds after 17:00 only)
        att_total = sum(v['duration'] for v in vals if v['work_entry_type_id'].code == self.att_type.code)
        self.assertAlmostEqual(att_total, 8.0, places=5)


    def _make_deficit_alloc_rule(self, gap_type, comp_type):
        self.time_rule.write({
            'threshold_operator': 'less_than',
            'work_entry_type_id': gap_type.id,
            'leave_compensation_rate': 1.0,
            'allocation_type_id': comp_type.id,
        })

    def _make_validated_allocation(self, employee, comp_type, days):
        alloc = self.env['hr.leave.allocation'].sudo().with_context(skip_time_rules=True).create({
            'employee_id': employee.id,
            'work_entry_type_id': comp_type.id,
            'number_of_days': days,
            'date_to': False,
            'state': 'confirm',
        })
        alloc.with_context(leave_skip_state_check=True).action_approve()
        return alloc


    def test_no_prior_allocation_deficit_then_overtime_surplus_then_leave(self):
        """
        schedule: 8h/day
        - day 1: 1h attendance  -> 7h deficit  -> -0.875d allocation created
        - day 2: 13h attendance -> 5h excess   -> +0.625d credited -> net -0.25d
        - day 3: 13h attendance -> 5h excess   -> +0.625d credited -> net 0.375d
        - take a 3h leave (0.375d) from the surplus -> 0.0d virtual balance
        """
        self.time_rule.write({'active': False})
        comp_type = self.env['hr.work.entry.type'].create({
            'name': 'Comp NoAlloc Att', 'code': 'CNAAT',
            'requires_allocation': True, 'time_off_selectable': True,
            'allows_negative': True, 'max_allowed_negative': 5,
            'unit_of_measure': 'day',
            'leave_validation_type': 'no_validation',
        })
        gap_type = self.env['hr.work.entry.type'].create({
            'name': 'Under NoAlloc Att', 'code': 'UNAAT',
            'count_as': 'absence', 'requires_allocation': False,
        })
        self.env['hr.time.rule'].create({
            'name': 'Undertime no-alloc att',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'threshold_operator': 'less_than',
            'work_entry_type_id': gap_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
            'allocation_type_id': comp_type.id,
            'leave_compensation_rate': 1.0,
        })
        self.env['hr.time.rule'].create({
            'name': 'Overtime no-alloc att',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'threshold_operator': 'exceed',
            'work_entry_type_id': self.overtime_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
            'allocation_type_id': comp_type.id,
            'leave_compensation_rate': 1.0,
        })

        Att = self.env['hr.attendance']
        Alloc = self.env['hr.leave.allocation'].sudo()

        def _comp_alloc():
            return Alloc.with_context(active_test=False).search([
                ('employee_id', '=', self.cal_emp.id),
                ('work_entry_type_id', '=', comp_type.id),
                ('state', '=', 'validate'),
            ])

        self.assertFalse(_comp_alloc(), "no allocation before we start")

        # day 1
        Att.create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 9),
        })
        alloc = _comp_alloc()
        self.assertTrue(alloc, "deficit must create an allocation when none exists")
        self.assertEqual(alloc.date_from, date(2022, 12, 12),
                         "allocation starts on the source attendance date")
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, -0.875, places=5,
                               msg="7h deficit / 8h = -0.875d")

        # day 2
        Att.create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 13, 6),
            'check_out': datetime(2022, 12, 13, 19),
        })
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, -0.25, places=5,
                               msg="5h excess / 8h = +0.625d, net = -0.875 + 0.625 = -0.25d")

        # day 3
        Att.create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 14, 6),
            'check_out': datetime(2022, 12, 14, 19),
        })
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 0.375, places=5,
                               msg="5h excess / 8h = +0.625d, net = -0.25 + 0.625 = 0.375d")

        # take a 3h comp leave (0.375d) from the surplus
        comp_leave = self.env['hr.leave'].with_context(
            leave_fast_create=True,
            leave_skip_date_from_to_computation=True,
            leave_skip_state_check=True,
            skip_time_rules=True,
        ).sudo().create({
            'employee_id': self.cal_emp.id,
            'work_entry_type_id': comp_type.id,
            'date_from': datetime(2022, 12, 15, 8),
            'date_to': datetime(2022, 12, 15, 11),
            'request_date_from': date(2022, 12, 15),
            'request_date_to': date(2022, 12, 15),
            'state': 'validate',
        })
        self.assertTrue(comp_leave.exists(), "3h leave from 0.375d surplus succeeds")
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 0.375, places=5,
                               msg="allocation days unchanged; leave consumes virtual balance")
        self.assertAlmostEqual(alloc.virtual_remaining_leaves, 0.0, places=5,
                               msg="virtual balance is 0 after 3h leave from 0.375d surplus")


    def test_deficit_not_blocked_by_expired_allocation_leaves(self):
        gap_type = self.env['hr.work.entry.type'].create({
            'name': 'Under Time Exp', 'code': 'UTEXP',
            'count_as': 'absence', 'requires_allocation': False,
        })
        comp_type = self.env['hr.work.entry.type'].create({
            'name': 'Comp Exp', 'code': 'CPEXP',
            'requires_allocation': True, 'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
            'unit_of_measure': 'day',
        })
        self._make_deficit_alloc_rule(gap_type, comp_type)

        # expired allocation: 5 days, fully consumed by old leaves
        expired_alloc = self._make_validated_allocation(self.cal_emp, comp_type, 5.0)
        expired_alloc.write({'date_from': date(2022, 1, 1), 'date_to': date(2022, 6, 30)})
        for day in range(5):
            self.env['hr.leave'].with_context(
                leave_skip_state_check=True,
                skip_time_rules=True,
                skip_allocation_check=True,
            ).sudo().create({
                'employee_id': self.cal_emp.id,
                'work_entry_type_id': comp_type.id,
                'request_date_from': date(2022, 3, 7 + day),
                'request_date_to': date(2022, 3, 7 + day),
                'state': 'validate',
            })

        # current allocation: 1 day, open-ended, fully available
        current_alloc = self._make_validated_allocation(self.cal_emp, comp_type, 1.0)
        current_alloc.date_from = date(2022, 7, 1)

        # 4h worked on 8h day -> 0.5d deficit, current allocation has 1.0d
        self.env['hr.attendance'].create({
            'employee_id': self.cal_emp.id,
            'check_in': datetime(2022, 12, 12, 8),
            'check_out': datetime(2022, 12, 12, 12),
        })
        output_atts = self.env['hr.leave'].search([
            ('employee_id', '=', self.cal_emp.id),
            ('time_rule_id', '!=', False),
        ])
        self.assertTrue(output_atts,
                        "Current allocation has balance: deficit must proceed")
        current_alloc.invalidate_recordset()
        self.assertAlmostEqual(current_alloc.number_of_days, 0.5, places=5,
                               msg="1.0 - 0.5 = 0.5 remaining on current allocation")
        expired_alloc.invalidate_recordset()
        self.assertAlmostEqual(expired_alloc.number_of_days, 5.0, places=5,
                               msg="Expired allocation must be untouched")


@tagged('-at_install', 'post_install', 'work_entry_pipeline', 'time_rule_pipeline')
class TestTimeRuleCronBehavior(TransactionCase):
    """
    Attendances recorded today are not processed immediately, the daily cron handles them the next morning.
    Past-dated attendances (retroactive entry or modification) re-trigger immediately so outputs stay consistent.
    Day and week crons are independent: each fires only its own rule period and leaves the other's outputs untouched.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.company.country_id = cls.env.ref('base.us')
        cls.calendar = cls.env['resource.calendar'].create({
            'name': '40h/week (cron tests)',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                for wd in ['0', '1', '2', '3', '4']
                for h in [8, 13]
            ],
        })
        cls.env.company.resource_calendar_id = cls.calendar
        # the time rules see the attendances as Work
        cls.att_type = cls.env.ref('hr_work_entry.generic_work_entry_type_attendance')

        cls.env['hr.time.rule'].search([]).write({'active': False})

        cls.day_ot_type = cls.env['hr.work.entry.type'].create({
            'name': 'Daily OT (cron)', 'code': 'CRNDAYOT', 'requires_allocation': False,
            'request_unit': 'hour',
        })
        cls.week_ot_type = cls.env['hr.work.entry.type'].create({
            'name': 'Weekly OT (cron)', 'code': 'CRNWKOT', 'requires_allocation': False,
            'request_unit': 'hour',
        })

        cls.emp = cls.env['hr.employee'].create({
            'name': 'Cron Test Employee',
            'tz': 'UTC',
            'work_entry_source': 'attendance',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3500,
        })

    def _outputs_for(self, att_id, ot_type=None):
        all_outputs = self.env['hr.attendance'].browse(att_id).related_leave_ids
        if ot_type:
            all_outputs = all_outputs.filtered(lambda a: a.work_entry_type_id == ot_type)
        return all_outputs

    def _hours(self, outputs):
        return sum((o.date_to - o.date_from).total_seconds() / 3600 for o in outputs)


    def test_day_and_week_cron_independence_overtime_attendance(self):
        day_rule = self.env['hr.time.rule'].create({
            'name': 'Daily > 4h',
            'working_hours_mode': 'day',
            'expected_hours': 4,
            'work_entry_type_id': self.day_ot_type.id,
            'condition_work_entry_type_ids': [self.att_type.id],
        })
        week_rule = self.env['hr.time.rule'].create({
            'name': 'Weekly > 5h',
            'working_hours_mode': 'week',
            'expected_hours': 5,
            'work_entry_type_id': self.week_ot_type.id,
            'condition_work_entry_type_ids': [self.att_type.id, self.day_ot_type.id],
        })
        try:
            with freeze_time('2022-12-12'):
                att = self.env['hr.attendance'].create({
                    'employee_id': self.emp.id,
                    'check_in': datetime(2022, 12, 12, 8),
                    'check_out': datetime(2022, 12, 12, 14),  # 6h
                })
                self.assertFalse(self._outputs_for(att.id), "today's attendance is deferred to the cron")

            with freeze_time('2022-12-13'):
                self.env['hr.attendance']._cron_process_day_time_rules()
                day_h = self._hours(self._outputs_for(att.id, self.day_ot_type))
                week_h = self._hours(self._outputs_for(att.id, self.week_ot_type))
                self.assertAlmostEqual(day_h, 2.0, places=5, msg="2h daily OT created by the day cron")
                self.assertAlmostEqual(week_h, 0.0, places=5, msg="week rules wait for the cron")

            with freeze_time('2022-12-19'):
                # Mon 2022-12-19: week cron processes Mon 12 - Sun 18.
                self.env['hr.attendance']._cron_process_week_time_rules()

            day_h = self._hours(self._outputs_for(att.id, self.day_ot_type))
            week_h = self._hours(self._outputs_for(att.id, self.week_ot_type))
            self.assertAlmostEqual(day_h, 1.0, places=5,
                msg="Day OT cut by weekly rule (last 1 hour is converted into weekly overtime)")
            self.assertAlmostEqual(week_h, 1.0, places=5,
                msg="1h weekly OT by week cron (6h - 5h threshold)")
        finally:
            day_rule.write({'active': False})
            week_rule.write({'active': False})


@tagged('-at_install', 'post_install', 'work_entry_pipeline', 'time_rule_pipeline')
class TestTimeRulePipelineLeaves(TransactionCase):
    """Leave-based time rule pipeline tests.

    Covers create/write/validate/refuse triggers, the past-vs-today day split,
    current-week deferral for weekly rules, cron methods, and edge cases.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.company.country_id = cls.env.ref('base.us')
        cls.env['hr.time.rule'].search([]).write({'active': False})

        cls.src_type = cls.env['hr.work.entry.type'].create({
            'name': 'Leave Src (pipeline)', 'code': 'LVSRC',
            'count_as': 'absence', 'requires_allocation': False, 'time_off_selectable': False,
            'request_unit': 'hour',
        })
        cls.out_type = cls.env['hr.work.entry.type'].create({
            'name': 'Leave Out (pipeline)', 'code': 'LVOUT',
            'count_as': 'absence', 'requires_allocation': False, 'time_off_selectable': False,
            'request_unit': 'hour',
        })

        cls.emp = cls.env['hr.employee'].create({
            'name': 'Leave Pipeline Employee',
            'tz': 'UTC',
            'work_entry_source': False,
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3000,
        })

    def _make_leave(self, date_from_dt, date_to_dt, *, state='validate', skip_rules=False, emp=None, wet=None):
        ctx = dict(leave_fast_create=True, leave_skip_date_from_to_computation=True, leave_skip_state_check=True)
        if skip_rules:
            ctx['skip_time_rules'] = True
        leave = self.env['hr.leave'].with_context(**ctx).sudo().create({
            'employee_id': (emp or self.emp).id,
            'work_entry_type_id': (wet or self.src_type).id,
            'date_from': date_from_dt,
            'date_to': date_to_dt,
            'request_date_from': date_from_dt.date(),
            'request_date_to': date_to_dt.date(),
            'state': state,
        })
        return leave.with_context({})

    def _outputs(self, leave, out_type=None):
        domain = [('source_leave_id', '=', leave.id)]
        if out_type:
            domain.append(('work_entry_type_id', '=', out_type.id))
        return self.env['hr.leave'].sudo().search(domain)

    def _output_hours(self, leave, out_type=None):
        return sum((l.date_to - l.date_from).total_seconds() / 3600 for l in self._outputs(leave, out_type))


    def test_employee_domain_filters_out_employee(self):

        rule = self.env['hr.time.rule'].create({
            'name': 'Exceed 4h (emp domain)',
            'working_hours_mode': 'day',
            'threshold_operator': 'exceed',
            'expected_hours': 4,
            'work_entry_type_id': self.out_type.id,
            'condition_work_entry_type_ids': [self.src_type.id],
            'employee_domain': '[("id", "=", -1)]',  # matches no employee
        })
        try:
            leave = self._make_leave(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 14))
            self.assertFalse(self._outputs(leave), "Employee excluded by domain: no output must be created")
        finally:
            rule.write({'active': False})


    def test_user_leave_blocked_by_type_changed_output(self):

        rule = self.env['hr.time.rule'].create({
            'name': 'All hours out (overlap block)',
            'working_hours_mode': 'day',
            'threshold_operator': 'exceed',
            'expected_hours': 0,
            'work_entry_type_id': self.out_type.id,
            'condition_work_entry_type_ids': [self.src_type.id],
        })
        try:
            leave = self._make_leave(datetime(2022, 12, 14, 8), datetime(2022, 12, 14, 14))
            leave.invalidate_recordset()
            self.assertEqual(leave.work_entry_type_id, self.out_type,
                             "Precondition: source type-changed in-place -> time_rule_id set")

            with self.assertRaises(ValidationError):
                self._make_leave(datetime(2022, 12, 14, 8), datetime(2022, 12, 14, 14))
        finally:
            rule.write({'active': False})


    def test_deficit_goes_around_non_matching_type_leave(self):
        """A validated leave that is invisible to the evaluator (wrong type, count_as=working_time)
        still blocks deficit placement; the engine routes around it in two separate output records."""
        cal = self.env['resource.calendar'].create({
            'name': 'Deficit Go-Around Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': str(d), 'hour_from': 8.0, 'hour_to': 14.0})
                for d in range(5)
            ],
        })
        emp = self.env['hr.employee'].create({
            'name': 'Deficit Go-Around Employee',
            'tz': 'UTC',
            'work_entry_source': False,
            'resource_calendar_id': cal.id,
            'date_version': '2022-12-01',
            'contract_date_start': '2022-12-01',
            'wage': 3000,
        })
        blocker_type = self.env['hr.work.entry.type'].create({
            'name': 'Blocker (working_time, go-around)', 'code': 'BLKWGA',
            # count_as='working_time' → not subtracted from the schedule leave pool
            # → evaluator sees full expected_duration; go-around must still avoid it
            'count_as': 'working_time', 'requires_allocation': False,
        })
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime (go-around)', 'code': 'UTGA',
            'count_as': 'absence', 'requires_allocation': False,
        })
        rule = self.env['hr.time.rule'].create({
            'name': 'Less than schedule (go-around)',
            'working_hours_mode': 'schedule_day',
            'threshold_operator': 'less_than',
            'work_entry_type_id': undertime_type.id,
            'condition_work_entry_type_ids': [self.src_type.id],
        })
        try:
            self._make_leave(
                datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 10),
                emp=emp, skip_rules=True,
            )
            blocker = self._make_leave(
                datetime(2022, 12, 12, 13), datetime(2022, 12, 12, 14),
                emp=emp, wet=blocker_type, skip_rules=True,
            )
            with freeze_time('2022-12-13'):
                self.env['hr.leave']._cron_process_day_undertime_rules()

            outputs = self.env['hr.leave'].sudo().search([
                ('employee_id', '=', emp.id),
                ('work_entry_type_id', '=', undertime_type.id),
            ])
            total_hours = sum((o.date_to - o.date_from).total_seconds() / 3600 for o in outputs)
            self.assertAlmostEqual(total_hours, 2.0, places=5,
                                   msg="Full 2h deficit must be placed (split around the blocker)")
            self.assertEqual(len(outputs), 2,
                             "Two output records expected: one before and one after the blocker")
            for out in outputs:
                self.assertFalse(
                    out.date_from < blocker.date_to and out.date_to > blocker.date_from,
                    f"Output {out.date_from}-{out.date_to} must not overlap with blocker",
                )
        finally:
            rule.write({'active': False})

    def test_deficit_partial_fill_when_period_mostly_blocked(self):
        """Deficit gap trims from the START of the available schedule; a blocker before
        the gap shrinks the schedule but does not interfere with the gap itself.

        The company default calendar is duration-based 8h/day centered at 12:00 → 08:00-16:00.
        Both source and blocker are subtracted from the schedule before computing the gap.

        Source:  08:00-09:00 (1h, src_type) -> threshold=3h -> deficit=2h.
        Blocker: 10:00-11:00 (out_type, not in condition).
        Schedule after leaves subtracted: (09:00-10:00, 11:00-16:00) = 6h.
        Trim 6h-2h=4h from start -> deficit gap at 14:00-16:00.
        """
        undertime_type = self.env['hr.work.entry.type'].create({
            'name': 'Undertime (partial)', 'code': 'UTPA',
            'count_as': 'absence', 'requires_allocation': False,
        })
        rule = self.env['hr.time.rule'].create({
            'name': 'Less than 3h/day (partial fill)',
            'working_hours_mode': 'day',
            'threshold_operator': 'less_than',
            'expected_hours': 3,
            'work_entry_type_id': undertime_type.id,
            'condition_work_entry_type_ids': [self.src_type.id],
        })
        try:
            self._make_leave(
                datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 9),
                skip_rules=True,  # 1h source → deficit=2h
            )
            # blocker within working hours but before the deficit window
            self._make_leave(
                datetime(2022, 12, 12, 10), datetime(2022, 12, 12, 11),
                wet=self.out_type, skip_rules=True,
            )
            with freeze_time('2022-12-13'):
                self.env['hr.leave']._cron_process_day_undertime_rules()

            outputs = self.env['hr.leave'].sudo().search([
                ('employee_id', '=', self.emp.id),
                ('work_entry_type_id', '=', undertime_type.id),
            ])
            total_hours = sum((o.date_to - o.date_from).total_seconds() / 3600 for o in outputs)
            self.assertAlmostEqual(total_hours, 2.0, places=5,
                msg="Full 2h deficit placed at 14:00-16:00; blocker at 10:00-11:00 ends before the gap")
            self.assertEqual(len(outputs), 1, "Single contiguous output record expected")
            self.assertEqual(outputs.date_from, datetime(2022, 12, 12, 14, 0),
                             "Deficit output starts at 14:00 (end of trimmed gap)")
            self.assertEqual(outputs.date_to, datetime(2022, 12, 12, 16, 0),
                             "Deficit output ends at 16:00 (end of working day)")
        finally:
            rule.write({'active': False})

    def test_multiday_absence_leave_clips_to_schedule(self):
        """Multi-day absence leave must only count scheduled working hours per day.

        Without schedule-clipping, a Mon 08:00 -> Wed 16:00 leave:
          Monday sees 16h, Tuesday 24h, Wednesday 16h (56h total).
        With clipping to the 8h/day schedule, each day sees exactly 8h (24h total).
        With a 4h/day threshold the correct excess is 4h * 3 days = 12h.
        """
        calendar = self.env['resource.calendar'].create({
            'name': '8h/day Mon-Fri (multi-day test)',
            'attendance_ids': [
                (0, 0, {'dayofweek': wd, 'hour_from': 8, 'hour_to': 16})
                for wd in ['0', '1', '2', '3', '4']
            ],
        })
        emp = self.env['hr.employee'].create({
            'name': 'Multi-Day Leave Employee',
            'tz': 'UTC',
            'work_entry_source': False,
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3000,
        })
        emp.sudo().version_id.write({'resource_calendar_id': calendar.id})

        rule = self.env['hr.time.rule'].create({
            'name': 'Exceed 4h/day (multi-day)',
            'working_hours_mode': 'day',
            'threshold_operator': 'exceed',
            'expected_hours': 4,
            'work_entry_type_id': self.out_type.id,
            'condition_work_entry_type_ids': [self.src_type.id],
        })
        try:
            leave = self._make_leave(
                datetime(2022, 12, 12, 8), datetime(2022, 12, 14, 16),
                emp=emp,
            )
            self.assertAlmostEqual(
                self._output_hours(leave, self.out_type), 12.0, places=5,
                msg="3-day absence leave: 8h/day - 4h threshold = 4h excess * 3 days = 12h total",
            )
        finally:
            rule.write({'active': False})

    def test_two_pp_only_rules_stack_alloc_acc(self):
        """Two pp-only rules fire in sequence; alloc_acc grows so each rule earns allocation credit.

        Pipeline after both rules fire on the same 6h interval:
          rule1 fires: (wet, src, rule1, {})
          rule2 fires: alloc_acc | {rule1} → (wet, src, rule2, {rule1})

        In _apply_output excess processing:
          - rule1 credited via alloc_acc loop  → excess_alloc gets (emp, rule1, 6h)
          - rule2 credited via pp-only branch  → excess_alloc gets (emp, rule2, 6h)

        Both rules target the same allocation type, so the days are accumulated into a
        single allocation record (2x credit) rather than two separate records.
        """
        comp_type = self.env['hr.work.entry.type'].create({
            'name': 'PP Stack Comp',
            'code': 'PPSC',
            'requires_allocation': True,
            'time_off_selectable': True,
            'leave_validation_type': 'no_validation',
        })

        rule1 = self.env['hr.time.rule'].create({
            'name': 'PP Only #1',
            'sequence': 1,
            'working_hours_mode': 'day',
            'condition_work_entry_type_ids': [(4, self.src_type.id)],
            'leave_compensation_rate': 1.0,
            'allocation_type_id': comp_type.id,
        })
        rule2 = self.env['hr.time.rule'].create({
            'name': 'PP Only #2',
            'sequence': 2,
            'working_hours_mode': 'day',
            'condition_work_entry_type_ids': [(4, self.src_type.id)],
            'leave_compensation_rate': 1.0,
            'allocation_type_id': comp_type.id,
        })
        try:
            leave = self._make_leave(datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 14))  # 6h

            self.assertEqual(leave.work_entry_type_id, self.src_type)

            # each rule must earn allocation credit for the full 6h interval:
            # rule1 via alloc_acc credit loop, rule2 via pp-only excess branch -> 2 credits total.
            # both excess_alloc entries target the same allocation type so the days are
            # accumulated into one allocation record with 2x the per-rule credit.
            allocations = self.env['hr.leave.allocation'].sudo().search([
                ('employee_id', '=', leave.employee_id.id),
                ('work_entry_type_id', '=', comp_type.id),
                ('state', '=', 'validate'),
            ])
            self.assertTrue(allocations, "At least one allocation must be created for comp_type")
            hours_per_day = leave.employee_id.resource_calendar_id.hours_per_day or 8.0
            # 6h x 1.0 rate / hours_per_day x 2 rules
            expected_days = 2 * 6.0 / hours_per_day
            self.assertAlmostEqual(
                sum(a.number_of_days for a in allocations), expected_days, places=4,
                msg="alloc_acc must stack rule1 + rule2: both rules credited for the 6h interval",
            )
        finally:
            rule1.write({'active': False})
            rule2.write({'active': False})


    def test_negative_allocation_undertime_then_overtime(self):
        """undertime pushes allocation negative (allows_negative), overtime credits it back,
        and the resulting positive balance is usable for a time off request.
        """
        comp_type = self.env['hr.work.entry.type'].create({
            'name': 'Comp Negative', 'code': 'CNEG',
            'requires_allocation': True, 'time_off_selectable': True,
            'allows_negative': True, 'max_allowed_negative': 5,
            'leave_validation_type': 'no_validation',
        })
        alloc = self.env['hr.leave.allocation'].sudo().with_context(skip_time_rules=True).create({
            'employee_id': self.emp.id,
            'work_entry_type_id': comp_type.id,
            'number_of_days': 0,
            'date_from': '2022-01-01',
            'date_to': False,
            'state': 'confirm',
        })
        alloc.with_context(leave_skip_state_check=True).action_approve()

        self.env['hr.time.rule'].create({
            'name': 'Undertime 4h neg alloc',
            'working_hours_mode': 'day',
            'threshold_operator': 'less_than',
            'expected_hours': 4,
            'work_entry_type_id': self.out_type.id,
            'condition_work_entry_type_ids': [self.src_type.id],
            'allocation_type_id': comp_type.id,
            'leave_compensation_rate': 1.0,
        })
        self.env['hr.time.rule'].create({
            'name': 'Overtime 4h neg alloc',
            'working_hours_mode': 'day',
            'threshold_operator': 'exceed',
            'expected_hours': 4,
            'condition_work_entry_type_ids': [self.src_type.id],
            'allocation_type_id': comp_type.id,
            'leave_compensation_rate': 1.0,
        })

        # day 1: 2h source -> deficit 2h -> deducts 0.25d, allocation goes negative
        self._make_leave(
            datetime(2022, 12, 12, 8), datetime(2022, 12, 12, 10),
            skip_rules=True,
        )
        with freeze_time('2022-12-13'):
            self.env['hr.leave']._cron_process_day_undertime_rules()
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, -0.25, places=5,
                                msg="Undertime pushed allocation to -0.25d via allows_negative")

        # day 2: 7h source -> excess 3h -> credits 0.375d
        with freeze_time('2022-12-14'):
            self._make_leave(
                datetime(2022, 12, 13, 8), datetime(2022, 12, 13, 15),
            )
        alloc.invalidate_recordset()
        self.assertAlmostEqual(alloc.number_of_days, 0.125, places=5,
                                msg="Overtime credited 0.375d, net = -0.25 + 0.375 = 0.125d")

        # take a 1h leave from the comp allocation (0.125d = 1h at 8h/day)
        comp_leave = self._make_leave(
            datetime(2022, 12, 14, 8), datetime(2022, 12, 14, 9),
            wet=comp_type,
        )
        self.assertTrue(comp_leave.exists(), "1h leave from 0.125d allocation succeeds")
