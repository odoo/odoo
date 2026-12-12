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
