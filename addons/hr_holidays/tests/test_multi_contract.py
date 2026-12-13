# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, date
from odoo.exceptions import ValidationError
from odoo.tests import Form, freeze_time, new_test_user, tagged
from odoo.addons.hr_holidays.tests.common import TestHolidayContract


@tagged('multi_contract')
class TestHolidaysMultiContract(TestHolidayContract):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def test_move_contract_in_leave(self):
        # test move contract dates such that a leave is across two contracts
        start = datetime.strptime('2015-11-05 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-12-15 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.contract_cdi.write({'contract_date_start': datetime.strptime('2015-12-30', '%Y-%m-%d').date()})
        # begins during contract, ends after contract
        leave = self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        # move contract in the middle of the leave
        with self.assertRaises(ValidationError):
            self.contract_cdi.contract_date_start = datetime.strptime('2015-11-17', '%Y-%m-%d').date()


    def test_leave_multi_contracts_split(self):
        # Check that setting a contract as running correctly
        # splits the existing time off for this employee that
        # are ovelapping with another contract with another
        # working schedule
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 30), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        self.assertEqual(leave.number_of_days, 22)
        self.assertEqual(leave.state, 'validate')

        self.contract_cdi.contract_date_end = date(2022, 6, 15)
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 16),
            'contract_date_start': date(2022, 6, 16),
            'contract_date_end': False,
            'name': 'New Contract for Jules',
            'resource_calendar_id': self.calendar_40h.id,
            'wage': 5000.0,
        })

        leaves = self.env['hr.leave'].search([('employee_id', '=', self.jules_emp.id)])
        self.assertEqual(len(leaves), 3)
        self.assertEqual(leave.state, 'refuse')

        first_leave = leaves.filtered(lambda l: l.date_from.day == 1 and l.date_to.day == 15)
        self.assertEqual(first_leave.state, 'validate')
        self.assertEqual(first_leave.number_of_days, 11)

        second_leave = leaves.filtered(lambda l: l.date_from.day == 16 and l.date_to.day == 30)
        self.assertEqual(second_leave.state, 'confirm')
        self.assertEqual(second_leave.number_of_days, 11)


    def test_new_version_without_contract_with_leaves(self):
        # An employee without contract, having time off, can get a new
        # version with another working schedule
        employee = self.env['hr.employee'].create({
            'name': 'No Contract Employee',
            'date_version': date(2022, 1, 1),
            'resource_calendar_id': self.calendar_35h.id,
        })
        leave = self.create_leave(date(2022, 7, 6), date(2022, 7, 8), name="Doctor Appointment", employee_id=employee.id)
        employee.create_version({
            'date_version': date(2022, 7, 1),
            'resource_calendar_id': self.calendar_40h.id,
        })
        self.assertEqual(len(employee.version_ids), 2)
        self.assertNotEqual(leave.state, 'refuse')

    def test_multi_contracts_draft(self):
        # Check that setting a contract as running correctly
        # make the existing time off to draft for this employee
        # which is after another contract with another
        # working schedule
        leave = self.create_leave(date(2022, 6, 27), date(2022, 6, 30), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        self.assertEqual(leave.number_of_days, 4)
        self.assertEqual(leave.state, 'validate')

        self.contract_cdi.contract_date_end = date(2022, 6, 15)
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 16),
            'contract_date_start': date(2022, 6, 16),
            'contract_date_end': False,
            'name': 'New Contract for Jules',
            'resource_calendar_id': self.calendar_40h.id,
            'wage': 5000.0,
        })

        leaves = self.env['hr.leave'].search([('employee_id', '=', self.jules_emp.id)])
        self.assertEqual(len(leaves), 1)
        self.assertEqual(leave.state, 'confirm')
        self.assertEqual(leave.number_of_days, 4)

    def test_update_calendar_preserves_leave_request_dates(self):
        duration_calendar = self.env['resource.calendar'].create({
            'name': 'Tuesday to Friday',
            'attendance_ids': [
                (0, 0, {
                    'dayofweek': dayofweek,
                    'duration_hours': 7.6,
                })
                for dayofweek in ['1', '2', '3', '4']
            ],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Employee with a new working schedule',
            'tz': 'Europe/Brussels',
        })
        employee.version_id.write({
            'date_version': date(2025, 3, 3),
            'contract_date_start': date(2025, 3, 3),
        })
        monday_leave = self.create_leave(
            date(2026, 2, 23), date(2026, 2, 26), employee_id=employee.id,
        )
        control_leave = self.create_leave(
            date(2026, 3, 3), date(2026, 3, 6), employee_id=employee.id,
        )
        self.assertEqual(monday_leave.number_of_days, 4)
        self.assertEqual(control_leave.number_of_days, 4)

        employee.version_id.write({
            'resource_calendar_id': duration_calendar.id,
        })

        self.assertEqual(monday_leave.number_of_days, 3)
        self.assertEqual(monday_leave.request_date_from, date(2026, 2, 23))
        self.assertEqual(monday_leave.request_date_to, date(2026, 2, 26))
        self.assertEqual(control_leave.number_of_days, 4)
        self.assertEqual(control_leave.request_date_from, date(2026, 3, 3))
        self.assertEqual(control_leave.request_date_to, date(2026, 3, 6))


    @freeze_time('2024-01-05')
    def test_multi_contract_out_of_office(self):
        """
            Test that the out of office feature works correctly with multiple contracts
            The Case is when the employee is out of the office for a period that overlaps multiple contracts
        """
        calendar_full, calendar_partial = self.env['resource.calendar'].create([
            {
                'name': 'Full time (5/5)',
            },
            {
                'name': 'Partial time (4/5)',
                'attendance_ids': [
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17})
                ]
            },
        ])

        employee = self.env['hr.employee'].create({
            'name': 'Employee',
            'resource_calendar_id': calendar_full.id,
        })

        employee.create_version({
            'name': 'Full time (5/5)',
            'date_version': datetime.strptime('2024-01-01', '%Y-%m-%d').date(),
            'contract_date_start': datetime.strptime('2024-01-01', '%Y-%m-%d').date(),
            'contract_date_end': datetime.strptime('2024-01-31', '%Y-%m-%d').date(),
            'resource_calendar_id': calendar_full.id,
            'wage': 1000.0,
        })
        employee.create_version({
            'name': 'Partial time (4/5)',
            'date_version': datetime.strptime('2024-02-01', '%Y-%m-%d').date(),
            'contract_date_start': datetime.strptime('2024-02-01', '%Y-%m-%d').date(),
            'contract_date_end': False,
            'resource_calendar_id': calendar_partial.id,
            'wage': 1000.0,
            # 'state': 'draft',
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Leave Type',
            'code': 'Leave Type',
            'count_as': 'absence',
            'requires_allocation': False,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        leaves = self.env['hr.leave'].create([
            {
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2024-01-01',
                'request_date_to': '2024-01-31',
            },
            {
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2024-02-01',
                'request_date_to': '2024-02-29',
            },
        ])
        leaves.action_approve()

        employee._compute_leave_status()
        self.assertEqual(employee.leave_date_to, date(2024, 3, 4))


    def _create_leave_managers(self):
        manager_user_1 = new_test_user(self.env, login='version_manager_1', groups='base.group_user')
        manager_user_2 = new_test_user(self.env, login='version_manager_2', groups='base.group_user')
        manager_1, manager_2 = self.env['hr.employee'].create([
            {'name': 'Manager 1', 'user_id': manager_user_1.id},
            {'name': 'Manager 2', 'user_id': manager_user_2.id},
        ])
        return manager_1, manager_2


    @freeze_time('2026-06-01')
    def test_archive_approver_keeps_past_versions(self):
        manager_1, _manager_2 = self._create_leave_managers()
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager_1.id, 'date_version': '2020-01-01',
        })
        past_version = employee.version_id
        current_version = employee.create_version({'date_version': '2026-01-01'})
        future_version = employee.create_version({'date_version': '2030-01-01'})
        self.assertEqual(employee.current_version_id, current_version)
        self.assertEqual((past_version | current_version | future_version).leave_manager_id, manager_1.user_id)

        manager_1.action_archive()
        self.assertEqual(past_version.leave_manager_id, manager_1.user_id, "Past versions keep their approver history")
        self.assertFalse((current_version | future_version).leave_manager_id)

    @freeze_time('2026-06-01')
    def test_future_manager_applies_with_its_version(self):
        """A manager set on a future version does not grant the approver group yet, only on the current version."""
        manager_1, manager_2 = self._create_leave_managers()
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager_1.id, 'date_version': '2020-01-01',
        })
        future_version = employee.create_version({'date_version': '2030-01-01'})
        approver_group = 'hr_holidays.group_hr_holidays_responsible'

        employee.with_context(version_id=future_version.id).parent_id = manager_2
        self.assertEqual(future_version.leave_manager_id, manager_2.user_id)
        self.assertEqual(employee.leave_manager_id, manager_1.user_id)
        self.assertFalse(manager_2.user_id.has_group(approver_group))

        employee.parent_id = manager_2
        self.assertEqual(employee.leave_manager_id, manager_2.user_id)
        self.assertTrue(manager_2.user_id.has_group(approver_group))

    def test_create_contract_in_leave(self):
        # test create contract such that a leave is across two contracts
        start = datetime.strptime('2015-11-05 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-12-15 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.contract_cdi.contract_date_start = datetime.strptime('2015-12-30', '%Y-%m-%d').date()  # remove this contract to be able to create the leave
        # begins during contract, ends after contract
        leave = self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        # move contract in the middle of the leave
        with self.assertRaises(ValidationError):
            self.jules_emp.create_version({
                'date_version': datetime.strptime('2015-11-30', '%Y-%m-%d').date(),
                'contract_date_start': datetime.strptime('2015-11-30', '%Y-%m-%d').date(),
                'contract_date_end': False,
                'name': 'Contract for Richard',
                'resource_calendar_id': self.calendar_40h.id,
                'wage': 5000.0,
            })

    def test_no_leave_overlapping_contracts(self):
        with self.assertRaises(ValidationError):
            # Overlap two contracts
            start = datetime.strptime('2015-11-12 07:00:00', '%Y-%m-%d %H:%M:%S')
            end = datetime.strptime('2015-11-17 18:00:00', '%Y-%m-%d %H:%M:%S')
            self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

        # Leave inside fixed term contract => should not raise
        start = datetime.strptime('2015-11-04 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-07 09:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

        # Leave inside contract (no end) => should not raise
        start = datetime.strptime('2015-11-18 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-20 09:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

    def test_leave_same_contract_multiple_versions_with_different_schedules(self):
        self.contract_cdi.contract_date_end = date(2022, 7, 30)
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 10),
            'contract_date_start': self.contract_cdi.contract_date_start,
            'contract_date_end': self.contract_cdi.contract_date_end,
            'name': 'New Version with a different schedule for Jules',
            'resource_calendar_id': self.calendar_40h.id,
            'wage': 5000.0,
        })
        with self.assertRaises(ValidationError):
            leave = self.create_leave(datetime(2022, 6, 1, 7, 0, 0), datetime(2022, 6, 30, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
            leave.action_approve()

        leave = self.create_leave(datetime(2022, 5, 1, 7, 0, 0), datetime(2022, 5, 10, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()

        leave = self.create_leave(datetime(2022, 6, 15, 7, 0, 0), datetime(2022, 7, 20, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
