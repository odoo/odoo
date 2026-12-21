# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date, datetime
from unittest.mock import patch

from odoo.tests.common import HttpCase, freeze_time, tagged


@tagged('post_install', '-at_install')
class TestHrAttendanceSystray(HttpCase):
    """ Tests for the systray check in/out JSON route. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({
            'name': 'systray_company',
            'country_id': cls.env.ref('base.us').id,
            'attendance_validation_tolerance': 0,
        })

        # A user linked to an employee: the regular check in/out case.
        cls.user_with_employee = cls.env['res.users'].create({
            'name': 'user_with_employee',
            'login': 'user_with_employee',
            'password': 'user_with_employee',
            'company_id': cls.company.id,
            'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'employee_with_user',
            'company_id': cls.company.id,
            'user_id': cls.user_with_employee.id,
            'tz': 'UTC',
            # company calendar: Mon-Fri, 8h a day
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
        })

        # A user with no linked employee: the previously crashing case.
        cls.user_without_employee = cls.env['res.users'].create({
            'name': 'user_without_employee',
            'login': 'user_without_employee',
            'password': 'user_without_employee',
            'company_id': cls.company.id,
            'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })

    def test_systray_check_in_out_without_employee(self):
        """ A user without a linked employee must not trigger a 500 (singleton
        ValueError); the route returns gracefully with an empty payload. """
        self.assertFalse(self.user_without_employee.employee_id)
        self.authenticate('user_without_employee', 'user_without_employee')
        result = self.make_jsonrpc_request('/hr_attendance/systray_check_in_out', {})
        self.assertEqual(result, {})

    def test_systray_check_in_out_with_employee(self):
        """ Control case: a user with a linked employee checks in normally. """
        self.assertEqual(self.employee.attendance_state, 'checked_out')
        self.authenticate('user_with_employee', 'user_with_employee')
        result = self.make_jsonrpc_request('/hr_attendance/systray_check_in_out', {})
        self.assertTrue(result)
        self.assertEqual(result['employee_name'], 'employee_with_user')
        self.assertEqual(self.employee.attendance_state, 'checked_in')

    def test_systray_check_in_records_device_with_or_without_tracking(self):
        """The IP address, browser and location are recorded whether location tracking is enabled
        or not: tracking only adds the precise position sent by the device."""
        self.authenticate('user_with_employee', 'user_with_employee')
        chrome = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'}
        position = {'latitude': 50.8466, 'longitude': 4.3528}
        for tracking in (False, True):
            with self.subTest(tracking=tracking), \
                    patch.object(self.registry['base.geocoder'], '_get_localisation', lambda self, latitude, longitude: 'Brussels'):
                self.company.attendance_device_tracking = tracking
                self.env.flush_all()
                self.make_jsonrpc_request('/hr_attendance/systray_check_in_out', position, headers=chrome)
                attendance = self.employee.last_attendance_id
                self.assertRecordValues(attendance, [{
                    'in_location': 'Brussels',
                    'in_ip_address': '127.0.0.1',
                    'in_browser': 'chrome',
                    'in_latitude': 50.8466 if tracking else 0,
                }])
                self.make_jsonrpc_request('/hr_attendance/systray_check_in_out', position, headers=chrome)
                self.assertRecordValues(attendance, [{'out_ip_address': '127.0.0.1', 'out_browser': 'chrome'}])
                # the next check-in can fall in the same second as this one, which would stay the last attendance
                attendance.unlink()

    @freeze_time('2026-06-17 12:00:00')
    def test_month_summary(self):
        """Only the closed attendances of the month count, refused ones count nothing. The overtime
        is the one of the Monthly Hours smart button, split between reviewed and to review."""
        for check_in, check_out, state in [
            (datetime(2026, 5, 29, 8, 0), datetime(2026, 5, 29, 18, 0), 'validated'),  # last month
            (datetime(2026, 6, 1, 8, 0), datetime(2026, 6, 1, 18, 0), 'validated'),  # 10h, +2h
            (datetime(2026, 6, 2, 8, 0), datetime(2026, 6, 2, 17, 30), 'draft'),  # 9.5h, +1.5h
            (datetime(2026, 6, 3, 8, 0), datetime(2026, 6, 3, 16, 0), 'validated'),  # 8h
            (datetime(2026, 6, 4, 8, 0), datetime(2026, 6, 4, 20, 0), 'refused'),
            (datetime(2026, 6, 17, 8, 0), False, 'draft'),  # running: counts once checked out
        ]:
            self.env['hr.attendance'].with_company(self.company).create({
                'employee_id': self.employee.id,
                'check_in': check_in,
                'check_out': check_out,
            }).state = state
        summary = self.employee._get_current_month_attendance_summary()

        self.assertEqual(summary, {
            'month': 6,
            'worked': 27.5,
            'expected': 24.0,
            'overtime': 3.5,
            'overtime_validated': 2.0,
            'overtime_draft': 1.5,
            'is_fully_flexible': False,
        })
        self.assertEqual(summary['overtime'], self.employee.hours_last_month_overtime)
