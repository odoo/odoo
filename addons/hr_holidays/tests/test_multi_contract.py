# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, date
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import Form, freeze_time, new_test_user, tagged
from odoo.addons.hr_holidays.tests.common import TestHolidayContract


@tagged('multi_contract')
class TestHolidaysMultiContract(TestHolidayContract):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    @freeze_time('2015-10-01')
    def test_move_contract_in_leave(self):
        # test move contract dates such that a leave is over the days outside the versions
        # (the time off already taken is left alone: the time off is in the future)
        start = datetime.strptime('2015-11-05 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-12-15 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.contract_cdi.write({'contract_date_start': datetime.strptime('2015-12-30', '%Y-%m-%d').date()})
        # begins during contract, ends after contract: the days after the contract count for nothing
        leave = self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, bool(leave.number_of_days)) for leave in self._get_employee_leaves().sorted('request_date_from')],
            [(date(2015, 11, 5), date(2015, 11, 15), True), (date(2015, 11, 16), date(2015, 12, 15), False)],
        )
        # the next contract starts in the middle of them: they are cut, the days it covers have no approver
        # (the superuser has no employee): they are to approve
        self.contract_cdi.contract_date_start = datetime.strptime('2015-11-17', '%Y-%m-%d').date()
        leaves = self._get_employee_leaves().sorted('request_date_from')
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, bool(leave.number_of_days)) for leave in leaves],
            [
                (date(2015, 11, 5), date(2015, 11, 15), True),
                (date(2015, 11, 16), date(2015, 11, 16), False),
                (date(2015, 11, 17), date(2015, 12, 15), True),
            ],
        )
        self.assertEqual(leaves.mapped('state'), ['validate', 'validate', 'confirm'])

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

    def test_leave_outside_contract(self):
        # Leave outside any version => refused, but accepted by an import, and counted for nothing
        start = datetime.strptime('2014-10-18 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2014-10-20 09:00:00', '%Y-%m-%d %H:%M:%S')
        with self.assertRaisesRegex(ValidationError, r'has no employee record covering'):
            self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        imported = self.env['hr.leave'].with_context(import_file=True).create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': start,
            'request_date_to': end,
        })
        self.assertEqual((imported.number_of_days, imported.number_of_hours), (0, 0))
        imported.action_approve()
        self.assertEqual(imported.state, 'validate', "nothing to count: it is only shown")

        # begins before contract, ends during contract => the days before the contract count for nothing
        start = datetime.strptime('2014-10-25 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-01-15 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        outside, inside = self._get_employee_leaves().filtered(lambda leave: leave.request_date_to > date(2014, 10, 30)).sorted('request_date_from')[:2]
        self.assertEqual((outside.request_date_from, outside.request_date_to, outside.number_of_days),
                         (date(2014, 10, 25), date(2014, 12, 31), 0))
        self.assertEqual((inside.request_date_from, inside.request_date_to), (date(2015, 1, 1), date(2015, 1, 15)))
        self.assertTrue(inside.number_of_days)

        # begins during contract, ends after contract => should not raise
        self.contract_cdi.date_end = datetime.strptime('2015-11-30', '%Y-%m-%d').date()
        start = datetime.strptime('2015-11-25 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-12-05 18:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

    def test_leave_overlapping_contracts_is_refused(self):
        # Overlap two contracts (Jules has a fixed term contract until 2015-11-15, then an
        # open-ended one): the time off is not created, whatever the schedules
        start = datetime.strptime('2015-11-12 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-17 18:00:00', '%Y-%m-%d %H:%M:%S')
        with self.assertRaisesRegex(ValidationError, r'several contracts'):
            self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

        # ...nor is an existing one moved over them
        leave = self.create_leave(date(2015, 11, 16), date(2015, 11, 17), employee_id=self.jules_emp.id)
        with self.assertRaisesRegex(ValidationError, r'several contracts'):
            leave.write({'request_date_from': date(2015, 11, 10), 'request_date_to': date(2015, 11, 20)})
        self.assertEqual(self._get_employee_leaves(), leave)
        leave.unlink()

        # Leave inside fixed term contract => should not raise
        start = datetime.strptime('2015-11-04 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-07 09:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

        # Leave inside contract (no end) => should not raise
        start = datetime.strptime('2015-11-18 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-20 09:00:00', '%Y-%m-%d %H:%M:%S')
        self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)

    def test_leave_request_next_contracts(self):
        start = datetime.strptime('2015-11-23 07:00:00', '%Y-%m-%d %H:%M:%S')
        end = datetime.strptime('2015-11-24 18:00:00', '%Y-%m-%d %H:%M:%S')
        leave = self.create_leave(start, end, name="Doctor Appointment", employee_id=self.jules_emp.id)
        self.assertEqual(leave.number_of_hours, 14, "It should count hours according to the future contract.")

    def test_leave_multi_contracts_same_schedule(self):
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
        self.contract_cdi.contract_date_end = date(2022, 7, 30)
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 10),
            'contract_date_start': self.contract_cdi.contract_date_start,
            'contract_date_end': self.contract_cdi.contract_date_end,
            'name': 'New Version with a different schedule for Jules',
            'resource_calendar_id': self.calendar_40h.id,
            'wage': 5000.0,
        })
        # across the versions with different schedules: one time off per version
        self.create_leave(datetime(2022, 6, 8, 7, 0, 0), datetime(2022, 6, 14, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
        parts = self.env['hr.leave'].search([('employee_id', '=', self.jules_emp.id)], order='request_date_from')
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id) for leave in parts],
            [
                (date(2022, 6, 8), date(2022, 6, 9), self.calendar_35h),
                (date(2022, 6, 10), date(2022, 6, 14), self.calendar_40h),
            ],
        )

        leave = self.create_leave(datetime(2022, 5, 1, 7, 0, 0), datetime(2022, 5, 10, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()

        leave = self.create_leave(datetime(2022, 6, 15, 7, 0, 0), datetime(2022, 7, 20, 18, 0, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()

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

    def test_leave_multi_versions_split(self):
        # Check that the split of an existing time off is done on the version
        # periods, not on the contract dates shared by all the versions
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 30), name="Doctor Appointment", employee_id=self.jules_emp.id)
        leave.action_approve()
        self.assertEqual(leave.number_of_days, 22)
        self.jules_emp.create_version({
            'date_version': date(2022, 6, 10),
            'wage': 6000.0,
        })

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

    def _create_leave_type(self, code, request_unit='day', **vals):
        return self.env['hr.work.entry.type'].create({
            'name': code,
            'code': code,
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': request_unit,
            'unit_of_measure': 'hour' if request_unit == 'hour' else 'day',
            **vals,
        })

    def _create_allocation(self, leave_type, days):
        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Allocation',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': leave_type.id,
            'number_of_days': days,
            'state': 'confirm',
            'date_from': date(2022, 1, 1),
            'date_to': date(2022, 12, 31),
        })
        allocation.action_approve()
        return allocation

    def _create_approval_setup(self):
        """Return an employee user, the approver of its time off and a type needing the approval."""
        approver = new_test_user(self.env, login='leave_approver', groups='base.group_user,hr_holidays.group_hr_holidays_responsible')
        employee_user = new_test_user(self.env, login='leave_employee', groups='base.group_user,hr_holidays.group_hr_holidays_employee')
        self.jules_emp.write({'user_id': employee_user.id, 'leave_manager_id': approver.id})
        return employee_user, approver, self._create_leave_type('MANAGER', leave_validation_type='manager')

    def _create_employee_without_contract(self, last_calendar=None):
        """Return an employee without contract with three versions and three schedules.

        The versions start on 2022-01-01 (35h, Monday to Friday), 2022-06-10 (40h, Monday to
        Friday) and 2022-06-20 (``last_calendar``, the 35h schedule by default).
        """
        employee = self.env['hr.employee'].create({
            'name': 'Employee without contract',
            'date_version': date(2022, 1, 1),
            'resource_calendar_id': self.calendar_35h.id,
        })
        employee.create_version({'date_version': date(2022, 6, 10), 'resource_calendar_id': self.calendar_40h.id})
        employee.create_version({
            'date_version': date(2022, 6, 20),
            'resource_calendar_id': (last_calendar or self.calendar_35h).id,
        })
        return employee

    def _create_four_days_calendar(self):
        return self.env['resource.calendar'].create({
            'name': '4 days calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': str(weekday), 'hour_from': hour, 'hour_to': hour + 4})
                for weekday in range(4)
                for hour in (8, 13)
            ],
        })

    def _create_three_versions(self, last_calendar):
        """Give Jules three versions of the same contract, with three working schedules.

        The versions start on 2022-06-01 (35h, Monday to Friday), 2022-06-10 (40h, Monday to
        Friday) and 2022-06-20 (``last_calendar``).
        """
        self.jules_emp.create_version({'date_version': date(2022, 6, 10), 'resource_calendar_id': self.calendar_40h.id})
        return self.jules_emp.create_version({'date_version': date(2022, 6, 20), 'resource_calendar_id': last_calendar.id})

    def _create_leave_across_versions(self, vals):
        # The versions are changed after the creation of the time off, to reach the split of
        # the existing time off: the check of the versions is skipped for the creation.
        leave = self.env['hr.leave'].with_context(skip_leave_version_check=True).create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            **vals,
        })
        leave.with_context(skip_leave_version_check=True).action_approve()
        return leave

    def test_leave_three_versions_split(self):
        # A time off over three versions with three different schedules is cut in three parts,
        # each one with the schedule of its version
        four_days_calendar = self._create_four_days_calendar()
        last_version = self._create_three_versions(self.calendar_35h)
        leave = self._create_leave_across_versions({
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        })
        self.assertEqual(leave.resource_calendar_id, self.calendar_35h)
        self.assertEqual(leave.state, 'validate')

        last_version.resource_calendar_id = four_days_calendar

        self.assertEqual(leave.state, 'refuse')
        leaves = self.env['hr.leave'].search(
            [('employee_id', '=', self.jules_emp.id), ('state', '!=', 'refuse')], order='request_date_from')
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.state, leave.number_of_days) for leave in leaves],
            [
                (date(2022, 6, 1), date(2022, 6, 9), self.calendar_35h, 'validate', 7),
                (date(2022, 6, 10), date(2022, 6, 19), self.calendar_40h, 'validate', 6),
                # 4 days a week: the Fridays are not counted
                (date(2022, 6, 20), date(2022, 6, 30), four_days_calendar, 'confirm', 8),
            ],
        )

    def test_leave_three_versions_split_hours(self):
        # A time off in hours keeps its first and last hours, the hours where the request is
        # cut between two versions are the first and last hours of the schedule of that day
        four_days_calendar = self._create_four_days_calendar()
        hour_type = self._create_leave_type('HOURLY', 'hour')
        last_version = self._create_three_versions(self.calendar_35h)
        leave = self._create_leave_across_versions({
            'work_entry_type_id': hour_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_hour_from': 10.0,
            'request_date_to': date(2022, 6, 30),
            'request_hour_to': 15.0,
        })

        last_version.resource_calendar_id = four_days_calendar

        self.assertEqual(leave.state, 'refuse')
        leaves = self.env['hr.leave'].search(
            [('employee_id', '=', self.jules_emp.id), ('state', '!=', 'refuse')], order='request_date_from')
        self.assertEqual(
            [(leave.request_date_from, leave.request_hour_from, leave.request_date_to, leave.request_hour_to) for leave in leaves],
            [
                # the 35h schedule ends at 16h, the others at 17h
                (date(2022, 6, 1), 10.0, date(2022, 6, 9), 16.0),
                (date(2022, 6, 10), 8.0, date(2022, 6, 19), 17.0),
                (date(2022, 6, 20), 8.0, date(2022, 6, 30), 15.0),
            ],
        )

    def test_leave_three_versions_same_schedule_neighbours(self):
        # Two neighbour versions with the same schedule do not change the days counted: each
        # part counts the days of the schedule of its own versions
        last_version = self._create_three_versions(self.calendar_35h)
        leave = self._create_leave_across_versions({
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        })

        # the schedules of the versions are 35h, 40h and 40h, the time off has the first one
        last_version.resource_calendar_id = self.calendar_40h

        leaves = self.env['hr.leave'].search(
            [('employee_id', '=', self.jules_emp.id), ('state', '!=', 'refuse')], order='request_date_from')
        self.assertEqual(leave.state, 'refuse')
        self.assertEqual(leaves[0].request_date_from, date(2022, 6, 1))
        self.assertEqual(leaves[-1].request_date_to, date(2022, 6, 30))
        self.assertEqual(sum(leaves.mapped('number_of_days')), 22)
        for part in leaves:
            self.assertEqual(
                part.resource_calendar_id,
                self.jules_emp._get_version(part.request_date_from).resource_calendar_id)

    def _get_employee_leaves(self, employee=None):
        return self.env['hr.leave'].search(
            [('employee_id', '=', (employee or self.jules_emp).id), ('state', '!=', 'refuse')], order='request_date_from')

    def test_create_leave_three_versions(self):
        # A request over three versions with three schedules creates one time off per version,
        # each one with the schedule and the duration of its version
        four_days_calendar = self._create_four_days_calendar()
        self._create_three_versions(four_days_calendar)
        vals = {
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        }

        # what the form shows before saving is what the parts hold together:
        # 7 days of 7h (35h calendar), 6 days of 8h (40h calendar), 8 days of 8h (4 days calendar)
        unsaved_leave = self.env['hr.leave'].new(vals)
        self.assertEqual((unsaved_leave.number_of_days, unsaved_leave.number_of_hours), (21, 7 * 7 + 6 * 8 + 8 * 8))

        self.env['hr.leave'].create(vals)

        parts = self._get_employee_leaves()
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.number_of_days, leave.number_of_hours) for leave in parts],
            [
                (date(2022, 6, 1), date(2022, 6, 9), self.calendar_35h, 7, 49),
                (date(2022, 6, 10), date(2022, 6, 19), self.calendar_40h, 6, 48),
                # 4 days a week: the Fridays are not counted
                (date(2022, 6, 20), date(2022, 6, 30), four_days_calendar, 8, 64),
            ],
        )
        # each part has a note linking the other ones
        for part in parts:
            note = part.message_ids.filtered(lambda m: 'working schedules' in (m.body or ''))
            self.assertEqual(len(note), 1)
            for other in parts - part:
                # a real link, not its escaped text
                self.assertIn(f"<a href=\"/mail/view?model=hr.leave&amp;res_id={other.id}\"", note.body)

    def test_create_leave_three_versions_hours(self):
        four_days_calendar = self._create_four_days_calendar()
        hour_type = self._create_leave_type('HOURLY', 'hour')
        self._create_three_versions(four_days_calendar)

        self.env['hr.leave'].create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': hour_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_hour_from': 10.0,
            'request_date_to': date(2022, 6, 30),
            'request_hour_to': 15.0,
        })

        self.assertEqual(
            [(leave.request_date_from, leave.request_hour_from, leave.request_date_to, leave.request_hour_to) for leave in self._get_employee_leaves()],
            [
                (date(2022, 6, 1), 10.0, date(2022, 6, 9), 16.0),
                (date(2022, 6, 10), 8.0, date(2022, 6, 19), 17.0),
                (date(2022, 6, 20), 8.0, date(2022, 6, 30), 15.0),
            ],
        )

    def test_create_leave_part_without_working_time(self):
        # A version lasting a weekend has nothing to take off: no time off for it, the request
        # is not refused for that
        self.jules_emp.create_version({'date_version': date(2022, 6, 11), 'resource_calendar_id': self.calendar_40h.id})
        self.jules_emp.create_version({'date_version': date(2022, 6, 13), 'resource_calendar_id': self.calendar_35h.id})

        self.create_leave(date(2022, 6, 6), date(2022, 6, 17), employee_id=self.jules_emp.id)

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to) for leave in self._get_employee_leaves()],
            [(date(2022, 6, 6), date(2022, 6, 10)), (date(2022, 6, 13), date(2022, 6, 17))],
        )

    def test_create_leave_three_versions_allocation(self):
        # The parts of a request are checked together against the allocation: the request is
        # accepted or refused as a whole
        four_days_calendar = self._create_four_days_calendar()
        self._create_three_versions(four_days_calendar)
        allocation_type = self._create_leave_type(
            'ALLOC', requires_allocation=True, leave_validation_type='no_validation')
        allocation = self._create_allocation(allocation_type, 10)
        request_vals = {
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': allocation_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        }

        # each part (7, 6 and 8 days) fits in the 10 days, the 21 days together do not
        self.assertTrue(self.env['hr.leave'].new(request_vals).allocation_display_warning)
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].create(request_vals)
        self.assertFalse(self._get_employee_leaves())

        # one day less than the parts together
        allocation.number_of_days = 20
        self.assertTrue(self.env['hr.leave'].new(request_vals).allocation_display_warning)
        # enough: with the schedule of the first version for the whole period it would be 22 days
        allocation.number_of_days = 21
        self.assertFalse(self.env['hr.leave'].new(request_vals).allocation_display_warning)
        self.env['hr.leave'].create(request_vals)
        self.assertEqual(len(self._get_employee_leaves()), 3)

    def test_write_leave_three_versions(self):
        # Extending a time off over versions with other schedules keeps it as the first part
        # and creates the other parts as new requests
        four_days_calendar = self._create_four_days_calendar()
        self._create_three_versions(four_days_calendar)
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 8), employee_id=self.jules_emp.id)
        # the dates of an approved time off cannot be changed
        leave.action_back_to_approval()

        leave.request_date_to = date(2022, 6, 30)

        leaves = self._get_employee_leaves()
        self.assertIn(leave, leaves)
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.number_of_days) for leave in leaves],
            [
                (date(2022, 6, 1), date(2022, 6, 9), self.calendar_35h, 7),
                (date(2022, 6, 10), date(2022, 6, 19), self.calendar_40h, 6),
                (date(2022, 6, 20), date(2022, 6, 30), four_days_calendar, 8),
            ],
        )
        for part in leaves:
            self.assertEqual(len(part.message_ids.filtered(lambda m: 'working schedules' in (m.body or ''))), 1)

    def test_create_leave_over_versions_parts_need_their_own_approval(self):
        # The parts are independent time off: each one is to approve
        self._create_three_versions(self.calendar_35h)
        employee_user, approver, leave_type = self._create_approval_setup()

        self.env['hr.leave'].with_user(employee_user).create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        })

        parts = self._get_employee_leaves()
        self.assertEqual(len(parts), 3)
        for part in parts:
            self.assertEqual(part.state, 'confirm')
            self.assertEqual(part.sudo().activity_ids.user_id, approver)

    def test_write_leave_over_versions_parts_need_their_own_approval(self):
        # The parts created by the change are new requests: the approver is asked for each one
        self._create_three_versions(self.calendar_35h)
        employee_user, approver, leave_type = self._create_approval_setup()
        leave = self.env['hr.leave'].with_user(employee_user).create({
            'name': 'Family trip',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 3),
        })
        self.assertEqual(leave.state, 'confirm')

        leave.with_user(employee_user).request_date_to = date(2022, 6, 30)

        parts = self._get_employee_leaves()
        self.assertEqual(len(parts), 3)
        for part in parts:
            self.assertEqual(part.state, 'confirm')
            self.assertEqual(part.sudo().activity_ids.user_id, approver)
            self.assertEqual(part.sudo().private_name, 'Family trip')

    def test_write_leave_same_version(self):
        # A time off staying in one version is not cut
        self._create_three_versions(self.calendar_35h)
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 3), employee_id=self.jules_emp.id)
        leave.action_back_to_approval()

        leave.request_date_to = date(2022, 6, 8)

        self.assertEqual(self._get_employee_leaves(), leave)
        self.assertEqual(leave.request_date_to, date(2022, 6, 8))

    def test_write_leave_three_versions_allocation(self):
        # The change is accepted or refused as a whole: nothing is cut when the parts do not
        # fit in the allocation together
        four_days_calendar = self._create_four_days_calendar()
        self._create_three_versions(four_days_calendar)
        allocation_type = self._create_leave_type(
            'ALLOC', requires_allocation=True, leave_validation_type='no_validation')
        self._create_allocation(allocation_type, 10)
        leave = self.env['hr.leave'].create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': allocation_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 3),
        })
        self.assertEqual(leave.state, 'validate')
        leave.action_back_to_approval()

        with self.assertRaises(ValidationError):
            leave.request_date_to = date(2022, 6, 30)

        self.assertEqual(self._get_employee_leaves(), leave)
        self.assertEqual(leave.request_date_to, date(2022, 6, 3))

    def test_write_several_leaves(self):
        # Only the time off moved over versions with different schedules are cut
        self._create_three_versions(self.calendar_35h)
        other_employee = self.env['hr.employee'].create({'name': 'Other employee', 'date_version': '2010-01-01'})
        leave = self.create_leave(date(2022, 6, 6), date(2022, 6, 7), employee_id=self.jules_emp.id)
        other_leave = self.create_leave(date(2022, 6, 6), date(2022, 6, 7), employee_id=other_employee.id)
        (leave | other_leave).action_back_to_approval()

        (leave | other_leave).write({'request_date_to': date(2022, 6, 14)})

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to) for leave in self._get_employee_leaves()],
            [(date(2022, 6, 6), date(2022, 6, 9)), (date(2022, 6, 10), date(2022, 6, 14))],
        )
        self.assertEqual((other_leave.request_date_from, other_leave.request_date_to), (date(2022, 6, 6), date(2022, 6, 14)))

    def test_write_employee_over_versions(self):
        # Giving the time off to an employee with other schedules cuts it too
        self._create_three_versions(self.calendar_35h)
        other_employee = self.env['hr.employee'].create({'name': 'Other employee', 'date_version': '2010-01-01'})
        leave = self.create_leave(date(2022, 6, 6), date(2022, 6, 14), employee_id=other_employee.id)
        leave.action_back_to_approval()

        leave.employee_id = self.jules_emp

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.employee_id) for leave in self._get_employee_leaves()],
            [(date(2022, 6, 6), date(2022, 6, 9), self.jules_emp), (date(2022, 6, 10), date(2022, 6, 14), self.jules_emp)],
        )

    def test_generate_time_off_over_versions(self):
        # The wizard creates validated time off, each part is validated with its resource leave
        self._create_three_versions(self.calendar_35h)

        self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2022, 6, 6),
            'date_to': date(2022, 6, 14),
            'employee_ids': self.jules_emp.ids,
        }).action_generate_time_off()

        leaves = self._get_employee_leaves()
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.state) for leave in leaves],
            [(date(2022, 6, 6), date(2022, 6, 9), 'validate'), (date(2022, 6, 10), date(2022, 6, 14), 'validate')],
        )
        for leave in leaves:
            self.assertTrue(self.env['resource.calendar.leaves'].search([('holiday_id', '=', leave.id)]))

    def test_create_returns_one_record_per_values(self):
        # The other parts of a request are created too, create keeps returning one record per values
        self._create_three_versions(self.calendar_35h)
        other_employee = self.env['hr.employee'].create({'name': 'Other employee', 'date_version': '2010-01-01'})
        common_vals = {'work_entry_type_id': self.work_entry_type.id}

        leaves = self.env['hr.leave'].create([
            {**common_vals, 'employee_id': self.jules_emp.id, 'request_date_from': date(2022, 6, 1), 'request_date_to': date(2022, 6, 30)},
            {**common_vals, 'employee_id': other_employee.id, 'request_date_from': date(2022, 6, 1), 'request_date_to': date(2022, 6, 3)},
        ])

        self.assertEqual(leaves.employee_id, self.jules_emp | other_employee)
        # the first part of the request over the versions
        self.assertEqual((leaves[0].request_date_from, leaves[0].request_date_to), (date(2022, 6, 1), date(2022, 6, 9)))
        self.assertEqual(len(self._get_employee_leaves()), 3)

    def test_create_leave_employee_from_context(self):
        # The employee given by the context is the one the parts are timed for
        four_days_calendar = self._create_four_days_calendar()
        self._create_three_versions(four_days_calendar)

        self.env['hr.leave'].with_context(default_employee_id=self.jules_emp.id).create({
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        })

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.number_of_days) for leave in self._get_employee_leaves()],
            [
                (date(2022, 6, 1), date(2022, 6, 9), self.calendar_35h, 7),
                (date(2022, 6, 10), date(2022, 6, 19), self.calendar_40h, 6),
                (date(2022, 6, 20), date(2022, 6, 30), four_days_calendar, 8),
            ],
        )

    def test_create_leave_over_versions_attachments(self):
        # The files of a request go to each of its parts, one file per time off
        self._create_three_versions(self.calendar_35h)
        # uploaded by the web client before the time off exists
        attachment_vals = {'name': 'certificate.txt', 'raw': b'certificate', 'res_model': 'hr.leave', 'res_id': 0}
        vals = {
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
        }
        # control: the same request in one version
        single_leave = self.env['hr.leave'].create({
            **vals,
            'request_date_from': date(2022, 5, 2),
            'request_date_to': date(2022, 5, 3),
            'supported_attachment_ids': [Command.set(self.env['ir.attachment'].create(attachment_vals).ids)],
        })
        self.assertEqual(single_leave.attachment_ids.mapped('name'), ['certificate.txt'])

        self.env['hr.leave'].create({
            **vals,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
            'supported_attachment_ids': [Command.set(self.env['ir.attachment'].create(attachment_vals).ids)],
        })

        parts = self._get_employee_leaves() - single_leave
        self.assertEqual(len(parts), 3)
        for part in parts:
            self.assertEqual(part.attachment_ids.mapped('name'), ['certificate.txt'])
        self.assertEqual(len(parts.attachment_ids), 3)

    def test_form_create_over_versions(self):
        # What the form shows is what is created
        four_days_calendar = self._create_four_days_calendar()
        self._create_three_versions(four_days_calendar)
        leave_type = self._create_leave_type(
            'ALLOC', requires_allocation=True, leave_validation_type='no_validation')
        self._create_allocation(leave_type, 21)

        with Form(self.env['hr.leave'].with_context(default_employee_id=self.jules_emp.id)) as leave_form:
            leave_form.work_entry_type_id = leave_type
            leave_form.request_date_from = date(2022, 6, 1)
            leave_form.request_date_to = date(2022, 6, 30)
            # 22 days with the schedule of the first day for the whole period
            self.assertEqual(leave_form.number_of_days, 21)
            self.assertFalse(leave_form.allocation_display_warning)
        leave = leave_form.save()

        # the first part is the record of the form, the others are created too
        self.assertEqual((leave.request_date_from, leave.request_date_to), (date(2022, 6, 1), date(2022, 6, 9)))
        self.assertEqual(len(self._get_employee_leaves()), 3)

    def test_form_edit_over_versions(self):
        self._create_three_versions(self._create_four_days_calendar())
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 3), employee_id=self.jules_emp.id)
        leave.action_back_to_approval()

        with Form(leave) as leave_form:
            leave_form.request_date_to = date(2022, 6, 30)
            self.assertEqual(leave_form.number_of_days, 21)

        self.assertEqual(leave.request_date_to, date(2022, 6, 9))
        self.assertEqual(len(self._get_employee_leaves()), 3)

    def test_write_leave_over_versions_without_contract(self):
        employee = self._create_employee_without_contract()
        leave = self.create_leave(date(2022, 6, 1), date(2022, 6, 3), employee_id=employee.id)
        leave.action_back_to_approval()

        leave.request_date_to = date(2022, 6, 14)

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id) for leave in self._get_employee_leaves(employee)],
            [
                (date(2022, 6, 1), date(2022, 6, 9), self.calendar_35h),
                (date(2022, 6, 10), date(2022, 6, 14), self.calendar_40h),
            ],
        )
        self.assertIn(leave, self._get_employee_leaves(employee))

    def test_create_leave_over_versions_without_contract_same_schedule(self):
        # The versions are cut even when they share their schedule: each part has its own version
        employee = self._create_employee_without_contract()
        employee.create_version({'date_version': date(2022, 7, 4), 'resource_calendar_id': self.calendar_35h.id})

        self.create_leave(date(2022, 6, 20), date(2022, 7, 8), employee_id=employee.id)

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to) for leave in self._get_employee_leaves(employee)],
            [(date(2022, 6, 20), date(2022, 7, 3)), (date(2022, 7, 4), date(2022, 7, 8))],
        )

    def test_create_leave_in_one_version_without_contract(self):
        employee = self._create_employee_without_contract()

        self.create_leave(date(2022, 6, 13), date(2022, 6, 17), employee_id=employee.id)

        leaves = self._get_employee_leaves(employee)
        self.assertEqual(len(leaves), 1)
        self.assertEqual(leaves.resource_calendar_id, self.calendar_40h)

    def test_create_leave_in_hours_over_versions_without_contract(self):
        # A 35h schedule then a 40h one: 7 hours on the Friday and 8 hours on the Monday
        hour_type = self._create_leave_type('HOURLY', 'hour')
        employee = self.env['hr.employee'].create({
            'name': 'Employee without contract',
            'date_version': date(2025, 10, 1),
            'resource_calendar_id': self.calendar_35h.id,
        })
        employee.create_version({'date_version': date(2026, 2, 1), 'resource_calendar_id': self.calendar_40h.id})
        vals = {
            'employee_id': employee.id,
            'work_entry_type_id': hour_type.id,
            'request_date_from': date(2026, 1, 30),
            'request_date_to': date(2026, 2, 2),
        }

        # what the form shows before saving, with the hours of the whole days or without hours
        self.assertEqual(self.env['hr.leave'].new({**vals, 'request_hour_from': 8, 'request_hour_to': 17}).number_of_hours, 15)
        self.assertEqual(self.env['hr.leave'].new(vals).number_of_hours, 15)

        self.env['hr.leave'].create(vals)

        leaves = self._get_employee_leaves(employee)
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.number_of_hours) for leave in leaves],
            # the second version starts on a Sunday
            [(date(2026, 1, 30), date(2026, 1, 31), 7), (date(2026, 2, 1), date(2026, 2, 2), 8)],
        )

    def test_create_leave_over_an_ended_contract_and_a_version_without_contract(self):
        # The versions count with or without contract: 35h in contract until the 15th, then 40h
        employee = self.env['hr.employee'].create({
            'name': 'Employee with an ended contract',
            'date_version': date(2022, 1, 1),
            'resource_calendar_id': self.calendar_35h.id,
        })
        employee.version_id.write({'contract_date_start': date(2022, 1, 1), 'contract_date_end': date(2022, 6, 15)})
        employee.create_version({'date_version': date(2022, 6, 16), 'resource_calendar_id': self.calendar_40h.id})

        self.create_leave(date(2022, 6, 10), date(2022, 6, 24), employee_id=employee.id)

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.number_of_days) for leave in self._get_employee_leaves(employee)],
            [
                (date(2022, 6, 10), date(2022, 6, 15), self.calendar_35h, 4),
                (date(2022, 6, 16), date(2022, 6, 24), self.calendar_40h, 7),
            ],
        )

    def test_new_version_in_leave_without_contract(self):
        # Adding a version with another schedule in a time off cuts it, with or without contract
        employee = self.env['hr.employee'].create({
            'name': 'Employee without contract',
            'date_version': date(2022, 1, 1),
            'resource_calendar_id': self.calendar_35h.id,
        })
        leave = self.create_leave(date(2022, 6, 6), date(2022, 6, 17), employee_id=employee.id)
        leave.action_approve()
        self.assertEqual(leave.state, 'validate')

        employee.create_version({'date_version': date(2022, 6, 10), 'resource_calendar_id': self._create_four_days_calendar().id})

        self.assertEqual(leave.state, 'refuse')
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id.name, leave.number_of_days, leave.state) for leave in self._get_employee_leaves(employee)],
            [
                (date(2022, 6, 6), date(2022, 6, 9), '35h calendar', 4, 'validate'),
                (date(2022, 6, 10), date(2022, 6, 17), '4 days calendar', 4, 'confirm'),
            ],
        )

    def test_new_version_in_leave_of_a_contract(self):
        # A version with another schedule in a contract cuts the time off, as without contract
        leave = self.create_leave(date(2022, 6, 6), date(2022, 6, 17), employee_id=self.jules_emp.id)
        leave.action_approve()
        self.assertEqual(leave.state, 'validate')

        self.jules_emp.create_version({'date_version': date(2022, 6, 10), 'resource_calendar_id': self.calendar_40h.id})

        self.assertEqual(leave.state, 'refuse')
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.state) for leave in self._get_employee_leaves()],
            [
                (date(2022, 6, 6), date(2022, 6, 9), self.calendar_35h, 'validate'),
                (date(2022, 6, 10), date(2022, 6, 17), self.calendar_40h, 'confirm'),
            ],
        )

    def test_create_leave_over_versions_without_contract_as_employee(self):
        # Without contract the versions are the ones of their effective dates. An ordinary employee does not
        # read them: the preview and the creation work for them
        four_days_calendar = self._create_four_days_calendar()
        employee = self._create_employee_without_contract(four_days_calendar)
        employee_user = new_test_user(
            self.env, login='leave_employee_no_contract', groups='base.group_user,hr_holidays.group_hr_holidays_employee')
        employee.user_id = employee_user
        vals = {
            'employee_id': employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        }

        # 7 days of 7h (35h calendar), 6 days of 8h (40h calendar), 8 days of 8h (4 days calendar)
        unsaved_leave = self.env['hr.leave'].with_user(employee_user).new(vals)
        self.assertEqual((unsaved_leave.number_of_days, unsaved_leave.number_of_hours), (21, 7 * 7 + 6 * 8 + 8 * 8))

        self.env['hr.leave'].with_user(employee_user).create(vals)

        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.resource_calendar_id, leave.number_of_days) for leave in self._get_employee_leaves(employee)],
            [
                (date(2022, 6, 1), date(2022, 6, 9), self.calendar_35h, 7),
                (date(2022, 6, 10), date(2022, 6, 19), self.calendar_40h, 6),
                (date(2022, 6, 20), date(2022, 6, 30), four_days_calendar, 8),
            ],
        )

    def test_check_contracts_without_contract(self):
        # The safety net covers the time off reaching it without being cut
        employee = self._create_employee_without_contract()
        leave = self.env['hr.leave'].with_context(skip_leave_version_check=True).create({
            'employee_id': employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        })

        # the context of the creation is the one of the record
        with self.assertRaises(ValidationError):
            leave.with_context(skip_leave_version_check=False)._check_contracts()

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

    # during the day: the time off in progress is the part starting on that day (2024-01-05)
    @freeze_time('2024-01-05 12:00:00')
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

        self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': '2024-01-01',
            'request_date_to': '2024-01-31',
        })

        self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': '2024-02-01',
            'request_date_to': '2024-02-29',
        })

        # the requests are cut on the versions: all the parts are approved
        self.env['hr.leave'].search([('employee_id', '=', employee.id)]).action_approve()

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
        self.create_leave(date(2026, 9, 30), date(2026, 10, 2), employee_id=employee.id)
        # one time off per version
        leaves = self.env['hr.leave'].search([('employee_id', '=', employee.id)])
        self.assertEqual(len(leaves), 2)
        leaves.action_approve()
        leaves._force_cancel("Not needed anymore")
        self.assertEqual(leaves.mapped('state'), ['cancel', 'cancel'])

        october_version.resource_calendar_id = self.calendar_35h

        self.assertEqual(leaves.mapped('state'), ['cancel', 'cancel'])
        self.assertEqual(leaves.resource_calendar_id, self.calendar_40h)
        self.assertEqual(self.env['hr.leave'].search([('employee_id', '=', employee.id)]), leaves)

    def _create_leave_managers(self):
        manager_user_1 = new_test_user(self.env, login='version_manager_1', groups='base.group_user')
        manager_user_2 = new_test_user(self.env, login='version_manager_2', groups='base.group_user')
        manager_1, manager_2 = self.env['hr.employee'].create([
            {'name': 'Manager 1', 'user_id': manager_user_1.id},
            {'name': 'Manager 2', 'user_id': manager_user_2.id},
        ])
        return manager_1, manager_2

    def test_leave_manager_is_versioned(self):
        manager_1, manager_2 = self._create_leave_managers()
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
        """A manager set on a future version grants the approver group only once that version is current."""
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

        with freeze_time('2030-01-01'):
            self.env['hr.employee']._cron_update_current_version_id()
        self.assertEqual(employee.leave_manager_id, manager_2.user_id)
        self.assertTrue(manager_2.user_id.has_group(approver_group))

    def test_create_leave_partly_outside_versions(self):
        # The days before the first version are a part of their own, that counts for nothing. An
        # ordinary employee cannot read the dates of the versions, the time off is cut all the same
        user = new_test_user(self.env, login='employee_outside_versions', groups='hr_holidays.group_hr_holidays_employee')
        employee = self._create_employee_without_contract()
        employee.user_id = user
        leave = self.env['hr.leave'].with_user(user).create({
            'employee_id': employee.id,
            'work_entry_type_id': self._create_leave_type('OUTSIDE', time_off_selectable=True, leave_validation_type='both').id,
            'request_date_from': date(2021, 12, 25),
            'request_date_to': date(2022, 6, 12),
        })
        leaves = self._get_employee_leaves(employee)
        # a type validated twice: the employee cannot give the second approval, the part outside
        # the versions has nothing to approve all the same, the other ones still wait for it
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.number_of_days > 0, leave.state) for leave in leaves],
            [
                (date(2021, 12, 25), date(2021, 12, 31), False, 'validate'),
                (date(2022, 1, 1), date(2022, 6, 9), True, 'confirm'),
                (date(2022, 6, 10), date(2022, 6, 12), True, 'confirm'),
            ],
        )
        self.assertEqual(leave, leaves[1], "create returns the first part in a version")

    @freeze_time('2021-11-01')
    def test_leaves_follow_the_versions(self):
        # The time off not yet taken is cut and counted again when a version starts, ends or is archived
        employee = self._create_employee_without_contract()
        leave_type = self.work_entry_type
        imported = self.env['hr.leave'].with_context(import_file=True).create({
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date(2021, 12, 10),
            'request_date_to': date(2021, 12, 20),
        })
        self.assertEqual(imported.number_of_days, 0)
        # a version starting inside it: the days from then count
        employee.create_version({'date_version': date(2021, 12, 15)})
        leaves = self._get_employee_leaves(employee)
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, bool(leave.number_of_days)) for leave in leaves],
            [(date(2021, 12, 10), date(2021, 12, 14), False), (date(2021, 12, 15), date(2021, 12, 20), True)],
        )
        self.assertEqual(leaves[0], imported, "the time off keeps its first part")

        # archiving the version of the first part: the days count for nothing again
        other_employee = self._create_employee_without_contract()
        first_version = other_employee.version_ids.filtered(lambda v: v.date_version == date(2022, 1, 1))
        leave = self.create_leave(date(2022, 1, 10), date(2022, 1, 14), employee_id=other_employee.id)
        self.assertTrue(leave.number_of_days)
        first_version.action_archive()
        self.assertFalse(leave.number_of_days)
        first_version.action_unarchive()
        self.assertTrue(leave.number_of_days)
        first_version.unlink()
        self.assertFalse(leave.number_of_days)

        # a contract ending inside a time off: the days after it count for nothing
        self.contract_cdi.contract_date_end = date(2021, 12, 31)
        jules_leave = self.create_leave(date(2021, 12, 20), date(2021, 12, 24), employee_id=self.jules_emp.id)
        # whoever changes the contract (here an HR officer who cannot see the time off of the employees)
        hr_officer = new_test_user(self.env, login='hr_officer_without_time_off', groups='hr.group_hr_user')
        self.contract_cdi.with_user(hr_officer).contract_date_end = date(2021, 12, 22)
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, bool(leave.number_of_days)) for leave in self._get_employee_leaves()],
            [(date(2021, 12, 20), date(2021, 12, 22), True), (date(2021, 12, 23), date(2021, 12, 24), False)],
        )
        self.assertEqual(self._get_employee_leaves()[0], jules_leave)

    def test_generate_time_off_partly_outside_versions(self):
        # An employee starting during the period gets the part in the versions (the part before counts for
        # nothing), one that is not working then is left out, with no error
        employee = self._create_employee_without_contract()
        new_employee = self.env['hr.employee'].create({'name': 'New employee'})  # first version: today
        self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2021, 12, 27),
            'date_to': date(2022, 1, 5),
            'employee_ids': (employee + new_employee).ids,
        }).action_generate_time_off()
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, bool(leave.number_of_days)) for leave in self._get_employee_leaves(employee)],
            [(date(2021, 12, 27), date(2021, 12, 31), False), (date(2022, 1, 1), date(2022, 1, 5), True)],
        )
        self.assertFalse(self._get_employee_leaves(new_employee))

    def test_time_off_outside_versions_consumes_no_allocation(self):
        # The allocation starts before the first version: the part outside the versions needs none
        # and, as it overlaps the start of the allocation, it consumes nothing of it. It has no day in
        # the time off per employee report either
        employee = self._create_employee_without_contract()
        leave_type = self._create_leave_type('ALLOC', requires_allocation=True, allocation_validation_type='no_validation')
        allocation = self.env['hr.leave.allocation'].create({
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'date_from': date(2021, 12, 28),
            'number_of_days': 10,
            'state': 'confirm',
        })
        allocation.action_approve()
        leave = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date(2021, 12, 25),
            'request_date_to': date(2022, 1, 5),
        })
        outside, inside = self._get_employee_leaves(employee)
        self.assertEqual(leave, inside)
        self.assertEqual(allocation._get_overlapping_work_duration(outside), {'day': 0, 'hour': 0})
        self.env.flush_all()
        report = self.env['hr.leave.employee.report']
        self.assertFalse(report.search([('leave_id', '=', outside.id)]))
        self.assertEqual(sum(report.search([('leave_id', '=', inside.id)]).mapped('number_of_days')), inside.number_of_days)

    def test_time_off_outside_versions_is_no_absence(self):
        # The employee is not working then: no absence status
        employee = self._create_employee_without_contract()
        with freeze_time('2021-12-29 10:00'):
            self.env['hr.leave'].with_context(import_file=True).create({
                'employee_id': employee.id,
                'work_entry_type_id': self.work_entry_type.id,
                'request_date_from': date(2021, 12, 27),
                'request_date_to': date(2021, 12, 31),
            })
            self.assertEqual(self._get_employee_leaves(employee).state, 'validate')
            employee.invalidate_recordset()
            self.assertFalse(employee.is_absent)
            self.assertFalse(employee.current_leave_state)

    def test_split_of_a_time_off_outside_versions(self):
        # The localizations cut a long absence in several types: the pieces of an existing time off
        # are not refused for being outside the versions of the employee
        employee = self._create_employee_without_contract()
        first_type = self._create_leave_type('SPLIT1')
        second_type = self._create_leave_type('SPLIT2')
        leave = self.env['hr.leave'].with_context(import_file=True).create({
            'employee_id': employee.id,
            'work_entry_type_id': first_type.id,
            'request_date_from': date(2021, 12, 20),
            'request_date_to': date(2021, 12, 24),
        })
        # validated later on (the split is made while it is validated), without the context of the import
        leave.with_context(leave_skip_state_check=True).write({'state': 'confirm'})
        leave = self.env['hr.leave'].browse(leave.id)
        # the ones splitting on number_of_days have nothing to split: they validate what the split
        # returns, so the time off itself must be returned
        self.assertEqual(leave._create_leaves_from_split([], use_worked_days=True), leave)
        self.assertEqual(self._get_employee_leaves(employee), leave)
        leave._create_leaves_from_split([(first_type, 2), (second_type, 3)])
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.work_entry_type_id) for leave in self._get_employee_leaves(employee)],
            [(date(2021, 12, 20), date(2021, 12, 21), first_type), (date(2021, 12, 22), date(2021, 12, 24), second_type)],
        )

    def _create_employee_with_ending_contract(self, login, allocated_days=0, **leave_type_vals):
        """Return a user, their employee whose contract ends on 2022-01-31, and a type for their time off.

        The type requires an allocation when ``allocated_days`` are given.
        """
        user = new_test_user(self.env, login=login, groups='hr_holidays.group_hr_holidays_employee')
        employee = self.env['hr.employee'].create({
            'name': login,
            'user_id': user.id,
            'date_version': date(2021, 1, 1),
            'contract_date_start': date(2021, 1, 1),
            'contract_date_end': date(2022, 1, 31),
            'resource_calendar_id': self.calendar_40h.id,
        })
        leave_type = self._create_leave_type(login, **{
            'requires_allocation': bool(allocated_days),
            'time_off_selectable': True,
            'leave_validation_type': 'hr',
            'allocation_validation_type': 'no_validation',
            **leave_type_vals,
        })
        if allocated_days:
            self.env['hr.leave.allocation'].create({
                'employee_id': employee.id,
                'work_entry_type_id': leave_type.id,
                'date_from': date(2021, 1, 1),
                'number_of_days': allocated_days,
            })
        return user, employee, leave_type

    def _create_officer(self):
        """Return a time off officer, with an employee: the approver of the time off they approve."""
        officer = new_test_user(self.env, login='time_off_officer', groups='hr_holidays.group_hr_holidays_user')
        self.env['hr.employee'].create({'name': 'Officer', 'user_id': officer.id, 'date_version': date(2021, 1, 1)})
        return officer

    def _request(self, user, employee, leave_type, date_from, date_to):
        return self.env['hr.leave'].with_user(user).create({
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
        }).with_env(self.env)

    def _renew_contract(self, employee, date_end, new_contract_calendar=None):
        """Extend the last contract of the employee, or sign a new one when a schedule is given.

        By an HR manager, who has no right on the time off.
        """
        hr_manager = self.env['res.users'].search([('login', '=', 'hr_manager_renewal')]) \
            or new_test_user(self.env, login='hr_manager_renewal', groups='hr.group_hr_manager')
        if new_contract_calendar:
            employee.with_user(hr_manager).create_version({
                'date_version': date(2022, 2, 1), 'contract_date_start': date(2022, 2, 1), 'contract_date_end': date_end,
                'resource_calendar_id': new_contract_calendar.id,
            })
        else:
            employee.version_ids.sorted('date_start')[-1].with_user(hr_manager).contract_date_end = date_end

    def _get_leaves_summary(self, employee):
        return [
            (leave.request_date_from, leave.request_date_to, leave.number_of_days, leave.state)
            for leave in self._get_employee_leaves(employee)
        ]

    @freeze_time('2021-12-01')
    def test_requested_time_off_covered_by_a_renewed_contract_is_to_approve(self):
        # The days after the contract are validated as they count for nothing: once the contract is
        # renewed they count, nobody approved them
        for index, calendar in enumerate((None, self.calendar_35h)):
            with self.subTest(new_contract=bool(calendar)):
                user, employee, leave_type = self._create_employee_with_ending_contract(f'requested_{index}', allocated_days=7)
                self._request(user, employee, leave_type, date(2022, 1, 24), date(2022, 2, 11))
                first_part = (date(2022, 1, 24), date(2022, 1, 31), 6, 'confirm')
                self.assertEqual(self._get_leaves_summary(employee), [first_part, (date(2022, 2, 1), date(2022, 2, 11), 0, 'validate')])

                # renewed until Friday 4 February: only the days covered are to approve. The allocation
                # does not cover them all: this does not block the renewal
                self._renew_contract(employee, date(2022, 2, 4), calendar)
                self.assertEqual(self._get_leaves_summary(employee), [
                    first_part,
                    (date(2022, 2, 1), date(2022, 2, 4), 4, 'confirm'),
                    (date(2022, 2, 5), date(2022, 2, 11), 0, 'validate'),
                ])
                renewed, outside = self._get_employee_leaves(employee)[1:]
                self.assertFalse(self.env['resource.calendar.leaves'].search([('holiday_id', '=', renewed.id)]))
                # the part created by the first renewal is to approve too once it is covered
                self._renew_contract(employee, date(2022, 12, 31))
                self.assertEqual((outside.number_of_days, outside.state), (5, 'confirm'))

    @freeze_time('2021-12-01')
    def test_approved_time_off_covered_by_a_renewed_contract_needs_the_allocation(self):
        # The days after the contract are approved without checking the allocation, as they count for
        # nothing: once the contract covers them, they stay approved only if the allocation does too
        officer = self._create_officer()
        cases = [
            # new contract, validation, allocated days, state once covered
            (False, 'hr', 7, 'confirm'),
            (False, 'both', 15, 'validate'),
            (False, 'no_validation', 15, 'validate'),
            (True, 'hr', 15, 'validate'),
            (True, 'both', 7, 'confirm'),
            (True, 'no_validation', 7, 'confirm'),
        ]
        for index, (new_contract, validation_type, allocated_days, expected_state) in enumerate(cases):
            with self.subTest(new_contract=new_contract, validation_type=validation_type, allocated_days=allocated_days):
                user, employee, leave_type = self._create_employee_with_ending_contract(
                    f'approved_{index}', allocated_days, leave_validation_type=validation_type)
                self._request(user if validation_type == 'no_validation' else officer, employee, leave_type, date(2022, 1, 24), date(2022, 2, 11))
                approved_part = (date(2022, 1, 24), date(2022, 1, 31), 6, 'validate')
                self.assertEqual(self._get_leaves_summary(employee), [approved_part, (date(2022, 2, 1), date(2022, 2, 11), 0, 'validate')])
                self._renew_contract(employee, date(2022, 12, 31), self.calendar_35h if new_contract else None)
                self.assertEqual(self._get_leaves_summary(employee), [approved_part, (date(2022, 2, 1), date(2022, 2, 11), 9, expected_state)])
                # only the time off that stays approved is an absence of the employee
                last_leave = self._get_employee_leaves(employee)[-1]
                resource_leaves = self.env['resource.calendar.leaves'].search([('holiday_id', '=', last_leave.id)])
                self.assertEqual(len(resource_leaves), expected_state == 'validate')

    @freeze_time('2021-12-01')
    def test_time_off_covered_by_a_contract_takes_its_schedule(self):
        # The contract is extended and changes of schedule in one edit, or a new one is signed
        officer = self._create_officer()
        for new_contract in (False, True):
            with self.subTest(new_contract=new_contract):
                _user, employee, leave_type = self._create_employee_with_ending_contract(f'schedule_{new_contract}')
                self._request(officer, employee, leave_type, date(2022, 1, 24), date(2022, 2, 11))
                if new_contract:
                    self._renew_contract(employee, date(2022, 12, 31), self.calendar_35h)
                else:
                    employee.version_id.write({'contract_date_end': date(2022, 12, 31), 'resource_calendar_id': self.calendar_35h.id})
                covered_part = self._get_employee_leaves(employee)[-1]
                self.assertEqual(
                    (covered_part.request_date_from, covered_part.resource_calendar_id, covered_part.number_of_days, covered_part.number_of_hours),
                    (date(2022, 2, 1), self.calendar_35h, 9, 63))

    @freeze_time('2021-12-01')
    def test_pending_time_off_does_not_block_the_contract(self):
        # The days after a shortened contract count for nothing, their allocation is used by another
        # time off: this is an issue for the approval, the contract can be renewed all the same
        officer = self._create_officer()
        for index, calendar in enumerate((None, self.calendar_40h, self.calendar_35h)):
            with self.subTest(new_contract=calendar and calendar.name):
                user, employee, leave_type = self._create_employee_with_ending_contract(f'pending_{index}', allocated_days=15)
                employee.version_id.contract_date_end = date(2022, 12, 31)
                self._request(user, employee, leave_type, date(2022, 1, 24), date(2022, 2, 11))
                employee.version_id.contract_date_end = date(2022, 1, 31)
                self._request(user, employee, leave_type, date(2022, 1, 10), date(2022, 1, 18))
                first_parts = [
                    (date(2022, 1, 10), date(2022, 1, 18), 7, 'confirm'),
                    (date(2022, 1, 24), date(2022, 1, 31), 6, 'confirm'),
                ]
                self.assertEqual(self._get_leaves_summary(employee), [*first_parts, (date(2022, 2, 1), date(2022, 2, 11), 0, 'confirm')])
                # the end of the contract cuts the time off, then covers it all
                self._renew_contract(employee, date(2022, 2, 4), calendar)
                covered_part = (date(2022, 2, 1), date(2022, 2, 4), 4, 'confirm')
                self.assertEqual(self._get_leaves_summary(employee), [
                    *first_parts, covered_part, (date(2022, 2, 5), date(2022, 2, 11), 0, 'confirm')])
                self._renew_contract(employee, date(2022, 12, 31))
                self.assertEqual(self._get_leaves_summary(employee), [
                    *first_parts, covered_part, (date(2022, 2, 5), date(2022, 2, 11), 5, 'confirm')])
                # the allocation is still checked by the approval
                with self.assertRaisesRegex(ValidationError, r'does not have a valid allocation'):
                    self._get_employee_leaves(employee)[2].with_user(officer).action_approve()

    @freeze_time('2021-12-01')
    def test_approved_time_off_cut_by_a_contract_stays_approved(self):
        # The parts of an approved time off are approved too: a contract shortened, then restored, does not
        # ask the approval again, whether the time off was approved, created by an officer or generated
        user, employee, leave_type = self._create_employee_with_ending_contract('cut_approved')
        officer = self._create_officer()
        self._request(user, employee, leave_type, date(2022, 1, 10), date(2022, 1, 14)).with_user(officer).action_approve()
        twice_validated_type = self._create_leave_type('TWICE', leave_validation_type='both')
        self._request(officer, employee, twice_validated_type, date(2022, 1, 17), date(2022, 1, 21))
        self.env['hr.leave.generate.multi.wizard'].with_user(officer).create({
            'name': 'Closing',
            'work_entry_type_id': twice_validated_type.id,
            'employee_ids': employee.ids,
            'date_from': date(2022, 1, 24),
            'date_to': date(2022, 1, 28),
        }).action_generate_time_off()
        self.assertEqual(self._get_employee_leaves(employee).mapped('state'), ['validate'] * 3)
        for date_end, days in ((date(2022, 1, 26), 13), (date(2022, 1, 19), 8), (date(2022, 1, 12), 3), (date(2022, 1, 31), 15)):
            employee.version_id.contract_date_end = date_end
            leaves = self._get_employee_leaves(employee)
            self.assertEqual(set(leaves.mapped('state')), {'validate'})
            self.assertEqual(sum(leaves.mapped('number_of_days')), days)

    def test_import_outside_versions_as_officer_only(self):
        user, employee, leave_type = self._create_employee_with_ending_contract('importer')
        officer = self._create_officer()
        vals = {
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date(2022, 2, 7),
            'request_date_to': date(2022, 2, 11),
        }
        with self.assertRaisesRegex(ValidationError, r'has no employee record covering'):
            self.env['hr.leave'].with_user(user).with_context(import_file=True).create(vals)
        leave = self.env['hr.leave'].with_user(officer).with_context(import_file=True).create(vals)
        self.assertEqual((leave.number_of_days, leave.state), (0, 'validate'))

    def test_half_day_over_versions(self):
        # A half day is a time off of its own: the request over versions is cut in whole days,
        # and a single half day is left as it is
        self._create_three_versions(self._create_four_days_calendar())
        half_day_type = self._create_leave_type('HALFDAY', 'half_day')

        self.env['hr.leave'].create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': half_day_type.id,
            'request_date_from': date(2022, 6, 1),
            'request_date_to': date(2022, 6, 30),
        })
        self.assertEqual(
            [(leave.request_date_from, leave.request_date_to, leave.request_duration) for leave in self._get_employee_leaves()],
            [
                (date(2022, 6, 1), date(2022, 6, 9), 'full'),
                (date(2022, 6, 10), date(2022, 6, 19), 'full'),
                (date(2022, 6, 20), date(2022, 6, 30), 'full'),
            ],
        )

        morning = self.env['hr.leave'].create({
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': half_day_type.id,
            'request_date_from': date(2022, 7, 6),
            'request_date_to': date(2022, 7, 6),
            'request_duration': 'am',
        })
        morning._split_leaves(date(2022, 7, 6))
        self.assertEqual((morning.request_date_from, morning.request_date_to, morning.request_duration),
                         (date(2022, 7, 6), date(2022, 7, 6), 'am'))
