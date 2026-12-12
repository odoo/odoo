# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date

from odoo import Command
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged('headcount')
class TestHeadcount(TransactionCase):

    @classmethod
    def setUpClass(cls):
        def lsplit(lst):
            return lst[0], lst[1:]

        super().setUpClass()
        # create 2 companies with distinct resource names and ressource calendars.
        cls.company_us = cls.add_class_company('base.test_company', {'name': 'US'})
        cls.company_be = cls.add_class_company('base.test_company_template', {'name': 'BE'})

        # create 4 resource calendars with distinct working hours.
        cls.resource_40h, cls.resource_35h, cls.resource_65h, cls.resource_30h = \
            cls.env['resource.calendar'].create([{
                'name': '40h',
                'company_id': cls.company_us.id,
                'attendance_ids': [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 8,
                    'hour_to': 12,
                }) for i in range(5)] + [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 13,
                    'hour_to': 17,
                }) for i in range(5)],
            }, {
                'name': '35h',
                'company_id': cls.company_us.id,
                'attendance_ids': [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 8,
                    'hour_to': 12,
                }) for i in range(5)] + [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 13,
                    'hour_to': 16,
                }) for i in range(5)],
            }, {
                'name': '65h',
                'company_id': cls.company_us.id,
                'attendance_ids': [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 8,
                    'hour_to': 12,
                }) for i in range(5)] + [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 13,
                    'hour_to': 17,
                }) for i in range(5)] + [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 18,
                    'hour_to': 23,
                }) for i in range(5)],
            }, {
                'name': '30h',
                'company_id': cls.company_us.id,
                'attendance_ids': [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 8,
                    'hour_to': 12,
                }) for i in range(5)] + [(0, 0, {
                    'dayofweek': str(i),
                    'hour_from': 13,
                    'hour_to': 15,
                }) for i in range(5)],
            }])

        cls.employee_be, cls.employees_us = lsplit(cls.env['hr.employee'].create([{
            'name': 'Employee BE',
            'company_id': cls.company_be.id,
            'date_version': date(2000, 1, 1),
            'contract_date_start': date(2000, 1, 1),
            'wage': 1000,
            'resource_calendar_id': cls.resource_40h.id,
        }] + [{
            'name': 'Employee %s' % i,
            'company_id': cls.company_us.id,
            'date_version': date(2000 + i // 3, 1, 1),
            'contract_date_start': date(2000 + i // 3, 1, 1),
            'contract_date_end': date(2000 + i // 2, 1, 1) if i % 3 else False,
            'wage': 1000 * (i + 1),
            'resource_calendar_id': cls.resource_40h.id if i % 2 else cls.resource_35h.id,
        } for i in range(10)]))

        # make one contract for the BE employee and make 12 versions for US
        # employees with some employees having two versions.
        # note that the versions are never overlapping if an employee has two versions.
        cls.version_be = cls.employee_be.version_id
        cls.versions_us = cls.employees_us.version_id
        cls.versions_us += cls.env['hr.version'].create([{
            'name': 'Contract 2:%s' % i,
            'employee_id': cls.employees_us[i].id,
            'company_id': cls.company_us.id,
            'date_version': date(2000 + i // 2, 1, 2),
            'contract_date_start': date(2000 + i // 2, 1, 2),
            'contract_date_end': date(2000 + i, 1, 1),
            'wage': 12000 * (i + 1),
            'resource_calendar_id': cls.resource_65h.id if i % 2 else cls.resource_30h.id,
        } for i in range(1, 3)])

    def test_headcount_title_company(self):
        """Test that the headcount name is properly set with the company."""

        headcount = self.env['hr.headcount'].create({
            'company_id': self.company_us.id,
            'date_from': date.today(),
        })
        self.assertEqual(headcount.name, 'Headcount for US on the %s' % date.today())
        headcount = self.env['hr.headcount'].create({
            'company_id': self.company_be.id,
            'date_from': date.today(),
        })
        self.assertEqual(headcount.name, 'Headcount for BE on the %s' % date.today())


    def test_headcount_lines_multi_company(self):
        """The lines of a headcount are only visible in the company of the headcount."""
        headcount = self.env['hr.headcount'].create({
            'company_id': self.company_us.id,
            'date_from': date(1900, 1, 1),
            'date_to': date(2100, 1, 1),
        })
        headcount.action_populate()
        be_user = new_test_user(
            self.env, login='headcount_be_user', groups='hr.group_hr_user',
            company_id=self.company_be.id, company_ids=[Command.set(self.company_be.ids)],
        )
        self.assertFalse(self.env['hr.headcount.line'].with_user(be_user).search([('headcount_id', '=', headcount.id)]))


    def test_headcount_population_no_versions_started(self):
        """Test that the headcount can be populated where no versions have
        started in the selected range to ensure that the headcount is still
        consistent and don't take into account the versions that haven't
        started yet.
        """

        headcount = self.env['hr.headcount'].create({
            'company_id': self.company_us.id,
            'date_from': date(1999, 1, 1),
        })
        self.assertEqual(headcount.employee_count, 0)
        headcount.action_populate()
        self.assertEqual(headcount.employee_count, 0)


