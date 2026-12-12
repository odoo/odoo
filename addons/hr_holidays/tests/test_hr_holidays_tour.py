# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date
from freezegun import freeze_time

from odoo.tests import Form, TransactionCase
from odoo.tests.common import tagged
from odoo.addons.hr.tests.test_utils import get_admin_employee


@tagged('post_install', '-at_install')
class TestHrHolidaysTour(TransactionCase):
    @freeze_time('01/17/2022')
    def test_hr_holidays_tour_onboarding(self):
        admin_user = self.env.ref('base.user_admin')
        admin_user.company_id.country_id = self.env.ref('base.us')
        admin_user.write({
            'email': 'mitchell.admin@example.com',
        })
        admin_employee = get_admin_employee(self.env)
        HRLeave = self.env['hr.leave'].with_user(admin_user)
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

        # Open dashboard and create a sick time off request (Guaranteed wage illness)
        self.env['hr.employee'].with_user(admin_user).get_time_off_dashboard_data()
        sick_type = HrWorkEntryType.search([
            ('name', '=', 'Guaranteed wage illness'),
            ('country_id', 'in', [admin_user.company_id.country_id.id, False]),
        ], limit=1)
        self.assertTrue(sick_type)

        with Form(
            HRLeave.with_context(default_employee_id=admin_employee.id),
            view='hr_holidays.hr_leave_view_form_dashboard_new_time_off',
        ) as leave_form:
            leave_form.work_entry_type_id = sick_type
            leave_form.request_date_from = date(2022, 1, 22)
            leave_form.request_date_to = date(2022, 1, 25)
            leave_form.name = 'Sick leave'
        created_leave = leave_form.save()

        # Verify Management -> Time Off list and form views load cleanly
        views = HRLeave.get_views([(False, 'list'), (False, 'form')])
        self.assertIn('list', views['views'])
        records = HRLeave.web_search_read(
            [('id', '=', created_leave.id)],
            {'employee_id': {}, 'work_entry_type_id': {}, 'state': {}},
        )['records']
        self.assertEqual([r['id'] for r in records], [created_leave.id])

        new_leave = HRLeave.search([('employee_id', '=', admin_employee.id)]) - leaves_before
        self.assertRecordValues(new_leave, [{'state': 'validate'}])
