# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from odoo.tests import tagged, TransactionCase


@tagged('post_install', '-at_install', 'time_rule_pipeline')
class TestHrAttendanceAutomaticRules(TransactionCase):
    """The automatic schedule rule of a country (``l10n_xx_time_rule_employee_schedule``) writes the
    hours worked beyond the schedule as time off of the overtime type of the country."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        belgium = cls.env.ref('base.be')
        cls.env.company.country_id = belgium
        cls.env.company.partner_id.country_id = belgium

        # isolate the automatic rule of Belgium from the other time rules
        cls.env['hr.time.rule'].search([]).write({'active': False})
        cls.be_rule = cls.env.ref('hr_work_entry.l10n_be_time_rule_employee_schedule')
        cls.be_rule.active = True
        cls.overtime_wet = cls.env.ref('hr_work_entry.be_work_entry_type_overtime')

        cls.calendar_40h = cls.env['resource.calendar'].create({
            'name': 'Standard 40h/week',
            'calendar_type': 'fixed',
            'attendance_ids': [
                (0, 0, {
                    'dayofweek': weekday,
                    'hour_from': hour,
                    'hour_to': hour + 4,
                })
                for weekday in ['0', '1', '2', '3', '4']
                for hour in [8, 13]
            ],
        })
        cls.env.company.resource_calendar_id = cls.calendar_40h

        # the attendances end before today, so that the rules run when they are created
        cls.belgian_emp = cls.env['hr.employee'].create({
            'name': 'Richard',
            'tz': 'UTC',
            'country_id': belgium.id,
            'wage': 5000.0,
            'work_entry_source': 'attendance',
            'date_version': date(2025, 10, 27),
            'contract_date_start': date(2025, 10, 27),
            'resource_calendar_id': cls.calendar_40h.id,
        })

    def _create_attendance(self, check_in, check_out):
        return self.env['hr.attendance'].create({
            'employee_id': self.belgian_emp.id,
            'check_in': check_in,
            'check_out': check_out,
        })

    def _get_outputs(self):
        return self.env['hr.leave'].search([
            ('employee_id', '=', self.belgian_emp.id),
            ('time_rule_id', '!=', False),
        ], order='date_from')

    def test_automatic_overtime_rule(self):
        """Fixed calendar (40h/week, 8h/day): working 10h gives 2h of overtime, the attendance is kept."""
        # Monday Nov 3, 2025: 08:00 to 18:00 (10h)
        attendance = self._create_attendance(
            datetime(2025, 11, 3, 8, 0, 0),
            datetime(2025, 11, 3, 18, 0, 0),
        )
        self.assertAlmostEqual(attendance.worked_hours, 10.0)

        overtime = self._get_outputs()
        self.assertRecordValues(overtime, [{
            'work_entry_type_id': self.overtime_wet.id,
            'time_rule_id': self.be_rule.id,
            'attendance_id': attendance.id,
            'date_from': datetime(2025, 11, 3, 16, 0, 0),
            'date_to': datetime(2025, 11, 3, 18, 0, 0),
        }])

    def test_no_overtime_within_schedule(self):
        """Fixed calendar (40h/week, 8h/day): working the 8h of the schedule gives no overtime."""
        self._create_attendance(
            datetime(2025, 11, 3, 8, 0, 0),
            datetime(2025, 11, 3, 16, 0, 0),
        )
        self.assertFalse(self._get_outputs())

    def test_automatic_overtime_rule_fully_flexible_calendar(self):
        """Fully flexible calendar (undefined, 0h/w): _is_fully_flexible() is True.

        The employee has no baseline schedule, so the rule is skipped and no overtime is created.
        """
        calendar = self.env['resource.calendar'].create({
            'name': 'Fully Flexible Calendar (0 h/w)',
            'calendar_type': 'undefined',
            'hours_per_week': 0.0,
            'attendance_ids': [(5, 0, 0)],
        })
        self.belgian_emp.version_id.resource_calendar_id = calendar

        self.assertTrue(self.belgian_emp.version_id._is_flexible())
        self.assertTrue(self.belgian_emp.version_id._is_fully_flexible())

        # Monday Nov 3, 2025: 08:00 to 18:00 (10h)
        attendance = self._create_attendance(
            datetime(2025, 11, 3, 8, 0, 0),
            datetime(2025, 11, 3, 18, 0, 0),
        )
        self.assertAlmostEqual(attendance.worked_hours, 10.0)
        self.assertFalse(self._get_outputs())
