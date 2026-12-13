from datetime import date, datetime

from freezegun import freeze_time

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.hr_holidays.tests.common import TestFutureLeavesCommon, TestHrHolidaysCommon


@tagged('post_install', '-at_install', 'time_off_dashboard', 'future_leaves', 'time_off_display')
class TestDashboardFutureLeaves(TestFutureLeavesCommon):
    """ The dashboard subtracts the future leaves linked to an accrual plan from the balance it displays.
    The validation of the requests, the crons and every other caller must keep their behavior.
    """


    @freeze_time('2026-09-29')
    def test_dashboard_entry_point(self):
        """ Verify that the dashboard RPC entry point correctly returns the deducted balance for future accrual requests. """
        self._create_allocation()
        self._create_leave(date(2026, 11, 16), date(2026, 11, 17))
        employee_model = self.env['hr.employee'].with_context(employee_id=self.employee.id, from_dashboard=True)
        allocation_data = employee_model.get_time_off_dashboard_data()['allocation_data']

        info = next(info for _name, info, _requires_allocation, type_id in allocation_data
                    if type_id == self.work_entry_type.id)
        self.assertAlmostEqual(info['virtual_remaining_leaves'], 16)


    def _create_leaves_in_december_on_negative_type(self):
        """ Create 19 days of December leave requests on a leave type allowing negative balances. """
        for date_from, date_to in (
            (date(2026, 12, 7), date(2026, 12, 11)),
            (date(2026, 12, 14), date(2026, 12, 18)),
            (date(2026, 12, 21), date(2026, 12, 25)),
            (date(2026, 12, 28), date(2026, 12, 31)),
        ):
            self._create_leave(date_from, date_to, work_entry_type=self.negative_work_entry_type)


    @freeze_time('2026-09-29')
    def test_hours_dropdown_label(self):
        """ Test that dropdown selection labels correctly reflect the net remaining balance for hour based types. """
        self._create_allocation(self.hour_work_entry_type, self.hour_accrual_plan)
        self._create_leave(date(2026, 11, 16), date(2026, 11, 17), work_entry_type=self.hour_work_entry_type)
        work_entry_type = self.hour_work_entry_type.with_context(
            employee_id=self.employee.id, leave_date_from=date(2026, 10, 12))

        self.assertAlmostEqual(work_entry_type.max_leaves, 160)
        self.assertAlmostEqual(work_entry_type.virtual_remaining_leaves, 160)
        self.assertAlmostEqual(work_entry_type.display_virtual_remaining_leaves, 144)
        self.assertEqual(work_entry_type.remaining_leaves_label, "144 hours left")

    @freeze_time('2026-09-29')
    def test_hours_selectable_type_takes_future_leaves_into_account(self):
        """ Verify that selection domains filter out hour based leave types with no net remaining balance. """
        self._create_allocation(self.hour_work_entry_type, self.hour_accrual_plan)
        self._create_planned_leaves(self.hour_work_entry_type)

        work_entry_types = self.env['hr.work.entry.type'].with_context(
            employee_id=self.employee.id, leave_date_from=date(2026, 10, 12))
        displayed_domain = [('id', '=', self.hour_work_entry_type.id), ('display_virtual_remaining_leaves', '>', 0)]
        real_domain = [('id', '=', self.hour_work_entry_type.id), ('virtual_remaining_leaves', '>', 0)]
        self.assertFalse(work_entry_types.search(displayed_domain))
        self.assertTrue(work_entry_types.search(real_domain))

        work_entry_types = work_entry_types.with_context(leave_date_from=date(2026, 12, 21))
        self.assertTrue(work_entry_types.search(displayed_domain))

    def _get_smart_button_values(self):
        self.employee.invalidate_recordset(['allocation_remaining_display', 'allocation_display'])
        return self.employee.allocation_remaining_display, self.employee.allocation_display

    @freeze_time('2026-09-29')
    def test_employee_smart_button_hours(self):
        """ Test that future leave requests for hour-based types are converted to days for the smart button display. """
        self._create_allocation(self.hour_work_entry_type, self.hour_accrual_plan)
        self._create_leave(date(2026, 11, 16), date(2026, 11, 17), work_entry_type=self.hour_work_entry_type)
        self.assertEqual(self._get_smart_button_values(), ('16', '18'))

    @freeze_time('2026-09-29')
    def test_validation_still_blocks_when_not_enough_accrued(self):
        """ Verify that backend leave validation blocks requests when total planned leaves exceed future accrued amounts. """
        self._create_allocation()
        for date_from, date_to in (
            (date(2026, 11, 16), date(2026, 11, 20)),
            (date(2026, 11, 23), date(2026, 11, 27)),
            (date(2026, 12, 7), date(2026, 12, 11)),
            (date(2026, 12, 14), date(2026, 12, 18)),
        ):
            self._create_leave(date_from, date_to)

        with self.assertRaises(ValidationError):
            self._create_leave(date(2026, 12, 21), date(2026, 12, 25))

    @freeze_time('2026-09-29')
    def test_validation_same_result_with_dashboard_flag(self):
        """ Ensure that passing the dashboard context flag during creation does not alter backend validation restrictions. """
        self._create_allocation()
        for date_from, date_to in (
            (date(2026, 11, 16), date(2026, 11, 20)),
            (date(2026, 11, 23), date(2026, 11, 27)),
            (date(2026, 12, 7), date(2026, 12, 11)),
            (date(2026, 12, 14), date(2026, 12, 18)),
        ):
            self._create_leave(date_from, date_to)

        with self.assertRaises(ValidationError):
            self._create_leave(date(2026, 12, 21), date(2026, 12, 25), from_dashboard=True)

    @freeze_time('2026-09-29')
    def test_hours_validation_still_blocks_when_not_enough_accrued(self):
        """ Verify that backend validation still blocks hour based requests exceeding future accrual limits. """
        self._create_allocation(self.hour_work_entry_type, self.hour_accrual_plan)
        self._create_planned_leaves(self.hour_work_entry_type)
        with self.assertRaises(ValidationError):
            self._create_leave(date(2026, 12, 21), date(2026, 12, 25), work_entry_type=self.hour_work_entry_type)
