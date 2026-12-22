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
        manager_user_1 = new_test_user(cls.env, login='version_manager_1', groups='base.group_user')
        manager_user_2 = new_test_user(cls.env, login='version_manager_2', groups='base.group_user')
        # the versions of the managers are in effect at every date frozen by the tests
        cls.leave_manager_1, cls.leave_manager_2 = cls.env['hr.employee'].create([
            {'name': 'Manager 1', 'user_id': manager_user_1.id, 'date_version': '2020-01-01'},
            {'name': 'Manager 2', 'user_id': manager_user_2.id, 'date_version': '2020-01-01'},
        ])

    def test_move_contract_in_leave(self):
        """Moving a contract start into an approved leave raises a validation error."""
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

    def test_create_contract_in_leave(self):
        """Creating a contract starting inside an approved leave raises a validation error."""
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

    def test_leave_outside_contract(self):
        """Leaves outside or partly outside a contract can be created without error."""
        # Leave outside contract => should not raise
        start = datetime.strptime('2014-10-18 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2014-10-20 09:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

        # begins before contract, ends during contract => should not raise
        start = datetime.strptime('2014-10-25 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-01-15 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

        # begins during contract, ends after contract => should not raise
        self.contract_cdi.date_end = datetime.strptime('2015-11-30', '%Y-%m-%d').date()
        start = datetime.strptime('2015-11-25 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-12-05 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

    def test_no_leave_overlapping_contracts(self):
        """A leave cannot span two contracts but can lie within either one."""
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

    def test_leave_request_next_contracts(self):
        """A leave in a future contract counts its hours with that contract's schedule."""
        start = datetime.strptime('2015-11-23 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-24 18:00:00', '%Y-%m-%d %H:%M:%S')
        leave = self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        self.assertEqual(leave.number_of_hours, 14, "It should count hours according to the future contract.")

    def test_leave_multi_contracts_same_schedule(self):
        """A new contract starting inside an approved leave can be created without error."""
        # TODO DBE / ARPI : Is this test still valid ?
        # Allow leaves overlapping multiple contracts if same
        # resource calendar
        leave = self.create_leave(datetime(2022, 6, 1, 7, 0, 0), datetime(2022, 6, 30, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        self.contract_cdi.contract_date_end = date(2022, 6, 15)

        self.jules_emp.create_version({
            'date_version': date(2022, 6, 16),
            'contract_date_start': date(2022, 6, 16),
            'contract_date_end': False,
            'name': 'New Contract for Jules',
            'resource_calendar_id': self.calendar_35h.id,
            'wage': 5000.0,
        })

    def test_leave_same_contract_multiple_versions_with_different_schedules(self):
        """A leave cannot span two versions with different schedules but can lie within either one."""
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

    def test_leave_multi_contracts_split(self):
        """A new contract with another schedule splits an approved leave: old part validated, new part to approve."""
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

    def test_leave_multi_versions_split(self):
        """A leave is split on version periods, not on the contract dates shared by those versions."""
        # Check that the split of an existing time off is done on the version
        # periods, not on the contract dates shared by all the versions
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 10),
            'wage': 6000.0,
        })
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 30), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        self.assertEqual(leave.number_of_days, 22)

        self.contract_cdi.contract_date_end = date(2022, 6, 15)
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 16),
            'contract_date_start': date(2022, 6, 16),
            'contract_date_end': False,
            'name': 'New Contract for Jules',
            'resource_calendar_id': self.calendar_40h.id,
            'wage': 5000.0,
        })

        self.assertEqual(leave.state, 'refuse')
        leaves = self.env['hr.leave'].search([('employee_id', '=', self.jules_emp.id), ('state', '!=', 'refuse')])
        self.assertEqual(sum(leaves.mapped('number_of_days')), 22)
        self.assertEqual(
            sorted((l.request_date_from, l.request_date_to) for l in leaves),
            [
                (date(2022, 6, 1), date(2022, 6, 9)),
                (date(2022, 6, 10), date(2022, 6, 15)),
                (date(2022, 6, 16), date(2022, 6, 30)),
            ],
        )

    def test_new_version_without_contract_with_leaves(self):
        """An employee without contract can get a new version with another schedule without refusing leaves."""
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
        """A leave entirely in a new contract with another schedule goes back to approval, unsplit."""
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
        """Changing the version schedule recomputes leave durations but keeps their requested dates."""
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

    def test_contract_traceability_calculate_nbr_leave(self):
        """
            The goal is to test the traceability of contracts in the past,
            i.e. to check that expired contracts are taken into account
            to ensure the consistency of leaves (number of days/hours) in the past.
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
                    # Does not work on Wednesdays
                    (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17})
                ]
            },
        ])
        employee = self.env['hr.employee'].create({
            'name': 'Employee',
            'resource_calendar_id': calendar_partial.id,
        })
        employee.create_version({
            'name': 'Full time (5/5)',
            'date_version': datetime.strptime('2023-01-01', '%Y-%m-%d').date(),
            'contract_date_start': datetime.strptime('2023-01-01', '%Y-%m-%d').date(),
            'contract_date_end': datetime.strptime('2023-06-30', '%Y-%m-%d').date(),
            'resource_calendar_id': calendar_full.id,
            'wage': 1000.0,
        })
        employee.create_version({
            'name': 'Partial time (4/5)',
            'date_version': datetime.strptime('2023-07-01', '%Y-%m-%d').date(),
            'contract_date_start': datetime.strptime('2023-07-01', '%Y-%m-%d').date(),
            'contract_date_end': datetime.strptime('2023-12-31', '%Y-%m-%d').date(),
            'resource_calendar_id': calendar_partial.id,
            'wage': 1000.0,
        })
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Leave Type',
            'code': 'Leave Type',
            'count_as': 'absence',
            'requires_allocation': True,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Allocation',
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 10,
            'state': 'confirm',
            'date_from': datetime.strptime('2023-01-01', '%Y-%m-%d').date(),
            'date_to': datetime.strptime('2023-12-31', '%Y-%m-%d').date(),
        })
        leave_during_full_time, leave_during_partial_time = self.env['hr.leave'].create([
            {
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2023-01-03',  # Tuesday
                'request_date_to': '2023-01-05',  # Thursday
            },
            {
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2023-12-05',  # Tuesday
                'request_date_to': '2023-12-07',  # Thursday
            },
        ])
        self.assertEqual(leave_during_full_time.number_of_days, 3)
        self.assertEqual(leave_during_partial_time.number_of_days, 2)
        self.assertEqual(leave_during_full_time.number_of_hours, 24)
        self.assertEqual(leave_during_partial_time.number_of_hours, 16)
        # Simulate the unit change days/hours of the time type
        (leave_during_full_time + leave_during_partial_time)._compute_duration()
        self.assertEqual(leave_during_full_time.number_of_days, 3)
        self.assertEqual(leave_during_partial_time.number_of_days, 2)
        self.assertEqual(leave_during_full_time.number_of_hours, 24)
        self.assertEqual(leave_during_partial_time.number_of_hours, 16)
        # Check after leave approval
        (leave_during_full_time + leave_during_partial_time).action_approve()
        self.assertEqual(leave_during_full_time.number_of_hours, 24)
        self.assertEqual(leave_during_partial_time.number_of_hours, 16)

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

        leave1 = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': '2024-01-01',
            'request_date_to': '2024-01-31',
        })

        leave2 = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': '2024-02-01',
            'request_date_to': '2024-02-29',
        })

        leave1.action_approve()
        leave2.action_approve()

        employee._compute_leave_status()
        self.assertEqual(employee.leave_date_to, date(2024, 3, 4))

    def test_multi_contracts_with_different_work_schedules(self):
        """
            Test that the employee can have multiple non-overlapping versions with different work schedules,
            and that the leave requests are correctly calculated based on corresponding the contract's working schedule.
        """
        calendar_full, calendar_partial = self.env['resource.calendar'].create([
            {
                'name': 'Full time (5/5, 8h/day)',
                'attendance_ids': [
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17}),
                ]
            },
            {
                'name': 'Partial time (5/5, 6h/day)',
                'attendance_ids': [
                    (0, 0, {'dayofweek': '0', 'hour_from': 9, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 9, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 9, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 9, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 9, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 16}),
                ]
            },
        ])
        employee = self.env['hr.employee'].create({
            'name': "Employee",
            "resource_calendar_id": calendar_partial.id,
        })
        employee.create_version({
            "name": "Full time (5/5)",
            "date_version": datetime.strptime('2023-01-01', '%Y-%m-%d').date(),
            "contract_date_start": datetime.strptime('2023-01-01', '%Y-%m-%d').date(),
            "contract_date_end": datetime.strptime('2023-06-30', '%Y-%m-%d').date(),
            "resource_calendar_id": calendar_full.id,
            "wage": 1000.0,
        })
        employee.create_version({
            "name": "Partial time (5/5)",
            "date_version": datetime.strptime('2023-07-01', '%Y-%m-%d').date(),
            "contract_date_start": datetime.strptime('2023-07-01', '%Y-%m-%d').date(),
            "contract_date_end": datetime.strptime('2023-12-31', '%Y-%m-%d').date(),
            "resource_calendar_id": calendar_partial.id,
            "wage": 1000.0,
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Leave Type',
            'code': 'Leave Type',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = work_entry_type
            leave_form.request_date_from = date(2023, 2, 14)  # full-time calendar
            leave_form.request_date_to = date(2023, 2, 14)

        leave = leave_form.save()
        # Assert based on full-time calendar (8h)
        self.assertEqual(leave.number_of_days, 1)
        self.assertEqual(leave.number_of_hours, 8)
        # Change to date under partial-time contract
        leave.write({
            'request_date_from': date(2023, 7, 14),
            'request_date_to': date(2023, 7, 14),
        })
        # Assert based on partial-time calendar
        self.assertEqual(leave.number_of_days, 1)
        self.assertEqual(leave.number_of_hours, 6)

    def test_cancelled_leave_next_version_calendar_change(self):
        """A cancelled leave is untouched when the schedule of the next version changes."""
        # A cancelled time off shouldn't be impacted when the working schedule of the next version changes
        employee = self.env['hr.employee'].create({
            'name': 'Employee with two versions',
            'tz': 'Europe/Brussels',
        })
        employee.version_id.write({
            'date_version': date(2026, 9, 1),
            'contract_date_start': date(2026, 9, 1),
            'resource_calendar_id': self.calendar_40h.id,
        })
        october_version = employee.create_version({
            'date_version': date(2026, 10, 1),
            'resource_calendar_id': self.calendar_40h.id,
        })
        leave = self.create_leave(date(2026, 9, 30), date(2026, 10, 2), employee_id=employee.id)
        leave.action_approve()
        leave._force_cancel("Not needed anymore")
        self.assertEqual(leave.state, 'cancel')

        october_version.resource_calendar_id = self.calendar_35h

        self.assertEqual(leave.state, 'cancel')
        self.assertEqual(leave.resource_calendar_id, self.calendar_40h)
        self.assertEqual(self.env['hr.leave'].search([('employee_id', '=', employee.id)]), leave)

    def test_leave_manager_is_versioned(self):
        manager_1, manager_2 = self.leave_manager_1, self.leave_manager_2
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager_1.id, 'date_version': '2020-01-01',
        })
        old_version = employee.version_id
        self.assertEqual(old_version.leave_manager_id, manager_1.user_id)

        new_version = employee.create_version({'date_version': '2021-01-01'})
        self.assertEqual(employee.current_version_id, new_version)
        employee.parent_id = manager_2

        self.assertEqual(old_version.leave_manager_id, manager_1.user_id, "Past versions keep their approver")
        self.assertEqual(new_version.leave_manager_id, manager_2.user_id)
        self.assertEqual(employee.leave_manager_id, manager_2.user_id, "The current version drives the employee's approver")
        self.assertEqual(
            employee.with_context(version_id=old_version.id).leave_manager_id, manager_1.user_id,
        )
        self.assertEqual(self.env['hr.employee'].search([('leave_manager_id', '=', manager_1.user_id.id)]).ids, [])
        self.assertIn(employee, self.env['hr.employee'].search([('leave_manager_id', '=', manager_2.user_id.id)]))

    @freeze_time('2026-06-01')
    def test_archive_approver_keeps_past_versions(self):
        manager_1 = self.leave_manager_1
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
        """A manager set on a future version grants the approver group only once that version is current."""
        manager_1, manager_2 = self.leave_manager_1, self.leave_manager_2
        employee = self.env['hr.employee'].create({
            'name': 'Employee', 'parent_id': manager_1.id, 'date_version': '2020-01-01',
        })
        future_version = employee.create_version({'date_version': '2030-01-01'})
        approver_group = 'hr_holidays.group_hr_holidays_responsible'

        employee.with_context(version_id=future_version.id).parent_id = manager_2
        self.assertEqual(future_version.leave_manager_id, manager_2.user_id)
        self.assertEqual(employee.leave_manager_id, manager_1.user_id)
        self.assertFalse(manager_2.user_id.has_group(approver_group))

        with freeze_time('2030-01-01'):
            self.env['hr.employee']._cron_update_current_version_id()
        self.assertEqual(employee.leave_manager_id, manager_2.user_id)
        self.assertTrue(manager_2.user_id.has_group(approver_group))
