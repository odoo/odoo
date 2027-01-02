# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date, datetime, time, timedelta
from freezegun import freeze_time
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, new_test_user
from odoo.tests.common import tagged
from odoo.tools import float_compare


@tagged('hr_attendance_overtime')
class TestHrAttendanceOvertime(HttpCase):
    """ Tests for overtime """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ruleset = cls.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset schedule quantity',
            'rule_ids': [Command.create({
                    'name': 'Rule schedule quantity',
                    'base_off': 'quantity',
                    'expected_hours_from_contract': True,
                    'quantity_period': 'day',
                })],
        })

        cls.company = cls.env['res.company'].create({
            'name': 'SweatChipChop Inc.',
            'attendance_overtime_validation': 'no_validation',
            # 'overtime_company_threshold': 10,
            # 'overtime_employee_threshold': 10,
        })
        cls.company.tz = 'Europe/Brussels'
        cls.company_1 = cls.env['res.company'].create({
            'name': 'Overtime Inc.',
        })
        cls.company_1.tz = 'Europe/Brussels'
        cls.calendar_40h = cls.env['resource.calendar'].create({
            'attendance_ids': [
                (0, 0,
                    {
                        'dayofweek': weekday,
                        'hour_from': hour,
                        'hour_to': hour + 4,
                    })
                for weekday in ['0', '1', '2', '3', '4']
                for hour in [8, 13]
            ],
            'name': 'Standard 40h/week',
        })
        cls.company.resource_calendar_id = cls.calendar_40h
        cls.company_1.resource_calendar_id = cls.calendar_40h
        cls.user = new_test_user(cls.env, login='fru', groups='base.group_user,hr_attendance.group_hr_attendance_manager', company_id=cls.company.id).with_company(cls.company)
        cls.employee = cls.env['hr.employee'].create({
            'name': "Marie-Edouard De La Court",
            'user_id': cls.user.id,
            'company_id': cls.company.id,
            'tz': 'UTC',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': cls.company.resource_calendar_id.id,
            'ruleset_id': cls.ruleset.id
        })
        cls.other_employee = cls.env['hr.employee'].create({
            'name': 'Yolanda',
            'company_id': cls.company.id,
            'tz': 'UTC',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': cls.company.resource_calendar_id.id,
            'ruleset_id': cls.ruleset.id
        })
        cls.jpn_employee = cls.env['hr.employee'].create({
            'name': 'Sacha',
            'company_id': cls.company.id,
            'tz': 'Asia/Tokyo',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': cls.company.resource_calendar_id.id,
            'ruleset_id': cls.ruleset.id
        })
        cls.jpn_employee.tz = 'Asia/Tokyo'

        cls.honolulu_employee = cls.env['hr.employee'].create({
            'name': 'Susan',
            'company_id': cls.company.id,
            'tz': 'Pacific/Honolulu',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': cls.company.resource_calendar_id.id,
            'ruleset_id': cls.ruleset.id
        })
        cls.honolulu_employee.tz = 'Pacific/Honolulu'

        cls.europe_employee = cls.env['hr.employee'].with_company(cls.company_1).create({
            'name': 'Schmitt',
            'company_id': cls.company_1.id,
            'tz': 'Europe/Brussels',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': cls.company_1.resource_calendar_id.id,
            'ruleset_id': cls.ruleset.id
        })
        cls.europe_employee.tz = 'Europe/Brussels'

        cls.no_contract_employee = cls.env['hr.employee'].create({
            'name': 'No Contract',
            'company_id': cls.company.id,
            'tz': 'UTC',
            'resource_calendar_id': cls.company.resource_calendar_id.id,
            'date_version': date(2020, 1, 1),
            'contract_date_start': False,
        })
        cls.future_contract_employee = cls.env['hr.employee'].create({
            'name': 'Future contract',
            'company_id': cls.company.id,
            'tz': 'UTC',
            'resource_calendar_id': cls.company.resource_calendar_id.id,
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2030, 1, 1),
        })

        cls.flexible_employee = cls.env['hr.employee'].create({
            'name': 'Flexi',
            'company_id': cls.company.id,
            'tz': 'UTC',
            'resource_calendar_id': False,
            'hours_per_week': 40,
            'hours_per_day': 8,
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'ruleset_id': cls.ruleset.id
        })

    def test_overtime_company_settings(self):
        self.company.write({
            "attendance_overtime_validation": "by_manager"
        })

        morning_att, afternoon_att = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 8, 0),
                'check_out': datetime(2021, 1, 4, 12, 0)
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 13, 0),
                'check_out': datetime(2021, 1, 4, 20, 0)
            },
        ])

        self.assertEqual(morning_att.overtime_status, False)
        self.assertEqual(afternoon_att.overtime_status, 'to_approve')
        self.assertAlmostEqual(morning_att.validated_overtime_hours, 0, 2)
        self.assertAlmostEqual(afternoon_att.validated_overtime_hours, 0, 2)
        self.assertEqual(morning_att.employee_id.total_overtime, 0)

        afternoon_att.action_approve_overtime()

        self.assertEqual(afternoon_att.overtime_status, 'approved')
        self.assertAlmostEqual(morning_att.validated_overtime_hours, 0, 2)
        self.assertAlmostEqual(afternoon_att.validated_overtime_hours, 3, 2)
        self.assertAlmostEqual(morning_att.employee_id.total_overtime, 3, 2)

        # CASE 1: Daily Rule Only, Different Day
        attendance_2 = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 5, 8, 0),
            'check_out': datetime(2021, 1, 5, 20, 0)
        })
        self.assertEqual(
            afternoon_att.overtime_status, 'approved',
            "Updating an attendance on a different day should NOT reset a previously approved overtime."
        )

        # CASE 2: Daily Rule Only, Same Day
        attendance_2.action_approve_overtime()
        self.assertEqual(attendance_2.overtime_status, 'approved')

        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 5, 21, 0),
            'check_out': datetime(2021, 1, 5, 22, 0)
        })
        self.assertEqual(
            attendance_2.overtime_status, 'to_approve',
            "A second attendance on the same day MUST reset that day's approval."
        )
        self.assertEqual(
            afternoon_att.overtime_status, 'approved',
            "An attendance on a previous day should still remain unaffected."
        )

        # CASE 3: Weekly Rule Exists, Different Day
        self.env['hr.attendance.overtime.rule'].create({
            'name': 'Weekly Rule',
            'base_off': 'quantity',
            'quantity_period': 'week',
            'expected_hours': 40,
            'ruleset_id': self.ruleset.id,
        })

        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 8, 8, 0),
            'check_out': datetime(2021, 1, 8, 20, 0)
        })

        self.assertEqual(
            afternoon_att.overtime_status, 'to_approve',
            "Creating an attendance on another day of the week MUST reset the entire week's overtime approvals."
        )

        # Since the second and third days' overtimes are currently 'to_approve',
        # refusing the first day's overtime will drop the employee's total validated overtime to 0.
        afternoon_att.action_refuse_overtime()
        self.assertEqual(morning_att.employee_id.total_overtime, 0, 0)
        self.assertEqual(afternoon_att.employee_id.total_overtime, 0, 0)

    def test_regenerate_overtime_after_approval_setting_change(self):
        self.company.attendance_overtime_validation = 'by_manager'
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2025, 12, 31, 8),
            'check_out': datetime(2025, 12, 31, 17),
        })
        self.assertEqual(attendance.overtime_status, 'to_approve')
        self.assertEqual(self.employee.total_overtime, 0)

        self.company.attendance_overtime_validation = 'no_validation'
        self.assertEqual(attendance.overtime_status, 'to_approve')
        self.ruleset.action_regenerate_overtimes()

        self.assertRecordValues(attendance.linked_overtime_ids, [{
            'status': 'approved',
            'duration': 1,
            'manual_duration': 1,
        }])
        self.assertRecordValues(attendance, [{
            'overtime_status': 'approved',
            'validated_overtime_hours': 1,
        }])
        self.assertEqual(self.employee.total_overtime, 1)

    def test_regenerate_overtime_with_manual_adjustment(self):
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2025, 12, 31, 8),
            'check_out': datetime(2025, 12, 31, 17),
        })
        for validation, status, validated_hours in [
            ('no_validation', 'approved', 1),
            ('by_manager', 'to_approve', 0),
        ]:
            with self.subTest(validation=validation):
                self.company.attendance_overtime_validation = validation
                attendance.linked_overtime_ids.manual_duration = 0.5
                self.ruleset.action_regenerate_overtimes()

                self.assertRecordValues(attendance.linked_overtime_ids, [{
                    'status': status,
                    'duration': 1,
                    'manual_duration': 1,
                }])
                self.assertRecordValues(attendance, [{
                    'overtime_status': status,
                    'validated_overtime_hours': validated_hours,
                }])
                self.assertEqual(self.employee.total_overtime, validated_hours)

    def test_simple_overtime(self):
        checkin_am = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0)
        })
        self.env['hr.attendance'].create({
            'employee_id': self.other_employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 22, 0)
        })

        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id), ('date', '=', date(2021, 1, 4))])
        self.assertFalse(overtime, 'No overtime record should exist for that employee')

        checkin_am.write({'check_out': datetime(2021, 1, 4, 12, 0)})

        checkin_pm = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 13, 0)
        })
        self.assertEqual(overtime.duration, 0, 'Overtime duration should be 0 when an attendance has not been checked out.')
        checkin_pm.write({'check_out': datetime(2021, 1, 4, 18, 0)})
        # self.assertTrue(overtime.exists(), 'Overtime should not be deleted')
        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id), ('date', '=', date(2021, 1, 4))])
        self.assertAlmostEqual(overtime.duration, 1)
        self.assertAlmostEqual(self.employee.total_overtime, 1)

    def test_overtime_weekend(self):
        self.env['hr.attendance.overtime.rule'].create({
            'name': "Rule non working days",
            'base_off': 'timing',
            'timing_type': 'non_work_days',
            'ruleset_id': self.ruleset.id,
        })

        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 2, 8, 0),
            'check_out': datetime(2021, 1, 2, 11, 0)
        })

        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id), ('date', '=', date(2021, 1, 2))])
        self.assertTrue(overtime, 'Overtime should be created')
        self.assertEqual(overtime.duration, 3, 'Should have 3 hours of overtime')
        self.assertEqual(self.employee.total_overtime, 3, 'Should still have 3 hours of overtime')

    def test_overtime_multiple(self):
        self.env['hr.attendance.overtime.rule'].create({
            'name': "Rule non working days",
            'base_off': 'timing',
            'timing_type': 'non_work_days',
            'ruleset_id': self.ruleset.id,
        })
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 2, 8, 0),
            'check_out': datetime(2021, 1, 2, 19, 0)
        })
        self.assertEqual(self.employee.total_overtime, 11)

        self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 7, 0),
                'check_out': datetime(2021, 1, 4, 11, 0),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 12, 0),
                'check_out': datetime(2021, 1, 4, 17, 0),
            },
        ])
        self.assertEqual(self.employee.total_overtime, 12)

        attendance.unlink()
        self.assertAlmostEqual(self.employee.total_overtime, 1, 2)

    def test_overtime_change_employee(self):
        Attendance = self.env['hr.attendance']
        attendance = Attendance.create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 7, 0),
                'check_out': datetime(2021, 1, 4, 11, 0)
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 12, 0),
                'check_out': datetime(2021, 1, 4, 18, 0)
            }
        ])

        self.assertEqual(self.employee.total_overtime, 2)
        self.assertEqual(self.other_employee.total_overtime, 0)

        self.other_employee.ruleset_id = self.ruleset
        Attendance.create([
            {
                'employee_id': self.other_employee.id,
                'check_in': datetime(2021, 1, 4, 7, 0),
                'check_out': datetime(2021, 1, 4, 11, 0)
            },
            {
                'employee_id': self.other_employee.id,
                'check_in': datetime(2021, 1, 4, 12, 0),
                'check_out': datetime(2021, 1, 4, 18, 0)
            }
        ])
        attendance.unlink()
        self.assertEqual(self.other_employee.total_overtime, 2)
        self.assertEqual(self.employee.total_overtime, 0)

    def test_overtime_far_timezones(self):
        (self.jpn_employee | self.honolulu_employee).ruleset_id = self.ruleset
        # attendance from 10 to 21(japan time)
        _, att = self.env['hr.attendance'].create([
            {
                'employee_id': self.jpn_employee.id,
                'check_in': datetime(2021, 1, 4, 1, 0),
                'check_out': datetime(2021, 1, 4, 6, 0),
            },
            {
                'employee_id': self.jpn_employee.id,
                'check_in': datetime(2021, 1, 4, 7, 0),
                'check_out': datetime(2021, 1, 4, 12, 0),
            }
        ])
        self.assertEqual(att.linked_overtime_ids.date, date(2021, 1, 4))

        # attendance from 7 to 18 (honolulu time)
        self.env['hr.attendance'].create([
            {
                'employee_id': self.honolulu_employee.id,
                'check_in': datetime(2021, 1, 4, 17, 0),
                'check_out': datetime(2021, 1, 4, 23, 0),
            },
            {
                'employee_id': self.honolulu_employee.id,
                'check_in': datetime(2021, 1, 5, 0, 0),
                'check_out': datetime(2021, 1, 5, 4, 0),
            }
        ])
        self.assertAlmostEqual(self.jpn_employee.total_overtime, 2, 2)
        self.assertAlmostEqual(self.honolulu_employee.total_overtime, 2, 2)

    def test_overtime_unclosed(self):
        _, attendance = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 8, 0),
                'check_out': datetime(2021, 1, 4, 12, 0),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 13, 0),
            }
        ])
        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id)])
        self.assertFalse(overtime, 'Overtime entry should not exist at this point.')
        # Employees goes to eat
        attendance.write({
            'check_out': datetime(2021, 1, 4, 20, 0),
        })
        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id)])
        self.assertTrue(overtime, 'An overtime entry should have been created.')
        self.assertEqual(overtime.duration, 3, 'User should have 3 hours of overtime.')

    def test_overtime_company_threshold(self):
        self.ruleset.rule_ids[0].employer_tolerance = 10 / 60  # 10 minutes
        self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 7, 55),
                'check_out': datetime(2021, 1, 4, 12, 0),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 4, 13, 0),
                'check_out': datetime(2021, 1, 4, 17, 5),
            }
        ])
        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id)])
        self.assertFalse(overtime, 'No overtime should be counted because of the threshold.')

        self.ruleset.rule_ids[0].employer_tolerance = 4 / 60  # 4 minutes
        self.ruleset.action_regenerate_overtimes()

        overtime = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id)])
        self.assertTrue(overtime, 'Overtime entry should exist since the threshold has been lowered.')
        self.assertAlmostEqual(overtime.duration, 10 / 60, places=2, msg='Overtime should be equal to 10 minutes.')

    def test_overtime_lunch(self):
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 17, 0),
        })
        self.assertEqual(self.employee.total_overtime, 1, 'There should be overtime since the employee did not check out during the lunch period.')

        # check that no overtime is created when employee starts and finishes 1 hour earlier but works through lunch period
        attendance.check_in = datetime(2021, 1, 4, 7, 0)
        attendance.check_out = datetime(2021, 1, 4, 16, 0)
        self.assertEqual(self.employee.total_overtime, 1, 'There should be overtime since the employee worked through the lunch period.')

        # same but for 1 hour later
        attendance.check_in = datetime(2021, 1, 4, 9, 0)
        attendance.check_out = datetime(2021, 1, 4, 18, 0)
        self.assertEqual(self.employee.total_overtime, 1, 'There should be overtime since the employee worked through the lunch period.')

    def test_overtime_hours_inside_attendance(self):
        # 1 Attendance case
        _, attendance = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2023, 1, 2, 8, 0),
                'check_out': datetime(2023, 1, 2, 12, 0)
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2023, 1, 2, 13, 0),
                'check_out': datetime(2023, 1, 2, 21, 0)
            }
        ])

        # 8:00 -> 21:00 should contain 4 hours of overtime
        self.assertAlmostEqual(attendance.overtime_hours, 4, 2)

        # Total overtime for that day : 4 hours
        overtime_1 = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id),
                                                              ('date', '=', datetime(2023, 1, 2))])
        self.assertAlmostEqual(overtime_1.duration, 4, 2)

        # Multi attendance case

        _, m_attendance_1 = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2023, 1, 3, 8, 0),
                'check_out': datetime(2023, 1, 3, 12, 0)
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2023, 1, 3, 13, 0),
                'check_out': datetime(2023, 1, 3, 19, 0)
            }
        ])
        # 8:00 -> 19:00 should contain 2 hours of overtime
        self.assertAlmostEqual(m_attendance_1.overtime_hours, 2, 2)

        m_attendance_2 = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 3, 19, 0),
            'check_out': datetime(2023, 1, 3, 20, 0)
        })
        # 19:00 -> 20:00 should contain 1 hour of overtime
        self.assertAlmostEqual(m_attendance_2.overtime_hours, 1, 2)

        m_attendance_3 = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 3, 21, 0),
            'check_out': datetime(2023, 1, 3, 23, 0)
        })
        # 21:00 -> 23:00 should contain 2 hours of overtime
        self.assertAlmostEqual(m_attendance_3.overtime_hours, 2, 2)

        overtime_2 = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.employee.id),
                                                                ('date', '=', datetime(2023, 1, 3))])
        # Total overtime for that day : 5 hours
        self.assertEqual(sum(overtime_2.mapped('duration')), 5)

        # Attendance Modification case

        m_attendance_3.write({
            'check_out': datetime(2023, 1, 3, 22, 30)
        })

        self.assertEqual(m_attendance_3.overtime_hours, 1.5)

        # Deleting previous attendances should update correctly the overtime hours in other attendances
        m_attendance_2.unlink()
        m_attendance_1.write({
            'check_out': datetime(2023, 1, 3, 17, 0)
        })
        m_attendance_3.write({
            'check_out': datetime(2023, 1, 3, 21, 30)
        })
        self.assertEqual(m_attendance_3.overtime_hours, 0.5)

        self.europe_employee.ruleset_id = self.ruleset
        # Create an attendance record for early check-in
        _, early_attendance = self.env['hr.attendance'].create([
            {
                'employee_id': self.europe_employee.id,
                'check_in': datetime(2024, 5, 27, 23, 30),
                'check_out': datetime(2024, 5, 28, 3, 30)
            },
            {
                'employee_id': self.europe_employee.id,
                'check_in': datetime(2024, 5, 28, 4, 30),
                'check_out': datetime(2024, 5, 28, 13, 30)
            }
        ])

        # 5:00 -> 19:00[in emp tz] should contain 5 hours of overtime
        self.assertAlmostEqual(early_attendance.overtime_hours, 5)

        # Total overtime for that day : 5 hours
        overtime_record = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.europe_employee.id),
                                                              ('date', '=', datetime(2024, 5, 28))])
        self.assertAlmostEqual(overtime_record.duration, 5)

        # Check that the calendar's timezones take priority and that overtimes and attendances dates are consistent
        self.europe_employee.tz = 'America/New_York'
        early_attendance2 = self.env['hr.attendance'].create({
            'employee_id': self.europe_employee.id,
            'check_in': datetime(2024, 5, 30, 3, 0),  # 23:00 NY prev day -- attendance should be for the 29th
            'check_out': datetime(2024, 5, 30, 16, 0)  # 12:00 NY
        })
        # as his ruleset is per day; this employee works from 23h to 0h the 19th
        # and from 0h to 12h the 30th -> so he did 4h of overtime for this day

        self.assertAlmostEqual(early_attendance2.overtime_hours, 4)
        overtime_record2 = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', self.europe_employee.id),
                                                              ('date', '=', datetime(2024, 5, 30))])
        self.assertAlmostEqual(overtime_record2.duration, 4)

    @freeze_time("2024-02-01 23:00:00")
    def test_auto_check_out(self):
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1
        })
        self.env['hr.attendance'].create([{
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 2, 1, 8, 0),
            'check_out': datetime(2024, 2, 1, 11, 0)
        },
        {
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 2, 1, 11, 0),
            'check_out': datetime(2024, 2, 1, 13, 0)
        }
        ])

        attendance_utc_pending = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 2, 1, 14, 0)
        })

        # Based on the employee's working calendar, they should be within the allotted hours.
        attendance_utc_pending_within_allotted_hours = self.env['hr.attendance'].create({
            'employee_id': self.europe_employee.id,
            'check_in': datetime(2024, 2, 1, 20, 0, 0)
        })

        attendance_utc_done = self.env['hr.attendance'].create({
            'employee_id': self.other_employee.id,
            'check_in': datetime(2024, 2, 1, 8, 0),
            'check_out': datetime(2024, 2, 1, 17, 0)
        })

        attendance_jpn_pending = self.env['hr.attendance'].create({
            'employee_id': self.jpn_employee.id,
            'check_in': datetime(2024, 2, 1, 12, 0)
        })

        attendance_flexible_pending = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2024, 2, 1, 12, 0)
        })

        self.assertEqual(attendance_utc_pending.check_out, False)
        self.assertEqual(attendance_utc_pending_within_allotted_hours.check_out, False)
        self.assertEqual(attendance_utc_done.check_out, datetime(2024, 2, 1, 17, 0))
        self.assertEqual(attendance_jpn_pending.check_out, False)
        self.assertEqual(attendance_flexible_pending.check_out, False)

        self.env['hr.attendance']._cron_auto_check_out()

        self.assertEqual(attendance_utc_pending.check_out, datetime(2024, 2, 1, 18, 0))
        self.assertEqual(attendance_utc_pending_within_allotted_hours.check_out, False)
        self.assertEqual(attendance_utc_done.check_out, datetime(2024, 2, 1, 17, 0))
        self.assertEqual(attendance_jpn_pending.check_out, datetime(2024, 2, 1, 21, 0))

        # Employee with flexible working schedule should not be checked out
        self.assertEqual(attendance_flexible_pending.check_out, False)

    @freeze_time("2024-02-01 23:00:00")
    def test_auto_check_out_with_later_attendance(self):
        """ An open attendance followed by a later closed attendance on the same day must be
        checked out before the later one starts, instead of overlapping it."""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1
        })
        open_attendance, later_attendance = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2024, 2, 1, 7, 0),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2024, 2, 1, 13, 0),
                'check_out': datetime(2024, 2, 1, 15, 0),
            },
        ])

        self.env['hr.attendance']._cron_auto_check_out()

        self.assertEqual(open_attendance.check_out, later_attendance.check_in)
        self.assertEqual(open_attendance.out_mode, 'auto_check_out')
        self.assertEqual(later_attendance.check_out, datetime(2024, 2, 1, 15, 0))

    @freeze_time("2024-02-01 23:00:00")
    def test_auto_check_out_skip_faulty_attendance(self):
        """ An error on one attendance must not prevent the others from being checked out."""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1
        })
        faulty_attendance, other_attendance = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2024, 2, 1, 8, 0),
            },
            {
                'employee_id': self.other_employee.id,
                'check_in': datetime(2024, 2, 1, 7, 0),
            },
        ])

        HrEmployee = self.registry['hr.employee']
        get_expected_attendances = HrEmployee._get_expected_attendances

        def _get_expected_attendances(employee, *args, **kwargs):
            if employee == self.employee:
                raise ValidationError("Faulty attendance")
            return get_expected_attendances(employee, *args, **kwargs)

        with (
            patch.object(HrEmployee, '_get_expected_attendances', _get_expected_attendances),
            self.assertLogs('odoo.addons.hr_attendance.models.hr_attendance', level='WARNING') as logs,
        ):
            self.env['hr.attendance']._cron_auto_check_out()

        self.assertEqual(len(logs.records), 1)
        self.assertIn(f"Automatic check-out skipped for attendance {faulty_attendance.id}", logs.output[0])
        self.assertFalse(faulty_attendance.check_out)
        self.assertTrue(other_attendance.check_out)
        self.assertEqual(other_attendance.out_mode, 'auto_check_out')

    @freeze_time("2024-02-1 23:00:00")
    def test_auto_check_out_more_one_day_delta(self):
        """ Test that the checkout is correct if the delta between the check in and now is > 24 hours"""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1
        })

        attendance_utc_pending = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 1, 30, 8, 0)
        })

        self.assertEqual(attendance_utc_pending.check_out, False)
        self.env['hr.attendance']._cron_auto_check_out()
        self.assertEqual(attendance_utc_pending.check_out, datetime(2024, 1, 30, 17, 0))

    @freeze_time("2024-02-05 23:00:00")
    def test_auto_checkout_past_day(self):
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1,
        })
        attendance_utc_pending_7th_day = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 2, 1, 14, 0),
        })
        self.assertEqual(attendance_utc_pending_7th_day.check_out, False)
        self.env['hr.attendance']._cron_auto_check_out()
        self.assertEqual(attendance_utc_pending_7th_day.check_out, datetime(2024, 2, 1, 23, 0))

    @freeze_time("2024-02-2 20:00:00")
    def test_auto_check_out_calendar_tz(self):
        """Check expected working hours and previously worked hours are from the correct day when
        using a calendar with a different timezone."""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1
        })
        self.jpn_employee.tz = 'Asia/Tokyo'  # UTC+9
        self.jpn_employee.resource_calendar_id.attendance_ids.filtered(lambda a: a.dayofweek == "4" and a.day_period == "afternoon").unlink()

        attendances_jpn = self.env['hr.attendance'].create([
            {
                'employee_id': self.jpn_employee.id,
                'check_in': datetime(2024, 2, 1, 6, 0),
                'check_out': datetime(2024, 2, 1, 7, 0)
            },
            {
                'employee_id': self.jpn_employee.id,
                'check_in': datetime(2024, 2, 1, 21, 0),
                'check_out': datetime(2024, 2, 1, 22, 0)
            },
            {
                'employee_id': self.jpn_employee.id,
                'check_in': datetime(2024, 2, 1, 23, 0)
            }
        ])

        self.env['hr.attendance']._cron_auto_check_out()
        self.assertEqual(attendances_jpn[2].check_out, datetime(2024, 2, 2, 3, 0), "Check-out after 4 hours (4 hours expected from calendar + 1 hours tolerance - 1 hour previous attendance)")

    def test_auto_check_out_lunch_period(self):
        Attendance = self.env['hr.attendance']
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1
        })
        morning, afternoon = Attendance.create([{
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 1, 1, 8, 0),
            'check_out': datetime(2024, 1, 1, 12, 0)
        },
        {
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 1, 1, 13, 0)
        }])

        with freeze_time("2024-01-01 22:00:00"):
            Attendance._cron_auto_check_out()
            self.assertEqual(morning.worked_hours + afternoon.worked_hours, 9)  # 8 hours from calendar's attendances + 1 hour of tolerance
            self.assertEqual(afternoon.check_out, datetime(2024, 1, 1, 18, 0))

    @freeze_time("2026-02-26 07:00:00")
    def test_auto_check_out_specific_time(self):
        """Test various check-in times with 06:00 cutoff"""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_mode': 'specific_time',
            'auto_check_out_specific_time': 6.0,
        })
        night_shift, before_cutoff, one_min_before, midnight, just_after_midnight, already_checked, flexible = self.env['hr.attendance'].create([
            {'employee_id': self.employee.id, 'check_in': datetime(2026, 2, 25, 22, 0)},
            {'employee_id': self.other_employee.id, 'check_in': datetime(2026, 2, 26, 1, 0)},
            {'employee_id': self.jpn_employee.id, 'check_in': datetime(2026, 2, 25, 15, 0)},
            {'employee_id': self.honolulu_employee.id, 'check_in': datetime(2026, 2, 25, 12, 0)},
            {'employee_id': self.no_contract_employee.id, 'check_in': datetime(2026, 2, 25, 23, 1)},
            {'employee_id': self.future_contract_employee.id, 'check_in': datetime(2026, 2, 26, 1, 0), 'check_out': datetime(2026, 2, 26, 4, 30)},
            {'employee_id': self.flexible_employee.id, 'check_in': datetime(2026, 2, 26, 1, 0)},
        ])
        initial_checkout = already_checked.check_out
        self.assertEqual(night_shift.check_out, False)
        self.env['hr.attendance']._cron_auto_check_out_specific_time()
        self.assertEqual(night_shift.check_out, datetime(2026, 2, 26, 6, 0))
        self.assertEqual(night_shift.out_mode, 'auto_check_out')
        self.assertEqual(before_cutoff.check_out, datetime(2026, 2, 26, 6, 0))
        # 06:00 JST = 21:00 UTC previous day (JST = UTC+09:00)
        self.assertEqual(one_min_before.check_out, datetime(2026, 2, 25, 21, 0))
        # 06:00 HST = 16:00 UTC (HST = UTC-10:00)
        self.assertEqual(midnight.check_out, datetime(2026, 2, 25, 16, 0))
        self.assertEqual(just_after_midnight.check_out, datetime(2026, 2, 26, 6, 0))
        self.assertEqual(already_checked.check_out, initial_checkout)
        self.assertEqual(flexible.check_out, datetime(2026, 2, 26, 6, 0))

    @freeze_time("2026-02-27 13:00:00")
    def test_auto_check_out_specific_time_old_attendances(self):
        """Test multiday forgotten and backdated attendances"""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_mode': 'specific_time',
            'auto_check_out_specific_time': 6.0,
        })
        multiday, backdated, very_old = self.env['hr.attendance'].create([
            {'employee_id': self.employee.id, 'check_in': datetime(2026, 2, 24, 1, 0)},
            {'employee_id': self.other_employee.id, 'check_in': datetime(2026, 2, 25, 2, 0)},
            {'employee_id': self.jpn_employee.id, 'check_in': datetime(2026, 2, 25, 16, 0)},
        ])
        self.env['hr.attendance']._cron_auto_check_out_specific_time()
        self.assertEqual(multiday.check_out, datetime(2026, 2, 24, 6, 0))
        self.assertEqual(backdated.check_out, datetime(2026, 2, 25, 6, 0))
        self.assertEqual(very_old.check_out, datetime(2026, 2, 25, 21, 0))

    @freeze_time("2026-02-27 00:30:00")
    def test_auto_check_out_specific_time_edge_times(self):
        """Test cutoff times at start and end of day"""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_mode': 'specific_time',
            'auto_check_out_specific_time': 23.98,
        })
        end_of_day = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2026, 2, 26, 4, 30),
        })
        self.env['hr.attendance']._cron_auto_check_out_specific_time()
        self.assertEqual(end_of_day.check_out, datetime(2026, 2, 26, 23, 59))
        with freeze_time("2026-02-26 07:00:00"):
            self.company.write({'auto_check_out_specific_time': 0.0})
            start_of_day = self.env['hr.attendance'].create({
                'employee_id': self.other_employee.id,
                'check_in': datetime(2026, 2, 25, 16, 30),
            })
            self.env['hr.attendance']._cron_auto_check_out_specific_time()
            self.assertEqual(start_of_day.check_out, datetime(2026, 2, 26, 0, 0))

    @freeze_time("2024-02-01 23:00:00")
    def test_auto_check_out_specific_time_with_later_attendance(self):
        """ In specific time mode, an open attendance followed by a later closed attendance must be checked
        out before the later one starts, instead of overlapping it (which would make the whole cron fail)."""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_mode': 'specific_time',
            'auto_check_out_specific_time': 20.0,
        })
        open_attendance, later_attendance, other_attendance = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2024, 2, 1, 7, 0),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2024, 2, 1, 13, 0),
                'check_out': datetime(2024, 2, 1, 15, 0),
            },
            {
                'employee_id': self.other_employee.id,
                'check_in': datetime(2024, 2, 1, 8, 0),
            },
        ])

        self.env['hr.attendance']._cron_auto_check_out()

        self.assertEqual(open_attendance.check_out, later_attendance.check_in)
        self.assertEqual(open_attendance.out_mode, 'auto_check_out')
        self.assertEqual(later_attendance.check_out, datetime(2024, 2, 1, 15, 0))
        self.assertEqual(other_attendance.check_out, datetime(2024, 2, 1, 20, 0))
        self.assertEqual(other_attendance.out_mode, 'auto_check_out')

    def test_auto_check_out_employee_time_off(self):
        Attendance = self.env['hr.attendance']
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 0.1,
        })
        calendar = self.company.resource_calendar_id.copy({'company_id': self.company.id})
        self.employee.resource_calendar_id = calendar
        self.env['resource.calendar.leaves'].with_company(self.company).create({
            'name': 'Time Off',
            'calendar_id': calendar.id,
            'resource_id': self.employee.resource_id.id,
            'date_from': datetime(2024, 1, 1, 15, 0),
            'date_to': datetime(2024, 1, 1, 17, 0),
        })
        attendance = Attendance.create({
            'employee_id': self.employee.id,
            'check_in': datetime(2024, 1, 1, 8, 0),
        })

        with freeze_time('2024-01-01 17:06:00'):
            Attendance._cron_auto_check_out()

        self.assertEqual(attendance.check_out, datetime(2024, 1, 1, 14, 6))
        self.assertAlmostEqual(attendance.worked_hours, 6.1)
        overtime = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
            ('date', '=', date(2024, 1, 1)),
        ])
        self.assertAlmostEqual(overtime.duration, 0.1)

    def test_auto_check_out_two_weeks_calendar(self):
        """Test case: two weeks calendar with different attendances depending on the week. No morning attendance on
        wednesday of the first week."""
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 0
        })
        self.employee.resource_calendar_id.write({
            'calendar_type': 'variable',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {'date': datetime(2025, 3, 5), 'hour_from': 12, 'hour_to': 16}),
                               (0, 0, {'date': datetime(2025, 3, 12), 'hour_from': 8, 'hour_to': 16})],
        })

        with freeze_time("2025-03-05 22:00:00"):
            att = self.env['hr.attendance'].create({
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 3, 5, 8, 0)
            })
            self.env['hr.attendance']._cron_auto_check_out()
            self.assertEqual(att.worked_hours, 4)
            self.assertEqual(att.check_out, datetime(2025, 3, 5, 12, 0))

        with freeze_time("2025-03-12 22:00:00"):
            att = self.env['hr.attendance'].create({
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 3, 12, 8, 0),
            })
            self.env['hr.attendance']._cron_auto_check_out()
            self.assertEqual(att.worked_hours, 8)
            self.assertEqual(att.check_out, datetime(2025, 3, 12, 16, 0))

    def test_overtime_hours_flexible_resource(self):
        """ Test the computation of overtime hours for a single flexible resource with 8 hours_per_day.
        =========
        Test Case
        1) | 8:00  | 16:00 | -> No overtime
        2) | 12:00 | 18:00 | -> -2 hours of overtime
        3) | 10:00 | 22:00 | -> 4 hours of overtime
        """
        self.flexible_employee.ruleset_id = self.ruleset
        # 1) 8:00 - 16:00 should contain 0 hours of overtime
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2023, 1, 2, 8, 0),
            'check_out': datetime(2023, 1, 2, 16, 0)
        })
        self.assertEqual(attendance.overtime_hours, 0, 'There should be no overtime for the flexible resource.')

        # 2) 12:00 - 18:00 should contain -2 hours of overtime
        # as we expect the employee to work 8 hours per day
        attendance.write({
            'check_in': datetime(2023, 1, 3, 12, 0),
            'check_out': datetime(2023, 1, 3, 18, 0)
        })
        self.assertAlmostEqual(attendance.overtime_hours, 0, 2, 'There should be 0 hours of overtime for the flexible resource.')

        # 3) 10:00 - 22:00 should contain 4 hours of overtime
        attendance.write({
            'check_in': datetime(2023, 1, 4, 10, 0),
            'check_out': datetime(2023, 1, 4, 22, 0)
        })
        self.assertAlmostEqual(attendance.overtime_hours, 4, 2, 'There should be 4 hours of overtime for the flexible resource.')

    def test_overtime_hours_multiple_flexible_resources(self):
        """ Test the computation of overtime hours for multiple flexible resources on a single workday with 8 hours_per_day.
        =========

        We should see that the overtime hours are recomputed correctly when new attendance records are created.

        Test Case
        1) | 8:00  | 12:00 | -> -4 hours of overtime
        2) (| 8:00 | 12:00 |, | 13:00 | 15:00 |) -> (0, -2) hours of overtime
        3) (| 8:00 | 12:00 |, | 13:00 | 15:00 |, | 16:00 | 18:00 |) -> (0, 0, 0) hours of overtime
        """
        self.flexible_employee.ruleset_id = self.ruleset

        # 1) 8:00 - 12:00 should contain -4 hours of overtime
        attendance_1 = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2023, 1, 2, 8, 0),
            'check_out': datetime(2023, 1, 2, 12, 0)
        })
        self.assertAlmostEqual(attendance_1.overtime_hours, 0, 2, 'There should be -4 hours of overtime for the flexible resource.')

        # 2) 8:00 - 12:00 and 13:00 - 15:00 should contain 0 and -2 hours of overtime
        attendance_2 = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2023, 1, 2, 13, 0),
            'check_out': datetime(2023, 1, 2, 15, 0)
        })
        self.assertEqual(attendance_1.overtime_hours, 0, 'There should be no overtime for the flexible resource.')
        self.assertAlmostEqual(attendance_2.overtime_hours, 0, 2, 'There should be 0 hours of overtime for the flexible resource.')

        # 3) 8:00 - 12:00, 13:00 - 15:00 and 16:00 - 18:00 should contain 0, 0 and 0 hours of overtime
        attendance_3 = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2023, 1, 2, 16, 0),
            'check_out': datetime(2023, 1, 2, 18, 0),
        })
        self.assertEqual(attendance_1.overtime_hours, 0, 'There should be no overtime for the flexible resource.')
        self.assertEqual(attendance_2.overtime_hours, 0, 'There should be no overtime for the flexible resource.')
        self.assertEqual(attendance_3.overtime_hours, 0, 'There should be no overtime for the flexible resource.')

    def test_overtime_hours_fully_flexible_resource(self):
        """ Test the computation of overtime hours for a fully flexible resource.
        Fully flexible resources should not have any overtime. """

        # take the flexible resource and set the resource calendar to a fully flexible one
        self.flexible_employee.write({
            'resource_calendar_id': False,
            'hours_per_week': 0,
            'hours_per_day': 0,
        })

        # 1) 8:00 - 16:00 should contain 0 hours of overtime
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2023, 1, 2, 8, 0),
            'check_out': datetime(2023, 1, 2, 16, 0)
        })
        self.assertEqual(attendance.overtime_hours, 0, 'There should be no overtime for the fully flexible resource.')

        # 2) 16:00 - 09:00 (next day) should contain 0 hours of overtime
        attendance.write({
            'check_in': datetime(2023, 1, 3, 16, 0),
            'check_out': datetime(2023, 1, 4, 9, 0)
        })
        self.assertEqual(attendance.overtime_hours, 0, 'There should be no overtime for the fully flexible resource.')

        # A 'non working days' rule is use to match every single day for fully flexible resource,
        # because their working days were read from an empty schedule, so the whole attendance
        # was turned into overtime.
        self.env['hr.attendance.overtime.rule'].create({
            'name': "Rule non working days",
            'base_off': 'timing',
            'timing_type': 'non_work_days',
            'ruleset_id': self.ruleset.id,
        })

        # 3) on weekday
        attendance.write({
            'check_in': datetime(2026, 9, 1, 9, 0),
            'check_out': datetime(2026, 9, 1, 18, 0),
        })
        self.assertEqual(attendance.overtime_hours, 0)

        # 4) on weekend
        attendance.write({
            'check_in': datetime(2026, 9, 6, 9, 0),
            'check_out': datetime(2026, 9, 6, 18, 0),
        })
        self.assertEqual(attendance.overtime_hours, 0)

    def test_overtime_flexible_non_consecutive_days(self):
        """ A flexible hours employee working exactly their weekly budget
        spread across non consecutive days must not generate overtime. """
        self.flexible_employee.ruleset_id = self.ruleset
        self.flexible_employee.tz = 'Europe/Brussels'
        self.flexible_employee.write({
            'hours_per_day': 8,
            'hours_per_week': 16,
        })
        # Jan 6 2025 = Monday, Jan 11 = Saturday
        attendances = self.env['hr.attendance'].create([
            {'employee_id': self.flexible_employee.id, 'check_in': datetime(2025, 1, 6, 7, 0), 'check_out': datetime(2025, 1, 6, 15, 0)},
            {'employee_id': self.flexible_employee.id, 'check_in': datetime(2025, 1, 11, 7, 0), 'check_out': datetime(2025, 1, 11, 15, 0)},
        ])
        for att in attendances:
            self.assertEqual(att.overtime_hours, 0)

    def test_expected_hours_flexible_resource_weekly_limit(self):
        base_date = datetime(2024, 4, 1)  # Monday
        flexible_employee = self.env['hr.employee'].create({
            'name': 'Weekly Flexi',
            'company_id': self.company.id,
            'tz': 'UTC',
            'date_version': base_date.date(),
            'contract_date_start': base_date.date(),
            'resource_calendar_id': False,
            'hours_per_day': 8,
            'hours_per_week': 32,
            'ruleset_id': self.ruleset.id,
        })

        self.env['hr.attendance'].create([
            {
                'employee_id': flexible_employee.id,
                'check_in': base_date + timedelta(days=i, hours=9),
                'check_out': base_date + timedelta(days=i, hours=17),
            }
            for i in range(1, 5)
        ])
        attendances = self.env['hr.attendance'].search([('employee_id', '=', flexible_employee.id)], order='check_in')
        self.assertEqual(attendances.mapped('expected_hours'), [8, 8, 8, 8])

        self.env['hr.attendance'].create({
            'employee_id': flexible_employee.id,
            'check_in': base_date + timedelta(hours=9),
            'check_out': base_date + timedelta(hours=17),
        })
        attendances = self.env['hr.attendance'].search([('employee_id', '=', flexible_employee.id)], order='check_in')
        self.assertEqual(attendances.mapped('expected_hours'), [8, 8, 8, 8, 0])
        self.assertEqual(attendances.mapped('overtime_hours'), [0, 0, 0, 0, 8])

    def test_expected_hours_flexible_resource_weekly_limit_public_holiday(self):
        base_date = datetime(2026, 5, 25)  # Monday
        company_calendar = self.company.resource_calendar_id.copy({'company_id': self.company.id})
        self.company.resource_calendar_id = company_calendar
        flexible_employee = self.env['hr.employee'].create({
            'name': 'Weekly Holiday Flexi',
            'company_id': self.company.id,
            'tz': 'UTC',
            'date_version': base_date.date(),
            'contract_date_start': base_date.date(),
            'resource_calendar_id': False,
            'hours_per_day': 8,
            'hours_per_week': 40,
            'ruleset_id': self.ruleset.id,
        })
        self.env['resource.calendar.leaves'].with_company(self.company).create({
            'name': 'Public Holiday',
            'calendar_id': company_calendar.id,
            'date_from': base_date,
            'date_to': base_date.replace(hour=23, minute=59, second=59),
        })

        self.env['hr.attendance'].create([
            {
                'employee_id': flexible_employee.id,
                'check_in': base_date + timedelta(days=i, hours=9),
                'check_out': base_date + timedelta(days=i, hours=17),
            }
            for i in range(1, 6)
        ])

        attendances = self.env['hr.attendance'].search([('employee_id', '=', flexible_employee.id)], order='check_in')
        self.assertEqual(attendances.mapped('expected_hours'), [8, 8, 8, 8, 0])
        self.assertEqual(attendances.mapped('overtime_hours'), [0, 0, 0, 0, 8])

    @freeze_time('2026-09-14')
    def test_expected_hours_flexible_resource_weekly_limit_historical_version(self):
        base_date = datetime(2024, 4, 1)  # Monday
        flexible_employee = self.env['hr.employee'].create({
            'name': 'Historical Weekly Flexi',
            'company_id': self.company.id,
            'tz': 'UTC',
            'date_version': base_date.date(),
            'contract_date_start': base_date.date(),
            'resource_calendar_id': False,
            'hours_per_day': 8,
            'hours_per_week': 32,
            'ruleset_id': self.ruleset.id,
        })
        flexible_employee.create_version({
            'date_version': date(2026, 1, 1),
            'resource_calendar_id': False,
            'hours_per_day': 8,
            'hours_per_week': 40,
            'ruleset_id': self.ruleset.id,
        })

        self.env['hr.attendance'].create([
            {
                'employee_id': flexible_employee.id,
                'check_in': base_date + timedelta(days=i, hours=9),
                'check_out': base_date + timedelta(days=i, hours=17),
            }
            for i in range(5)
        ])

        attendances = self.env['hr.attendance'].search([('employee_id', '=', flexible_employee.id)], order='check_in')
        self.assertEqual(attendances.mapped('expected_hours'), [8, 8, 8, 8, 0])
        self.assertEqual(attendances.mapped('overtime_hours'), [0, 0, 0, 0, 8])

    def test_overtime_flexible_resource_timezones(self):
        """ A flexible hours employee only gets overtime for the hours worked beyond
        their daily hours, on both sides of UTC. """
        # A Monday per timezone, worked 07:00-12:00 and 13:00-21:00 local time (UTC below)
        for tz, (morning, afternoon) in {
            'America/Los_Angeles': (  # Oct 19 2026, UTC-7
                (datetime(2026, 10, 19, 14, 0), datetime(2026, 10, 19, 19, 0)),
                (datetime(2026, 10, 19, 20, 0), datetime(2026, 10, 20, 4, 0)),
            ),
            'America/New_York': (  # Oct 26 2026, UTC-4
                (datetime(2026, 10, 26, 11, 0), datetime(2026, 10, 26, 16, 0)),
                (datetime(2026, 10, 26, 17, 0), datetime(2026, 10, 27, 1, 0)),
            ),
            'Asia/Kolkata': (  # Nov 2 2026, UTC+5:30
                (datetime(2026, 11, 2, 1, 30), datetime(2026, 11, 2, 6, 30)),
                (datetime(2026, 11, 2, 7, 30), datetime(2026, 11, 2, 15, 30)),
            ),
            'Pacific/Auckland': (  # Nov 9 2026, UTC+13
                (datetime(2026, 11, 8, 18, 0), datetime(2026, 11, 8, 23, 0)),
                (datetime(2026, 11, 9, 0, 0), datetime(2026, 11, 9, 8, 0)),
            ),
        }.items():
            with self.subTest(tz=tz):
                self.flexible_employee.tz = tz
                attendances = self.env['hr.attendance'].create([
                    {'employee_id': self.flexible_employee.id, 'check_in': check_in, 'check_out': check_out}
                    for check_in, check_out in (morning, afternoon)
                ])
                self.assertEqual(attendances.mapped('overtime_hours'), [0, 5])

    def test_refuse_timeoff(self):
        self.company.write({
            "attendance_overtime_validation": "by_manager"
        })
        self.employee.tz = 'Europe/Brussels'
        # employee_tz and calendar_tz should be the same.
        # Currently due to this mismatch one hour in added
        # (because the employee stop working at 13h brussels so 12h UTC so before the lunch period)
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 2, 8, 0),
            'check_out': datetime(2023, 1, 3, 12, 0)
        })
        # hours are with the Europe/Brussels timezone
        # This employee works from 9h -> 0h (the 2nd)
        # he should works 8h
        # 15 - 8 = 7h of overtime
        # and from 0h -> 13h (the 3rd)
        # he should works 8h
        # 13 - 8 = 5h of overtime
        # so he should have 12 hours of overtime this day
        overtime = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
        ])
        self.assertItemsEqual(overtime.mapped('duration'), [7, 5])
        self.assertEqual(attendance.validated_overtime_hours, 0)
        overtime.action_approve()
        self.assertEqual(attendance.validated_overtime_hours, 12)
        self.assertEqual(attendance.overtime_hours, attendance.validated_overtime_hours)

        attendance.action_refuse_overtime()
        self.assertEqual(attendance.validated_overtime_hours, 0)

        # Create 2 attendance to avoid to work during lunch period; the overtime duration should be one hour less
        attendances = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 12, 18, 8, 0),
                'check_out': datetime(2025, 12, 18, 11, 0)  # == 12h Europe/Bussels
            }, {
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 12, 18, 12, 0),  # == 13h Europe/Bussels
                'check_out': datetime(2025, 12, 19, 11, 0)
            },
        ])
        overtimes = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
            ('date', '>=', datetime(2025, 12, 18).date())
        ])
        self.assertItemsEqual(overtimes.mapped('duration'), [6, 4])
        self.assertEqual(sum(attendances.mapped('validated_overtime_hours')), 0)
        overtimes.action_approve()
        self.assertEqual(sum(attendances.mapped('validated_overtime_hours')), 10)
        self.assertEqual(sum(attendances.mapped('overtime_hours')), sum(attendances.mapped('validated_overtime_hours')))

        attendances.action_refuse_overtime()
        self.assertEqual(sum(attendances.mapped('validated_overtime_hours')), 0)

    def test_no_validation_extra_hours_change(self):
        """
         Check that manual edits are recomputed when updating another attendance,
         but flags the record as 'to_approve'
        """
        self.company.attendance_overtime_validation = "no_validation"

        attendance = self.env['hr.attendance']
        # Form is used here as it will send a `validated_overtime_hours` value of 0 when saved.
        # This should not be considered as a manual edition of the field by the user.
        with Form(attendance) as attendance_form:
            attendance_form.employee_id = self.employee
            attendance_form.check_in = datetime(2023, 1, 2, 8, 0)
            attendance_form.check_out = datetime(2023, 1, 2, 18, 0)
        attendance = attendance_form.save()

        self.assertAlmostEqual(attendance.overtime_hours, 2, 2)
        self.assertAlmostEqual(attendance.validated_overtime_hours, 2, 2)

        attendance.linked_overtime_ids.manual_duration = 0.5
        self.assertNotEqual(attendance.validated_overtime_hours, attendance.overtime_hours)

        # Create another attendance for the same employee
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 8, 0),
            'check_out': datetime(2023, 1, 4, 18, 0)
        })
        # The hours will now be recomputed
        # But they should have the 'approved' status since it is on a different day and there is only daily rules
        self.assertEqual(attendance.overtime_status, 'approved')
        self.assertAlmostEqual(attendance.linked_overtime_ids.duration, 2.0, 2, "Math should be reset to 2.0")
        self.assertEqual(attendance.validated_overtime_hours, 0.5, "Validated hours should be 0.5 as it was already approved")

    def _check_overtimes(self, overtimes, vals_list):
        self.assertEqual(len(overtimes), len(vals_list), "Wrong number of overtimes")
        for overtime, vals in zip(overtimes, vals_list):
            for k, v in vals.items():
                self.assertEqual(overtime[k], v)

    def test_overtime_rule_timing(self):
        version = self.employee._get_version(date(2025, 8, 20))
        version.tz = 'Europe/Brussels'
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Test Timing Ruleset',
            'rule_ids': [
                Command.create({
                    'name': "Company Schedule",
                    'base_off': 'timing',
                    'timing_type': 'schedule',
                    'resource_calendar_id': self.company.resource_calendar_id.id,
                }),
                Command.create({
                    'name': "Naptime",
                    'base_off': 'timing',
                    'timing_type': 'work_days',
                    'timing_start': 14,
                    'timing_stop': 15,
                }),
            ],
        })

        version.ruleset_id = ruleset
        self.europe_employee.ruleset_id = ruleset

        self.env['hr.attendance'].create({
            'employee_id': self.europe_employee.id,
            'check_in': datetime(2025, 8, 20, 5, 0),  # 7h Europe/Brussels
            'check_out': datetime(2025, 8, 20, 14, 0),  # 16h Europe/Brussels
        })
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2025, 8, 20, 7, 0),
            'check_out': datetime(2025, 8, 20, 16, 0),
        })
        overtimes_by_employee = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', 'in', [self.employee.id, self.europe_employee.id]),
        ]).grouped('employee_id')
        self._check_overtimes(overtimes_by_employee.get(self.employee), [
            {  # 7:00 -> 8:00 & 12:00 -> 13:00 (no check out during lunch)
                'date': date(2025, 8, 20),
                'duration': 2,
            },
            {  # 14:00 -> 15:00
                'date': date(2025, 8, 20),
                'duration': 1,
            },
        ])

        self._check_overtimes(overtimes_by_employee.get(self.europe_employee), [
            {  # 7:00 -> 8:00 & 12:00 -> 13:00 (no check out during lunch)
                'date': date(2025, 8, 20),
                'duration': 2,
            },
            {  # 14:00 -> 15:00
                'date': date(2025, 8, 20),
                'duration': 1,
            },
        ])

    def test_overtime_rule_quantity(self):
        version = self.employee._get_version(date(2025, 8, 20))
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Test Qty Ruleset',
            'rule_ids': [
                Command.create({
                    'name': "> 9h/d",
                    'base_off': 'quantity',
                    'quantity_period': 'day',
                    'expected_hours_from_contract': False,
                    'expected_hours': 9,
                }),
                Command.create({
                    'name': "Weekly Overtime",
                    'base_off': 'quantity',
                    'quantity_period': 'week',
                    'expected_hours_from_contract': False,
                    'expected_hours': 40,
                }),
            ],
        })

        version.ruleset_id = ruleset

        # 10h on monday: 1h daily ot
        # 8h on tue-thu (24h)
        # 10h on friday: 1h daily ot
        # 10 + 24 + 10 - 40 = 4 weekly ot
        # Expected result:
        # * monday, friday: 1 h daily ot each on the end of the day, that are also weekly
        # * friday: 4h weekly, 1 overlaps with the hours
        # * total = 1 + 4 = 5
        self.env['hr.attendance'].create([
            # monday 8-18: 10h
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 8, 18, 6, 0),
                'check_out': datetime(2025, 8, 18, 16, 0),
            },
            # friday 8-19: 10h
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 8, 22, 6, 0),
                'check_out': datetime(2025, 8, 22, 16, 0),
            },
            # tue-thu 8-17: 8h each
            *[{
                'employee_id': self.employee.id,
                'check_in': datetime(2025, 8, day, 6, 0),
                'check_out': datetime(2025, 8, day, 14, 0),
            } for day in range(19, 22)]
        ])

        overtimes = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
        ])

        self.assertAlmostEqual(sum(ot.duration for ot in overtimes), 5.0, 2)
        self._check_overtimes(overtimes, [
            {  # monday 17:00->18:00 (weekly + monday daily)
                'date': date(2025, 8, 18),
                'duration': 1,
            },
            {  # friday 14:00->17:00 (weekly)
                'date': date(2025, 8, 22),
                'duration': 3,
            },
            {  # friday 18:00->19:00 (weekly + friday daily)
                'date': date(2025, 8, 22),
                'duration': 1,
            },
        ])

    def test_overtime_rule_combined(self):
        # TODO
        pass

    @freeze_time("2025-02-01 23:00:00")
    def test_single_checkin_system(self):
        # ==========================================================================================================
        # Once an employee has checked in, they should not be able to check in or check out again.
        # The auto-checkout feature will automatically check out the employee when it runs.
        # Case: Employee already checked in and trying to checkin/checkout -> shouldn't be allowed
        # ==========================================================================================================
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1,
            'single_check_in': True,
        })
        attendance_pending = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2025, 2, 1, 14, 0),
        })

        # Case 1 checkout not by systray
        self.employee._attendance_action_change()
        self.assertFalse(attendance_pending.check_out)

        # Case 1 checkout by systray
        with self.assertRaises(UserError):
            self.employee.with_context({'is_from_systray_check_in_out': True})._attendance_action_change()
        self.assertFalse(attendance_pending.check_out)

        # auto checkout ran, checkout time should have value.
        self.env['hr.attendance']._cron_auto_check_out()
        self.assertTrue(attendance_pending.check_out)

        # employee checkin next day, should be able to checkin
        with freeze_time('2025-02-02'):
            self.assertEqual(self.employee.attendance_state, 'checked_out')
            self.employee._attendance_action_change()
            self.assertEqual(self.employee.attendance_state, 'checked_in')

    @freeze_time("2025-02-01 23:00:00")
    def test_single_checkin_system_flexible_resource(self):
        # ==========================================================================================================
        # Flexible working employee should not be affected by single_checkin_feature
        # ==========================================================================================================
        self.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 1,
            'single_check_in': True,
        })
        flexible_employee_attendance = self.env['hr.attendance'].create({
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2025, 2, 1, 14, 0),
        })

        self.flexible_employee.with_context({'is_from_systray_check_in_out': True})._attendance_action_change()
        self.assertTrue(flexible_employee_attendance.check_out)

    def test_overtime_rule_timing_type_not_set(self):
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Test Timing Ruleset',
            'rule_ids': [
                Command.create({
                    'name': "Company Schedule",
                    'base_off': 'timing',
                }),
            ],
        })

        self.assertEqual(ruleset.rule_ids.timing_type, 'work_days',
                 "Employee work Timing type should default to 'work_days' when not set.")

    @freeze_time("2026-06-11 18:00:00")
    def test_employee_overtime_with_multiple_attendance_lines(self):
        """Validate that multiple overtime lines for today are summed correctly
        and that the entire attendance_employee_data response is consistent.
        """
        attendance_id = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime.combine(date.today(), time(7, 0)),
            'check_out': datetime.combine(date.today(), time(12, 0)),
        })
        domain = {
            'attendance_id': attendance_id.id,
            'date': date.today(),
            'duration': 5,
        }
        if 'compensable_as_leave' in self.env['hr.attendance.overtime.line']._fields:
            domain.update({
                'compensable_as_leave': True,
                'leave_compensation_rate': 1.0,
            })
        self.env['hr.attendance.overtime.line'].create([domain for _ in range(2)])
        token = self.employee.company_id.attendance_kiosk_key
        response = self.make_jsonrpc_request(
            '/hr_attendance/attendance_employee_data',
            {'token': token, 'employee_id': self.employee.id},
        )
        self.assertEqual(response.get('hours_previously_today'), 0)
        self.assertEqual(response.get('hours_today'), 5)
        self.assertEqual(response.get('last_attendance_worked_hours'), 5)
        self.assertEqual(response.get('overtime_today'), 10)
        self.assertEqual(response.get('total_overtime'), 10)

    def test_overtime_with_public_leave_timing_type(self):
        """
        Validate that a public leave timing type is correctly applied.
        Comapny 1 has a public holiday, while Company 2 does not.
        Employee from Company 2 should not get overtime for working that day.
        Also Employee from Company 1 should not get overtime for working on a weekend.
        """

        with freeze_time("2025-11-11 12:00:00"):
            self.env.user.tz = 'UTC'  # to avoid to shift the public holidays hours
            company_be = self.env['res.company'].create({'name': 'Odoo BE'})
            company_de = self.env['res.company'].create({'name': 'Odoo DE'})

            self.env['resource.calendar.leaves'].with_company(company_be).create({
                'name': 'Armistice Day',
                'date_from': datetime(2025, 11, 11, 0, 0, 0),
                'date_to': datetime(2025, 11, 11, 23, 59, 59),
                'calendar_id': company_be.resource_calendar_id.id,
                'company_id': company_be.id,
            })

            ruleset_be = self.env['hr.attendance.overtime.ruleset'].with_company(company_be).create({
                'name': 'Ruleset schedule timing',
                'rule_ids': [Command.create({
                        'name': 'Rule schedule timing',
                        'base_off': 'timing',
                        'timing_type': 'public_leave',
                        'timing_start': 0,
                        'timing_stop': 24,
                    })],
            })
            ruleset_de = self.env['hr.attendance.overtime.ruleset'].with_company(company_de).create({
                'name': 'Ruleset schedule timing',
                'rule_ids': [Command.create({
                        'name': 'Rule schedule timing',
                        'base_off': 'timing',
                        'timing_type': 'public_leave',
                        'timing_start': 0,
                        'timing_stop': 24,
                    })],
            })

            employee_be = self.env['hr.employee'].with_company(company_be).create({
                'name': 'Hans Belgian',
                'ruleset_id': ruleset_be.id,
            })
            employee_de = self.env['hr.employee'].with_company(company_de).create({
                'name': 'Henry German',
                'ruleset_id': ruleset_de.id,
            })

            attendance_company_be = self.env['hr.attendance'].create({
                'employee_id': employee_be.id,
                'check_in': datetime(2025, 11, 11, 8, 0),
                'check_out': datetime(2025, 11, 11, 17, 0),
            })
            attendance_company_de = self.env['hr.attendance'].create({
                'employee_id': employee_de.id,
                'check_in': datetime(2025, 11, 11, 8, 0),
                'check_out': datetime(2025, 11, 11, 17, 0),
            })
            attendance_saturday_be = self.env['hr.attendance'].create({
                'employee_id': employee_be.id,
                'check_in': datetime(2025, 11, 15, 8, 0),  # Saturday
                'check_out': datetime(2025, 11, 15, 17, 0),
            })

            self.assertAlmostEqual(attendance_company_be.overtime_hours, 9, 2, "Employee from Company 1 should have overtime for working on a public holiday.")
            self.assertAlmostEqual(attendance_company_de.overtime_hours, 0, 2, "Employee from Company 2 should not have overtime for working on a non-holiday day.")
            self.assertAlmostEqual(attendance_saturday_be.overtime_hours, 0, 2, "Shouldn't have overtime for working on a public holiday.")

    def test_overtime_with_public_holidays(self):
        """ Comapny 1 has a public holiday, while Company 2 does not.
            Employee from Company 2 should not get overtime for working that day.
        """
        with freeze_time("2025-11-11 12:00:00"):
            self.env.user.tz = 'UTC'  # to avoid to shift the public holidays hours
            company_be = self.env['res.company'].create({'name': 'Odoo BE'})
            company_de = self.env['res.company'].create({'name': 'Odoo DE'})

            self.env['resource.calendar.leaves'].with_company(company_be).create({
                'name': 'Armistice Day',
                'date_from': datetime(2025, 11, 11, 0, 0, 0),
                'date_to': datetime(2025, 11, 11, 23, 59, 59),
                'calendar_id': company_be.resource_calendar_id.id,
                'company_id': company_be.id,
            })

            ruleset_be = self.env['hr.attendance.overtime.ruleset'].with_company(company_be).create({
                'name': 'Ruleset schedule timing',
                'rule_ids': [Command.create({
                        'name': 'Rule schedule timing',
                        'base_off': 'timing',
                        'timing_type': 'non_work_days',
                        'timing_start': 0,
                        'timing_stop': 24,
                    })],
            })
            ruleset_de = self.env['hr.attendance.overtime.ruleset'].with_company(company_de).create({
                'name': 'Ruleset schedule timing',
                'rule_ids': [Command.create({
                        'name': 'Rule schedule timing',
                        'base_off': 'timing',
                        'timing_type': 'non_work_days',
                        'timing_start': 0,
                        'timing_stop': 24,
                    })],
            })

            employee_be = self.env['hr.employee'].with_company(company_be).create({
                'name': 'Hans Belgian',
                'ruleset_id': ruleset_be.id,
            })
            employee_de = self.env['hr.employee'].with_company(company_de).create({
                'name': 'Henry German',
                'ruleset_id': ruleset_de.id,
            })

            attendances_company_be = self.env['hr.attendance'].create([
                {
                    'employee_id': employee_be.id,
                    'check_in': datetime(2025, 11, 11, 8, 0),
                    'check_out': datetime(2025, 11, 11, 12, 0),
                },
                {
                    'employee_id': employee_be.id,
                    'check_in': datetime(2025, 11, 11, 13, 0),
                    'check_out': datetime(2025, 11, 11, 17, 0),
                }
            ])
            attendances_company_de = self.env['hr.attendance'].create([
                {
                    'employee_id': employee_de.id,
                    'check_in': datetime(2025, 11, 11, 8, 0),
                    'check_out': datetime(2025, 11, 11, 12, 0),
                },
                {
                    'employee_id': employee_de.id,
                    'check_in': datetime(2025, 11, 11, 13, 0),
                    'check_out': datetime(2025, 11, 11, 17, 0),
                }
            ])

            self.assertAlmostEqual(sum(attendances_company_be.mapped('overtime_hours')), 8, 2, "Employee from Company 1 should have overtime for working on a public holiday.")
            self.assertAlmostEqual(sum(attendances_company_de.mapped('overtime_hours')), 0, 2, "Employee from Company 2 should not have overtime for working on a non-holiday day.")

    def test_officer_access_on_overtime_records(self):
        user1 = new_test_user(self.env, login='user1', groups='hr_attendance.group_hr_attendance_officer', company_id=self.company.id).with_company(self.company)
        self.other_employee.attendance_manager_id = user1.id
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.other_employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 20, 0)
        })
        self.assertTrue(attendance.with_user(user1).linked_overtime_ids.rule_ids.has_access("read"))

    def test_attendance_overtime_with_timing_rule_cross_midnight(self):
        """Test attendance creation when the overtime timing rule crosses midnight."""
        self.employee.ruleset_id.rule_ids.base_off = 'timing'
        self.employee.ruleset_id.rule_ids.timing_start = 14
        self.employee.ruleset_id.rule_ids.timing_stop = 5
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 18, 0)
        })

        self.assertEqual(attendance.worked_hours, 10.0)
        self.assertEqual(attendance.overtime_hours, 4.0)
        self.assertEqual(attendance.expected_hours, 6.0)

    def test_company_tolerance_multiple_attendances(self):
        """
        This test checks that the company tolerance is correct in case of multiple attendances registered
        for a same day.
        """
        self.employee.ruleset_id.rule_ids.employer_tolerance = 0.25
        attendance_1, attendance_2, attendance_3, attendance_4, attendance_5, attendance_6 = self.env['hr.attendance'].create([{
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 7, 0),
            'check_out': datetime(2023, 1, 4, 8, 0)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 12, 0),
            'check_out': datetime(2023, 1, 4, 19, 30)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 5, 7, 0),
            'check_out': datetime(2023, 1, 5, 8, 0)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 5, 12, 0),
            'check_out': datetime(2023, 1, 5, 19, 14)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 6, 7, 44),
            'check_out': datetime(2023, 1, 6, 12, 00)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 6, 13, 30),
            'check_out': datetime(2023, 1, 6, 17, 44)
        }])
        expected = (0.0, 0.5, 0.0, 0.0, 0.0, 0.5)
        actual = (
            attendance_1.overtime_hours,
            attendance_2.overtime_hours,
            attendance_3.overtime_hours,
            attendance_4.overtime_hours,
            attendance_5.overtime_hours,
            attendance_6.overtime_hours,
        )

        for a, e in zip(actual, expected):
            self.assertAlmostEqual(a, e)

    def test_employee_tolerance_multiple_attendances(self):
        """
        This test checks that the employee tolerance is correct in case of multiple attendances registered
        for a same day.
        """
        self.employee.ruleset_id.rule_ids.employee_tolerance = 0.25
        self.employee.company_id.absence_management = True
        self.employee.ruleset_id.rule_ids.company_id = self.employee.company_id
        attendance_1, attendance_2, attendance_3, attendance_4, attendance_5, attendance_6 = self.env['hr.attendance'].create([{
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 7, 0),
            'check_out': datetime(2023, 1, 4, 8, 0)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 12, 0),
            'check_out': datetime(2023, 1, 4, 18, 30)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 5, 7, 0),
            'check_out': datetime(2023, 1, 5, 8, 0)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 5, 12, 0),
            'check_out': datetime(2023, 1, 5, 18, 54)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 6, 7, 44),
            'check_out': datetime(2023, 1, 6, 12, 00)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 6, 13, 30),
            'check_out': datetime(2023, 1, 6, 16, 44)
        }])

        expected = (0.0, -0.5, 0.0, 0.0, 0.0, -0.5)
        actual = (
            attendance_1.overtime_hours,
            attendance_2.overtime_hours,
            attendance_3.overtime_hours,
            attendance_4.overtime_hours,
            attendance_5.overtime_hours,
            attendance_6.overtime_hours,
        )

        for a, e in zip(actual, expected):
            self.assertAlmostEqual(a, e)

    def test_check_linked_overtime_to_attendance(self):
        morning_att, afternoon_att = self.env['hr.attendance'].create([{
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 7, 0),
            'check_out': datetime(2023, 1, 4, 11, 0)
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 12, 0),
            'check_out': datetime(2023, 1, 4, 19, 30)
        }])
        overtime_lines = (morning_att + afternoon_att).linked_overtime_ids
        self.assertFalse(morning_att.linked_overtime_ids)
        # The overtime line is linked to the afternoon attendance
        self.assertTrue(afternoon_att.linked_overtime_ids)
        # Should be the same as it's the reverse checking
        self.assertEqual(overtime_lines.attendance_id, afternoon_att)

    def test_overtime_across_midnight_in_utc_timezone(self):
        self.europe_employee.tz = 'UTC'
        self.europe_employee.ruleset_id = self.ruleset
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.europe_employee.id,
            'check_in': datetime(2026, 2, 3, 22, 0),
            'check_out': datetime(2026, 2, 4, 2, 0),
        })

        self.assertEqual(attendance.worked_hours, 4.0)
        self.assertEqual(attendance.overtime_hours, 0.0)

        overtime_attendance = self.env['hr.attendance'].create({
            'employee_id': self.europe_employee.id,
            'check_in': datetime(2026, 2, 5, 22, 0),
            'check_out': datetime(2026, 2, 6, 10, 0),
        })

        self.assertEqual(overtime_attendance.worked_hours, 12.0)
        self.assertEqual(overtime_attendance.overtime_hours, 2.0)  # overtime should be 2 hours as the employee works 10 hours on the 5th of February

    def test_overtime_across_midnight_in_utc_plus_timezone(self):
        self.jpn_employee.ruleset_id = self.ruleset
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.jpn_employee.id,        # UTC+9
            'check_in': datetime(2026, 2, 3, 13, 0),    # 3rd 22:00 in Tokyo is 3rd 13:00 UTC
            'check_out': datetime(2026, 2, 3, 17, 0),   # 4th 02:00 in Tokyo is 3rd 17:00 UTC
        })

        self.assertEqual(attendance.worked_hours, 4.0)
        self.assertEqual(attendance.overtime_hours, 0.0)

        overtime_attendance = self.env['hr.attendance'].create({
            'employee_id': self.jpn_employee.id,        # UTC+9
            'check_in': datetime(2026, 2, 5, 13, 0),    # 5th 22:00 in Tokyo is 5th 13:00 UTC
            'check_out': datetime(2026, 2, 6, 1, 0),    # 6th 10:00 in Tokyo is 6h 01:00 UTC
        })

        self.assertEqual(overtime_attendance.worked_hours, 12.0)
        self.assertEqual(overtime_attendance.overtime_hours, 2.0)

    def test_overtime_across_midnight_in_utc_minus_timezone(self):
        self.honolulu_employee.ruleset_id = self.ruleset
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.honolulu_employee.id,   # UTC-10
            'check_in': datetime(2026, 2, 4, 8, 0),     # 3rd 22:00 in Honolulu is 4th 08:00 UTC
            'check_out': datetime(2026, 2, 4, 12, 0),   # 4th 02:00 in Honolulu is 4th 12:00 UTC
        })

        self.assertEqual(attendance.worked_hours, 4.0)
        self.assertEqual(attendance.overtime_hours, 0.0)

        overtime_attendance = self.env['hr.attendance'].create({
            'employee_id': self.honolulu_employee.id,   # UTC-10
            'check_in': datetime(2026, 2, 6, 8, 0),     # 5th 22:00 in Honolulu is 6th 08:00 UTC
            'check_out': datetime(2026, 2, 6, 20, 0),   # 6th 10:00 in Honolulu is 6th 20:00 UTC
        })

        self.assertEqual(overtime_attendance.worked_hours, 12.0)
        self.assertEqual(overtime_attendance.overtime_hours, 2.0)

    def test_overtime_access_rules(self):
        """Test ir.rules on hr.attendance.overtime.line per access level:
        - own_reader (base user): can only read their own overtime lines.
        - officer: can read overtime lines of managed employees and their own.
        - admin (group_hr_attendance_user): can read all overtime lines.
        """
        officer_user = new_test_user(self.env, login='officer', groups='base.group_user,hr_attendance.group_hr_attendance_officer', company_id=self.company.id).with_company(self.company)
        own_reader_user = new_test_user(self.env, login='own_reader', groups='hr_attendance.group_hr_attendance_own_reader', company_id=self.company.id).with_company(self.company)
        officer_employee, own_reader_employee = self.env['hr.employee'].create([{
            'name': 'Officer Employee',
            'user_id': officer_user.id,
            'company_id': self.company.id,
            'tz': 'UTC',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': self.company.resource_calendar_id.id,
            'ruleset_id': self.ruleset.id,
        }, {
            'name': 'Own Reader Employee',
            'user_id': own_reader_user.id,
            'company_id': self.company.id,
            'tz': 'UTC',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': self.company.resource_calendar_id.id,
            'ruleset_id': self.ruleset.id,
        }])
        self.other_employee.attendance_manager_id = officer_user.id
        self.env['hr.attendance'].create([{
            'employee_id': own_reader_employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 19, 0),  # 3h overtime
        }, {
            'employee_id': officer_employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 19, 0),
        }, {
            'employee_id': self.other_employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 19, 0),
        }])
        overtime_line = self.env['hr.attendance.overtime.line']
        all_lines = overtime_line.search([('employee_id', 'in', (own_reader_employee | officer_employee | self.other_employee).ids)])
        self.assertEqual(len(all_lines.employee_id), 3)
        self.assertEqual(own_reader_employee.total_overtime, 3)
        self.assertEqual(self.other_employee.total_overtime, 3)
        self.assertEqual(officer_employee.total_overtime, 3)

        # Basic user: should only have access to his own overtime_ids and total_overtime
        own_reader_lines = overtime_line.with_user(own_reader_user).search([])
        self.assertEqual(own_reader_lines.employee_id, own_reader_employee)
        with self.assertRaises(AccessError, msg="Simple user should not have access to others overtime lines"):
            _ = self.other_employee.with_user(own_reader_user).overtime_ids
        self.assertEqual(
            own_reader_employee.with_user(own_reader_user).total_overtime, 3,
            "Basic user should be able to access his own overtime hours",
        )
        self.assertEqual(
            self.other_employee.with_user(own_reader_user).total_overtime, 0,
            "Basic user should not have access to others overtime hours",
        )  # access denied, _compute_total_overtime() silently fails and returns 0

        # Officer: can access his managed employees overtime_ids and total_overtime
        officer_lines = overtime_line.with_user(officer_user).search([])
        self.assertEqual(officer_lines.mapped('employee_id'), officer_employee | self.other_employee)
        with self.assertRaises(AccessError, msg="Officer user should not have access to non-managed employee overtime lines"):
            _ = own_reader_employee.with_user(officer_user).overtime_ids
        self.assertEqual(
            self.other_employee.with_user(officer_user).total_overtime, 3,
            "Officer user should be able to access his managed employee overtime hours",
        )
        self.assertEqual(
            own_reader_employee.with_user(officer_user).total_overtime, 0,
            "Officer user should not have access to non managed employee overtime hours",
        )

        # Admin: can access all employees overtime_ids and total_overtime
        admin_lines = overtime_line.with_user(self.user).search([])
        self.assertIn(own_reader_employee, admin_lines.employee_id)
        self.assertIn(officer_employee, admin_lines.employee_id)
        self.assertIn(self.other_employee, admin_lines.employee_id)
        self.assertEqual(
            self.other_employee.with_user(self.user).total_overtime, 3,
            "Admin user should be able to access all overtime hours",
        )
        self.assertEqual(
            officer_employee.with_user(self.user).total_overtime, 3,
            "Admin user should be able to access all overtime hours",
        )

    def test_attendance_expected_hours_compute(self):
        att = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 7, 0),
            'check_out': datetime(2023, 1, 4, 18, 0)
        })
        self.assertEqual(att.expected_hours, 8)
        att.check_out = datetime(2023, 1, 4, 8, 0)
        self.assertEqual(att.expected_hours, 1)  # This is because absence management is off

        self.employee.ruleset_id.company_id.absence_management = True
        att.check_out = datetime(2023, 1, 4, 9, 0)
        self.assertEqual(att.expected_hours, 8)

        self.assertEqual(att.overtime_hours, -6)
        self.assertEqual(att.validated_overtime_hours, -6)
        self.assertEqual(att.expected_hours, 8)

        att.linked_overtime_ids.manual_duration = 10
        self.assertEqual(att.overtime_hours, -6)
        self.assertEqual(att.validated_overtime_hours, 10)
        self.assertEqual(att.expected_hours, 8)

    def test_updating_overtimes_on_midnight_boundary(self):
        """ Ensure that we can update overtimes for attendances that start
            and/or stop on a midnight boundary in the user's TZ.

            We'll do this with and without the ruleset's company's "Absence
            Management" setting enabled.
        """
        EXPECTED_DAILY_WORKING_HOURS = 8
        FLOAT_COMPARISON_PRECISION_DIGITS = 2
        attendances = self.env['hr.attendance'].create([
            {
                "employee_id": self.europe_employee.id,
                "check_in": datetime(2026, 4, 1, 22, 0, 0),   # Start at midnight in Brussels
                "check_out": datetime(2026, 4, 2, 13, 0, 0),
            },
            {
                "employee_id": self.europe_employee.id,
                "check_in": datetime(2026, 4, 3, 6, 0, 0),
                "check_out": datetime(2026, 4, 3, 22, 0, 0),  # End at midnight in Brussels
            },
        ])
        # Add the overtime rule specifically after we create the attendance
        # records so that we can test the update of overtimes for attendances
        # that have already been made.
        self.ruleset.write({
            'rule_ids': [Command.create({
                    'name': 'Rule with expected hours',
                    'base_off': 'quantity',
                    'expected_hours_from_contract': False,
                    'expected_hours': EXPECTED_DAILY_WORKING_HOURS,
                    'quantity_period': 'day',
                })],
        })

        def assert_overtime_durations(attendances):
            for attendance in attendances:
                hours_after_daily_working_hours = attendance.worked_hours - EXPECTED_DAILY_WORKING_HOURS
                result = float_compare(
                    attendance.overtime_hours,
                    hours_after_daily_working_hours,
                    precision_digits=FLOAT_COMPARISON_PRECISION_DIGITS)
                self.assertEqual(result, 0, "Overtime hours were not consistent with hours worked and the expected daily working hours.")

        attendances._update_overtime()
        assert_overtime_durations(attendances)
        self.ruleset.company_id.absence_management = True
        attendances._update_overtime()
        assert_overtime_durations(attendances)

    def test_regenerate_overtime_with_two_working_schedules(self):
        """ Checks that the extra hours are computed against the schedule of the version covering
         the attendance, and not against the schedule of the most recent version. """
        calendar_20h = self.env['resource.calendar'].create({
            'name': 'Standard 20h/week',
            'attendance_ids': [Command.create({
                'dayofweek': weekday,
                'hour_from': 8,
                'hour_to': 12,
            }) for weekday in ['0', '1', '2', '3', '4']],
        })
        self.employee.version_id.resource_calendar_id = calendar_20h
        self.employee.create_version({
            'date_version': date(2023, 2, 1),
            'resource_calendar_id': self.calendar_40h.id,
            'ruleset_id': self.ruleset.id,
        })
        part_time_attendance, full_time_attendance = self.env['hr.attendance'].create([{
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 1, 4, 8, 0),
            'check_out': datetime(2023, 1, 4, 18, 0),  # 10 hours worked, 4 expected
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2023, 2, 1, 8, 0),
            'check_out': datetime(2023, 2, 1, 18, 0),  # 10 hours worked, 8 expected
        }])

        self.ruleset.action_regenerate_overtimes()

        self.assertEqual(part_time_attendance.overtime_hours, 6, "The 20h/week schedule of the first version should be used")
        self.assertEqual(full_time_attendance.overtime_hours, 2, "The 40h/week schedule of the second version should be used")

    def test_regenerate_weekly_overtime_flexible_employee(self):
        self.ruleset.rule_ids.write({
            'expected_hours_from_contract': True,
            'quantity_period': 'week'
        })
        attendances = self.env['hr.attendance'].create([
            {
                "employee_id": self.flexible_employee.id,
                "check_in": datetime(2026, 5, 5, 8, 15, 0),
                "check_out": datetime(2026, 5, 5, 16, 15, 0),
            },
            {
                "employee_id": self.flexible_employee.id,
                "check_in": datetime(2026, 5, 6, 8, 15, 0),
                "check_out": datetime(2026, 5, 6, 18, 15, 0),
            },
            {
                "employee_id": self.flexible_employee.id,
                "check_in": datetime(2026, 5, 7, 8, 15, 0),
                "check_out": datetime(2026, 5, 7, 13, 15, 0),
            },
            {
                "employee_id": self.flexible_employee.id,
                "check_in": datetime(2026, 5, 8, 8, 15, 0),
                "check_out": datetime(2026, 5, 8, 23, 15, 0),
            },
            {
                "employee_id": self.flexible_employee.id,
                "check_in": datetime(2026, 5, 9, 8, 15, 0),
                "check_out": datetime(2026, 5, 9, 20, 15, 0),
            },
        ])
        self.ruleset.action_regenerate_overtimes()
        self.assertEqual(sum(attendances.mapped('overtime_hours')), 10)

    def test_regenerate_weekly_overtime_flexible_employee_schedule_changed(self):
        """ Regenerating the weekly overtime of a past week uses the version of that
        week, not the current one, when the working schedule changed since. """
        self.ruleset.rule_ids.write({
            'expected_hours_from_contract': True,
            'quantity_period': 'week',
        })
        # Monday to Friday, 10 hours a day: 50 hours worked for 40 expected hours
        attendances = self.env['hr.attendance'].create([{
            'employee_id': self.flexible_employee.id,
            'check_in': datetime(2026, 5, day, 8, 0),
            'check_out': datetime(2026, 5, day, 18, 0),
        } for day in range(4, 9)])
        self.assertEqual(sum(attendances.mapped('overtime_hours')), 10)

        # The employee leaves the flexible schedule afterwards
        self.flexible_employee.create_version({
            'date_version': date(2026, 6, 1),
            'resource_calendar_id': self.company.resource_calendar_id.id,
        })
        self.ruleset.action_regenerate_overtimes()
        self.assertEqual(sum(attendances.mapped('overtime_hours')), 10)

    def test_overtime_rule_timing_adjacent_intervals(self):
        """ Test that adjacent overtime timing rules are not prematurely merged.
            Daytime: 17:00 -> 21:00 (4h)
            Nighttime: 21:00 -> 24:00 (3h)
            Attendance: 17:00 -> 24:00
            Expected: 4h Daytime, 3h Nighttime
        """
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Day and Night Ruleset',
            'rule_ids': [
                Command.create({
                    'name': 'Daytime',
                    'base_off': 'timing',
                    'timing_type': 'work_days',
                    'timing_start': 17.0,
                    'timing_stop': 21.0,
                }),
                Command.create({
                    'name': 'Nighttime',
                    'base_off': 'timing',
                    'timing_type': 'work_days',
                    'timing_start': 21.0,
                    'timing_stop': 24.0,
                }),
            ],
        })
        self.employee.ruleset_id = ruleset

        # Create an attendance from 17:00 to midnight
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 17, 0, 0),
            'check_out': datetime(2021, 1, 4, 23, 59, 59),
        })

        overtimes = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
            ('date', '=', date(2021, 1, 4))
        ])

        self.assertEqual(len(overtimes), 2, "There should be exactly two distinct overtime lines generated.")

        daytime_ot = overtimes.filtered(lambda ot: 'Daytime' in ot.rule_ids.mapped('name'))
        nighttime_ot = overtimes.filtered(lambda ot: 'Nighttime' in ot.rule_ids.mapped('name'))

        self.assertAlmostEqual(daytime_ot.duration, 4.0, 2, "Daytime overtime should be exactly 4 hours.")
        self.assertAlmostEqual(nighttime_ot.duration, 3.0, 2, "Nighttime overtime should be exactly 3 hours.")

    def test_two_days_shift_different_rules(self):
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset',
            'rule_ids': [
                Command.create({
                    'name': 'Rule weekends',
                    'base_off': 'timing',
                    'timing_type': 'non_work_days',
                    'timing_start': 0,
                    'timing_stop': 24,
                }),
                Command.create({
                    'name': 'Rule schedule quantity',
                    'base_off': 'timing',
                    'timing_type': 'schedule',
                    'resource_calendar_id': self.company.resource_calendar_id.id,
                }),
            ],
        })
        self.employee.ruleset_id = ruleset

        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 8, 21, 0, 0),
            'check_out': datetime(2021, 1, 9, 4, 0, 0),
        })

        overtimes = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
        ])
        actual = [
            {'date': ot.date, 'duration': ot.duration, 'rule_ids_amount': len(ot.rule_ids)}
            for ot in overtimes
        ]
        expected = [
            {'date': date(2021, 1, 8), 'duration': 3, 'rule_ids_amount': 1},
            {'date': date(2021, 1, 9), 'duration': 4, 'rule_ids_amount': 2},
        ]
        self.assertCountEqual(actual, expected)

    def test_overtime_timing_rule_employer_tolerance(self):
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Test Timing Tolerance Ruleset',
            'rule_ids': [
                Command.create({
                    'name': 'Weekend Rule',
                    'base_off': 'timing',
                    'timing_type': 'non_work_days',
                    'employer_tolerance': 1.0,
                }),
            ],
        })
        self.employee.ruleset_id = ruleset
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 2, 8, 0),
            'check_out': datetime(2021, 1, 2, 8, 10),
        })
        overtime = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
            ('date', '=', date(2021, 1, 2)),
        ])
        self.assertFalse(
            overtime,
            'No overtime should be created when worked time (10 min) is below employer tolerance (1 hour).',
        )
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 9, 8, 0),
            'check_out': datetime(2021, 1, 9, 9, 0),
        })
        overtime = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
            ('date', '=', date(2021, 1, 9)),
        ])
        self.assertFalse(
            overtime,
            'No overtime should be created when worked time equals employer tolerance exactly (1 hour = 1 hour).',
        )
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 16, 8, 0),
            'check_out': datetime(2021, 1, 16, 12, 0),
        })
        overtime = self.env['hr.attendance.overtime.line'].search([
            ('employee_id', '=', self.employee.id),
            ('date', '=', date(2021, 1, 16)),
        ])
        self.assertTrue(
            overtime,
            'Overtime should be created when worked time (4 hours) exceeds employer tolerance (1 hour).',
        )
        self.assertEqual(
            sum(overtime.mapped('duration')),
            4.0,
            msg='Overtime duration should be the full 4 hours worked, not 4 - 1 = 3 hours.',
        )

    def test_overtime_recomputation_attendance_overlapping_midnight(self):
        attendance1 = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 22, 0),
            'check_out': datetime(2021, 1, 5, 10, 0)
        })
        self.assertEqual(attendance1.overtime_hours, 2.0, "There should be 2 hours of overtime on the 5th.")

        attendance2 = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 5, 14, 0),
            'check_out': datetime(2021, 1, 5, 18, 0)
        })
        self.assertEqual(attendance2.overtime_hours, 4.0, "The whole attendance should be in overtime.")

    def test_overtime_recomputation_attendance_ending_at_midnight(self):
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 8, 0),
            'check_out': datetime(2021, 1, 4, 17, 0),
        })
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 21, 0),
            'check_out': datetime(2021, 1, 5, 0, 0),
        })

        self.assertEqual(
            attendance.overtime_hours,
            3.0,
            "There should be 3 hours of overtime on the 4th.",
        )

        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 5, 8, 0),
            'check_out': datetime(2021, 1, 5, 17, 0),
        })

        self.assertEqual(
            attendance.overtime_hours,
            3.0,
            "An attendance ending at midnight should not be recomputed "
            "when updating overtime for the following day.",
        )

    def test_overtime_recomputation_consecutive_night_shifts(self):
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 4, 22, 0),
            'check_out': datetime(2021, 1, 5, 2, 0),
        })
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 5, 14, 0),
            'check_out': datetime(2021, 1, 6, 1, 0),
        })
        self.assertEqual(attendance.overtime_hours, 4.0, "The 5th has 12 worked hours over two attendances.")

        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 1, 6, 8, 0),
            'check_out': datetime(2021, 1, 6, 17, 0),
        })
        self.assertEqual(attendance.overtime_hours, 4.0,
                         "The overtime of the 5th should still count the previous night shift.")

    @freeze_time('2026-07-30 00:00:00')
    def test_update_overtime_hours_on_absence_attendance(self):
        self.company.write({
            'absence_management': True
        })
        absent_employee = self.env['hr.employee'].create({
            'name': 'John Odoo',
            'resource_calendar_id': self.company.resource_calendar_id.id,
            'contract_date_start': date(2026, 7, 28),
            'ruleset_id': self.ruleset.id
        })
        absent_employee.company_id.write({
            'absence_management': True
        })
        # Employee should have worked yesterday, but didn't
        # An absence is created when the cron is run
        self.env['hr.attendance']._cron_absence_detection()
        absence_attendance = self.env['hr.attendance'].search([
            ('employee_id', '=', absent_employee.id),
            ('in_mode', '=', 'technical')
        ])
        self.assertTrue(absence_attendance.linked_overtime_ids.duration < 0)
        # An attendance is created that covers the absence from yesterday
        self.env['hr.attendance'].create({
            'check_in': datetime(2026, 7, 29, 6, 0),
            'check_out': datetime(2026, 7, 29, 14, 0),
            'employee_id': absent_employee.id
        })
        # Since the absence has been covered, there should no longer be any overtime
        self.assertEqual(absence_attendance.linked_overtime_ids.duration, 0)

    def test_absence_detection_weekly_rule_unscheduled_days(self):
        """ With a weekly quantity rule, the week-to-date deficit must not turn
        days without scheduled work (weekend) into unjustified absences. """
        self.company.absence_management = True
        weekly_ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset weekly schedule quantity',
            'company_id': self.company.id,
            'rule_ids': [Command.create({
                'name': 'Rule weekly schedule quantity',
                'base_off': 'quantity',
                'expected_hours_from_contract': True,
                'quantity_period': 'week',
            })],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Weekly Worker',
            'company_id': self.company.id,
            'tz': 'Europe/Brussels',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': self.company.resource_calendar_id.id,
            'ruleset_id': weekly_ruleset.id,
        })
        # Monday 3 to Friday 7 August 2026: 4 hours worked instead of 8 each day
        self.env['hr.attendance'].create([{
            'employee_id': employee.id,
            'check_in': datetime(2026, 8, day, 6, 0),
            'check_out': datetime(2026, 8, day, 10, 0),
        } for day in range(3, 8)])
        technical_domain = [('employee_id', '=', employee.id), ('in_mode', '=', 'technical')]

        # Saturday and Sunday are not scheduled: no absence despite the weekly deficit
        for today in ('2026-08-09 06:00:00', '2026-08-10 06:00:00'):
            with freeze_time(today):
                self.env['hr.attendance']._cron_absence_detection()
            self.assertFalse(self.env['hr.attendance'].search(technical_domain))

        # Monday 10 is scheduled but not worked: an absence is created
        with freeze_time('2026-08-11 06:00:00'):
            self.env['hr.attendance']._cron_absence_detection()
        absence = self.env['hr.attendance'].search(technical_domain)
        self.assertEqual(len(absence), 1)
        self.assertEqual(absence.check_in, datetime(2026, 8, 9, 22, 0))
        self.assertLess(absence.overtime_hours, 0)

    def test_absence_detection_employee_timezone(self):
        """ Absences are detected on the employee's own yesterday: an attendance
        on that day is found whenever it starts and ends in UTC, and the absence
        is created only once, however many times the cron runs that day. """
        (self.company | self.company_1).absence_management = True
        self.ruleset.company_id = self.company
        attendances = self.env['hr.attendance'].create([{
            # Monday 10 August 2026 from 00:00 to 00:30 in Europe/Brussels
            'employee_id': self.europe_employee.id,
            'check_in': datetime(2026, 8, 9, 22, 0),
            'check_out': datetime(2026, 8, 9, 22, 30),
        }, {
            # Sunday 9 at 08:00 to Tuesday 11 at 03:00 in Pacific/Honolulu
            'employee_id': self.honolulu_employee.id,
            'check_in': datetime(2026, 8, 9, 18, 0),
            'check_out': datetime(2026, 8, 11, 13, 0),
        }])
        # Monday 10 is not worked in Asia/Tokyo
        for now in ('2026-08-11 02:00:00', '2026-08-11 06:00:00'):
            with freeze_time(now):
                self.env['hr.attendance']._cron_absence_detection()
        self.assertEqual((self.europe_employee | self.honolulu_employee).attendance_ids, attendances)
        self.assertRecordValues(self.jpn_employee.attendance_ids, [{'check_in': datetime(2026, 8, 9, 15, 0), 'in_mode': 'technical'}])

    def test_absence_detection_weekly_rule_keeps_approved_extra_hours(self):
        """ With a weekly quantity rule, running the absence detection after a
        day worked as scheduled keeps the approved extra hours of the week. """
        self.company.write({
            'absence_management': True,
            'attendance_overtime_validation': 'by_manager',
        })
        weekly_ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset weekly schedule quantity',
            'company_id': self.company.id,
            'rule_ids': [Command.create({
                'name': 'Rule weekly schedule quantity',
                'base_off': 'quantity',
                'expected_hours_from_contract': True,
                'quantity_period': 'week',
            })],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Weekly Worker',
            'company_id': self.company.id,
            'tz': 'Europe/Brussels',
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
            'resource_calendar_id': self.company.resource_calendar_id.id,
            'ruleset_id': weekly_ruleset.id,
        })
        # Monday 3 to Friday 7 August 2026: 2 extra hours on Tuesday and Wednesday
        self.env['hr.attendance'].create([{
            'employee_id': employee.id,
            'check_in': datetime(2026, 8, day, 6, 0),
            'check_out': datetime(2026, 8, day, 17 if day in (4, 5) else 15, 0),
        } for day in range(3, 8)])
        self.env['hr.attendance.overtime.line'].search([('employee_id', '=', employee.id)]).action_approve()

        with freeze_time('2026-08-04 06:00:00'):
            self.env['hr.attendance']._cron_absence_detection()
        overtimes = self.env['hr.attendance.overtime.line'].search([('employee_id', '=', employee.id)])
        self.assertEqual(overtimes.mapped('status'), ['approved'])
