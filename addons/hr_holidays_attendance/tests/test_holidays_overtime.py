# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from odoo import Command
from odoo.tests import new_test_user
from odoo.tests.common import HttpCase, TransactionCase, tagged

from odoo.exceptions import ValidationError

from freezegun import freeze_time
import time

@tagged('post_install', '-at_install', 'holidays_attendance')
class TestHolidaysOvertime(HttpCase, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({
            'name': 'SweatChipChop Inc.',
        })
        cls.company.resource_calendar_id = cls.env['resource.calendar'].create({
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
        cls.user = new_test_user(cls.env, login='user', groups='base.group_user,hr_holidays.group_hr_holidays_employee', company_id=cls.company.id).with_company(cls.company)
        cls.user_manager = new_test_user(cls.env, login='manager', groups='base.group_user,hr_holidays.group_hr_holidays_user,hr_attendance.group_hr_attendance_manager', company_id=cls.company.id).with_company(cls.company)

        cls.manager = cls.env['hr.employee'].create({
            'name': 'Dominique',
            'user_id': cls.user_manager.id,
            'company_id': cls.company.id,
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Barnabé',
            'user_id': cls.user.id,
            'parent_id': cls.manager.id,
            'company_id': cls.company.id,
        })

        cls.work_entry_type_no_alloc = cls.env['hr.work.entry.type'].create({
            'name': 'Overtime Compensation No Allocation',
            'code': 'Overtime Compensation No Allocation',
            'requires_allocation': False,
            'overtime_deductible': True,
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'country_id': False,
        })
        cls.work_entry_type_employee_allocation = cls.env['hr.work.entry.type'].create({
            'name': 'Overtime Compensation Employee Allocation',
            'code': 'Overtime Compensation Employee Allocation',
            'requires_allocation': True,
            'employee_requests': True,
            'allocation_validation_type': 'hr',
            'overtime_deductible': True,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.regular_leave_type = cls.env['hr.work.entry.type'].create({
            'name': 'Regular Leave Type',
            'code': 'Regular Leave Type',
            'requires_allocation': False,
            'count_as': 'absence',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        cls.ruleset = cls.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset schedule quantity',
            'company_id': cls.company.id,
            'rule_ids': [
                Command.create({
                    'name': 'Rule schedule quantity',
                    'base_off': 'quantity',
                    'expected_hours_from_contract': True,
                    'quantity_period': 'day',
                    'compensable_as_leave': True,
                }),
            ],
        })

        cls.ruleset_with_timing_rule = cls.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset schedule quantity',
            'rule_ids': [
                Command.create({
                    'name': 'Rule schedule quantity',
                    'base_off': 'quantity',
                    'expected_hours_from_contract': True,
                    'quantity_period': 'day',
                    'compensable_as_leave': True,
                }),
                Command.create({
                    'name': 'Rule employee is off',
                    'base_off': 'timing',
                    'timing_type': 'leave',
                }),
            ],
        })

        cls.employee.ruleset_id = cls.ruleset
        cls.employee.version_ids.sorted('date_version')[0].date_version = datetime(2020, 1, 1).date()

        cls.manager.ruleset_id = cls.ruleset
        cls.manager.version_ids.sorted('date_version')[0].date_version = datetime(2020, 1, 1).date()

    def new_attendance(self, check_in, check_out=False):
        return self.env['hr.attendance'].sudo().create({
            'employee_id': self.employee.id,
            'check_in': check_in,
            'check_out': check_out,
        })

    def _check_deductible(self, expected_hours):
        ded = self.employee._get_deductible_employee_overtime()
        self.assertAlmostEqual(ded[self.employee], expected_hours, 5)

    def test_check_overtime(self):
        with self.with_user('user'):
            self.assertEqual(self.employee.total_overtime, 0, 'No overtime')

            self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 16))
            self.assertEqual(self.employee.total_overtime, 8, 'Should have 8 hours of overtime')

    def test_check_negative_overtime(self):
        self.company.absence_management = True
        self.new_attendance(check_in=datetime(2026, 6, 19, 10), check_out=datetime(2026, 6, 19, 16))
        self.assertEqual(self.employee.total_overtime, -2.0)
        overtime_data = self.employee.get_attendace_data_by_employee(
            datetime(2026, 6, 1), datetime(2026, 6, 30)
        )[self.employee.id]
        self.assertDictEqual(overtime_data, {
            'worked_hours': 6.0,
            'overtime_hours': -2.0,
            'unspent_compensable_overtime': -2.0,
        })

    def test_leave_adjust_overtime(self):
        self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 16))
        self.assertEqual(self.employee.total_overtime, 8, 'Should have 8 hours of overtime')

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'no overtime',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_no_alloc.id,
            'request_date_from': datetime(2021, 1, 4),
            'request_date_to': datetime(2021, 1, 4),
        })

        self._check_deductible(0)
        leave.action_refuse()
        self._check_deductible(8)

    def test_leave_check_overtime_write(self):
        self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 16))
        self.new_attendance(check_in=datetime(2021, 1, 3, 8), check_out=datetime(2021, 1, 3, 16))
        self.assertEqual(self.employee.total_overtime, 16)

        leave = self.env['hr.leave'].create({
            'name': 'no overtime',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_no_alloc.id,
            'request_date_from': '2021-01-04',
            'request_date_to': '2021-01-04',
        })
        leave.action_back_to_approval()
        self._check_deductible(8)

        leave.date_to = datetime(2021, 1, 5)
        self._check_deductible(0)
        with self.assertRaises(ValidationError):
            leave.date_to = datetime(2021, 1, 6)

        leave.date_to = datetime(2021, 1, 4)
        self._check_deductible(8)

    def test_allocation_check_overtime_write(self):
        self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 16))
        self.new_attendance(check_in=datetime(2021, 1, 3, 8), check_out=datetime(2021, 1, 3, 16))
        self.assertEqual(self.employee.total_overtime, 16, 'Should have 16 hours of overtime')
        self._check_deductible(16)

        alloc = self.env['hr.leave.allocation'].create({
            'name': 'test allocation',
            'work_entry_type_id': self.work_entry_type_employee_allocation.id,
            'employee_id': self.employee.id,
            'number_of_days': 1,
            'state': 'confirm',
            'date_from': time.strftime('%Y-01-01'),
            'date_to': time.strftime('%Y-12-31'),
        })
        self._check_deductible(8)

        with self.assertRaises(ValidationError):
            alloc.number_of_days = 3

        alloc.number_of_days = 2
        self._check_deductible(0)

    def test_allocation_change_leave_type_to_overtime(self):
        """Changing an allocation's leave type to an overtime-deductible type should validate overtime."""
        non_overtime_type = self.env['hr.work.entry.type'].create({
            'name': 'Regular Leave',
            'code': 'Regular Leave',
            'requires_allocation': 'yes',
            'employee_requests': 'yes',
            'allocation_validation_type': 'hr',
            'overtime_deductible': False,
        })
        # Create allocation with non-overtime type
        alloc = self.env['hr.leave.allocation'].create({
            'name': 'test allocation',
            'work_entry_type_id': non_overtime_type.id,
            'employee_id': self.employee.id,
            'number_of_days': 1,
            'state': 'confirm',
            'date_from': time.strftime('%Y-1-1'),
            'date_to': time.strftime('%Y-12-31'),
        })
        # Change to overtime-deductible type without enough overtime → should raise
        with self.assertRaises(ValidationError):
            alloc.work_entry_type_id = self.work_entry_type_employee_allocation.id

    @freeze_time('2022-01-01')
    def test_leave_check_cancel(self):
        self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 16))
        self.new_attendance(check_in=datetime(2021, 1, 3, 8), check_out=datetime(2021, 1, 3, 16))
        self.assertEqual(self.employee.total_overtime, 16)

        leave = self.env['hr.leave'].create({
            'name': 'no overtime',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_no_alloc.id,
            'request_date_from': '2022-01-06',
            'request_date_to': '2022-01-06',
        })
        self._check_deductible(8)

        self.assertTrue(leave.with_user(self.user).can_cancel)
        self.env['hr.holidays.cancel.leave'].with_user(self.user).with_context(default_leave_id=leave.id) \
            .new({'reason': 'Test remove holiday'}) \
            .action_cancel_leave()
        self._check_deductible(16)

    def test_public_leave_overtime_with_timing_rule(self):
        (self.employee.version_ids + self.manager.version_ids).ruleset_id = self.ruleset_with_timing_rule
        self.manager.company_id = self.env.company
        leave = self.env['resource.calendar.leaves'].with_company(self.manager.company_id).create([{
            'name': 'Public Holiday',
            'date_from': datetime(2022, 5, 5, 6),
            'date_to': datetime(2022, 5, 5, 18),
        }])

        leave.company_id.write({
            'attendance_overtime_validation': 'no_validation',
        })
        for emp in [self.employee, self.manager]:
            self.env['hr.attendance'].create({
                'employee_id': emp.id,
                'check_in': datetime(2022, 5, 5, 8),
                'check_out': datetime(2022, 5, 5, 16),
            })

        self.assertEqual(self.employee.total_overtime, 0, 'Should have 0 hours of overtime')
        self.assertEqual(self.manager.total_overtime, 8, "Should have 8 hours of overtime")

    def test_public_leave_overtime_without_timing_rule(self):
        self.manager.company_id = self.env.company
        leave = self.env['resource.calendar.leaves'].with_company(self.manager.company_id).create([{
            'name': 'Public Holiday',
            'date_from': datetime(2022, 5, 5, 6),
            'date_to': datetime(2022, 5, 5, 18),
        }])

        leave.company_id.write({
            'attendance_overtime_validation': 'no_validation',
        })
        for emp in [self.employee, self.manager]:
            self.env['hr.attendance'].create({
                'employee_id': emp.id,
                'check_in': datetime(2022, 5, 5, 8),
                'check_out': datetime(2022, 5, 5, 16),
            })

        self.assertEqual(self.employee.total_overtime, 0, 'Should have 0 hours of overtime')
        self.assertEqual(self.manager.total_overtime, 8, "Should have 8 hours of overtime (because of the quantity rule)")

    def test_worked_work_entry_type_overtime(self):
        """ Test that an attendance during a worked time off doesn't count as overtime. """
        calendar = self.env['resource.calendar'].create({'name': 'Calendar'})
        self.env['hr.version'].create({
            'date_version': datetime(2021, 1, 1),
            'contract_date_start': datetime(2021, 1, 1),
            'contract_date_end': datetime(2021, 12, 31),
            'name': 'Contract 2021',
            'resource_calendar_id': calendar.id,
            'wage': 5000.0,
            'employee_id': self.employee.id,
        })

        work_entry_type_worked = self.env['hr.work.entry.type'].create({
            'name': 'Worked Leave Type',
            'code': 'Worked Leave Type',
            'requires_allocation': False,
            'overtime_deductible': False,
            'count_as': 'working_time',
        })

        self.env['hr.leave'].create({
            'name': 'no overtime',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type_worked.id,
            'request_date_from': datetime(2021, 1, 5),
            'request_date_to': datetime(2021, 1, 5),
        })

        atts = self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 5, 8),
                'check_out': datetime(2021, 1, 5, 12),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 1, 5, 13),
                'check_out': datetime(2021, 1, 5, 16),
            }
        ])

        self.assertEqual(sum(atts.mapped('overtime_hours')), 0)
        self.assertEqual(sum(atts.mapped('worked_hours')), 7)

        self.assertEqual(self.employee.total_overtime, 0, 'Should have 0 hours of overtime')

    def test_overtime_approval_after_refusal(self):
        self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 16))
        self.new_attendance(check_in=datetime(2021, 1, 3, 8), check_out=datetime(2021, 1, 3, 16))
        self.assertEqual(self.employee.total_overtime, 16)

        leave = self.env['hr.leave'].create({
            'name': 'no overtime',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_no_alloc.id,
            'request_date_from': '2022-1-6',
            'request_date_to': '2022-1-6',
        })
        self._check_deductible(8)

        leave.with_user(self.user_manager).action_refuse()
        self._check_deductible(16)

        leave.with_user(self.user_manager).action_approve(check_state=False)
        self._check_deductible(8)

    def test_get_attendance_data_by_employee(self):
        # Even if employee has not overtime, it should still appear in return
        # value
        expected_initial_data = {
            'worked_hours': 0,
            'overtime_hours': 0,
            'unspent_compensable_overtime': 0,
        }
        initial_data = self.employee.get_attendace_data_by_employee(
            datetime(2021, 1, 1, 0, 0), datetime(2021, 1, 31, 23, 59)
        )
        self.assertEqual(
            initial_data[self.employee.id],
            expected_initial_data,
            "get_attendace_data_by_employee() did not return an empty overtime_data",
        )

        # These attendances will create some extra hours that is deductible as
        # time off
        self.new_attendance(
            check_in=datetime(2021, 1, 1, 8), check_out=datetime(2021, 1, 1, 12)
        )
        self.new_attendance(
            check_in=datetime(2021, 1, 1, 13), check_out=datetime(2021, 1, 1, 20)
        )
        self.new_attendance(
            check_in=datetime(2021, 1, 2, 4), check_out=datetime(2021, 1, 2, 20)
        )
        self.new_attendance(
            check_in=datetime(2021, 2, 2, 4), check_out=datetime(2021, 2, 2, 12)
        )
        self.new_attendance(
            check_in=datetime(2021, 2, 2, 13), check_out=datetime(2021, 2, 2, 18)
        )

        # The extra hours from the next attendances will not be deductible as
        # time off. Affects compensable_overtime's value.
        not_compensable_ruleset = self.env[
            'hr.attendance.overtime.ruleset'
        ].create(
            {
                'name': 'Ruleset schedule quantity',
                'rule_ids': [
                    Command.create(
                        {
                            'name': 'Extra Mile',
                            'base_off': 'quantity',
                            'expected_hours_from_contract': True,
                            'quantity_period': 'day',
                            'compensable_as_leave': False,
                        }
                    ),
                ],
            }
        )
        self.employee.ruleset_id = not_compensable_ruleset

        # Creates extra hours, but won't be usable as time off
        # do not affect unspent_compensable_overtime's value.
        self.new_attendance(
            check_in=datetime(2021, 3, 3, 5), check_out=datetime(2021, 3, 3, 12)
        )
        self.new_attendance(
            check_in=datetime(2021, 3, 3, 13), check_out=datetime(2021, 3, 3, 20)
        )

        # Use some of the overtime as a day off (8 hours)
        # Affects unspent_compensable_time's value
        self.env['hr.leave'].create(
            {
                'name': 'no overtime',
                'employee_id': self.employee.id,
                'work_entry_type_id': self.work_entry_type_no_alloc.id,
                'request_date_from': '2022-1-6',
                'request_date_to': '2022-1-6',
            }
        )
        expected_final_data = {
            'worked_hours': 27.0,  # 11 + 16 hours from Jan attendances
            'overtime_hours': 19.0,  # 3 + 16 hours from Jan attendances
            'unspent_compensable_overtime': 16.0,  # 3 + 16 + 5 - 8 hours from all attendances and leave
        }
        final_data = self.employee.get_attendace_data_by_employee(
            datetime(2021, 1, 1, 0, 0), datetime(2021, 1, 31, 23, 59)
        )
        self.assertEqual(
            final_data[self.employee.id],
            expected_final_data,
            "get_attendace_data_by_employee() did not return the expected values",
        )

    def test_request_extra_hours_leave_from_attendance(self):
        # These attendances will create some extra hours that is deductible as time off
        self.new_attendance(
            check_in=datetime(2021, 1, 1, 8), check_out=datetime(2021, 1, 1, 12)
        )
        self.new_attendance(
            check_in=datetime(2021, 1, 1, 13), check_out=datetime(2021, 1, 1, 20)
        )
        self.new_attendance(
            check_in=datetime(2021, 1, 2, 4), check_out=datetime(2021, 1, 2, 20)
        )
        overtime_by_employee = self.employee._get_deductible_employee_overtime()
        self.assertEqual(
            overtime_by_employee[self.employee],
            19.0,
            "Employee should have 19 hours of deductible overtime before requesting leave",
        )
        # Enable overtime display
        self.company.hr_attendance_display_overtime = True
        self.start_tour(
            "/odoo",
            "request_overtime_leave_from_attendance_calendar",
            login="user",
        )
        overtime_by_employee = self.employee._get_deductible_employee_overtime()
        self.assertEqual(
            overtime_by_employee[self.employee],
            11.0,
            "Employee should have 11 hours of deductible overtime after requesting leave",
        )

    def test_overtime_update_after_leave(self):
        self.employee.ruleset_id = self.ruleset_with_timing_rule

        self.new_attendance(check_in=datetime(2026, 1, 13, 8), check_out=datetime(2026, 1, 13, 16))
        self.assertEqual(self.employee.total_overtime, 0, 'Should have 0 hours of overtime')

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Vacation Yippie',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.regular_leave_type.id,
            'request_date_from': datetime(2026, 1, 13),
            'request_date_to': datetime(2026, 1, 13),
        })
        self.assertEqual(self.employee.total_overtime, 0, 'Should have 0 hours of overtime as the leave has not been approved yet.')

        leave.action_approve()
        self.assertEqual(self.employee.total_overtime, 8, 'Should have 8 hours of overtime as the leave has been approved.')

        leave.action_refuse()
        self.assertEqual(self.employee.total_overtime, 0, 'Should have 0 hours of overtime as the leave has been refused.')

    def test_employee_kiosk_remaining_overtime(self):
        self.new_attendance(check_in=datetime(2021, 1, 2, 8), check_out=datetime(2021, 1, 2, 17))
        self.new_attendance(check_in=datetime(2021, 1, 3, 8), check_out=datetime(2021, 1, 3, 17))
        self.assertEqual(self.employee.total_overtime, 18, 'Should have 18 hours of overtime')

        self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'overtime leave',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_no_alloc.id,
            'request_date_from': datetime(2021, 1, 4),
            'request_date_to': datetime(2021, 1, 4),
        })

        self._check_deductible(10)
        response = self.make_jsonrpc_request(
            '/hr_attendance/attendance_employee_data',
            {
                'token': self.employee.company_id.attendance_kiosk_key,
                'employee_id': self.employee.id,
            },
        )
        self.assertEqual(
            response.get('total_overtime'),
            10,
            "Kiosk should show remaining deductible overtime after leave deduction",
        )

    def test_timing_leave_overtime_without_break(self):
        """ Ensure that the scheduled break is not counted as extra hours when the employee works while off. """
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({
            'name': 'Ruleset employee is off',
            'company_id': self.company.id,
            'rule_ids': [
                Command.create({
                    'name': 'Rule employee is off',
                    'base_off': 'timing',
                    'timing_type': 'leave',
                }),
            ],
        })
        self.employee.ruleset_id = ruleset
        # Keep the schedule in UTC so it matches the attendance hours below
        self.employee.tz = 'UTC'

        leave = self.env['hr.leave'].create({
            'name': 'Vacation Yippie',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.regular_leave_type.id,
            'request_date_from': datetime(2026, 1, 13),
            'request_date_to': datetime(2026, 1, 13),
        })
        leave.action_approve()

        # The employee works the whole shift, the one hour break included.
        self.new_attendance(check_in=datetime(2026, 1, 13, 8), check_out=datetime(2026, 1, 13, 17))
        # Only the 8 scheduled work hours are extra hours, the break is not worked.
        self.assertEqual(self.employee.total_overtime, 8, 'The break should not be counted as extra hours.')

    def test_absence_management_with_timeoff(self):
        self.company.write({
            'absence_management': True,
        })
        self.employee.contract_date_start = datetime(2026, 1, 1)
        self.env.user.tz = 'UTC'
        self.employee.tz = 'UTC'
        self.employee.ruleset_id = self.ref('hr_attendance.hr_attendance_default_ruleset')

        leave = self.env['hr.leave'].create({
            'name': 'Vacation Yippie',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.regular_leave_type.id,
            'request_date_from': datetime(2026, 1, 13),
            'request_date_to': datetime(2026, 1, 13),
        })
        leave.action_approve()
        with freeze_time('2026-01-14'):
            self.env['hr.attendance']._cron_absence_detection()
        self.assertEqual(self.env['hr.attendance'].search_count([
            ('employee_id', '=', self.employee.id),
            ('check_in', '=', '2026-01-13'),
        ]), 0)

        with freeze_time('2026-01-15'):
            self.env['hr.attendance']._cron_absence_detection()
        self.assertEqual(self.env['hr.attendance'].search_count([
            ('employee_id', '=', self.employee.id),
            ('check_in', '=', '2026-01-14'),
        ]), 1)

    def test_timeoff_after_absence_management(self):
        """
        Test that when an employee creates a leave covering an autogenerated
        absence attendance (created at 12:00 AM), the negative extra hours
        are correctly reset to 0.
        """
        self.company.write({
            'absence_management': True,
        })
        self.employee.contract_date_start = datetime(2026, 1, 1)
        self.env.user.tz = 'Europe/Brussels'
        self.employee.tz = 'Europe/Brussels'
        self.employee.ruleset_id = self.env.ref('hr_attendance.hr_attendance_default_ruleset')

        with freeze_time('2026-01-14'):
            self.env['hr.attendance']._cron_absence_detection()

        self.assertEqual(self.env['hr.attendance'].search_count([
            ('employee_id', '=', self.employee.id),
            ('check_in', '>=', '2026-01-12'),
        ]), 1)
        self.assertAlmostEqual(self.employee.total_overtime, -8.0, 2)

        leave = self.env['hr.leave'].create({
            'name': 'Vacation Yippie',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.regular_leave_type.id,
            'request_date_from': datetime(2026, 1, 13),
            'request_date_to': datetime(2026, 1, 13),
        })
        leave.action_approve()

        self.assertAlmostEqual(self.employee.total_overtime, 0.0, 2)

    def test_deduct_extra_hours_default_type_country(self):
        """This test makes sure that the default work entry type for overtime
        deduction is one of the allowed work entry types for the employee's
        country."""
        self.company.country_id = self.env.ref('base.be')
        self.env.ref('hr_work_entry.generic_work_entry_type_overtime').sequence = 0
        be_overtime = self.env.ref('hr_work_entry.be_work_entry_type_overtime')
        be_overtime.sequence = 1
        defaults = self.env['hr.leave.allocation'].with_user(self.user_manager).with_context(
            deduct_extra_hours=True,
            default_employee_id=self.employee.id,
        ).default_get(['employee_id', 'work_entry_type_id'])
        self.assertEqual(defaults['work_entry_type_id'], be_overtime.id)

    def test_refuse_overtime_leave_when_negative_balance(self):
        self.company.absence_management = True
        self.new_attendance(check_in=datetime(2021, 1, 4, 8), check_out=datetime(2021, 1, 4, 20))
        self.assertEqual(self.employee.total_overtime, 4, 'Should have 4 hours of overtime')

        self.work_entry_type_no_alloc.request_unit = 'half_day'

        leave = self.env['hr.leave'].create({
            'name': 'overtime leave',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_no_alloc.id,
            'request_date_from': datetime(2021, 1, 5),
            'request_date_to': datetime(2021, 1, 5),
            'request_date_from_period': 'am',
            'request_date_to_period': 'am',
        })
        leave.action_approve()

        self.new_attendance(check_in=datetime(2021, 1, 6, 8), check_out=datetime(2021, 1, 6, 10))
        self._check_deductible(-6)

        leave.action_refuse()
        self.assertEqual(leave.state, 'refuse')

    def test_overtime_flexible_leave_attendance(self):
        self.env.user.tz = 'Europe/Brussels'
        employee = self.env['hr.employee'].create({
            'name': 'Flex Employee',
            'tz': 'Europe/Brussels',
            'resource_calendar_id': False,
            'company_id': self.company.id,
            'ruleset_id': self.ruleset.id,
            'hours_per_week': 40.0,
            'hours_per_day': 8.0,
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
        })
        employee.company_id.absence_management = True

        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Leave Type Hours',
            'code': 'Leave Type Hours',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'hour',
        })

        leave = self.env['hr.leave'].create({
            'name': 'Leave',
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': datetime(2026, 1, 9),
            'request_date_to': datetime(2026, 1, 9),
            'request_hour_from': 17,
            'request_hour_to': 18,
        })

        leave.action_approve()

        attendance = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': datetime(2026, 1, 9, 10),
            'check_out': datetime(2026, 1, 9, 17),
        })

        self.assertEqual(attendance.validated_overtime_hours, 0.0)
        self.assertEqual(attendance.worked_hours, 7.0)

    def _create_flexible_employee_with_hour_leave(self, hour_from, hour_to):
        employee = self.env['hr.employee'].create({
            'name': 'Flex Employee',
            'resource_calendar_id': False,
            'company_id': self.company.id,
            'ruleset_id': self.ruleset.id,
            'hours_per_week': 40.0,
            'hours_per_day': 8.0,
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
        })

        employee.company_id.absence_management = True

        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Leave Type Hours',
            'code': 'Leave Type Hours',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'hour',
        })
        leave = self.env['hr.leave'].create({
            'name': 'Leave',
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': datetime(2026, 1, 9),
            'request_date_to': datetime(2026, 1, 9),
            'request_hour_from': hour_from,
            'request_hour_to': hour_to,
        })
        leave.action_approve()
        return employee

    def test_overtime_flexible_leave_inside_virtual_attendance(self):
        # The virtual attendance of an 8h flexible day is 08:00-16:00
        employee = self._create_flexible_employee_with_hour_leave(10, 11)
        attendance = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': datetime(2026, 1, 9, 8),
            'check_out': datetime(2026, 1, 9, 15),
        })
        self.assertEqual(attendance.worked_hours, 7.0)
        self.assertEqual(attendance.overtime_hours, 0.0)

    def test_overtime_flexible_leave_covering_virtual_attendance(self):
        employee = self._create_flexible_employee_with_hour_leave(8, 16)
        attendance = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': datetime(2026, 1, 9, 17),
            'check_out': datetime(2026, 1, 9, 19),
        })
        self.assertEqual(attendance.worked_hours, 2.0)
        self.assertEqual(attendance.overtime_hours, 2.0)
