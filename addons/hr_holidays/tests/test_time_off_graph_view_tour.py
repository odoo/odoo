from odoo.tests import TransactionCase, tagged, users


@tagged('post_install', '-at_install')
class TestTimeOffGraphViewTour(TransactionCase):

    @users('admin')
    def test_time_off_graph_view_tour(self):
        """ The time off report opened from the reporting menu: its graph view and the groups it reads. """
        reports = self.env['hr.leave.report']
        views = reports.get_views([
            (False, 'graph'),
            (self.env.ref('hr_holidays.view_hr_holidays_filter_report').id, 'search'),
        ])
        self.assertIn('hr_holidays_graph', views['views']['graph']['arch'])
        domain = [('state', 'in', ('confirm', 'validate1', 'validate'))]
        for groupby in (['work_entry_type_id'], ['employee_id', 'leave_type']):
            with self.subTest(groupby=groupby):
                self.assertIn('groups', reports.web_read_group(domain, groupby=groupby, aggregates=['number_of_days:sum']))
