# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from freezegun import freeze_time

from odoo.tests import tagged

from .common import HrWorkEntryAttendanceCommon


@tagged('-at_install', 'post_install', 'work_entry_attendance')
class TestWorkentryAttendance(HrWorkEntryAttendanceCommon):


    def test_time_off_of_attendances_is_no_conflict(self):
        """The time off generated from the attendances, the working time of a flexible schedule or
        the time rule outputs of a fixed one, is no time off the attendances overlap."""
        self.env['hr.time.rule'].search([]).write({'active': False})
        self.env['hr.time.rule'].create({
            'name': 'Daily overtime',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'work_entry_type_id': self.env.ref('hr_work_entry.l10n_us_work_entry_type_overtime').id,
            'condition_work_entry_type_ids': [self.env.ref('hr_work_entry.generic_work_entry_type_attendance').id],
        })
        self.richard_emp.version_id.write({
            'resource_calendar_id': self.env['resource.calendar'].create({
                'name': 'Flexible Calendar',
                'calendar_type': 'undefined',
                'attendance_ids': [],
            }).id,
            'work_entry_source': 'attendance',
        })
        day_off = self.env['hr.leave'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.env['hr.work.entry.type'].create({
                'name': 'Day Off',
                'code': 'DAYOFF',
                'count_as': 'absence',
                'requires_allocation': False,
            }).id,
            'request_date_from': date(2021, 9, 14),
            'request_date_to': date(2021, 9, 14),
        })
        day_off.action_approve()
        flexible, overtime, on_day_off = self.env['hr.attendance'].create([{
            'employee_id': self.richard_emp.id,
            'check_in': datetime(2021, 9, 13, 8, 0, 0),
            'check_out': datetime(2021, 9, 13, 16, 0, 0),
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 9, 13, 8, 0, 0),
            'check_out': datetime(2021, 9, 13, 18, 0, 0),
        }, {
            'employee_id': self.employee.id,
            'check_in': datetime(2021, 9, 14, 8, 0, 0),
            'check_out': datetime(2021, 9, 14, 12, 0, 0),
        }])
        self.assertTrue(flexible.related_leave_ids, "the working time of the flexible schedule")
        self.assertTrue(overtime.related_leave_ids, "the overtime above the schedule")
        attendances = flexible | overtime | on_day_off
        self.assertEqual(attendances.mapped('has_time_off_conflict'), [False, False, True])
        self.assertEqual(
            self.env['hr.attendance'].search([('id', 'in', attendances.ids), ('has_time_off_conflict', '=', True)]),
            on_day_off,
        )


    def test_fully_flexible_employee_overlapping_leaves(self):
        """
        Test Fully Flexible employee with overlapping leaves doesn't cause singleton errors.
        """
        fully_flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Fully Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })
        fully_flexible_emp = self.env['hr.employee'].create({
            'name': 'Flexible Employee',
            'date_version': datetime(2025, 6, 1).date(),
            'contract_date_start': datetime(2025, 6, 1).date(),
            'wage': 5000.0,
            'work_entry_source': 'attendance',
            'resource_calendar_id': fully_flexible_calendar.id,
        })

        sick_work_entry_type = self.env['hr.work.entry.type'].search([('code', '=', '013.00')], limit=1)

        self.env['resource.calendar.leaves'].create([
            {
                'name': 'Sick Leave',
                'date_from': datetime(2025, 6, 25),
                'date_to': datetime(2025, 6, 29),
                'resource_id': fully_flexible_emp.resource_id.id,
                'work_entry_type_id': sick_work_entry_type.id,
            },
            {
                'name': 'Public Holiday',
                'date_from': datetime(2025, 6, 27),
                'date_to': datetime(2025, 6, 27, 23, 59, 59),
                'calendar_id': False,
                'work_entry_type_id': self.work_entry_type_leave.id,
            }
        ])

        # This should NOT raise singleton errors
        fully_flexible_emp.generate_work_entries(
            datetime(2025, 6, 25).date(),
            datetime(2025, 6, 29).date()
        )

    def test_timezones(self):
        """ Basic check that timezones do not cause weird behaviors:
            * check that the date range of ``generate_work_entries`` accounts for timezones.
            * check that times are all stored in utc and are not improperly converted
        """
        self.employee.version_id.tz = 'Asia/Tokyo'
        monday_morning_tokyo = datetime(2024, 10, 20, 22, 0, 0)  # 22:00 sunday utc = 7:00 monday tokyo
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': monday_morning_tokyo,
            'check_out': monday_morning_tokyo.replace(day=21, hour=6),  # 15:00
        })
        work_entries_vals = self.version.generate_work_entries(date(2024, 10, 21), date(2024, 10, 21))
        work_entries_vals = [vals for vals in work_entries_vals if vals['date'] >= monday_morning_tokyo.date()]

        self.assertEqual(len(work_entries_vals), 1)
        self.assertEqual(work_entries_vals[0]['date'], date(2024, 10, 21))
        self.assertEqual(work_entries_vals[0]['duration'], 8)

    def test_multiple_attendances_same_day(self):
        """
        Test that multiple attendances on the same day create only one work entry for that day
        with the correct total duration.
        """
        self.env['hr.attendance'].create([
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 9, 15, 8, 0, 0),
                'check_out': datetime(2021, 9, 15, 12, 0, 0),
            },
            {
                'employee_id': self.employee.id,
                'check_in': datetime(2021, 9, 15, 13, 0, 0),
                'check_out': datetime(2021, 9, 15, 17, 0, 0),
            }
        ])

        work_entries_vals = self.version.generate_work_entries(date(2021, 9, 15), date(2021, 9, 15))
        self.assertEqual(len(work_entries_vals), 1)
        self.assertEqual(work_entries_vals[0]['duration'], 8)

    def test_gto_flexible_calendar(self):
        """
        Test when having a public time off and a flexible user has two
        separate attendances in this day: a flexible schedule has no expected
        working days, the public time off gives no work entry.
        """
        start = datetime(2018, 1, 1, 6, 0, 0)
        end = datetime(2018, 1, 1, 18, 0, 0)
        self.env['resource.calendar.leaves'].create({
            'date_from': start,
            'date_to': end,
            'work_entry_type_id': self.work_entry_type_leave.id,
        })

        flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40,
            'hours_per_day': 8,
        })
        self.richard_emp.version_id.write({
            'resource_calendar_id': flexible_calendar.id,
            'work_entry_source': 'attendance',
            'tz': 'Europe/Brussels',
        })

        self.env['hr.attendance'].create([
            {
                'check_in': datetime(2018, 1, 1, 9, 0, 0),
                'check_out': datetime(2018, 1, 1, 11, 0, 0),
                'employee_id': self.richard_emp.id,
            },
            {
                'check_in': datetime(2018, 1, 1, 13, 0, 0),
                'check_out': datetime(2018, 1, 1, 15, 0, 0),
                'employee_id': self.richard_emp.id,
            }
        ])

        work_entries_vals = self.richard_emp.version_ids.generate_work_entries(start.date(), end.date())
        time_off_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'].code == 'LEAVETEST100']
        other_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'].code != 'LEAVETEST100']
        self.assertFalse(time_off_entries)
        self.assertEqual(sum(vals['duration'] for vals in other_entries), 4)
