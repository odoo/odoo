# Part of Odoo. See LICENSE file for full copyright and licensing details.
from ast import literal_eval
from datetime import datetime

from lxml import etree

from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestHrAttendanceReview(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, no_reset_password=True))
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

    def test_review(self):
        manager = new_test_user(self.env, login='att_manager', groups='base.group_user,hr_attendance.group_hr_attendance_user')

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

        # Each counter toggles the filter of the search view with the name the counter's card gives it (see the
        # AttendanceDashboard cards, pinned by attendance_dashboard.test.js): both count the same attendances.
        Attendance = self.env['hr.attendance'].with_user(manager)
        # the attendances of this test only, as the database may hold demo attendances
        employees = (regular | late | early | overtime | undertime | no_check_out | _at_work).employee_id
        domain = [('employee_id', 'in', employees.ids)]
        counts = Attendance.get_attendance_dashboard_data(domain)
        self.assertEqual(counts, {
            'to_review': 5, 'at_work': 1, 'late_check_in': 1, 'early_check_out': 1, 'no_check_out': 1,
            'overtime': 1, 'undertime': 2,
        })
        search_view = self.env.ref('hr_attendance.hr_attendance_action').search_view_id
        arch = Attendance.get_views([(search_view.id, 'search')])['views']['search']['arch']
        filters = {node.get('name'): node.get('domain') for node in etree.fromstring(arch).iter('filter')}
        for counter, filter_name in [
            ('to_review', 'state_draft'), ('at_work', 'nocheckout'), ('late_check_in', 'late_check_in'),
            ('early_check_out', 'early_check_out'), ('no_check_out', 'auto_check'), ('overtime', 'overtime'),
            ('undertime', 'undertime'),
        ]:
            filter_domain = literal_eval(filters[filter_name])
            self.assertEqual(Attendance.search_count(domain + filter_domain), counts[counter], filter_name)

        late[0].with_user(manager).action_validate()
        early[1].with_user(manager).action_refuse()
        self.assertRecordValues(early, [
            {'state': 'validated', 'is_early_check_out': True},  # the morning now ends the day early
            {'state': 'refused', 'is_early_check_out': False},
        ])
        early[1].with_user(manager).action_reset_to_draft()
        self.assertRecordValues(late[0] | early[1], [{'state': 'validated'}, {'state': 'draft'}])

    def test_my_attendance_edit(self):
        user = new_test_user(self.env, login='att_user', groups='base.group_user,hr_attendance.group_hr_attendance_own')
        employee = self.env['hr.employee'].create({'name': 'Tour User', 'tz': 'UTC', 'user_id': user.id})
        morning, afternoon = self._create_kiosk_attendances(employee, ((8, 0), (12, 0)), ((13, 0), (17, 0)))
        self.assertEqual((morning | afternoon).mapped('state'), ['validated', 'validated'])

        my_form = self.env.ref('hr_attendance.hr_attendance_my_form_view')
        arch = afternoon.with_user(user).get_views([(my_form.id, 'form')])['views']['form']['arch']
        self.assertNotIn('<chatter', arch, "Users see neither the chatter nor the logs")
        self.assertNotIn('<notebook', arch)
        with Form(afternoon.with_user(user), view=my_form) as form:
            form.break_duration = 0.5
        self.assertRecordValues(morning | afternoon, [
            {'state': 'validated', 'break_duration': 0},
            {'state': 'draft', 'break_duration': 0.5},
        ])
