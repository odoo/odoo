# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime

from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestHrAttendanceTours(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'attendance_validation': 'exception_validation',
            'attendance_validation_tolerance': 15,
            'resource_calendar_id': cls.env['resource.calendar'].create({
                'name': '40h/week',
                'attendance_ids': [
                    (0, 0, {'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                    for wd in ['0', '1', '2', '3', '4']
                    for h in [8, 13]
                ],
            }).id,
        })

    def _create_kiosk_attendances(self, employee, *spans):
        return self.env['hr.attendance'].create([{
            'employee_id': employee.id,
            'check_in': datetime(2024, 1, 1, *start),  # Monday, 8-12 and 13-17 expected
            'check_out': datetime(2024, 1, 1, *stop),
            'in_mode': 'kiosk',
            'out_mode': 'kiosk',
        } for start, stop in spans])

    def test_review_tour(self):
        att_manager = new_test_user(self.env, login='att_manager', groups='base.group_user,hr_attendance.group_hr_attendance_user')

        def kiosk_day(name, *spans):
            employee = self.env['hr.employee'].create({'name': f'Tour {name} Employee', 'tz': 'UTC'})
            return self._create_kiosk_attendances(employee, *spans)

        # Monday, 8-12 and 13-17 expected, 15 minutes of tolerance
        regular = kiosk_day('Regular', ((8, 0), (12, 0)), ((13, 0), (17, 0)))
        late = kiosk_day('Late', ((9, 0), (12, 0)), ((13, 0), (18, 0)))
        early = kiosk_day('Early', ((7, 0), (12, 0)), ((13, 0), (16, 0)))
        overtime = kiosk_day('Overtime', ((8, 0), (12, 0)), ((13, 0), (18, 0)))
        undertime = kiosk_day('Undertime', ((8, 0), (11, 0)), ((13, 0), (17, 0)))
        no_check_out, _at_work = self.env['hr.attendance'].create([{
            'employee_id': self.env['hr.employee'].create({'name': f'Tour {name} Employee', 'tz': 'UTC'}).id,
            'check_in': datetime(2024, 1, 1, 8),
            'check_out': check_out,
            'in_mode': 'kiosk',
            'out_mode': out_mode,
        } for name, check_out, out_mode in [
            ('No Check-Out', datetime(2024, 1, 1, 12), 'auto_check_out'),
            ('At Work', False, 'kiosk'),
        ]])
        self.assertRecordValues(regular | late[0] | early[1] | overtime[1] | undertime[1] | no_check_out, [
            {'state': 'validated', 'has_issue': False},
            {'state': 'validated', 'has_issue': False},
            {'state': 'draft', 'has_issue': True},
            {'state': 'draft', 'has_issue': True},
            {'state': 'draft', 'has_issue': True},
            {'state': 'draft', 'has_issue': True},
            {'state': 'draft', 'has_issue': True},  # Because of the undertime.
        ])
        self.assertRecordValues(late[0] | early[1] | overtime[1] | undertime[1], [
            {'is_late_check_in': True, 'is_early_check_out': False, 'overtime_hours': 0.0},
            {'is_late_check_in': False, 'is_early_check_out': True, 'overtime_hours': 0.0},
            {'is_late_check_in': False, 'is_early_check_out': False, 'overtime_hours': 1.0},
            {'is_late_check_in': False, 'is_early_check_out': False, 'overtime_hours': -1.0},
        ])

        Attendance = self.env['hr.attendance'].with_user(att_manager)
        home_action = Attendance._get_home_action()
        self.assertEqual(home_action['name'], 'Overview')

        to_review_action = Attendance._get_to_review_action()
        self.assertEqual(to_review_action['name'], 'To Review')
        self.assertEqual(to_review_action['context'], {'search_default_state_draft': 1})

        # Verify dashboard counters and filter domains match all review exceptions
        dashboard = Attendance.get_attendance_dashboard_data([])
        for counter in ('to_review', 'at_work', 'no_check_out', 'overtime', 'undertime', 'late_check_in', 'early_check_out'):
            self.assertGreaterEqual(dashboard[counter], 1, f"Expected counter {counter} >= 1")

        to_review_records = Attendance.search([('state', '=', 'draft'), ('check_out', '!=', False)])
        self.assertNotIn(regular[0], to_review_records)
        self.assertNotIn(regular[1], to_review_records)
        self.assertIn(late[0], to_review_records)
        self.assertIn(early[1], to_review_records)
        self.assertIn(overtime[1], to_review_records)
        self.assertIn(undertime[1], to_review_records)
        self.assertIn(no_check_out, to_review_records)

        self.assertIn(_at_work, Attendance.search(['|', ('check_out', '=', False), '&', ('check_in', '<=', 'now'), ('check_out', '>', 'now')]))
        self.assertIn(no_check_out, Attendance.search([('out_mode', '=', 'auto_check_out')]))
        self.assertIn(overtime[1], Attendance.search([('overtime_hours', '>', 0)]))
        self.assertIn(undertime[1], Attendance.search([('overtime_hours', '<', 0)]))
        self.assertIn(late[0], Attendance.search([('is_late_check_in', '=', True)]))

        # Approve the late attendance
        late[0].with_user(att_manager).action_validate()
        self.assertEqual(late[0].state, 'validated')

        # Filter early check-out and refuse the afternoon attendance
        self.assertIn(early[1], Attendance.search([('is_early_check_out', '=', True)]))
        early[1].with_user(att_manager).action_refuse()
        self.assertEqual(early[1].state, 'refused')
        # The morning attendance now ends the day early and stays validated
        self.assertEqual(early[0].state, 'validated')
        self.assertTrue(early[0].is_early_check_out)
        self.assertIn(early[1], Attendance.search([('state', '=', 'refused')]))

        # Reset the refused attendance back to draft (To Review)
        early[1].with_user(att_manager).action_reset_to_draft()
        self.assertIn(early[1], Attendance.search([('state', '=', 'draft'), ('check_out', '!=', False)]))
        self.assertRecordValues(late[0] | early[1], [{'state': 'validated'}, {'state': 'draft'}])

    def test_my_attendance_tour(self):
        user = new_test_user(self.env, login='att_user', groups='base.group_user,hr_attendance.group_hr_attendance_own')
        employee = self.env['hr.employee'].create({'name': 'Tour User', 'tz': 'UTC', 'user_id': user.id})
        morning, afternoon = self._create_kiosk_attendances(employee, ((8, 0), (12, 0)), ((13, 0), (17, 0)))
        self.assertEqual((morning | afternoon).mapped('state'), ['validated', 'validated'])

        Attendance = self.env['hr.attendance'].with_user(user).with_context(my_attendances=True)
        home_action = Attendance._get_home_action()
        self.assertIn(
            home_action['id'],
            (
                self.env.ref('hr_attendance.hr_attendance_my_action').id,
                self.env.ref('hr_attendance.hr_attendance_action_my_attendance').id,
            ),
        )

        # Users without officer rights see neither chatter nor logs notebook on my form view
        my_form_view = self.env.ref('hr_attendance.hr_attendance_my_form_view')
        views = Attendance.get_views([(my_form_view.id, 'form')])
        self.assertNotIn('<chatter', views['views']['form']['arch'])
        self.assertNotIn('<notebook', views['views']['form']['arch'])

        # Edit break_duration on the latest (afternoon) attendance -> moves back to draft (To Review)
        with Form(afternoon.with_user(user).with_context(my_attendances=True), view=my_form_view) as att_form:
            self.assertEqual(att_form.state, 'validated')
            att_form.break_duration = 0.5
        self.assertRecordValues(morning | afternoon, [
            {'state': 'validated', 'break_duration': 0},
            {'state': 'draft', 'break_duration': 0.5},
        ])
