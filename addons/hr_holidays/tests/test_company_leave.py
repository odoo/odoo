# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, warmup


@tagged('company_leave')
class TestCompanyLeave(TransactionCase):
    """ Test leaves for a whole company, conflict resolutions """

    @classmethod
    def setUpClass(cls):
        super(TestCompanyLeave, cls).setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')
        cls.company = cls.add_class_company('base.test_company', {
            'name': 'A company',
            'country_id': cls.env.ref('base.us').id,
        })
        cls.company.tz = "Europe/Brussels"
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

        cls.bank_holiday = cls.env['hr.work.entry.type'].create({
            'name': 'Bank Holiday',
            'code': 'Bank Holiday',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        cls.paid_time_off = cls.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'leave_validation_type': 'both',
            'requires_allocation': False,
        })

        cls.employee = cls.env['hr.employee'].create({
            'name': 'My Employee',
            'company_id': cls.company.id,
            'tz': "Europe/Brussels",
        })

    def test_01_leave_whole_company(self):
        """A company time off inside a day-based leave splits it around the generated validated company leave."""
        # TEST CASE 1: Leaves taken in days. Take a 3 days leave
        # Add a company leave on the second day.
        # Check that leave is split into 2.

        self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Hol11',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.paid_time_off.id,
            'request_date_from': date(2020, 1, 7),
            'request_date_to': date(2020, 1, 9),
        })

        company_leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'company_id': self.company.id,
            'work_entry_type_id': self.bank_holiday.id,
            'date_from': date(2020, 1, 8),
            'date_to': date(2020, 1, 8),
        })
        company_leave.action_generate_time_off()

        all_leaves = self.env['hr.leave'].search([('employee_id', '=', self.employee.id)], order='id')
        self.assertEqual(len(all_leaves), 3)
        # Before Time Off
        self.assertEqual(all_leaves[0].date_from, datetime(2020, 1, 7, 7, 0))
        self.assertEqual(all_leaves[0].date_to, datetime(2020, 1, 7, 16, 0))
        self.assertEqual(all_leaves[0].number_of_days, 1)
        self.assertEqual(all_leaves[0].state, 'confirm')
        # After Time Off
        self.assertEqual(all_leaves[1].date_from, datetime(2020, 1, 9, 7, 0))
        self.assertEqual(all_leaves[1].date_to, datetime(2020, 1, 9, 16, 0))
        self.assertEqual(all_leaves[1].number_of_days, 1)
        self.assertEqual(all_leaves[1].state, 'confirm')
        # Company Time Off
        self.assertEqual(all_leaves[2].date_from, datetime(2020, 1, 8, 7, 0))
        self.assertEqual(all_leaves[2].date_to, datetime(2020, 1, 8, 16, 0))
        self.assertEqual(all_leaves[2].number_of_days, 1)
        self.assertEqual(all_leaves[2].state, 'validate')

    def test_02_leave_whole_company(self):
        """A company time off inside a half-day based leave splits it around the generated company leave."""
        # TEST CASE 2: Leaves taken in half-days. Take a 3 days leave
        # Add a company leave on the second day
        # Check that leave is split into 2
        self.paid_time_off.request_unit = 'half_day'
        self.paid_time_off.unit_of_measure = 'day'

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Hol11',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.paid_time_off.id,
            'request_date_from': date(2020, 1, 7),
            'request_date_to': date(2020, 1, 9),
        })
        leave._compute_date_from_to()

        company_leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'company_id': self.company.id,
            'work_entry_type_id': self.bank_holiday.id,
            'date_from': date(2020, 1, 8),
            'date_to': date(2020, 1, 8),
        })

        company_leave.action_generate_time_off()

        all_leaves = self.env['hr.leave'].search([('employee_id', '=', self.employee.id)], order='id')
        self.assertEqual(len(all_leaves), 3)
        # Before Time Off
        self.assertEqual(all_leaves[0].date_from, datetime(2020, 1, 7, 7, 0))
        self.assertEqual(all_leaves[0].date_to, datetime(2020, 1, 7, 16, 0))
        self.assertEqual(all_leaves[0].number_of_days, 1)
        self.assertEqual(all_leaves[0].state, 'confirm')
        # After Time Off
        self.assertEqual(all_leaves[1].date_from, datetime(2020, 1, 9, 7, 0))
        self.assertEqual(all_leaves[1].date_to, datetime(2020, 1, 9, 16, 0))
        self.assertEqual(all_leaves[1].number_of_days, 1)
        self.assertEqual(all_leaves[1].state, 'confirm')
        # Company Time Off
        self.assertEqual(all_leaves[2].date_from, datetime(2020, 1, 8, 7, 0))
        self.assertEqual(all_leaves[2].date_to, datetime(2020, 1, 8, 16, 0))
        self.assertEqual(all_leaves[2].number_of_days, 1)
        self.assertEqual(all_leaves[2].state, 'validate')

    def test_03_leave_whole_company(self):
        """A company time off on the day of a half-day leave refuses that leave."""
        # TEST CASE 3: Time Off taken in half-days. Take a 0.5 days leave
        # Add a company leave on the same day
        # Check that leave refused
        self.paid_time_off.request_unit = 'half_day'
        self.paid_time_off.unit_of_measure = 'day'

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Hol11',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.paid_time_off.id,
            'request_date_from': date(2020, 1, 7),
            'request_date_to': date(2020, 1, 7),
        })
        leave._compute_date_from_to()

        company_leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'company_id': self.company.id,
            'work_entry_type_id': self.bank_holiday.id,
            'date_from': date(2020, 1, 7),
            'date_to': date(2020, 1, 7),
        })
        company_leave.action_generate_time_off()

        all_leaves = self.env['hr.leave'].search([('employee_id', '=', self.employee.id)], order='id')
        self.assertEqual(len(all_leaves), 2)
        # Original Time Off
        self.assertEqual(leave.state, 'refuse')
        # Company Time Off
        self.assertEqual(all_leaves[1].date_from, datetime(2020, 1, 7, 7, 0))
        self.assertEqual(all_leaves[1].date_to, datetime(2020, 1, 7, 16, 0))
        self.assertEqual(all_leaves[1].number_of_days, 1)
        self.assertEqual(all_leaves[1].state, 'validate')

    def test_04_leave_whole_company(self):
        """A company time off on the day of a one-day leave refuses that leave."""
        # TEST CASE 4: Leaves taken in days. Take a 1 days leave
        # Add a company leave on the same day
        # Check that leave is refused
        self.paid_time_off.request_unit = 'day'
        self.paid_time_off.unit_of_measure = 'day'

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Hol11',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.paid_time_off.id,
            'request_date_from': date(2020, 1, 9),
            'request_date_to': date(2020, 1, 9),

        })
        leave._compute_date_from_to()

        company_leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'company_id': self.company.id,
            'work_entry_type_id': self.bank_holiday.id,
            'date_from': date(2020, 1, 9),
            'date_to': date(2020, 1, 9),
        })

        company_leave.action_generate_time_off()

        all_leaves = self.env['hr.leave'].search([('employee_id', '=', self.employee.id)], order='id')
        self.assertEqual(len(all_leaves), 2)
        # Original Time Off
        self.assertEqual(leave.state, 'refuse')
        # Company Time Off
        self.assertEqual(all_leaves[1].date_from, datetime(2020, 1, 9, 7, 0))
        self.assertEqual(all_leaves[1].date_to, datetime(2020, 1, 9, 16, 0))
        self.assertEqual(all_leaves[1].number_of_days, 1)
        self.assertEqual(all_leaves[1].state, 'validate')

    def test_06_leave_whole_company(self):
        """A company time off on the last working day of a part-time week leave shortens it to the other days."""
        # Test case 6: Leaves taken in days. But the employee
        # only works on Monday, Wednesday and Friday
        # Takes a time off for all the week (3 days), should be split

        self.employee.resource_calendar_id.write({'attendance_ids': [
            (5, 0, 0),
            (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
            (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
            (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
            (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
            (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
            (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17})
        ]})

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Hol11',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.paid_time_off.id,
            'request_date_from': date(2020, 1, 6),
            'request_date_to': date(2020, 1, 10),
        })
        leave._compute_date_from_to()

        company_leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'company_id': self.company.id,
            'work_entry_type_id': self.bank_holiday.id,
            'date_from': date(2020, 1, 10),
            'date_to': date(2020, 1, 10),
        })
        company_leave.action_generate_time_off()

        all_leaves = self.env['hr.leave'].search([('employee_id', '=', self.employee.id)], order='id')
        self.assertEqual(len(all_leaves), 2)
        # Before Time Off
        self.assertEqual(all_leaves[0].date_from, datetime(2020, 1, 6, 7, 0))
        self.assertEqual(all_leaves[0].date_to, datetime(2020, 1, 9, 16, 0))
        self.assertEqual(all_leaves[0].number_of_days, 2)
        self.assertEqual(all_leaves[0].state, 'confirm')
        # Company Time Off
        self.assertEqual(all_leaves[1].date_from, datetime(2020, 1, 10, 7, 0))
        self.assertEqual(all_leaves[1].date_to, datetime(2020, 1, 10, 16, 0))
        self.assertEqual(all_leaves[1].number_of_days, 1)
        self.assertEqual(all_leaves[1].state, 'validate')

    @warmup
    def test_07_leave_whole_company(self):
        """Generating a company time off for 31 employees stays within the query budget."""
        # Test Case 7: Try to create a bank holidays for a lot of
        # employees, and check the performances
        # 30 employees - 5 already on holidays that day

        employees = self.env['hr.employee'].create([{
            'name': 'Employee %s' % i,
            'company_id': self.company.id
        } for i in range(30)])

        leaves = self.env['hr.leave'].with_context(leave_fast_create=True).create([{
            'name': 'Holiday - %s' % employee.name,
            'employee_id': employee.id,
            'work_entry_type_id': self.paid_time_off.id,
            'request_date_from': date(2020, 3, 29),
            'request_date_to': date(2020, 4, 1),
        } for employee in employees[0:5]])
        leaves._compute_date_from_to()

        company_leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'company_id': self.company.id,
            'work_entry_type_id': self.bank_holiday.id,
            'date_from': date(2020, 4, 2),
            'date_to': date(2020, 4, 2),
        })

        with self.assertQueryCount(__system__=1950):  # 770 community
            # Original query count: 1987 (1950 before every employee owned a user)
            # Without tracking/activity context keys: 5154
            # Each active employee now has a user, so generating company-wide time
            # off does per-employee user work (mail/activity notifications).
            company_leave.action_generate_time_off()

        leaves = self.env['hr.leave'].search([('work_entry_type_id', '=', self.bank_holiday.id)])
        self.assertEqual(len(leaves), 31)

    def test_08_group_requests_single_company(self):
        """A group time off or allocation request is for the employees of its company only, with the time types of
        its country: the company is in the view and the employees are checked against it."""
        company_fr = self.add_company('base.test_company_template', {'name': 'French Company', 'country_id': self.env.ref('base.fr').id})
        employee_fr = self.env['hr.employee'].create({'name': 'French Employee', 'company_id': company_fr.id})
        self.assertEqual(self.bank_holiday.country_id, self.env.ref('base.us'))

        for model in ('hr.leave.generate.multi.wizard', 'hr.leave.allocation.generate.multi.wizard'):
            Wizard = self.env[model].with_context(allowed_company_ids=(self.company + company_fr).ids)
            values = {
                'company_id': self.company.id,
                'work_entry_type_id': self.bank_holiday.id,
                'date_from': date(2020, 4, 2),
                'date_to': date(2020, 4, 2),
            }
            self.assertIn("company_id", Wizard.fields_get(['employee_ids'])['employee_ids']['domain'])
            self.assertIn('<field name="company_id"', Wizard.get_view()['arch'])
            with self.assertRaises(UserError):
                Wizard.create({**values, 'employee_ids': [Command.set((self.employee + employee_fr).ids)]})

            wizard = Wizard.new({**values, 'employee_ids': [Command.set((self.employee + employee_fr).ids)]})
            wizard.company_id = company_fr
            wizard._onchange_company_id()
            self.assertEqual(wizard.employee_ids._origin, employee_fr)
            self.assertFalse(wizard.work_entry_type_id, "The time type of the previous company's country is removed")
