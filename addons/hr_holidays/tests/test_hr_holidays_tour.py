# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo.tests import HttpCase
from odoo.tests.common import tagged
from odoo.addons.hr.tests.test_utils import get_admin_employee

from datetime import date


@tagged('post_install', '-at_install')
class TestHrHolidaysTour(HttpCase):
    @freeze_time('01/17/2022')
    def test_hr_holidays_tour_onboarding(self):
        admin_user = self.env.ref('base.user_admin')
        admin_user.company_id.country_id = self.env.ref('base.us')
        admin_user.write({
            'email': 'mitchell.admin@example.com',
        })
        admin_employee = get_admin_employee(self.env)
        # the date is frozen in the past: the employee is working then
        admin_employee.version_id.date_version = '2010-01-01'
        HRLeave = self.env['hr.leave']
        date_from = date(2022, 1, 17)
        date_to = date(2022, 1, 18)
        leaves_on_freeze_date = HRLeave.search([
            ('date_from', '>=', date_from),
            ('date_to', "<=", date_to),
            ('employee_id', '=', admin_employee.id)
        ])
        leaves_on_freeze_date.sudo().unlink()

        HrWorkEntryType = self.env['hr.work.entry.type'].with_user(admin_user)

        holidays_type_1 = HrWorkEntryType.create({
            'name': 'NotLimitedHR',
            'code': 'NotLimitedHR',
            'requires_allocation': False,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence',
            'country_id': admin_user.company_id.country_id.id,
        })
        # add allocation
        self.env['hr.leave.allocation'].create({
            'name': 'Expired Allocation',
            'employee_id': admin_employee.id,
            'work_entry_type_id': holidays_type_1.id,
            'number_of_days': 1,
            'state': 'confirm',
            'date_from': '2022-01-01',
            'date_to': '2022-12-31',
        })

        leaves_before = HRLeave.search([('employee_id', '=', admin_employee.id)])
        self.start_tour('/odoo', 'hr_holidays_tour', login="admin", code="odoo.startTour('hr_holidays_tour', {'mode': 'manual', 'robot': true})")
        new_leave = HRLeave.search([('employee_id', '=', admin_employee.id)]) - leaves_before
        self.assertRecordValues(new_leave, [{'state': 'validate'}])
