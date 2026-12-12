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
        cls.env = cls.env(context=dict(
            cls.env.context,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            mail_notrack=True,
            tracking_disable=True,
        ))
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

        cls.bank_holiday, cls.paid_time_off = cls.env['hr.work.entry.type'].create([
            {
                'name': 'Bank Holiday',
                'code': 'Bank Holiday',
                'requires_allocation': False,
                'request_unit': 'day',
                'unit_of_measure': 'day',
            },
            {
                'name': 'Paid Time Off',
                'code': 'Paid Time Off',
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'leave_validation_type': 'both',
                'requires_allocation': False,
            },
        ])

        cls.employee = cls.env['hr.employee'].create({
            'name': 'My Employee',
            'company_id': cls.company.id,
            'tz': "Europe/Brussels",
        })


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
