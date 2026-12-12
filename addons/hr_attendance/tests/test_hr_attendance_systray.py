# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime
from unittest.mock import patch

from odoo.tests.common import HttpCase, freeze_time, tagged


@tagged('post_install', '-at_install')
class TestHrAttendanceSystray(HttpCase):
    """ Tests for the systray check in/out JSON route. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'systray_company', 'country_id': cls.env.ref('base.us').id})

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

    def _check_in_out_offline(self, action, action_date):
        return self.env['hr.attendance'].with_user(self.user_with_employee).check_in_out_offline(action, action_date)

    @freeze_time('2026-12-02 12:00:00')
    def test_systray_offline_check_in_out_route(self):
        """A check-in/out made offline is replayed by the browser through the ORM, as the
        employee, and recorded at the time it was made."""
        self.authenticate('user_with_employee', 'user_with_employee')
        self.make_jsonrpc_request('/web/dataset/call_kw/hr.attendance/check_in_out_offline', {
            'model': 'hr.attendance',
            'method': 'check_in_out_offline',
            'args': ['check_in', '2026-12-02 10:30:00'],
            'kwargs': {'context': {'allowed_company_ids': self.company.ids}},
        })
        self.assertEqual(self.employee.attendance_state, 'checked_in')
        self.assertRecordValues(self.employee.last_attendance_id, [{
            'check_in': datetime(2026, 12, 2, 10, 30),
            'in_mode': 'systray',
        }])

    @freeze_time('2026-12-02 12:00:00')
    def test_systray_offline_check_in_out(self):
        """The check-ins/outs made offline are recorded at their time, in order."""
        self.assertTrue(self._check_in_out_offline('check_in', '2026-12-02 09:00:00'))
        self.assertTrue(self._check_in_out_offline('check_out', '2026-12-02 10:00:00'))
        self.assertTrue(self._check_in_out_offline('check_in', '2026-12-02 10:15:00'))
        attendances = self.env['hr.attendance'].search([('employee_id', '=', self.employee.id)], order='check_in')
        self.assertRecordValues(attendances, [
            {'check_in': datetime(2026, 12, 2, 9), 'check_out': datetime(2026, 12, 2, 10), 'out_mode': 'systray'},
            {'check_in': datetime(2026, 12, 2, 10, 15), 'check_out': False, 'out_mode': False},
        ])

    @freeze_time('2026-12-02 12:00:00')
    def test_systray_offline_check_in_out_resolved_silently(self):
        """The check-ins/outs that cannot be recorded any more are ignored, without error."""
        # older than the delay allowed
        self.assertFalse(self._check_in_out_offline('check_in', '2026-12-02 08:59:59'))
        self.assertEqual(self.employee.attendance_state, 'checked_out')

        self.assertTrue(self._check_in_out_offline('check_in', '2026-12-02 10:00:00'))
        # replayed: already done
        self.assertFalse(self._check_in_out_offline('check_in', '2026-12-02 10:00:00'))
        # before the open attendance
        self.assertFalse(self._check_in_out_offline('check_out', '2026-12-02 09:30:00'))
        self.assertEqual(self.employee.attendance_state, 'checked_in')

        self.assertTrue(self._check_in_out_offline('check_out', '2026-12-02 11:00:00'))
        # before the last attendance, checked out meanwhile
        self.assertFalse(self._check_in_out_offline('check_in', '2026-12-02 10:30:00'))
        self.assertEqual(self.employee.attendance_state, 'checked_out')
        self.assertEqual(len(self.env['hr.attendance'].search([('employee_id', '=', self.employee.id)])), 1)

        # a device clock ahead: recorded now
        self.assertTrue(self._check_in_out_offline('check_in', '2026-12-02 15:00:00'))
        self.assertEqual(self.employee.last_attendance_id.check_in, datetime(2026, 12, 2, 12))

    def test_systray_offline_check_in_out_without_employee(self):
        self.assertFalse(self.env['hr.attendance'].with_user(self.user_without_employee).check_in_out_offline(
            'check_in', '2026-12-02 10:00:00'))
