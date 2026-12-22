# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from odoo import Command, tests
from odoo.exceptions import AccessError
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
from odoo.addons.mail.tests.common import mail_new_test_user


@tests.tagged('post_install', '-at_install')
class TestHrHolidaysAccessRightsCommon(TestHrHolidaysCommon):

    @classmethod
    def setUpClass(cls):
        super(TestHrHolidaysAccessRightsCommon, cls).setUpClass()
        cls.company_2 = cls.env['res.company'].create({'name': 'Test company 2'})

    def test_unrelated_public_leave(self):
        public_leave = self.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off for Company 2',
            'resource_id': False,
            'date_from': datetime(2024, 1, 3, 6, 0, 0),
            'date_to': datetime(2024, 1, 3, 19, 0, 0),
        })
        public_leave.company_id = self.company_2
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Leave Type',
            'code': 'Test Leave Type',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        leave = self.env['hr.leave'].create({
            'name': '3 days leave',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date(2024, 1, 2),
            'request_date_to': datetime(2024, 1, 4),
        })
        self.assertNotEqual(public_leave.company_id, self.employee_emp.company_id)
        self.assertEqual(
            leave.number_of_days, 3,
            "The leave should not depend on other companies public leaves.")

    def test_time_type_of_other_country_readable(self):
        """ Time off keeps its time type when the employee moves to a company of
        another country. Officers, the employee and their time off approver must
        still read it, without modifying it; other users only see the time types
        of their country. """
        company_br = self.env['res.company'].create({'name': 'Company BR', 'country_id': self.env.ref('base.br').id})
        type_be, type_be_unused = self.env['hr.work.entry.type'].create([
            {'name': 'Belgian Time Off', 'code': 'TEST_BE', 'country_id': self.env.ref('base.be').id},
            {'name': 'Unused Belgian Time Off', 'code': 'TEST_BE_UNUSED', 'country_id': self.env.ref('base.be').id},
        ])
        self.employee_emp.company_id = company_br
        self.env['hr.leave.allocation'].create({
            'name': 'Belgian allocation',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': type_be.id,
            'number_of_days': 5,
            'date_from': date(2024, 1, 1),
        })
        user_colleague = mail_new_test_user(self.env, login='colleague', groups='hr_holidays.group_hr_holidays_employee')
        expected_types = {
            self.user_hrmanager: type_be | type_be_unused,
            self.user_employee: type_be,
            self.user_responsible: type_be,
            user_colleague: self.env['hr.work.entry.type'],
        }
        for user, expected in expected_types.items():
            user.write({'company_ids': [Command.set(company_br.ids)], 'company_id': company_br.id})
            work_entry_types = self.env['hr.work.entry.type'].with_user(user).with_context(allowed_company_ids=company_br.ids)
            self.assertEqual(work_entry_types.search([('id', 'in', (type_be | type_be_unused).ids)]), expected, user.login)
            self.assertEqual(work_entry_types.browse(type_be.ids).has_access('read'), type_be in expected, user.login)
        with self.assertRaises(AccessError):
            type_be.with_user(self.user_hrmanager).with_context(allowed_company_ids=company_br.ids).name = 'Renamed'
