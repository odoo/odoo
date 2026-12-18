# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from datetime import timedelta
from unittest.mock import patch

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
        cls.company_A = cls.env['res.company'].create({'name': 'company_A'})
        cls.company_B = cls.env['res.company'].create({'name': 'company_B'})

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

    def test_employee_count_kiosk(self):
        """The kiosk page renders the kiosk company name and its per-department employee count."""
        # the mock need to return a None value which can be converted into a Reponse object
        with patch.object(Request, "render", return_value=None) as render:
            self.url_open(self.company_B.attendance_kiosk_url)

        render.assert_called_once()
        _template, kiosk_info = render.call_args[0]
        kiosk_info = kiosk_info['kiosk_backend_info']
        self.assertEqual(kiosk_info['company_name'], 'company_B')
        self.assertEqual(kiosk_info['departments'][0]['count'], 1)

    def test_employee_infos_on_kiosk(self):
        """The kiosk employees_infos route returns employees matching a department and name domain."""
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
        """Kiosk break update needs a valid token, PIN or barcode and the employee's own attendance."""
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
        """Kiosk break update is refused on older or open attendances and fails when too long."""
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

    def test_update_break_duration_validated_attendance(self):
        """
        Test that a break entered at the kiosk is saved on an attendance already validated at
        check-out, and that the attendance gets the state of the validation policy again.
        """
        # manual approval: back to draft
        attendance = self._create_checked_out_attendance()
        attendance.with_context(skip_time_rules=True).write({'state': 'validated'})
        result = self._update_break(employee_id=self.employee_A.id, attendance_id=attendance.id, break_duration=0.5)
        self.assertTrue(result['attendance'])
        self.assertRecordValues(attendance, [{'break_duration': 0.5, 'worked_hours': 0.5, 'state': 'draft'}])

        # automatic approval (default): stays validated
        self.company_B.attendance_validation = 'no_validation'
        attendance.unlink()
        attendance = self._create_checked_out_attendance()
        self.assertEqual(attendance.state, 'validated')
        result = self._update_break(employee_id=self.employee_A.id, attendance_id=attendance.id, break_duration=0.5)
        self.assertTrue(result['attendance'])
        self.assertRecordValues(attendance, [{'break_duration': 0.5, 'worked_hours': 0.5, 'state': 'validated'}])

        # approval outside tolerance, within tolerance: validated again
        self.company_B.write({'attendance_validation': 'tolerance_validation', 'attendance_validation_tolerance': 24})
        attendance.unlink()
        attendance = self._create_checked_out_attendance()
        self.assertEqual(attendance.state, 'validated')
        result = self._update_break(employee_id=self.employee_A.id, attendance_id=attendance.id, break_duration=0.5)
        self.assertTrue(result['attendance'])
        self.assertRecordValues(attendance, [{'break_duration': 0.5, 'worked_hours': 0.5, 'state': 'validated'}])

    def test_update_break_duration_does_not_change_refused_attendance(self):
        """Kiosk break update leaves a refused attendance unchanged."""
        attendance = self._create_checked_out_attendance()
        attendance.with_context(skip_time_rules=True).write({'state': 'refused'})

        result = self._update_break(
            employee_id=self.employee_A.id,
            attendance_id=attendance.id,
            break_duration=0.5,
        )

        self.assertFalse(result)
        self.assertFalse(attendance.break_duration)

    def test_kiosk_check_in_time_type_of_employee_company(self):
        """ The attendance created by the kiosk of a company has the time type of that company,
        and not the one of the company of the public user """
        work_type_a, work_type_b = self.env['hr.work.entry.type'].create([{
            'name': f'Attendance {company.name}',
            'code': f'ATT_{company.name}',
            'count_as': 'working_time',
        } for company in (self.company_A, self.company_B)])
        self.company_A.attendance_work_entry_type_id = work_type_a
        self.company_B.attendance_work_entry_type_id = work_type_b
        self.make_jsonrpc_request('/hr_attendance/manual_selection', {
            'token': self.company_B.attendance_kiosk_key,
            'employee_id': self.employee_A.id,
            'pin_code': '1234',
        })
        attendance = self.env['hr.attendance'].search([('employee_id', '=', self.employee_A.id)])
        self.assertEqual(attendance.work_entry_type_id, work_type_b)

    def test_set_settings_writes_token_company(self):
        """Kiosk set_settings writes the mode on the company of the token, not on the user's main company."""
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
