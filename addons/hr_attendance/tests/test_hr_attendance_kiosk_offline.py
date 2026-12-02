# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime, timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.tests.common import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestHrAttendanceKioskOffline(HttpCase):
    """The check-ins/outs made on the kiosk while offline, sent once the connection is back."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({'name': 'Other company'})
        cls.department = cls.env['hr.department'].create({'name': 'Bakery', 'company_id': cls.company.id})
        cls.employee = cls.env['hr.employee'].create({
            'name': 'John Kiosk',
            'company_id': cls.company.id,
            'department_id': cls.department.id,
            'barcode': 'BADGE-JOHN',
            'pin': '1234',
        })
        cls.other_employee = cls.env['hr.employee'].create({
            'name': 'Jane Elsewhere',
            'company_id': cls.other_company.id,
            'barcode': 'BADGE-JANE',
        })

    def _send(self, *check_ins_outs, token=None):
        return self.make_jsonrpc_request('/hr_attendance/kiosk_check_in_out_offline', {
            'token': token or self.company.attendance_kiosk_key,
            'check_ins_outs': [
                {**entry, 'action_date': fields.Datetime.to_string(entry['action_date'])}
                if isinstance(entry, dict) and isinstance(entry.get('action_date'), datetime) else entry
                for entry in check_ins_outs
            ],
        })

    def _badge(self, hour, minute=0, second=0, barcode='BADGE-JOHN'):
        return {'barcode': barcode, 'action_date': datetime(2026, 12, 22, hour, minute, second)}

    @freeze_time('2026-12-22 12:00:00')
    def test_badge_check_in_and_out_deduced(self):
        self.assertEqual(self._send(self._badge(10), self._badge(11)), {'recorded': [True, True]})
        self.assertRecordValues(self.employee.attendance_ids, [{
            'check_in': datetime(2026, 12, 22, 10),
            'check_out': datetime(2026, 12, 22, 11),
            'in_mode': 'kiosk',
            'out_mode': 'kiosk',
        }])

    @freeze_time('2026-12-22 12:00:00')
    def test_deduced_from_the_status_before_the_disconnection(self):
        self.env['hr.attendance'].create({'employee_id': self.employee.id, 'check_in': datetime(2026, 12, 22, 9)})
        self.assertEqual(
            self._send(self._badge(10), self._badge(11), self._badge(11, 30)),
            {'recorded': [True, True, True]},
        )
        self.assertRecordValues(self.employee.attendance_ids.sorted('check_in'), [
            {'check_in': datetime(2026, 12, 22, 9), 'check_out': datetime(2026, 12, 22, 10)},
            {'check_in': datetime(2026, 12, 22, 11), 'check_out': datetime(2026, 12, 22, 11, 30)},
        ])

    @freeze_time('2026-12-22 12:00:00')
    def test_in_the_order_they_were_made(self):
        self.assertEqual(self._send(self._badge(11), self._badge(10)), {'recorded': [True, True]})
        self.assertRecordValues(self.employee.attendance_ids, [{
            'check_in': datetime(2026, 12, 22, 10),
            'check_out': datetime(2026, 12, 22, 11),
        }])

    @freeze_time('2026-12-22 12:00:00')
    def test_manual_selection_checks_the_pin(self):
        self.company.attendance_kiosk_use_pin = True
        wrong_pin = {'employee_id': self.employee.id, 'pin_code': '0000', 'action_date': datetime(2026, 12, 22, 10)}
        pin = {'employee_id': self.employee.id, 'pin_code': '1234', 'action_date': datetime(2026, 12, 22, 10, 30)}
        self.assertEqual(self._send(wrong_pin), {'recorded': [False]})
        self.assertFalse(self.employee.attendance_ids)
        self.assertEqual(self._send(pin), {'recorded': [True]})
        self.assertEqual(self.employee.attendance_state, 'checked_in')

    @freeze_time('2026-12-22 12:00:00')
    def test_manual_selection_without_pin(self):
        self.company.attendance_kiosk_use_pin = False
        self.assertEqual(
            self._send({'employee_id': self.employee.id, 'action_date': datetime(2026, 12, 22, 10)}),
            {'recorded': [True]},
        )

    @freeze_time('2026-12-22 12:00:00')
    def test_employee_of_another_company_is_ignored(self):
        self.company.attendance_kiosk_use_pin = False
        self.assertEqual(
            self._send(
                self._badge(10, barcode='BADGE-JANE'),
                {'employee_id': self.other_employee.id, 'action_date': datetime(2026, 12, 22, 11)},
            ),
            {'recorded': [False, False]},
        )
        self.assertFalse(self.other_employee.attendance_ids)

    @freeze_time('2026-12-22 12:00:00')
    def test_unknown_badge_or_token(self):
        self.assertEqual(self._send(self._badge(10, barcode='UNKNOWN')), {'recorded': [False]})
        self.assertEqual(self._send(self._badge(10), token='wrong-token'), {})
        self.assertFalse(self.employee.attendance_ids)

    @freeze_time('2026-12-22 12:00:00')
    def test_not_recorded_stops_the_next_ones_of_the_employee(self):
        """Once one is not recorded, the next ones would be inverted: the employee stays as
        before the disconnection."""
        self.company.attendance_kiosk_use_pin = True
        other = self.env['hr.employee'].create({'name': 'Other Kiosk', 'barcode': 'BADGE-OTHER'})
        self.assertEqual(self._send(
            self._badge(8),  # older than the 3 hours accepted
            self._badge(10, barcode='BADGE-OTHER'),
            self._badge(10),
            {'employee_id': other.id, 'pin_code': 'wrong', 'action_date': datetime(2026, 12, 22, 11)},
            self._badge(11, 30, barcode='BADGE-OTHER'),
        ), {'recorded': [False, True, False, False, False]})
        self.assertFalse(self.employee.attendance_ids)
        self.assertEqual(self.employee.attendance_state, 'checked_out')
        self.assertRecordValues(other.attendance_ids, [{'check_in': datetime(2026, 12, 22, 10), 'check_out': False}])

    @freeze_time('2026-12-22 12:00:00')
    def test_sent_twice(self):
        # e.g. the connection was lost before the answer: the kiosk sends them again
        self.assertEqual(self._send(self._badge(10), self._badge(11)), {'recorded': [True, True]})
        self.assertEqual(self._send(self._badge(10), self._badge(11)), {'recorded': [False, False]})
        # the badge scanned twice in the same second
        self.assertEqual(self._send(self._badge(11, 15), self._badge(11, 15)), {'recorded': [True, False]})
        self.assertEqual(len(self.employee.attendance_ids), 2)
        self.assertEqual(self.employee.attendance_state, 'checked_in')

    @freeze_time('2026-12-22 12:00:00')
    def test_malformed(self):
        self.assertEqual(
            self._send({'barcode': 'BADGE-JOHN', 'action_date': 'not a date'}, 'not a dict', {'barcode': 'BADGE-JOHN'}),
            {'recorded': [False, False, False]},
        )
        self.assertEqual(self._send(self._badge(10)), {'recorded': [True]})  # in another sync

    @freeze_time('2026-12-22 12:00:00')
    def test_time_in_the_future_is_recorded_as_now(self):
        self._send({'barcode': 'BADGE-JOHN', 'action_date': datetime(2026, 12, 22, 12, 5)})
        self.assertEqual(self.employee.attendance_ids.check_in, datetime(2026, 12, 22, 12))

    def test_employees_kept_for_offline(self):
        self.company.attendance_kiosk_use_pin = True
        result = self.make_jsonrpc_request('/hr_attendance/kiosk_employees_offline', {
            'token': self.company.attendance_kiosk_key,
        })
        self.assertTrue(result['use_pin'])
        john = next(employee for employee in result['employees'] if employee['id'] == self.employee.id)
        self.assertEqual(john, {
            'id': self.employee.id,
            'display_name': 'John Kiosk',
            'job_id': False,
            'department_id': self.department.id,
        })
        self.assertNotIn(self.other_employee.id, [employee['id'] for employee in result['employees']])
        self.assertEqual(
            self.make_jsonrpc_request('/hr_attendance/kiosk_employees_offline', {'token': 'wrong-token'}),
            {},
        )
