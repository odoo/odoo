# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('post_install', '-at_install', 'paid_time_off_pool')
class TestPaidTimeOffPool(TestHrHolidaysCommon):
    """ Employees request a pool, replaced by its members on approval. They work 8 hours a day, Monday to Friday.
    January 7th, 2030 is a Monday. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pool_type, cls.legal_type, cls.extra_type, cls.rest_type, cls.youth_type = cls.env['hr.work.entry.type'].create([{
            'name': code,
            'code': code,
            'country_id': cls.company.country_id.id,
            'count_as': 'absence',
            'requires_allocation': code != 'POOL',
            'request_unit': request_unit,
            'unit_of_measure': unit_of_measure,
            'pool_sequence': pool_sequence,
            'sequence': sequence,
        } for code, request_unit, unit_of_measure, pool_sequence, sequence in (
            ('POOL', 'half_day', 'day', 0, -1),
            ('LEGAL', 'half_day', 'day', 10, -2),
            ('EXTRA', 'half_day', 'day', 20, 25),
            ('REST', 'day', 'hour', 20, 25),
            ('YOUTH', 'half_day', 'day', 30, 25),
        )])
        cls.members = cls.legal_type | cls.extra_type | cls.rest_type | cls.youth_type
        cls.members.pool_id = cls.pool_type

    def _allocate(self, work_entry_type, amount, date_from=date(2030, 1, 1), date_to=date(2030, 12, 31), employee=None):
        """ ``amount`` is in the unit of measure of the type. """
        allocation = self.env['hr.leave.allocation'].create({
            'name': work_entry_type.name,
            'employee_id': (employee or self.employee_emp).id,
            'work_entry_type_id': work_entry_type.id,
            'date_from': date_from,
            'date_to': date_to,
            'number_of_hours' if work_entry_type.unit_of_measure == 'hour' else 'number_of_days': amount,
        })
        allocation.action_approve()
        return allocation

    def _request(self, date_from, date_to, user=None, **values):
        self.env.invalidate_all()
        return self.env['hr.leave'].with_user(user or self.user_employee).with_company(self.company).create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.pool_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
            **values,
        })

    def _approve(self, leaves, user=None):
        self.env.invalidate_all()
        leaves.with_user(user or self.user_hruser).with_context(allowed_company_ids=self.company.ids).action_approve()

    def _assert_leaves(self, expected_leaves):
        """ ``expected_leaves``: ``(type, first day, last day, duration, hours)`` of the time off of the employee """
        self.env.invalidate_all()
        leaves = self.env['hr.leave'].search(
            [('employee_id', '=', self.employee_emp_id), ('state', '!=', 'refuse')], order='date_from')
        self.assertEqual(
            [(leave.work_entry_type_id.code, leave.request_date_from.day, leave.request_date_to.day, leave.request_duration,
              leave.number_of_hours) for leave in leaves],
            expected_leaves)
        return leaves

    def _get_balance(self, work_entry_type, **context):
        """ ``(left once every request is deducted, left once the approved ones are)`` """
        self.env.invalidate_all()
        employee = self.employee_emp.with_context(**context)
        data = work_entry_type.with_context(**context).get_allocation_data(employee, date(2030, 1, 7))[employee][0][1]
        return data['virtual_remaining_leaves'], data['remaining_leaves']

    def test_types_to_request(self):
        """ Employees and approvers get the pool instead of its members, in the form and for a team. The officers get
        everything, and everybody does when the pool is archived. """
        self._allocate(self.legal_type, 5, date_from=date(date.today().year, 1, 1), date_to=False)
        all_types = self.pool_type | self.members

        def check_types(user, expected_types, default_type):
            self.env.invalidate_all()
            Leave = self.env['hr.leave'].with_user(user)
            leave = Leave.new({'employee_id': self.employee_emp_id, 'company_id': self.company.id})
            self.assertEqual(leave.allowed_work_entry_type_ids._origin & all_types, expected_types)
            defaults = Leave.with_context(default_employee_id=self.employee_emp_id).default_get(['employee_id', 'work_entry_type_id'])
            self.assertEqual(defaults['work_entry_type_id'], default_type.id)

        check_types(self.user_employee, self.pool_type, self.pool_type)
        check_types(self.user_hruser, all_types, self.legal_type)
        wizard = self.env['hr.leave.generate.multi.wizard'].with_user(self.user_responsible).new({'company_id': self.company.id})
        self.assertEqual(wizard.allowed_work_entry_type_ids._origin & all_types, self.pool_type)
        self.pool_type.active = False
        check_types(self.user_employee, self.members, self.legal_type)

    def test_configuration(self):
        """ A pool is counted in working days without allocation, its members need one and are not requested by the hour. """
        for work_entry_type, values in (
            (self.pool_type, {'requires_allocation': True}),
            (self.pool_type, {'unit_of_measure': 'hour'}),
            (self.pool_type, {'request_unit': 'hour'}),
            (self.pool_type, {'pool_id': self.pool_type.id}),
            (self.legal_type, {'requires_allocation': False}),
            (self.legal_type, {'request_unit': 'hour'}),
            (self.legal_type, {'count_days_as': 'calendar'}),
            (self.legal_type, {'country_id': self.env.ref('base.be').id}),
        ):
            with self.subTest(work_entry_type=work_entry_type.code, values=values), self.assertRaises(ValidationError):
                work_entry_type.write(values)

    def test_request_and_approval(self):
        """ A request reserves the members in their order and their own unit, then is replaced by requests of these types. """
        self._allocate(self.youth_type, 5)
        self._allocate(self.rest_type, 8)
        self._allocate(self.legal_type, 1.75)  # 0.25 day can't be taken
        pool_type = self.pool_type.with_user(self.user_employee).with_company(self.company).with_context(
            employee_id=self.employee_emp_id, leave_date_from=date(2030, 1, 7))
        self.assertEqual(pool_type.remaining_leaves_label, "7.5 days left")

        # Thursday to Tuesday
        leave = self._request(date(2030, 1, 10), date(2030, 1, 15))
        self.assertEqual(leave.pool_split_preview, (
            "If approved now, this time off uses:\n- LEGAL: 1.5 day(s)\n- REST: 1 day(s)\n- YOUTH: 1.5 day(s)"))
        self.assertEqual(self._get_balance(self.legal_type), (0.25, 1.75))
        self.assertEqual(self._get_balance(self.rest_type), (0, 8))
        self.assertEqual(self._get_balance(self.youth_type), (3.5, 5))

        self._approve(leave)
        # The rest is taken by full days: the half day of legal leave waits for a type that can share a day
        leaves = self._assert_leaves([
            ('LEGAL', 10, 10, 'full', 8), ('REST', 11, 11, 'full', 8),
            ('LEGAL', 14, 14, 'am', 4), ('YOUTH', 14, 14, 'pm', 4), ('YOUTH', 15, 15, 'full', 8)])
        self.assertEqual(leaves[0], leave)
        self.assertEqual(set(leaves.mapped('state')), {'validate'})
        self.assertEqual([leave.requested_work_entry_type_id for leave in leaves], [self.pool_type] * 5)
        self.assertEqual(self.env['resource.calendar.leaves'].search([('holiday_id', 'in', leaves.ids)]).holiday_id, leaves)
        # The parts are independent
        leaves[-1].with_user(self.user_hruser).action_refuse()
        self.assertEqual(self._get_balance(self.youth_type), (4.5, 4.5))
        self.assertEqual(self._get_balance(self.legal_type), (0.25, 0.25))

    def test_several_requests(self):
        """ A request can't use what the others reserve, then the first one approved takes the first types. """
        self._allocate(self.legal_type, 1)
        self._allocate(self.extra_type, 1)
        self._allocate(self.rest_type, 4)  # less than a full day
        youth_allocation = self._allocate(self.youth_type, 3)
        first_leave = self._request(date(2030, 1, 7), date(2030, 1, 8))
        second_leave = self._request(date(2030, 1, 14), date(2030, 1, 16))
        with self.assertRaises(ValidationError) as error:
            self._request(date(2030, 1, 21), date(2030, 1, 21))
        self.assertEqual(str(error.exception), (
            "David Employee does not have enough time off left: 1 of the 1 day(s) requested are not covered.\n"
            "Time off left:\n- REST: 4 hour(s), full days only"))

        self._approve(second_leave)
        # The approved legal leave is not reported as exceeded because of the days the first request reserved
        self.assertFalse(second_leave.allocation_display_warning)
        youth_allocation.sudo().number_of_days = 2
        with self.assertRaisesRegex(ValidationError, "1 of the 2 day"):
            self._approve(first_leave)
        self.assertEqual((first_leave.state, first_leave.work_entry_type_id), ('confirm', self.pool_type))
        youth_allocation.sudo().number_of_days = 3
        self._approve(first_leave)
        leaves = self._assert_leaves([
            ('YOUTH', 7, 8, 'full', 16), ('LEGAL', 14, 14, 'full', 8), ('EXTRA', 15, 15, 'full', 8), ('YOUTH', 16, 16, 'full', 8)])

        # Approved at once, the oldest is the first one
        leaves.with_user(self.user_hruser).action_refuse()
        self._approve(self._request(date(2030, 1, 7), date(2030, 1, 8)) | self._request(date(2030, 1, 14), date(2030, 1, 16)))
        self._assert_leaves([('LEGAL', 7, 7, 'full', 8), ('EXTRA', 8, 8, 'full', 8), ('YOUTH', 14, 16, 'full', 24)])

    def test_allocations_and_schedule(self):
        """ Each day uses an allocation valid on it, the first one to end, for the hours planned that day. """
        self._allocate(self.rest_type, 12)
        self._allocate(self.extra_type, 1, date_to=date(2030, 12, 30))
        self._allocate(self.legal_type, 5, date(2031, 1, 1), date(2031, 12, 31))
        self._approve(self._request(date(2030, 12, 30), date(2031, 1, 3)))
        leaves = self._assert_leaves([('EXTRA', 30, 30, 'full', 8), ('REST', 31, 31, 'full', 8), ('LEGAL', 1, 3, 'full', 24)])
        leaves.with_user(self.user_hruser).action_refuse()
        # A half day can't be taken on the rest
        self._allocate(self.youth_type, 5)
        self._approve(self._request(date(2030, 12, 31), date(2030, 12, 31), request_duration='pm'))
        self._assert_leaves([('YOUTH', 31, 31, 'pm', 4)]).with_user(self.user_hruser).action_refuse()

        # 4 hours on Friday, public holiday on Tuesday
        self.employee_emp.resource_calendar_id = self.env['resource.calendar'].create({
            'name': '36h/week',
            'company_id': self.company.id,
            'attendance_ids': [(0, 0, {'dayofweek': str(day), 'hour_from': hour, 'hour_to': hour + 4})
                               for day in range(5) for hour in (8, 13) if (day, hour) != (4, 13)],
        })
        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'company_id': self.company.id,
            'date_from': '2030-01-07 23:00:00',
            'date_to': '2030-01-08 22:59:59',
            'count_as': 'absence',
        })
        self.extra_type.pool_id = False
        leave = self._request(date(2030, 1, 7), date(2030, 1, 11))
        # The public holidays of the employee count whatever the active company
        self.assertEqual(self._get_balance(self.youth_type, allowed_company_ids=self.external_company.ids), (3, 5))
        self._approve(leave)
        self._assert_leaves([('REST', 7, 7, 'full', 8), ('YOUTH', 9, 10, 'full', 16), ('REST', 11, 11, 'full', 4)])

    def test_approvers(self):
        """ Who may approve the request approves all its parts. It stays whole until its last approval. """
        self.pool_type.leave_validation_type = 'both'
        (self.legal_type | self.youth_type).leave_validation_type = 'both'
        self._allocate(self.legal_type, 1)
        self._allocate(self.youth_type, 5)
        leave = self._request(date(2030, 1, 7), date(2030, 1, 8))
        with self.assertRaises(UserError):
            self._approve(leave, self.user_employee)
        self._approve(leave, self.user_responsible)
        self.assertEqual((leave.state, leave.work_entry_type_id), ('validate1', self.pool_type))
        self._approve(leave)
        leaves = self._assert_leaves([('LEGAL', 7, 7, 'full', 8), ('YOUTH', 8, 8, 'full', 8)])
        self.assertEqual([leave.first_approver_id for leave in leaves], [self.employee_responsible] * 2)
        self.assertEqual([leave.second_approver_id for leave in leaves], [self.employee_hruser] * 2)

        # The approver could not validate the youth days alone
        self.pool_type.leave_validation_type = 'manager'
        leave = self._request(date(2030, 1, 14), date(2030, 1, 14))
        self._approve(leave, self.user_responsible)
        self.assertEqual((leave.state, leave.work_entry_type_id), ('validate', self.youth_type))

    def test_created_by_an_officer(self):
        """ A request approved on creation is split too, with the time rules run on each part. It is never approved whole. """
        self._allocate(self.legal_type, 1)
        self._allocate(self.youth_type, 5)
        time_rule_leave_ids = set()
        with patch.object(
            self.env.registry['hr.leave'], '_trigger_time_rules', lambda leaves: time_rule_leave_ids.update(leaves.ids),
        ):
            self._request(date(2030, 1, 7), date(2030, 1, 8), user=self.user_hruser)
        leaves = self._assert_leaves([('LEGAL', 7, 7, 'full', 8), ('YOUTH', 8, 8, 'full', 8)])
        self.assertEqual(set(leaves.mapped('state')), {'validate'})
        self.assertEqual(time_rule_leave_ids, set(leaves.ids))
        with self.assertRaisesRegex(ValidationError, "cannot be created as approved"):
            self.env['hr.leave'].with_context(leave_fast_create=True, leave_skip_state_check=True).create({
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.pool_type.id,
                'request_date_from': date(2030, 1, 14),
                'request_date_to': date(2030, 1, 14),
                'state': 'validate',
            })

    def test_team_request(self):
        """ The time off generated for a team is split when an officer does it, and waits for its approval otherwise. The
        employees without enough days are left out. """
        other_employee, uncovered_employee = self.env['hr.employee'].create([{
            'name': name,
            'company_id': self.company.id,
            'leave_manager_id': self.user_responsible_id,
        } for name in ('Other Employee', 'Uncovered Employee')])
        for employee, work_entry_type, days in (
            (self.employee_emp, self.legal_type, 1),
            (self.employee_emp, self.youth_type, 5),
            (other_employee, self.legal_type, 2),
            (uncovered_employee, self.legal_type, 1),
        ):
            self._allocate(work_entry_type, days, employee=employee)
        employees = self.employee_emp | other_employee | uncovered_employee

        def check_generated_leaves(user, expected_leaves):
            self.env.invalidate_all()
            action = self.env['hr.leave.generate.multi.wizard'].with_user(user).with_company(self.company).create({
                'name': 'Closing',
                'work_entry_type_id': self.pool_type.id,
                'employee_ids': employees.ids,
                'company_id': self.company.id,
                'date_from': date(2030, 1, 7),
                'date_to': date(2030, 1, 8),
            }).action_generate_time_off()
            leaves = self.env['hr.leave'].search([('employee_id', 'in', employees.ids), ('state', '!=', 'refuse')])
            self.assertEqual(
                [(leave.employee_id, leave.work_entry_type_id, leave.number_of_days, leave.state)
                 for leave in leaves.sorted(lambda leave: (leave.employee_id.id, leave.date_from))],
                expected_leaves)
            self.assertEqual(self.env['hr.leave'].search(action['params']['next']['domain']), leaves)
            return leaves

        check_generated_leaves(self.user_responsible, [
            (self.employee_emp, self.pool_type, 2, 'confirm'),
            (other_employee, self.pool_type, 2, 'confirm'),
        ]).with_user(self.user_hruser).action_refuse()
        check_generated_leaves(self.user_hruser, [
            (self.employee_emp, self.legal_type, 1, 'validate'),
            (self.employee_emp, self.youth_type, 1, 'validate'),
            (other_employee, self.legal_type, 2, 'validate'),
        ])
