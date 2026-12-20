# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json

from odoo.tests.common import tagged, HttpCase
from unittest.mock import patch
from odoo.http import Request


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
        })
        cls.employee_B = cls.env['hr.employee'].create({
            'name': 'employee_B',
            'company_id': cls.company_A.id,
            'department_id': cls.department_A.id,
        })

    def test_employee_count_kiosk(self):
        # the mock need to return a None value which can be converted into a Reponse object
        with patch.object(Request, "render", return_value=None) as render:
            self.url_open(self.company_B.attendance_kiosk_url)

        render.assert_called_once()
        _template, kiosk_info = render.call_args[0]
        kiosk_info = kiosk_info['kiosk_backend_info']
        self.assertEqual(kiosk_info['company_name'], 'company_B')
        self.assertEqual(kiosk_info['departments'][0]['count'], 1)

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
                }
            }),
            headers={'Content-Type': 'application/json'},
        )
        result = json.loads(response.content).get('result')
        self.assertTrue(result['records'])

    def test_manual_selection_employee_without_pin(self):
        self.company_B.attendance_kiosk_use_pin = True
        for pin_code in (False, None, ''):
            result = self.make_jsonrpc_request('/hr_attendance/manual_selection', {
                'token': self.company_B.attendance_kiosk_key,
                'employee_id': self.employee_A.id,
                'pin_code': pin_code,
            })
            self.assertEqual(result, {})
        self.assertFalse(self.employee_A.attendance_ids)
