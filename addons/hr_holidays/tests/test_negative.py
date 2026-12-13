# Part of Odoo. See LICENSE file for full copyright and licensing details.
# Consolidated into test_hr_work_entry_type.py (TestHrWorkEntryType).

from datetime import datetime
from freezegun import freeze_time
from odoo.tests.common import tagged
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
from odoo.exceptions import ValidationError
@tagged('negative_time_off')
class TestNegative(TestHrHolidaysCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Limited with negative',
            'code': 'Limited with negative',
            'leave_validation_type': 'no_validation',
            'requires_allocation': True,
            'allows_negative': True,
            'max_allowed_negative': 5,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        cls.allocation_2022 = cls.env['hr.leave.allocation'].create({
            'employee_id': cls.employee_emp_id,
            'work_entry_type_id': cls.work_entry_type.id,
            'date_from': '2022-01-01',
            'date_to': '2022-12-31',
            'number_of_days': 1,
        })

        cls.allocation_2023 = cls.env['hr.leave.allocation'].create({
            'employee_id': cls.employee_emp_id,
            'work_entry_type_id': cls.work_entry_type.id,
            'date_from': '2023-01-01',
            'number_of_days': 5,
        })

    def test_negative_allocation_exceeds_limit_days(self):
        """Negative allocation exceeding limit should fail."""
        with self.assertRaises(ValidationError):
            self.env['hr.leave.allocation'].create({
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': -6,  # exceeds max_allowed_negative of 5
            })

    def test_negative_allocation_exceeds_limit_hours(self):
        """Negative allocation exceeding limit should fail (hours)."""
        work_entry_type_hours = self.env['hr.work.entry.type'].create({
            'name': 'Negative Hours',
            'code': 'Negative Hours',
            'requires_allocation': True,
            'allows_negative': True,
            'max_allowed_negative': 10,
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        # hours_per_day is 8, so -2 days = -16 hours (exceeds limit of 10)
        with self.assertRaises(ValidationError):
            self.env['hr.leave.allocation'].create({
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': work_entry_type_hours.id,
                'number_of_days': -2,
            })
