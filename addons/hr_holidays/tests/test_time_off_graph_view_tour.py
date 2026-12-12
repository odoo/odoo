from odoo.tests import TransactionCase, tagged, users


@tagged('post_install', '-at_install')
class TestTimeOffGraphViewTour(TransactionCase):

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
