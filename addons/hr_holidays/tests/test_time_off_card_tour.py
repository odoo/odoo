from datetime import date

from odoo.tests import TransactionCase, tagged, users
from odoo.addons.hr.tests.test_utils import get_admin_employee


@tagged('post_install', '-at_install')
class TestTimeOffCardTour(TransactionCase):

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
