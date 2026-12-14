# Part of Odoo. See LICENSE file for full copyright and licensing details.
# Consolidated into test_out_of_office.py (TestOutOfOffice).

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
@tagged("post_install", "-at_install")
class TestCalendarReschedule(TestHrHolidaysCommon):

    """Covers ``can_reschedule`` and the backend behaviour the calendar drag relies on."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        WorkEntryType = cls.env["hr.work.entry.type"].with_user(cls.user_hrmanager_id)
        cls.type_no_validation = WorkEntryType.create(
            {
                "name": "Reschedule - no validation",
                "code": "RESCH_NOVAL",
                "requires_allocation": False,
                "leave_validation_type": "no_validation",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )
        cls.type_manager = WorkEntryType.create(
            {
                "name": "Reschedule - manager validation",
                "code": "RESCH_MGR",
                "requires_allocation": False,
                "leave_validation_type": "manager",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )
        cls.type_hours = WorkEntryType.create(
            {
                "name": "Reschedule - hourly",
                "code": "RESCH_HOUR",
                "requires_allocation": False,
                "leave_validation_type": "manager",
                "request_unit": "hour",
                "unit_of_measure": "hour",
            }
        )
        cls.type_allocated = WorkEntryType.create(
            {
                "name": "Reschedule - allocated",
                "code": "RESCH_ALLOC",
                "requires_allocation": True,
                "employee_requests": True,
                "leave_validation_type": "manager",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )

    def _create_leave(self, work_entry_type, date_from, date_to, user=None):
        model = self.env["hr.leave"]
        if user:
            model = model.with_user(user)
        return model.create(
            {
                "name": "Reschedule test",
                "employee_id": self.employee_emp_id,
                "work_entry_type_id": work_entry_type.id,
                "request_date_from": date_from,
                "request_date_to": date_to,
            }
        )

    @freeze_time("2024-01-08")
    def test_reschedule_beyond_allocation_is_rejected(self):
        # Increasing the duration past the available allocation must be refused.
        (
            self.env["hr.leave.allocation"]
            .with_user(self.user_hruser_id)
            .create(
                {
                    "name": "Reschedule allocation",
                    "employee_id": self.employee_emp_id,
                    "work_entry_type_id": self.type_allocated.id,
                    "number_of_days": 2,
                    "date_from": "2024-01-01",
                    "date_to": "2024-12-31",
                }
            )
        )

        leave = self._create_leave(
            self.type_allocated, "2024-02-05", "2024-02-06", user=self.user_employee_id
        )
        leave.with_user(self.user_responsible_id).action_approve()
        self.assertEqual(leave.state, "validate")

        # Mon 2024-02-05 -> Thu 2024-02-08 is four working days, the allocation covers two.
        with self.assertRaises(ValidationError):
            leave.with_user(self.user_hruser_id).write(
                {
                    "state": "confirm",
                    "request_date_from": "2024-02-05",
                    "request_date_to": "2024-02-08",
                }
            )
