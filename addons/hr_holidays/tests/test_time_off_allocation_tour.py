from datetime import date, timedelta

from odoo.tests import Form, TransactionCase, tagged
from odoo.addons.hr.tests.test_utils import get_admin_employee


@tagged("post_install", "-at_install")
class TestTimeOffAllocationTour(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')

    def test_time_off_allocation_warning_tour(self):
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
