# Part of Odoo. See LICENSE file for full copyright and licensing details.
from ast import literal_eval
from datetime import datetime

from lxml import etree

from odoo.tests import TransactionCase, tagged

from odoo.addons.mail.tests.common import mail_new_test_user


@tagged('post_install', '-at_install')
class TestHrAttendanceReview(TransactionCase):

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

        # Monday, 8-12 and 13-17 expected, 15 minutes of tolerance
        hours_of_employee = {
            'Regular': [(8, 12), (13, 17)],
            'Late': [(9, 12), (13, 18)],
            'Early': [(7, 12), (13, 16)],
            'Overtime': [(8, 12), (13, 18)],
            'Undertime': [(8, 11), (13, 17)],
        }
        employees = cls.env['hr.employee'].create([{'name': name, 'tz': 'UTC'} for name in hours_of_employee])
        attendances = cls.env['hr.attendance'].create([{
            'employee_id': employee.id,
            'check_in': datetime(2024, 1, 1, check_in),
            'check_out': datetime(2024, 1, 1, check_out),
            'in_mode': 'kiosk',
            'out_mode': 'kiosk',
        } for employee, hours in zip(employees, hours_of_employee.values()) for check_in, check_out in hours])
        cls.regular, cls.late, cls.early, cls.overtime, cls.undertime = attendances.grouped('employee_id').values()
        cls.no_check_out, cls.at_work = cls.env['hr.attendance'].create([{
            'employee_id': cls.env['hr.employee'].create({'name': name, 'tz': 'UTC'}).id,
            'check_in': datetime(2024, 1, 1, 8),
            'check_out': check_out,
            'in_mode': 'kiosk',
            'out_mode': out_mode,
        } for name, check_out, out_mode in [
            ('No Check-Out', datetime(2024, 1, 1, 12), 'auto_check_out'),
            ('At Work', False, 'kiosk'),
        ]])
        # leave out the demo attendances, if any
        cls.test_domain = [('employee_id', 'in', (attendances | cls.no_check_out | cls.at_work).employee_id.ids)]

    def test_review_on_create(self):
        """Attendances without an issue are reviewed when created. Those with an issue wait for a manager."""
        self.assertRecordValues(self.regular, [{'state': 'validated', 'has_issue': False}] * 2)
        self.assertRecordValues(self.late[0] | self.early[1] | self.overtime[1] | self.undertime[1], [
            {'state': 'draft', 'is_late_check_in': True, 'is_early_check_out': False, 'overtime_hours': 0.0},
            {'state': 'draft', 'is_late_check_in': False, 'is_early_check_out': True, 'overtime_hours': 0.0},
            {'state': 'draft', 'is_late_check_in': False, 'is_early_check_out': False, 'overtime_hours': 1.0},
            {'state': 'draft', 'is_late_check_in': False, 'is_early_check_out': False, 'overtime_hours': -1.0},
        ])
        # 4 hours instead of 8
        self.assertRecordValues(self.no_check_out, [{'state': 'draft', 'has_issue': True}])

    def test_dashboard_counters(self):
        """The counters above the attendance list, as an attendance manager sees them."""
        manager = mail_new_test_user(self.env, login='att_manager', groups='base.group_user,hr_attendance.group_hr_attendance_user')
        counts = self.env['hr.attendance'].with_user(manager).get_attendance_dashboard_data(self.test_domain)
        self.assertEqual(counts, {
            'to_review': 5, 'at_work': 1, 'late_check_in': 1, 'early_check_out': 1, 'no_check_out': 1,
            'overtime': 1, 'undertime': 2,
        })

    def test_manager_review(self):
        """A manager validates, refuses and resets attendances. A refused attendance is not worked time, so it moves
        the issues of its day to the other attendances."""
        manager = mail_new_test_user(self.env, login='att_manager', groups='base.group_user,hr_attendance.group_hr_attendance_user')
        self.late[0].with_user(manager).action_validate()
        self.assertEqual(self.late[0].state, 'validated')

        self.early[1].with_user(manager).action_refuse()
        self.assertEqual(self.early[1].state, 'refused')
        self.assertFalse(self.early[1].is_early_check_out, "a refused attendance has no issue")
        self.assertTrue(self.early[0].is_early_check_out, "the morning is now the end of the day, before 17:00")
        self.assertEqual(self.early[0].state, 'validated', "a new issue does not send a reviewed attendance back")

        self.early[1].with_user(manager).action_reset_to_draft()
        self.assertEqual(self.early[1].state, 'draft')

    def test_counters_match_their_filters(self):
        """Each counter card applies the search filter of the same name, so both must count the same attendances.
        Their domains are written separately, in Python and in the view."""
        counts = self.env['hr.attendance'].get_attendance_dashboard_data(self.test_domain)
        search_view = self.env.ref('hr_attendance.hr_attendance_view_filter')
        arch = self.env['hr.attendance'].get_views([(search_view.id, 'search')])['views']['search']['arch']
        filter_domains = {node.get('name'): node.get('domain') for node in etree.fromstring(arch).iter('filter')}
        filter_of_counter = {
            'to_review': 'state_draft',
            'at_work': 'nocheckout',
            'late_check_in': 'late_check_in',
            'early_check_out': 'early_check_out',
            'no_check_out': 'auto_check',
            'overtime': 'overtime',
            'undertime': 'undertime',
        }
        for counter, filter_name in filter_of_counter.items():
            filter_domain = literal_eval(filter_domains[filter_name])
            filter_count = self.env['hr.attendance'].search_count(self.test_domain + filter_domain)
            self.assertEqual(filter_count, counts[counter], f"the {counter} counter and the {filter_name} filter")
