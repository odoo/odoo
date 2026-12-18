# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestOptionalHoliday(TestHrHolidaysCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.country_id = cls.env.ref('base.in').id
        cls.env.user.tz = 'Asia/Kolkata'

        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Indian Leave Type',
            'code': 'Indian Leave Type',
            'requires_allocation': False,
            'count_as': 'absence',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'l10n_in_is_limited_to_optional_days': True,
        })

        cls.optional_holiday = cls.env['l10n.in.hr.leave.optional.holiday'].create({
            'name': 'optional holiday',
            'date': '2025-01-02',
        })

    def test_optional_holiday_valid_leave_request(self):
        """A leave of the optional holiday type can be requested on a date that is an optional holiday."""
        with Form(self.env['hr.leave'].with_context(default_employee_id=self.employee_emp_id), view="l10n_in_hr_holidays.hr_leave_view_form_inherit") as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            leave_form.request_date_from = '2025-01-02'
            leave_form.request_date_to = '2025-01-02'

    def test_optional_holiday_invalid_leave_request(self):
        """Requesting an optional holiday leave on a date that is not an optional holiday raises a ValidationError."""
        with self.assertRaises(ValidationError):
            with Form(self.env['hr.leave'].with_context(default_employee_id=self.employee_hruser_id), view="l10n_in_hr_holidays.hr_leave_view_form_inherit") as leave_form:
                leave_form.work_entry_type_id = self.work_entry_type
                leave_form.request_date_from = '2025-01-03'
                leave_form.request_date_to = '2025-01-03'

    def test_optional_holidays_sorted_by_date(self):
        # The dashboard lists the optional holidays from the earliest one, as the company holidays
        self.env['l10n.in.hr.leave.optional.holiday'].create([
            {'name': 'later optional holiday', 'date': '2025-03-14'},
            {'name': 'earlier optional holiday', 'date': '2025-01-01'},
        ])
        data = self.env['hr.employee'].with_context(employee_id=self.employee_emp_id).get_special_days_data(
            '2025-01-01 00:00:00', '2025-12-31 23:59:59')
        self.assertEqual(
            [holiday['title'] for holiday in data['optionalHolidays']],
            ['earlier optional holiday', 'optional holiday', 'later optional holiday'],
        )
