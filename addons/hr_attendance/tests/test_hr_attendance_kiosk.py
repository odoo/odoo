# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.http.requestlib import Request
from odoo.tests.common import HttpCase, JsonRpcException, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install', 'hr_attendance_overtime')
class TestHrAttendanceKiosk(HttpCase):
    """ Tests for kiosk """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')
        cls.company_A = cls.add_class_company('base.test_company', {'name': 'company_A', 'country_id': cls.env.ref('base.us').id})
        cls.company_B = cls.add_class_company('base.test_company_with_branch', {'name': 'company_B', 'country_id': cls.env.ref('base.us').id})

        cls.department_A = cls.env['hr.department'].create({'name': 'department_A', 'company_id': cls.company_B.id})

        cls.employee_A = cls.env['hr.employee'].create({
            'name': 'employee_A',
            'company_id': cls.company_B.id,
            'department_id': cls.department_A.id,
            'barcode': 'EMPLOYEEA123',
            'pin': '1234',
        })
        cls.employee_B = cls.env['hr.employee'].create({
            'name': 'employee_B',
            'company_id': cls.company_A.id,
            'department_id': cls.department_A.id,
        })
        cls.company_B.attendance_break_management = True
        cls.company_B.attendance_validation = 'manual_validation'

    def _create_checked_out_attendance(self, employee=None):
        employee = employee or self.employee_A
        now = fields.Datetime.now()
        return self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': now - timedelta(hours=2),
            'check_out': now - timedelta(hours=1),
        })

    def _update_break(self, **params):
        return self.make_jsonrpc_request('/hr_attendance/update_break_duration', {
            'token': self.company_B.attendance_kiosk_key,
            **params,
        })


    def test_employee_infos_on_kiosk(self):
        with patch.object(Request, "render", return_value=None) as render:
            self.url_open(self.company_B.attendance_kiosk_url)
        _template, kiosk_info = render.call_args[0]

        kiosk_info = kiosk_info['kiosk_backend_info']
        token = kiosk_info.get('token')
        domain = ['&', ('department_id', '=', self.department_A.id), ('name', 'ilike', 'employee')]

        # search the employee with department
        response = self.url_open(
            url='/hr_attendance/employees_infos',
            data=json.dumps({
                'params': {
                    'token': token,
                    'limit': 10,
                    'offset': 0,
                    'domain': domain,
                },
            }),
            headers={'Content-Type': 'application/json'},
        )
        result = json.loads(response.content).get('result')
        self.assertTrue(result['records'])

    def test_update_break_duration_checks_identification_and_attendance(self):
        attendance = self._create_checked_out_attendance()
        self.company_B.attendance_kiosk_use_pin = True

        self.assertFalse(self._update_break(
            employee_id=self.employee_A.id,
            pin_code='wrong',
            attendance_id=attendance.id,
            break_duration=0.5,
        ))
        self.assertFalse(self._update_break(
            employee_id=self.employee_B.id,
            attendance_id=attendance.id,
            break_duration=0.5,
        ))
        self.assertFalse(self.make_jsonrpc_request('/hr_attendance/update_break_duration', {
            'token': 'invalid',
            'barcode': self.employee_A.barcode,
            'attendance_id': attendance.id,
            'break_duration': 0.5,
        }))
        result = self._update_break(
            barcode=self.employee_A.barcode,
            attendance_id=attendance.id,
            break_duration=0.5,
        )
        self.assertTrue(result['attendance'])
        self.assertEqual(attendance.break_duration, 0.5)

    def test_update_break_duration_only_updates_last_closed_attendance(self):
        previous_attendance = self._create_checked_out_attendance()
        now = fields.Datetime.now()
        latest_attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee_A.id,
            'check_in': now - timedelta(minutes=30),
        })

        self.assertFalse(self._update_break(
            employee_id=self.employee_A.id,
            attendance_id=previous_attendance.id,
            break_duration=0.5,
        ))
        self.assertFalse(self._update_break(
            employee_id=self.employee_A.id,
            attendance_id=latest_attendance.id,
            break_duration=0.5,
        ))
        latest_attendance.check_out = now
        with self.assertRaises(JsonRpcException), mute_logger('odoo.http'):
            self._update_break(
                employee_id=self.employee_A.id,
                attendance_id=latest_attendance.id,
                break_duration=1,
            )


    def test_update_break_duration_does_not_change_refused_attendance(self):
        attendance = self._create_checked_out_attendance()
        attendance.with_context(skip_time_rules=True).write({'state': 'refused'})

        result = self._update_break(
            employee_id=self.employee_A.id,
            attendance_id=attendance.id,
            break_duration=0.5,
        )

        self.assertFalse(result)
        self.assertFalse(attendance.break_duration)

    def test_set_settings_writes_token_company(self):
        admin = self.env.ref('base.user_admin')
        admin.company_ids |= self.company_B
        main_company = admin.company_id
        main_company.attendance_kiosk_mode = 'barcode_manual'
        self.company_B.attendance_kiosk_mode = 'barcode_manual'
        self.authenticate('admin', 'admin')
        self.make_jsonrpc_request('/hr_attendance/set_settings', {
            'token': self.company_B.attendance_kiosk_key,
            'mode': 'manual',
        })
        self.env.invalidate_all()
        self.assertEqual(self.company_B.attendance_kiosk_mode, 'manual')
        self.assertEqual(main_company.attendance_kiosk_mode, 'barcode_manual')

    def _setup_systray(self):
        self.company = self.add_company('base.test_company', {'name': 'systray_company', 'country_id': self.env.ref('base.us').id})
        self.user_with_employee = self.env['res.users'].create({
            'name': 'user_with_employee',
            'login': 'user_with_employee',
            'password': 'user_with_employee',
            'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        self.employee = self.env['hr.employee'].create({
            'name': 'employee_with_user',
            'company_id': self.company.id,
            'user_id': self.user_with_employee.id,
        })
        self.user_without_employee = self.env['res.users'].create({
            'name': 'user_without_employee',
            'login': 'user_without_employee',
            'password': 'user_without_employee',
            'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })

    def test_systray_check_in_out_without_employee(self):
        """ A user without a linked employee must not trigger a 500 (singleton
        ValueError); the route returns gracefully with an empty payload. """
        self._setup_systray()
        self.assertFalse(self.user_without_employee.employee_id)
        self.authenticate('user_without_employee', 'user_without_employee')
        result = self.make_jsonrpc_request('/hr_attendance/systray_check_in_out', {})
        self.assertEqual(result, {})

        # Cover hr_attendance/models/ir_http.py (lazy_session_info with and without employee)
        info_with = self.env['ir.http'].with_user(self.user_with_employee).lazy_session_info()
        self.assertIn('attendance_state', info_with)
        info_without = self.env['ir.http'].with_user(self.user_without_employee).lazy_session_info()
        self.assertNotIn('attendance_state', info_without)

        # Cover hr_attendance/models/ir_websocket.py (_build_bus_channel_list)
        mock_wsrequest = MagicMock()
        mock_wsrequest.session.uid = self.user_with_employee.id
        with patch("odoo.addons.bus.models.ir_websocket.wsrequest", new=mock_wsrequest):
            ws = self.env['ir.websocket'].with_user(self.user_with_employee)
            channels = ws._build_bus_channel_list(['other_channel', f'hr.employee_{self.employee.id}'])
            self.assertIn(self.employee, channels)
            ws._build_bus_channel_list([])

        # Cover hr_attendance/models/hr_employee.py (_compute_hours_last_month attendance filter lambda)
        now = datetime.now().replace(microsecond=0)
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': now - timedelta(hours=2),
            'check_out': now - timedelta(hours=1),
        })
        self.employee.invalidate_recordset(['hours_last_month'])
        self.assertGreaterEqual(self.employee.hours_last_month, 0.0)
