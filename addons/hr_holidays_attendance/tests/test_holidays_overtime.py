# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo import Command
from odoo.tests import new_test_user, tagged
from odoo.tests.common import HttpCase, TransactionCase


class HrHolidaysOvertimeCommon(TransactionCase):
    """Shared setup for overtime time-rule tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')
        cls.env.company.resource_calendar_id = cls.env['resource.calendar'].create({
            'name': 'Standard 40h/week',
            'attendance_ids': [
                Command.create({'dayofweek': wd, 'hour_from': h, 'hour_to': h + 4})
                for wd in ['0', '1', '2', '3', '4']
                for h in [8, 13]
            ],
        })
        cls.env.company.tz = 'UTC'

        # the time rules see the attendances as Work
        cls.att_wet = cls.env.ref('hr_work_entry.generic_work_entry_type_attendance')
        cls.overtime_wet = cls.env.ref('hr_work_entry.be_work_entry_type_overtime')

        # deactivate all data-file rules so tests are self-contained
        cls.env['hr.time.rule'].search([]).write({'active': False})

        cls.user = new_test_user(
            cls.env,
            login='overtime_user',
            groups='base.group_user,hr_holidays.group_hr_holidays_employee',
        )
        cls.employee = cls.env['hr.employee'].create({
            'name': 'OT Test Employee',
            'user_id': cls.user.id,
            'tz': 'UTC',
            'work_entry_source': 'attendance',
            'date_version': '2020-01-01',
            'contract_date_start': '2020-01-01',
            'wage': 3500,
        })

        # daily schedule rule — applies all hours, all days (timing 0-24, all weekdays True by default)
        cls.daily_rule = cls.env['hr.time.rule'].create({
            'name': 'Daily OT Rule',
            'working_hours_mode': 'schedule_day',
            'work_entry_type_id': cls.overtime_wet.id,
            'condition_work_entry_type_ids': [Command.set([cls.att_wet.id])],
        })

    def _output_atts(self, employee, rule=None):
        domain = [
            ('employee_id', '=', employee.id),
            ('attendance_id', '!=', False),
            ('time_rule_id', '!=', False),
        ]
        if rule:
            domain.append(('time_rule_id', '=', rule.id))
        return self.env['hr.leave'].search(domain)

    def _output_hours(self, atts):
        return sum((a.date_to - a.date_from).total_seconds() / 3600 for a in atts)

    def new_attendance(self, check_in, check_out):
        return self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': check_in,
            'check_out': check_out,
        })


@tagged('-at_install', 'post_install', 'holidays_attendance')
class TestHolidaysOvertimeKiosk(HrHolidaysOvertimeCommon, HttpCase):

    def test_employee_kiosk_total_overtime(self):
        """Kiosk endpoint reports the total_overtime of the employee: worked - expected hours.

        Two weekend attendances of 9h each = 18h of overtime (schedule has 0h on Sat/Sun).
        """
        # Jan 2 (Sat) and Jan 3 (Sun) 2021 — 0h scheduled → all hours are overtime
        self.new_attendance(
            check_in=datetime(2021, 1, 2, 8),
            check_out=datetime(2021, 1, 2, 17),
        )
        self.new_attendance(
            check_in=datetime(2021, 1, 3, 8),
            check_out=datetime(2021, 1, 3, 17),
        )
        self.assertAlmostEqual(self.employee.total_overtime, 18, places=1,
                               msg="9h × 2 weekend days = 18h overtime")

        token = self.employee.company_id.attendance_kiosk_key
        response = self.make_jsonrpc_request(
            '/hr_attendance/attendance_employee_data',
            {'token': token, 'employee_id': self.employee.id},
        )
        self.assertAlmostEqual(
            response.get('total_overtime'),
            18.0,
            places=1,
            msg="Kiosk should show total_overtime matching the overtime of the attendances",
        )
        admin = self.env.ref('base.user_admin')
        admin.group_ids |= (
            self.env.ref('hr_attendance.group_hr_attendance_manager')
            | self.env.ref('hr_holidays.group_hr_holidays_user')
        )
        self.env['ir.ui.menu'].with_user(admin)._load_menus_blacklist()
