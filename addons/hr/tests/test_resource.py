# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
from datetime import datetime, date, UTC
from zoneinfo import ZoneInfo

from odoo import tools
from odoo.exceptions import AccessError
from odoo.fields import Date, Datetime
from odoo.tests import Form, tagged
from odoo.tests.common import freeze_time
from odoo.tools.date_utils import sum_intervals
from odoo.tools.intervals import Intervals

from odoo.addons.mail.tests.common import mail_new_test_user
from .common import TestHrCommon


class TestResource(TestHrCommon):

    def _setup_resource(self):
        self.calendar_40h, self.calendar_richard, self.calendar_35h = self.env['resource.calendar'].create([
            {'name': 'Default calendar'},
            {'name': 'Calendar of Richard'},
            {
                'name': '35h calendar',
                'attendance_ids': [
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 16}),
                ],
            },
        ])
        self.employee_niv = self.env['hr.employee'].create({
            'name': 'Sharlene Rhodes',
            'departure_date': '2022-06-01',
            'resource_calendar_id': self.calendar_40h.id,
        })
        self.employee_niv_create_date = '2021-01-01 10:00:00'
        self.env.cr.execute("UPDATE hr_employee SET create_date=%s WHERE id=%s",
                           (self.employee_niv_create_date, self.employee_niv.id))
        self.employee.resource_calendar_id = self.calendar_richard
        self.contract_cdd = self.employee.version_id
        self.contract_cdd.write({
            'date_version': Date.to_date('2021-09-01'),
            'contract_date_start': Date.to_date('2021-09-01'),
            'contract_date_end': Date.to_date('2021-10-31'),
            'name': 'First CDD Contract for Richard',
            'resource_calendar_id': self.calendar_35h.id,
            'wage': 5000.0,
            'employee_id': self.employee.id,
        })
        self.contract_cdi_values = {
            'date_version': Date.to_date('2021-11-01'),
            'contract_date_start': Date.to_date('2021-11-01'),
            'contract_date_end': False,
            'name': 'CDI Contract for Richard',
            'resource_calendar_id': self.calendar_richard.id,
            'wage': 5000.0,
            'employee_id': self.employee.id,
        }

    def test_availability_hr_infos_resource(self):
        """ Ensure that all the hr infos needed to display the avatar popover card
            are available on the model resource.resource, even if the employee is archived
        """
        self._setup_resource()
        user = self.env.ref('base.test_user')
        user.write({
            'email': 'test@odoo.perso',
            'phone': '+32488990011',
        })
        department = self.env['hr.department'].create([{
            'name': 'QA',
        }])
        resource = self.env['resource.resource'].create([{
            'name': 'Test resource',
            'user_id': user.id,
        }])
        employee = self.env['hr.employee'].create([{
            'name': 'Test employee',
            'active': False,
            'user_id': user.id,
            'department_id': department.id,
            'work_email': 'test@odoo.pro',
            'work_phone': '+32800100100',
            'resource_id': resource.id,
        }])
        for field in 'email', 'phone':
            self.assertEqual(resource[field], user[field])
        for field in 'department_id', 'work_email', 'work_phone', 'show_hr_icon_display', 'hr_icon_display':
            self.assertEqual(resource[field], employee[field])

    def test_calendars_validity_within_period(self):
        self._setup_resource()
        self.employee.create_version(self.contract_cdi_values)
        tz = ZoneInfo(self.employee.tz)
        calendars = self.employee.resource_id._get_calendars_validity_within_period(
            datetime(2021, 10, 1, tzinfo=tz),
            datetime(2021, 12, 1, tzinfo=tz),
        )
        interval_35h = Intervals([(
            datetime(2021, 10, 1, tzinfo=tz),
            datetime.combine(date(2021, 10, 31), datetime.max.time(), tzinfo=tz),
            self.env['resource.calendar.attendance']
        )])
        interval_40h = Intervals([(
            datetime(2021, 11, 1, tzinfo=tz),
            datetime(2021, 12, 1, tzinfo=tz),
            self.env['resource.calendar.attendance']
        )])

        self.assertEqual(1, len(calendars), "The dict returned by calendars validity should only have 1 entry")
        self.assertEqual(2, len(calendars[self.employee.resource_id.id]), "Jean should only have one calendar")
        richard_entries = calendars[self.employee.resource_id.id]
        for calendar in richard_entries:
            self.assertTrue(calendar in (self.calendar_35h | self.calendar_richard), "Each calendar should be listed")
            if calendar == self.calendar_35h:
                self.assertFalse(richard_entries[calendar] - interval_35h, "Interval 35h should cover all calendar 35h validity")
                self.assertFalse(interval_35h - richard_entries[calendar], "Calendar 35h validity should cover all interval 35h")
            elif calendar == self.calendar_richard:
                self.assertFalse(richard_entries[calendar] - interval_40h, "Interval 40h should cover all calendar 40h validity")
                self.assertFalse(interval_40h - richard_entries[calendar], "Calendar 40h validity should cover all interval 40h")

    def test_multi_contract_attendance(self):
        """ Verify whether retrieving an employee's calendar attendances can
            handle multiple contracts with different calendars.
        """
        self._setup_resource()

        date_from = datetime(2021, 10, 1, tzinfo=UTC)
        date_to = datetime(2021, 11, 30, tzinfo=UTC)

        attendances = self.employee._get_calendar_attendances(date_from, date_to)
        self.assertEqual(21 * 7, attendances['hours'],
            "Attendances should only include running or finished contracts.")

        self.employee.create_version(self.contract_cdi_values)

        attendances = self.employee._get_calendar_attendances(date_from, date_to)
        self.assertEqual(21 * 7 + 21 * 8, attendances['hours'],
            "Attendances should add up multiple contracts with varying work weeks.")

    def test_unusual_days_without_date_to(self):
        """ Without ``date_to``, the unusual days of the single day ``date_from`` are returned. """
        self._setup_resource()
        self.assertEqual(self.employee_niv._get_unusual_days('2026-01-05 00:00:00'), {'2026-01-05': False})
        self.employee_niv.version_id.contract_date_start = date(2026, 1, 1)
        self.assertEqual(self.employee_niv._get_unusual_days('2026-01-10 00:00:00'), {'2026-01-10': True})

    def _setup_calendar_sync(self):
        self.calendar_richard = self.env['resource.calendar'].create({'name': 'Calendar of Richard'})
        self.employee.resource_calendar_id = self.calendar_richard
        self.employee.version_id.date_version = Date.to_date('2015-01-01')
        self.calendar_35h = self.env['resource.calendar'].create({'name': '35h calendar'})
        self.contract_cdd_values = {
            'date_version': Date.to_date('2016-01-01'),
            'date_start': Date.to_date('2016-01-01'),
            'name': 'First CDD Contract for Richard',
            'resource_calendar_id': self.calendar_35h.id,
            'wage': 5000.0,
        }
        self.calendar_fully_flexible = self.env['resource.calendar'].create({
            'name': 'Fully Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })
        self.contract_fully_flexible_values = {
            'date_version': Date.to_date('2017-01-01'),
            'date_start': Date.to_date('2017-01-01'),
            'name': 'Fully Flexible Contract for Richard',
            'resource_calendar_id': self.calendar_fully_flexible.id,
            'wage': 5000.0,
        }

    def test_contract_transfer_leaves(self):

        self._setup_calendar_sync()
        def create_calendar_leave(start, end, resource=None):
            return self.env['resource.calendar.leaves'].create({
                'name': 'leave name',
                'date_from': start,
                'date_to': end,
                'resource_id': resource.id if resource else None,
                'calendar_id': self.employee.resource_calendar_id.id,
                'count_as': 'absence',
            })

        start = Datetime.to_datetime('2015-11-17 07:00:00')
        end = Datetime.to_datetime('2015-11-20 18:00:00')
        leave1 = create_calendar_leave(start, end, resource=self.employee.resource_id)

        start = Datetime.to_datetime('2015-11-25 07:00:00')
        end = Datetime.to_datetime('2015-11-28 18:00:00')
        leave2 = create_calendar_leave(start, end, resource=self.employee.resource_id)

        # global leave
        start = Datetime.to_datetime('2015-11-25 07:00:00')
        end = Datetime.to_datetime('2015-11-28 18:00:00')
        leave3 = create_calendar_leave(start, end)

        self.calendar_richard.transfer_leaves_to(self.calendar_35h, resources=self.employee.resource_id, from_date=Date.to_date('2015-11-21'))

        self.assertEqual(leave1.calendar_id, self.calendar_richard, "It should stay in Richard's calendar")
        self.assertEqual(leave3.calendar_id, self.calendar_richard, "Global leave should stay in original calendar")
        self.assertEqual(leave2.calendar_id, self.calendar_35h, "It should be transferred to the other calendar")

        # Transfer global leaves
        self.calendar_richard.transfer_leaves_to(self.calendar_35h, resources=None, from_date=Date.to_date('2015-11-21'))

        self.assertEqual(leave3.calendar_id, self.calendar_35h, "Global leave should be transfered")

    def test_employee_resource_contract_without_and_with_date_from(self):
        """
        Test setting the resource with an employee contract on resource leave without and with start date.
        """
        self._setup_calendar_sync()
        leave_form = Form(self.env['resource.calendar.leaves'])
        leave_form.date_from = False

        leave_form.resource_id = self.employee.resource_id
        self.assertFalse(leave_form.calendar_id)

        leave_form.date_from = Datetime.to_datetime('2018-01-01 07:00:00')
        self.assertEqual(leave_form.calendar_id, self.employee.version_id.resource_calendar_id)

    def _setup_attendances(self):
        self.env.company.tz = "Europe/Brussels"
        contract_now = self.employee.create_version({
            'wage': 1,
            'contract_date_start': date(2024, 6, 1),
            'date_version': date(2024, 6, 1),
        })
        resource_calendar_half_time = self.env['resource.calendar'].create([{
            'name': "Test Calendar: Half Time",
            'company_id': self.env.company.id,
            'attendance_ids': [(5, 0, 0)] + [(0, 0, {
                'dayofweek': dayofweek,
                'hour_from': hour_from,
                'hour_to': hour_to,
            }) for dayofweek, hour_from, hour_to in [
                ("0", 8.0, 12.0),
                ("0", 13.0, 16.6),
                ("1", 8.0, 12.0),
                ("1", 13.0, 16.6),
                ("2", 8.0, 11.8),
            ]],
        }])
        self.employee.create_version({
            'resource_calendar_id': resource_calendar_half_time.id,
            'contract_date_start': date(2024, 6, 1),
            'contract_date_end': date(2024, 7, 31),
            'wage': 1,
            'date_version': date(2024, 7, 1),
        })
        self.employee.create_version({
            'contract_date_start': date(2024, 8, 1),
            'wage': 1,
            'date_version': date(2024, 9, 1),
        })
        self.employee.resource_calendar_id = contract_now.resource_calendar_id

    def test_incoming_overlapping_contract(self):
        self._setup_attendances()
        tz = ZoneInfo("Europe/Brussels")
        check_in_tz = datetime.combine(datetime(2024, 6, 1), datetime.min.time()).astimezone(tz)
        check_out_tz = datetime.combine(datetime(2024, 6, 30), datetime.max.time()).astimezone(tz)
        intervals = self.employee._get_expected_attendances(check_in_tz, check_out_tz)
        self.assertEqual(len(intervals), 40)

        check_in_tz = datetime.combine(datetime(2024, 7, 1), datetime.min.time()).astimezone(tz)
        check_out_tz = datetime.combine(datetime(2024, 7, 31), datetime.max.time()).astimezone(tz)
        intervals = self.employee._get_expected_attendances(check_in_tz, check_out_tz)
        self.assertEqual(len(intervals), 25)

        check_in_tz = datetime.combine(datetime(2024, 8, 1), datetime.min.time()).astimezone(tz)
        check_out_tz = datetime.combine(datetime(2024, 8, 31), datetime.max.time()).astimezone(tz)
        intervals = self.employee._get_expected_attendances(check_in_tz, check_out_tz)
        self.assertEqual(len(intervals), 20)

    def _setup_emp_public(self):
        self.res_users_without_hr_right = mail_new_test_user(
            self.env,
            email='nhr@example.com',
            login='nhr',
            groups='base.group_user,base.group_partner_manager',
            name='No HR Right',
        )

    def test_access_search_on_users_department(self):
        self._setup_emp_public()
        dep = self.env['hr.department'].create({'name': 'test'})
        emp = self.env['hr.employee'].create({'department_id': dep.id, 'name': 'Joe'})
        # the search can be performed on the user (without access error)
        User = self.env['res.users'].with_user(self.res_users_without_hr_right)
        User.search([('employee_id.department_id', '=', dep.id)])
        # the search on the resource should find the user
        res = self.env['resource.resource'].with_user(self.res_users_without_hr_right)
        res = res.search([('employee_id.department_id', '=', dep.id)])
        self.assertIn(emp.resource_id, res, "Resource should be found")

    def test_read_group_private_fields(self):
        self._setup_emp_public()
        dep = self.env['hr.department'].create({'name': 'test'})
        manager = self.env['hr.employee'].create({'name': 'Manager', 'private_email': 'manager@example.com'})
        self.env['hr.employee'].create({
            'name': 'Joe',
            'department_id': dep.id,
            'parent_id': manager.id,
            'private_email': 'joe@example.com',
            'identification_id': '123456',
            'wage': 5000,
        })
        Employee = self.env['hr.employee'].with_user(self.res_users_without_hr_right)
        self.assertEqual(
            Employee._read_grouping_sets([('department_id', '=', dep.id)], [['department_id']], ['__count']),
            [[(dep, 1)]],
        )
        for groupby, aggregates in [
            (['name'], ['wage:sum']),
            (['private_email'], ['__count']),
            (['identification_id'], ['__count']),
            (['parent_id.private_email'], ['__count']),
            (['version_id'], ['__count']),
        ]:
            with self.subTest(groupby=groupby, aggregates=aggregates):
                with self.assertRaises(AccessError):
                    Employee.web_read_group([], groupby, aggregates)
                with self.assertRaises(AccessError):
                    Employee.formatted_read_grouping_sets([], [groupby], aggregates)

    def test_resource_avatar_without_hr_right(self):
        self._setup_emp_public()
        with tools.file_open("base/static/img/avatar.png", "rb") as f:
            image = base64.b64encode(f.read()).decode()
        emp = self.env["hr.employee"].create({"name": "Joe", "image_1920": image})
        resource = emp.resource_id.with_user(self.res_users_without_hr_right)
        self.assertEqual(resource.avatar_128, emp.avatar_128)

    def _setup_mc_report(self):
        self.company_1 = self.add_company('base.test_company', {'name': 'Opoo'})
        self.company_2 = self.add_company('base.test_company_with_branch', {'name': 'Otoo'})
        self.employees = self.env['hr.employee'].create([
            {'name': 'Bidule', 'company_id': self.company_1.id},
            {'name': 'Machin', 'company_id': self.company_2.id},
        ])
        self.res_users_hr_officer.company_ids = [
            (4, self.company_1.id),
            (4, self.company_2.id),
        ]
        self.res_users_hr_officer.company_id = self.company_1.id
        self.env.flush_all()
        self.env.invalidate_all()

    def test_single_company_report(self):
        self._setup_mc_report()
        with self.assertRaises(AccessError):  # CacheMiss followed by AccessError
            self.env['ir.actions.report'].with_user(self.res_users_hr_officer).with_context(
                allowed_company_ids=self.company_1.ids,
            )._render_qweb_pdf('hr.hr_employee_print_badge', res_ids=self.employees.ids)

    def test_employees_count_hidden_without_hr_access(self):
        """ Every internal user can read a working schedule, but the count behind
            `employees_count` needs the rights on the versions, so the field must
            not reach a user without them. """
        user = self.env['res.users'].create({
            'name': "Plain user",
            'login': "plain_user",
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        arch = self.env['resource.calendar'].with_user(user).get_view(
            self.env.ref('resource.resource_calendar_form').id)['arch']
        self.assertNotIn('employees_count', arch)

    def test_calendars_validity_within_period_default(self):
        self._setup_resource()
        calendars = self.employee_niv.resource_id._get_calendars_validity_within_period(
            datetime(2021, 7, 1, 8, tzinfo=UTC),
            datetime(2021, 7, 30, 17, tzinfo=UTC),
        )
        interval = Intervals([(
            datetime(2021, 7, 1, 8, tzinfo=UTC),
            datetime(2021, 7, 30, 17, tzinfo=UTC),
            self.env['resource.calendar.attendance']
        )])

        self.assertEqual(1, len(calendars), "The dict returned by calendars validity should only have 1 entry")
        self.assertEqual(1, len(calendars[self.employee_niv.resource_id.id]), "Niv should only have one calendar")
        niv_entry = calendars[self.employee_niv.resource_id.id]
        niv_calendar = next(iter(niv_entry))
        self.assertEqual(niv_calendar, self.calendar_40h, "It should be Niv's Calendar")
        self.assertFalse(niv_entry[niv_calendar] - interval, "Interval should cover all calendar's validity")
        self.assertFalse(interval - niv_entry[niv_calendar], "Calendar validity should cover all interval")

    def test_calendars_validity_within_period_creation(self):
        self._setup_resource()
        calendars = self.employee_niv.resource_id._get_calendars_validity_within_period(
            datetime(2020, 12, 1, 8, tzinfo=UTC),
            datetime(2021, 1, 31, 17, tzinfo=UTC),
        )
        interval = Intervals([(
            datetime(2020, 12, 1, 8, tzinfo=UTC),
            datetime(2021, 1, 31, 17, tzinfo=UTC),
            self.env['resource.calendar.attendance']
        )])
        niv_entry = calendars[self.employee_niv.resource_id.id]
        self.assertFalse(niv_entry[self.calendar_40h] - interval, "Interval should cover all calendar's validity")
        self.assertFalse(interval - niv_entry[self.calendar_40h], "Calendar validity should cover all interval")

    def test_get_valid_work_intervals(self):
        self._setup_resource()
        self.employee.create_version(self.contract_cdi_values)
        start = datetime(2021, 10, 24, 2, tzinfo=ZoneInfo(self.employee.tz))
        end = datetime(2021, 11, 6, 23, 59, 59, tzinfo=ZoneInfo(self.employee.tz))
        work_intervals, _ = self.employee.resource_id._get_valid_work_intervals(start, end)
        sum_work_intervals = sum_intervals(work_intervals[self.employee.resource_id.id])
        self.assertEqual(75, sum_work_intervals, "Sum of the work intervals for the employee should be 35h+40h = 75h")

    def test_calendar_attendances_working_time_leave(self):
        """ Only leaves counted as absence are deducted from the calendar attendances. """
        self._setup_resource()
        # From Monday to Friday
        date_from = datetime(2021, 10, 4, tzinfo=UTC)
        date_to = datetime(2021, 10, 9, tzinfo=UTC)
        self.env['resource.calendar.leaves'].create({
            'name': 'Company training',
            'calendar_id': self.calendar_35h.id,
            'date_from': datetime(2021, 10, 6, 6),
            'date_to': datetime(2021, 10, 6, 18),
            'count_as': 'working_time',
        })
        attendances = self.employee._get_calendar_attendances(date_from, date_to)
        self.assertEqual(attendances, {'days': 5, 'hours': 35})

        self.env['resource.calendar.leaves'].create({
            'name': 'Public holiday',
            'calendar_id': self.calendar_35h.id,
            'date_from': datetime(2021, 10, 7, 6),
            'date_to': datetime(2021, 10, 7, 18),
        })
        attendances = self.employee._get_calendar_attendances(date_from, date_to)
        self.assertEqual(attendances, {'days': 4, 'hours': 28})

    def test_calendar_validity_with_new_version_same_contract(self):
        """ Test that when a new version is created for the same contract with a different
            working schedule, the calendar validity is correctly split at the version
            boundary.
        """
        self._setup_resource()
        self.employee_niv.version_id.write({
            'contract_date_start': date(2026, 3, 1),
            'resource_calendar_id': self.calendar_40h.id,
        })
        self.employee_niv.create_version({
            'date_version': date(2026, 4, 12),
            'resource_calendar_id': self.calendar_35h.id,
        })

        tz = ZoneInfo(self.employee_niv.tz)
        # Query the week of April 13-17 (Mon-Fri), entirely after the new version date
        start = datetime(2026, 4, 13, 0, 0, 0, tzinfo=tz)
        end = datetime(2026, 4, 17, 23, 59, 59, tzinfo=tz)
        work_intervals, _ = self.employee_niv.resource_id._get_valid_work_intervals(start, end)
        total_hours = sum_intervals(work_intervals[self.employee_niv.resource_id.id])
        self.assertEqual(total_hours, 35.0)
