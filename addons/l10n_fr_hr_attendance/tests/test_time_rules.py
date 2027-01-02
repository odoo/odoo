# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime, time, timedelta

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'time_rule_pipeline')
class TestL10nFrTimeRules(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['hr.time.rule'].search([]).write({'active': False})
        cls.rule = cls.env['hr.time.rule'].create({
            'name': 'Schedule Overtime (Pipeline Test)',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'work_entry_type_id': cls.env['hr.work.entry.type'].create({
                'name': 'Pipeline Test Overtime', 'code': 'OT_PIPELINE_TEST'}).id,
            'condition_work_entry_type_ids': [(4, cls.env.company._get_default_attendance_work_entry_type().id)],
        })
        # employee with a schedule (default company calendar, Mon-Fri 8-17)
        cls.employee_scheduled = cls.env['hr.employee'].create({
            'name': 'Scheduled Employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'wage': 3000,
        })

    def test_france_weekly_overtime_counts_paid_leave(self):
        """The paid leave of the week counts toward the 35 hours of the French weekly overtime (Cass. soc.
        10/09/2025 n° 23-14.455) without being reclassified: 8 hours of paid leave on Monday and 38 hours worked
        from Tuesday to Friday give 11 overtime hours, 8 at 25% and 3 at 50% (3 hours at 25% if the leave did not
        count). A public holiday inside the leave (company-wide or given to the employee) is not counted unless its
        type is added to the rule."""
        rule_25 = self.env.ref('hr_work_entry.hr_time_rule_l10n_fr_overtime_25')
        rule_50 = self.env.ref('hr_work_entry.hr_time_rule_l10n_fr_overtime_50')
        legal_leave = self.env.ref('hr_work_entry.fr_work_entry_type_legal_leave')
        self.assertEqual(rule_25.threshold_work_entry_type_ids, legal_leave)
        self.rule.active = False
        att_type = self.env.company._get_default_attendance_work_entry_type()
        (rule_25 | rule_50).write({'active': True, 'employee_domain': '[]', 'country_id': False})
        rule_25.condition_work_entry_type_ids |= att_type
        employee = self.employee_scheduled
        calendar = employee.resource_calendar_id
        public_holiday = self.env['hr.work.entry.type'].create({'name': 'Pipeline Test Public Holiday', 'code': 'PH_PIPELINE_TEST'})

        def leave(day_from, day_to, work_entry_type, resource=True):
            return self.env['resource.calendar.leaves'].create({
                'name': work_entry_type.name,
                'resource_id': employee.resource_id.id if resource else False,
                'calendar_id': calendar.id,
                'date_from': datetime.combine(day_from, time.min),
                'date_to': datetime.combine(day_to, time(23, 59, 59)),
                'work_entry_type_id': work_entry_type.id,
            })

        def overtime_hours(monday, days, check_in, check_out):
            self.env['hr.attendance'].create([{
                'employee_id': employee.id,
                'check_in': datetime.combine(monday + timedelta(days=day), check_in),
                'check_out': datetime.combine(monday + timedelta(days=day), check_out),
            } for day in days])
            outputs = self.env['hr.attendance'].search([
                ('employee_id', '=', employee.id),
                ('time_rule_id', '!=', False),
                ('check_in', '>=', datetime.combine(monday, time.min)),
                ('check_in', '<', datetime.combine(monday + timedelta(days=7), time.min)),
            ])
            hours = {}
            for output in outputs:
                hours[output.work_entry_type_id] = hours.get(output.work_entry_type_id, 0.0) + output.worked_hours
            return (round(hours.get(rule_25.work_entry_type_id, 0.0), 2), round(hours.get(rule_50.work_entry_type_id, 0.0), 2))

        # Monday 8 June 2026: paid leave (8 scheduled hours), 9.5 hours a day from Tuesday to Friday
        leave(date(2026, 6, 8), date(2026, 6, 8), legal_leave)
        self.assertEqual(overtime_hours(date(2026, 6, 8), range(1, 5), time(8, 0), time(17, 30)), (8.0, 3.0))
        # Same week without counted absence (1 June 2026): only the 38 hours worked count
        rule_25.threshold_work_entry_type_ids = False
        leave(date(2026, 6, 1), date(2026, 6, 1), legal_leave)
        self.assertEqual(overtime_hours(date(2026, 6, 1), range(1, 5), time(8, 0), time(17, 30)), (3.0, 0.0))
        rule_25.threshold_work_entry_type_ids = legal_leave
        # Paid leave Monday 15 and Tuesday 16 June 2026, Monday being a public holiday (not counted), 12 hours a day
        # from Wednesday to Friday: 36 + 8 = 44 hours -> 8 hours at 25% and 1 at 50%
        leave(date(2026, 6, 15), date(2026, 6, 16), legal_leave)
        leave(date(2026, 6, 15), date(2026, 6, 15), public_holiday, resource=False)
        self.assertEqual(overtime_hours(date(2026, 6, 15), range(2, 5), time(6, 0), time(18, 0)), (8.0, 1.0))
        # Same week with a company agreement counting the public holidays (22 June 2026): 52 hours -> 8 hours at 25%
        # and 9 at 50%
        rule_25.threshold_work_entry_type_ids |= public_holiday
        leave(date(2026, 6, 22), date(2026, 6, 23), legal_leave)
        leave(date(2026, 6, 22), date(2026, 6, 22), public_holiday, resource=False)
        self.assertEqual(overtime_hours(date(2026, 6, 22), range(2, 5), time(6, 0), time(18, 0)), (8.0, 9.0))
        # An employee's own public holiday (e.g. the Alsace-Moselle holidays, given per employee) inside the paid leave
        # is not counted either (29 June 2026: 36 + 8 = 44 hours -> 8 hours at 25% and 1 at 50%), unless its type is
        # counted (6 July 2026: 52 hours -> 8 hours at 25% and 9 at 50%)
        rule_25.threshold_work_entry_type_ids = legal_leave
        leave(date(2026, 6, 29), date(2026, 6, 30), legal_leave)
        leave(date(2026, 6, 29), date(2026, 6, 29), public_holiday)
        self.assertEqual(overtime_hours(date(2026, 6, 29), range(2, 5), time(6, 0), time(18, 0)), (8.0, 1.0))
        rule_25.threshold_work_entry_type_ids |= public_holiday
        leave(date(2026, 7, 6), date(2026, 7, 7), legal_leave)
        leave(date(2026, 7, 6), date(2026, 7, 6), public_holiday)
        self.assertEqual(overtime_hours(date(2026, 7, 6), range(2, 5), time(6, 0), time(18, 0)), (8.0, 9.0))
        rule_25.threshold_work_entry_type_ids = legal_leave
        # A rule based on the schedule already leaves the absences out of its expected hours: nothing counted twice
        self.rule.threshold_work_entry_type_ids = legal_leave
        work_intervals = self.rule._get_work_intervals(employee, datetime(2026, 6, 8), datetime(2026, 6, 14))
        self.assertFalse(self.rule._get_counted_absence_intervals(employee, datetime(2026, 6, 8), datetime(2026, 6, 14), work_intervals))
        self.assertTrue(rule_25._get_counted_absence_intervals(employee, datetime(2026, 6, 8), datetime(2026, 6, 14), work_intervals)[employee])
