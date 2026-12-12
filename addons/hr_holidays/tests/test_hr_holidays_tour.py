# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, timedelta
from freezegun import freeze_time

from odoo.tests import Form, TransactionCase, users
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

    def test_time_off_allocation_warning_tour(self):
        self.env.company.country_id = self.env.ref('base.us')
        self.admin_employee = get_admin_employee(self.env)
        today = date.today()
        past_date_from = today - timedelta(days=3)
        past_date_to = today - timedelta(days=2)
        future_date_to = today + timedelta(days=2)

        Allocation = self.env['hr.leave.allocation']
        views = Allocation.get_views([(False, 'kanban'), (False, 'form')])
        self.assertIn(
            'The allocated days cannot be used, because the allocation is set to finish in the past.',
            views['views']['form']['arch'],
        )

        leave_type = self.env['hr.work.entry.type'].search([
            ('requires_allocation', '=', True),
        ], limit=1)
        self.assertTrue(leave_type)

        with Form(Allocation) as alloc_form:
            alloc_form.employee_id = self.admin_employee
            alloc_form.work_entry_type_id = leave_type
            alloc_form.date_from = past_date_from
            alloc_form.date_to = past_date_to
            self.assertLess(alloc_form.date_to, today)

            # Update end date to the future before saving
            alloc_form.date_to = future_date_to
            self.assertGreaterEqual(alloc_form.date_to, today)

        allocation = alloc_form.save()
        self.assertEqual(allocation.date_from, past_date_from)
        self.assertEqual(allocation.date_to, future_date_to)

    @users('admin')
    def test_time_off_card_tour(self):
        self.env.company.country_id = self.env.ref('base.us').id
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Time Off with no validation for approval',
            'code': 'Time Off with no validation for approval',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        admin_employee = get_admin_employee(self.env)
        allocation = self.env['hr.leave.allocation'].create({
            'employee_id': admin_employee.id,
            'work_entry_type_id': work_entry_type.id,
            'type_request_unit': 'half_day',
        })

        # Dashboard data includes the allocation card for this work entry type
        dashboard = self.env['hr.employee'].with_context(from_dashboard=True).get_time_off_dashboard_data()
        alloc_entries = [
            (name, data, req_alloc, wet_id)
            for name, data, req_alloc, wet_id in dashboard['allocation_data']
            if wet_id == work_entry_type.id
        ]
        self.assertEqual(len(alloc_entries), 1)
        _name, card_data, requires_allocation, _wet_id = alloc_entries[0]
        self.assertTrue(requires_allocation)
        self.assertEqual(card_data['max_leaves'], 1.0)
        self.assertEqual(card_data['leaves_approved'], 0)
        self.assertEqual(card_data['leaves_requested'], 0)

        # Popover "Allocated" link opens hr.leave.allocation list view with matching domain
        today_str = date.today().isoformat()
        alloc_domain = [
            ('work_entry_type_id', '=', work_entry_type.id),
            ('employee_company_id', '=', card_data['employee_company']),
            '|',
            ('date_to', '=', False),
            ('date_to', '>=', today_str),
            ('employee_id', '=', admin_employee.id),
        ]
        self.assertIn('list', self.env['hr.leave.allocation'].get_views([(False, 'list'), (False, 'form')])['views'])
        alloc_records = self.env['hr.leave.allocation'].web_search_read(alloc_domain, {'name': {}, 'state': {}})['records']
        self.assertEqual([r['id'] for r in alloc_records], [allocation.id])

        # Popover "Approved" and "Pending" links open hr.leave list view without error
        self.assertIn('list', self.env['hr.leave'].get_views([(False, 'list'), (False, 'form')])['views'])
        for states in (['validate'], ['confirm', 'validate1']):
            leave_domain = [
                ('state', 'in', states),
                ('work_entry_type_id', '=', work_entry_type.id),
                ('employee_id', '=', admin_employee.id),
            ]
            leave_res = self.env['hr.leave'].web_search_read(leave_domain, {'name': {}, 'state': {}})
            self.assertEqual(leave_res['records'], [])

    @users('admin')
    def test_time_off_graph_view_tour(self):
        action = self.env.ref('hr_holidays.action_hr_leave_report')
        self.assertEqual(action.res_model, 'hr.leave.report')

        Report = self.env['hr.leave.report']
        views = Report.get_views([
            (False, 'graph'),
            (False, 'list'),
            (False, 'pivot'),
            (self.env.ref('hr_holidays.view_hr_holidays_filter_report').id, 'search'),
        ])
        self.assertIn('graph', views['views'])
        self.assertIn('hr_holidays_graph', views['views']['graph']['arch'])

        # Execute the report grouped reads used by the default pie/bar graph views
        domain = [('state', 'in', ('confirm', 'validate1', 'validate'))]
        groups_by_type = Report.web_read_group(
            domain,
            groupby=['work_entry_type_id'],
            aggregates=['number_of_days:sum', 'number_of_hours:sum'],
        )
        self.assertIn('groups', groups_by_type)
        groups_bar = Report.web_read_group(
            domain,
            groupby=['employee_id', 'leave_type'],
            aggregates=['number_of_days:sum'],
        )
        self.assertIn('groups', groups_bar)
