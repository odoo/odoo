# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import UTC, date, datetime, time, timedelta, timezone
from dateutil.relativedelta import relativedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from freezegun import freeze_time

from odoo import fields
from odoo.addons.base.tests.common import TransactionCaseWithUserDemo
from odoo.exceptions import ValidationError
from odoo.tests import Form
from odoo.tests.common import tagged, users, warmup
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
from odoo.addons.mail.tools.discuss import Store


def _next_weekday(start, weekday):
    """ Return the first date on/after `start` whose date.weekday() is `weekday`. """
    d = start
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


@tagged("post_install", "-at_install", "out_of_office", "holiday_calendar")
class TestOutOfOffice(TestHrHolidaysCommon):

    def _setup_ooo(self):
        self.work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Legal Leaves',
            'code': 'Legal Leaves',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

    @freeze_time('2024-06-06')
    def test_leave_ooo(self):
        self._setup_ooo()
        self.assertFalse(self.employee_hruser.leave_date_to, 'user should not be on leave')
        # validate a leave from 2024-06-05 (Wednesday) to 2024-06-07 (Friday)
        first_leave = self.env['hr.leave'].create({
            'name': 'Christmas',
            'employee_id': self.employee_hruser.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': "2024-06-05",
            'request_date_to': "2024-06-07",
        })
        first_leave.action_approve()
        # validate a leave from 2024-06-10 (Monday) to 2024-06-11 (Tuesday)
        second_leave = self.env['hr.leave'].create({
            'name': 'Christmas',
            'employee_id': self.employee_hruser.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': "2024-06-10",
            'request_date_to': "2024-06-11",
        })
        second_leave.action_approve()
        # missing dependencies on compute functions
        self.employee_hruser.invalidate_recordset(["leave_date_to"])

        partner = self.employee_hruser.user_id.partner_id
        partner2 = self.user_employee.partner_id

        channel = self.env['discuss.channel'].with_user(self.user_employee).with_context({
            'mail_create_nolog': True,
            'mail_create_nosubscribe': True,
        }).create({
            'channel_partner_ids': [(4, partner.id), (4, partner2.id)],
            'channel_type': 'chat',
            'name': 'test'
        })
        data = Store().add(channel, "_store_channel_fields")._build_result()
        partner_info = next(p for p in data["res.partner"] if p["id"] == partner.id)
        partner2_info = next(p for p in data["res.partner"] if p["id"] == partner2.id)
        user_info = next(u for u in data["res.users"] if u["id"] == partner_info["main_user_id"])
        user2_info = next(u for u in data["res.users"] if u["id"] == partner2_info["main_user_id"])
        employee_info = next(e for e in data["hr.employee"] if e["id"] == user_info["all_employee_ids"][0])
        employee2_info = next(e for e in data["hr.employee"] if e["id"] == user2_info["all_employee_ids"][0])
        self.assertFalse(employee2_info["leave_date_to"], "current user should not be out of office")
        # The employee will be back in the office the day after his second leave ends
        self.assertEqual(
            employee_info["leave_date_to"], "2024-06-12", "correspondent should be out of office"
        )
        self.assertEqual(
            self.employee_hruser.user_id.with_context(formatted_display_name=True).display_name,
            'armande (base.group_user,hr_holidays.group_hr_holidays_user) !!✈ Back on Jun 12, 2024!!',
            'formatted display name should show the "Back on" formatted date'
        )

    @freeze_time('2024-06-04')
    def test_leave_status_without_hr_access(self):
        """ The leave status is read by every internal user: it feeds the
        presence icon and the avatar card of its colleagues. Computing it must
        not require the officer access of the employee versions.
        """
        self._setup_ooo()
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_hruser.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': "2024-06-03",
            'request_date_to': "2024-06-05",
        })
        leave.action_approve()

        self.env.invalidate_all()
        employee = self.employee_hruser.with_user(self.user_employee)
        self.assertFalse(
            employee.has_field_access(employee._fields['version_ids'], 'read'),
            "an employee is not an officer: the versions stay out of reach")
        self.assertTrue(employee.leave_date_to, "a colleague reads when the employee is back")
        self.assertEqual(employee.hr_icon_display, 'presence_holiday_absent')

    @freeze_time("2024-06-05")
    def test_public_holiday_ooo(self):
        self._setup_ooo()
        self.assertFalse(self.employee_hruser.leave_date_to, "user should not be on leave")
        self.env["resource.calendar.leaves"].create({
            "name": "Public Holiday",
            "resource_id": False,
            "company_id": self.employee_hruser.company_id.id,
            "date_from": datetime(2024, 6, 5, 0, 0, 0),
            "date_to": datetime(2024, 6, 5, 23, 59, 59),
        })
        employee = self.employee_hruser
        employee.invalidate_recordset(["leave_date_to"])
        self.assertTrue(employee.leave_date_to, "correspondent should be back on office after the public holiday")
        user = employee.user_id
        user.invalidate_recordset(["leave_date_to"])
        self.assertTrue(user.leave_date_to, "correspondent should be back on office after the public holiday")

    @users('enguerran')
    def test_hours_time_off_request_calendar_view(self):
        """
        Testing the flow of clicking on a day, save the leave request directly
        and verify that the start/end time are correctly set.
        """
        self.env.user.tz = 'UTC'
        first_day_of_year = date(date.today().year, 1, 1)
        days_to_thursday = (3 - first_day_of_year.weekday()) % 7
        first_thursday_of_year = first_day_of_year + timedelta(days=days_to_thursday)

        leave = self.env['hr.leave'].new({
            'name': 'Reference Holiday',
            'employee_id': self.employee_emp.id,
            'request_date_from': first_thursday_of_year,
            'request_date_to': first_thursday_of_year,
        })
        leave._compute_date_from_to()
        expected_leave_start = leave.date_from.hour
        expected_leave_end = leave.date_to.hour

        # Create a leave on the first Thursday of the year using the calendar click context
        leave_ctx = {
            'tz': 'UTC',
            'default_request_date_hour_from': f'{first_thursday_of_year} 07:00:00',
            'default_request_date_hour_to': f'{first_thursday_of_year} 19:00:00',
            'default_employee_id': self.employee_emp.id,
        }
        leave_form = Form(
            self.env['hr.leave'].with_context(**leave_ctx),
            view='hr_holidays.hr_leave_view_form_dashboard_new_time_off',
        )
        leave_form.save()

        last_leave = self.env['hr.leave'].search([('employee_id.id', '=', self.employee_emp.id)]).sorted(lambda leave: leave.create_date)[-1]
        self.assertEqual(last_leave.date_from.weekday(), 3, "It should be Thursday")
        self.assertEqual(last_leave.date_from.hour, expected_leave_start, "Wrong start of the day")
        self.assertEqual(last_leave.date_to.hour, expected_leave_end, "Wrong end of the day")

    @freeze_time("2026-10-01")
    def test_full_day_leave_resizable_in_month(self):
        # A full-day leave that stays in 'confirm' (manager validation) so the
        # employee may reschedule it and the calendar lets it be edited.
        leave_type = self.env["hr.work.entry.type"].create(
            {
                "name": "Resize tour type",
                "code": "RESIZE_TOUR",
                "requires_allocation": False,
                "leave_validation_type": "manager",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )
        # Next Mon-Thu from today: future (so it is reschedulable), within the month
        # grid currently displayed, and with target+1 also a working day.
        target = date.today() + timedelta(days=1)
        while target.weekday() >= 4:
            target += timedelta(days=1)
        leave = (
            self.env["hr.leave"]
            .with_user(self.user_employee_id)
            .create(
                {
                    "name": "Resize me",
                    "employee_id": self.employee_emp_id,
                    "work_entry_type_id": leave_type.id,
                    "request_date_from": target,
                    "request_date_to": target,
                }
            )
        )
        self.assertEqual(leave.state, "confirm")
        self.assertTrue(leave.with_user(self.user_employee_id).can_reschedule)

        # Simulate month-grid resize dragging end border onto target + 1 day (exclusive end = target + 2 days 00:00)
        leave.with_user(self.user_employee_id).with_context(tz="UTC").reschedule_from_calendar(
            datetime.combine(target, time.min),
            datetime.combine(target + timedelta(days=2), time.min),
        )

        leave.invalidate_recordset()
        self.assertEqual(
            leave.request_date_to,
            target + timedelta(days=1),
            "Resizing the leave in month view should extend it by one day",
        )

    @freeze_time("2026-10-01")
    def test_half_day_leave_resizable_in_month(self):
        # "half_day" is a unit (AM/PM endpoints), not a half-day-long leave: a
        # half-day leave is (half-)day-measured and must resize on the month grid by
        # whole days, exactly like a full-day one. A single-day half-day leave is
        # under 24h, so this also exercises the all-day remap that gives it a handle.
        leave_type = self.env["hr.work.entry.type"].create(
            {
                "name": "Resize tour half day",
                "code": "RESIZE_TOUR_HD",
                "requires_allocation": False,
                "leave_validation_type": "manager",
                "request_unit": "half_day",
                "unit_of_measure": "day",
            }
        )
        target = date.today() + timedelta(days=1)
        while target.weekday() >= 4:
            target += timedelta(days=1)
        leave = (
            self.env["hr.leave"]
            .with_user(self.user_employee_id)
            .create(
                {
                    "name": "Resize me",
                    "employee_id": self.employee_emp_id,
                    "work_entry_type_id": leave_type.id,
                    "request_date_from": target,
                    "request_date_to": target,
                }
            )
        )
        self.assertEqual(leave.state, "confirm")
        self.assertEqual(leave.work_entry_type_request_unit, "half_day")
        self.assertTrue(leave.with_user(self.user_employee_id).can_reschedule)

        leave.with_user(self.user_employee_id).with_context(tz="UTC").reschedule_from_calendar(
            datetime.combine(target, time.min),
            datetime.combine(target + timedelta(days=2), time.min),
        )

        leave.invalidate_recordset()
        self.assertEqual(
            leave.request_date_to,
            target + timedelta(days=1),
            "A half-day-unit leave should resize by whole days in month view too",
        )

    def _setup_leave_outside_schedule(self):
        self.saturday = _next_weekday(date(2024, 1, 1), 5)
        self.working_time_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Overtime (day)',
            'code': 'TESTOVERTIMEDAY',
            'count_as': 'working_time',
            'request_unit': 'day',
            'requires_allocation': False,
        })
        self.working_time_type_hour = self.env['hr.work.entry.type'].create({
            'name': 'Test Overtime (hour)',
            'code': 'TESTOVERTIMEHOUR',
            'count_as': 'working_time',
            'request_unit': 'hour',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
        })
        self.absence_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Absence (day)',
            'code': 'TESTABSENCEDAY',
            'count_as': 'absence',
            'request_unit': 'day',
            'requires_allocation': False,
            'leave_validation_type': 'hr',
        })

    def test_leave_without_allocation_dropped_by_time_off_responsible(self):
        """ The time off manager of the employee (without officer rights) creating a group time off:
        the time off not covered by an allocation are dropped, although they can not delete them """
        self._setup_leave_outside_schedule()
        allocation_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Absence with allocation',
            'code': 'TESTABSENCEALLOC',
            'count_as': 'absence',
            'request_unit': 'day',
            'requires_allocation': True,
        })
        monday = _next_weekday(date.today() + timedelta(days=7), 0)
        with patch.object(self.env.registry['bus.bus'], '_sendone') as mock_send:
            leaves = self.env['hr.leave'].with_user(self.user_responsible).with_context(multi_leave_request=True).create([{
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': allocation_type.id,
                'request_date_from': monday,
                'request_date_to': monday,
            }])
            self.assertFalse(leaves.exists(), "the time off without allocation should have been dropped")
            self.assertEqual(mock_send.call_args.args[2]['type'], 'danger')

    def test_hour_unit_working_time_outside_schedule_longer_than_the_day(self):
        """ Hours that run past the day they are asked on are refused, not spread onto
        the days after. """
        self._setup_leave_outside_schedule()
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_context(tracking_disable=True).create({
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.working_time_type_hour.id,
                'request_date_from': self.saturday,
                'request_date_to': self.saturday,
                'request_duration': 'full',
                'number_of_hours': 20,
            })

    def _setup_calendar_reschedule(self):
        WorkEntryType = self.env["hr.work.entry.type"].with_user(self.user_hrmanager_id)
        self.type_no_validation = WorkEntryType.create(
            {
                "name": "Reschedule - no validation",
                "code": "RESCH_NOVAL",
                "requires_allocation": False,
                "leave_validation_type": "no_validation",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )
        self.type_manager = WorkEntryType.create(
            {
                "name": "Reschedule - manager validation",
                "code": "RESCH_MGR",
                "requires_allocation": False,
                "leave_validation_type": "manager",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )
        self.type_hours = WorkEntryType.create(
            {
                "name": "Reschedule - hourly",
                "code": "RESCH_HOUR",
                "requires_allocation": False,
                "leave_validation_type": "manager",
                "request_unit": "hour",
                "unit_of_measure": "hour",
            }
        )
        self.type_allocated = WorkEntryType.create(
            {
                "name": "Reschedule - allocated",
                "code": "RESCH_ALLOC",
                "requires_allocation": True,
                "employee_requests": True,
                "leave_validation_type": "manager",
                "request_unit": "day",
                "unit_of_measure": "day",
            }
        )

    def _create_reschedule_leave(self, work_entry_type, date_from, date_to, user=None):
        model = self.env["hr.leave"]
        if user:
            model = model.with_user(user)
        return model.create(
            {
                "name": "Reschedule test",
                "employee_id": self.employee_emp_id,
                "work_entry_type_id": work_entry_type.id,
                "request_date_from": date_from,
                "request_date_to": date_to,
            }
        )

    @freeze_time("2024-01-08")
    def test_pending_leave_is_reschedulable_by_owner(self):
        # A request still "To Approve" can be moved freely by its owner.
        self._setup_calendar_reschedule()
        leave = self._create_reschedule_leave(
            self.type_manager, "2024-02-05", "2024-02-06", user=self.user_employee_id
        )
        self.assertEqual(leave.state, "confirm")
        self.assertTrue(leave.with_user(self.user_employee_id).can_reschedule)

    @freeze_time("2024-01-08")
    def test_approved_leave_not_reschedulable_without_reset_right(self):
        # Approving resets nobody but the officer may send it back to "To Approve",
        # so only a real officer (group_hr_holidays_user) can drag it.
        self._setup_calendar_reschedule()
        leave = self._create_reschedule_leave(
            self.type_manager, "2024-02-05", "2024-02-06", user=self.user_employee_id
        )
        leave.with_user(self.user_responsible_id).action_approve()
        self.assertEqual(leave.state, "validate")

        # Owner: cannot reset an approved leave -> not draggable.
        self.assertFalse(leave.with_user(self.user_employee_id).can_reschedule)
        # Leave manager but not an officer: same restriction holds.
        self.assertFalse(leave.with_user(self.user_responsible_id).can_reschedule)
        # Officer: allowed the validate -> confirm transition -> draggable.
        self.assertTrue(leave.with_user(self.user_hruser_id).can_reschedule)

    @freeze_time("2024-01-08")
    def test_calendar_drag_writes_request_dates(self):
        # a drag sends the endpoints the calendar displays, whose end is exclusive
        self._setup_calendar_reschedule()
        leave = self._create_reschedule_leave(
            self.type_manager, "2024-02-05", "2024-02-06", user=self.user_employee_id
        ).with_user(self.user_employee_id)
        self.assertEqual(leave.state, "confirm")

        # four weeks later: the same weekdays, so the request keeps its extent
        leave.reschedule_from_calendar(
            leave.request_date_hour_from + relativedelta(weeks=4),
            leave.request_date_hour_to + relativedelta(weeks=4),
        )
        self.assertEqual(leave.request_date_from, fields.Date.from_string("2024-03-04"))
        self.assertEqual(leave.request_date_to, fields.Date.from_string("2024-03-05"))


@tagged('out_of_office')
@tagged('at_install', '-post_install')  # LEGACY at_install, fails post install
class TestOutOfOfficePerformance(TestHrHolidaysCommon, TransactionCaseWithUserDemo):

    @classmethod
    def setUpClass(cls):
        super(TestOutOfOfficePerformance, cls).setUpClass()
        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Legal Leaves',
            'code': 'Legal Leaves',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.leave_date_end = (datetime.today() + relativedelta(days=2))
        cls.leave = cls.env['hr.leave'].create({
            'name': 'Christmas',
            'employee_id': cls.employee_hruser_id,
            'work_entry_type_id': cls.work_entry_type.id,
            'request_date_from': (date.today() - relativedelta(days=1)),
            'request_date_to': cls.leave_date_end,
        })

        cls.hr_user = cls.employee_hruser.user_id
        cls.hr_partner = cls.employee_hruser.user_id.partner_id
        cls.employer_partner = cls.user_employee.partner_id

    def test_search_absent_employee(self):
        present_employees = self.env['hr.employee'].search([('is_absent', '!=', True)])
        absent_employees = self.env['hr.employee'].search([('is_absent', '=', True)])
        today_date = datetime.now(timezone.utc).date()
        holidays = self.env['hr.leave'].sudo().search([
            ('employee_id', '!=', False),
            ('state', '=', 'validate'),
            ('date_from', '<=', today_date),
            ('date_to', '>=', today_date),
        ])
        for employee in present_employees:
            self.assertFalse(employee in holidays.employee_id)
        for employee in absent_employees:
            self.assertFalse(employee not in holidays.employee_id)
