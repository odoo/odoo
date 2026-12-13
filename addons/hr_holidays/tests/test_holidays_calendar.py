# Part of Odoo. See LICENSE file for full copyright and licensing details.
# Consolidated into test_out_of_office.py (TestOutOfOffice).

from datetime import date, timedelta
from odoo.addons.base.tests.common import HttpCase
from odoo.tests.common import tagged
from odoo.tests.common import users
from odoo.exceptions import ValidationError
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
@tagged('post_install', '-at_install', 'holiday_calendar')
class TestHolidaysCalendar(HttpCase, TestHrHolidaysCommon):


    def test_overlapping_refused_time_off_approval(self):
        """
        Test that a refused time off request shows a warning message
        when another approved request exists for the same period.
        """
        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Leave Type',
            'code': "TEST",
            'requires_allocation': False,
            'request_unit': 'day',
            'leave_validation_type': 'no_validation',
            'allow_request_on_top': False,
        })
        test_date = date(2025, 4, 22)

        # Now create leave requests
        leave_request_a = self.env['hr.leave'].create({
            'name': 'First Time Off Request',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': test_date,
            'request_date_to': test_date,
        })
        leave_request_a.action_approve()
        leave_request_a.action_refuse()
        leave_request_b = self.env['hr.leave'].create({
            'name': 'Second Time Off Request',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': test_date,
            'request_date_to': test_date,
        })
        leave_request_b.action_approve()
        with self.assertRaises(ValidationError):
            leave_request_a.action_approve()
