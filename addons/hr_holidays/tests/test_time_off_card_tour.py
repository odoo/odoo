from odoo.tests import TransactionCase, tagged, users
from odoo.addons.hr.tests.test_utils import get_admin_employee

@tagged('post_install', '-at_install')
class TestTimeOffCardTour(TransactionCase):

    @users('admin')
    def test_time_off_card_tour(self):
        """The dashboard shows one card for an allocated half-day type with the allocated day and nothing taken."""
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
        self.env['hr.leave.allocation'].create({
            'employee_id': admin_employee.id,
            'work_entry_type_id': work_entry_type.id,
            'type_request_unit': 'half_day',
        })

        # the dashboard shows a card for the allocated type, nothing taken nor requested yet
        dashboard = self.env['hr.employee'].with_context(from_dashboard=True).get_time_off_dashboard_data()
        cards = [
            (card_data, requires_allocation)
            for _name, card_data, requires_allocation, work_entry_type_id in dashboard['allocation_data']
            if work_entry_type_id == work_entry_type.id
        ]
        self.assertEqual(len(cards), 1)
        card_data, requires_allocation = cards[0]
        self.assertTrue(requires_allocation)
        self.assertEqual(card_data['max_leaves'], 1.0)
        self.assertEqual(card_data['leaves_approved'], 0)
        self.assertEqual(card_data['leaves_requested'], 0)
