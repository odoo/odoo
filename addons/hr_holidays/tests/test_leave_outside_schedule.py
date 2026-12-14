# Part of Odoo. See LICENSE file for full copyright and licensing details.
# Consolidated into test_out_of_office.py (TestOutOfOffice).


from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
def _next_weekday(start, weekday):
    """ Return the first date on/after `start` whose date.weekday() is `weekday`. """
    d = start
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d

@tagged('post_install', '-at_install')
class TestLeaveOutsideSchedule(TestHrHolidaysCommon):

    """Encoding a time type outside an employee's working schedule (on
    the payrun time step):
    - working time entries count real duration and get a correct date_from, date_to instead of collapsing to 0.
    - absence entries outside the schedule are rejected with a notification instead of silently persisting.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # employee_emp has a real Mon-Fri 8-12/13-17 calendar, see common.py.
        cls.saturday = _next_weekday(date(2024, 1, 1), 5)

        cls.working_time_type = cls.env['hr.work.entry.type'].create({
            'name': 'Test Overtime (day)',
            'code': 'TESTOVERTIMEDAY',
            'count_as': 'working_time',
            'request_unit': 'day',
            'requires_allocation': False,
        })
        cls.working_time_type_hour = cls.env['hr.work.entry.type'].create({
            'name': 'Test Overtime (hour)',
            'code': 'TESTOVERTIMEHOUR',
            'count_as': 'working_time',
            'request_unit': 'hour',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
        })
        cls.absence_type = cls.env['hr.work.entry.type'].create({
            'name': 'Test Absence (day)',
            'code': 'TESTABSENCEDAY',
            'count_as': 'absence',
            'request_unit': 'day',
            'requires_allocation': False,
            'leave_validation_type': 'hr',
        })

    def test_absence_outside_schedule_kept_without_multi_leave_request(self):
        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.absence_type.id,
            'request_date_from': self.saturday,
            'request_date_to': self.saturday,
        })
        self.assertTrue(leave.exists())
        self.assertEqual(leave.number_of_days, 0)
