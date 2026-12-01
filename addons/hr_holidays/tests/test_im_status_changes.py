from datetime import datetime, timedelta

from odoo.addons.bus.tests.common import BusCase, BusResult
from odoo.addons.mail.tests.common import ImStatusCronCase, mail_new_test_user
from odoo.addons.mail.tools.discuss import Store
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestImStatusChanges(ImStatusCronCase, TransactionCase, BusCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.absence_type = cls.env["hr.work.entry.type"].create(
            {
                "name": "Legal Leaves",
                "code": "Legal Leaves",
                "requires_allocation": False,
                "count_as": "absence",
                "request_unit": "hour",
                "unit_of_measure": "hour",
            }
        )
        cls.employee = cls._create_employee("im_status_leave")

    @classmethod
    def _create_employee(cls, login):
        user = mail_new_test_user(cls.env, login=login)
        return cls.env["hr.employee"].create({"name": login, "user_id": user.id})

    def _create_leave(self, employees, state="validate", work_entry_type=None):
        leaves = self.env["hr.leave"].create(
            [
                {
                    "request_date_from": "2026-10-27",
                    "request_date_to": "2026-10-27",
                    "request_hour_from": 10,
                    "request_hour_to": 11,
                    "employee_id": employee.id,
                    "work_entry_type_id": (work_entry_type or self.absence_type).id,
                }
                for employee in employees
            ]
        )
        leaves.write({"state": state})
        return leaves

    def _expected(self, employees, until, off_hours=False):
        self.env.invalidate_all()
        with self.mock_datetime_and_now(until):
            return BusResult(
                (employees.user_id, "presence_internal"),
                "mail.record/insert",
                Store().add(
                    employees,
                    lambda res: (
                        res.attr("is_absent", version=False),
                        *([res.attr("is_off_hours", version=False)] if off_hours else []),
                        res.attr("is_on_public_holiday", version=False),
                        res.attr("leave_date_to", version=False),
                    ),
                ),
            )

    def _around(self, dt):
        return dt - timedelta(minutes=1), dt + timedelta(minutes=1)

    def test_leave_start_sends_absent(self):
        since, until = self._around(self._create_leave(self.employee).date_from)
        expected = self._expected(self.employee, until, off_hours=True)
        self.assertTrue(expected.payload["hr.employee"][0]["is_absent"])
        with self.assertBus(expected):
            self._run_cron(since, until)

    def test_leave_end_sends_back(self):
        since, until = self._around(self._create_leave(self.employee).date_to)
        expected = self._expected(self.employee, until, off_hours=True)
        self.assertFalse(expected.payload["hr.employee"][0]["is_absent"])
        with self.assertBus(expected):
            self._run_cron(since, until)

    def test_unvalidated_leave_ignored(self):
        leave = self._create_leave(self.employee, state="confirm")
        with self.assertBus([]):
            self._run_cron(*self._around(leave.date_from))

    def test_working_time_leave_ignored(self):
        working_time_type = self.absence_type.copy(
            {"count_as": "working_time", "elligible_for_accrual_rate": True}
        )
        leave = self._create_leave(self.employee, work_entry_type=working_time_type)
        with self.assertBus([]):
            self._run_cron(*self._around(leave.date_from))

    def test_leave_meeting_is_not_a_meeting(self):
        self.absence_type.create_calendar_meeting = True
        leave = self._create_leave(self.employee)
        self.assertTrue(leave.meeting_id)
        with self.mock_datetime_and_now(leave.date_from + timedelta(minutes=30)):
            self.assertFalse(self.employee.user_id.partner_id.is_in_meeting)

    def _absence_changes(self, until):
        return self._let_time_pass(until, self.employee, "is_absent")

    def test_cron_follows_validated_leave(self):
        leave = self._create_leave(self.employee, state="confirm")
        self._run_im_status_cron(datetime(2026, 10, 27, 7, 30))
        with self.mock_datetime_and_now("2026-10-27 07:40:00"):
            leave.write({"state": "validate"})
        self.assertEqual(
            self._absence_changes(datetime(2026, 10, 28)),
            [(leave.date_from, True), (leave.date_to, False)],
        )

    def test_cron_follows_leave_moved_earlier(self):
        leave = self._create_leave(self.employee)
        self._run_im_status_cron(datetime(2026, 10, 27, 7, 30))
        with self.mock_datetime_and_now("2026-10-27 07:40:00"):
            leave.with_context(leave_skip_state_check=True).write(
                {"request_hour_from": 9, "request_hour_to": 10}
            )
        self.assertEqual(
            self._absence_changes(datetime(2026, 10, 28)),
            [(leave.date_from, True), (leave.date_to, False)],
        )

    def test_validate_ongoing_leave_sends_absent(self):
        leave = self._create_leave(self.employee, state="confirm")
        now = leave.date_from + timedelta(minutes=30)
        with (
            self.mock_datetime_and_now(now),
            self.assertBus(lambda: self._expected(self.employee, now)),
        ):
            leave.write({"state": "validate"})
        expected = self._expected(self.employee, now)
        self.assertTrue(expected.payload["hr.employee"][0]["is_absent"])

    def test_auto_approved_ongoing_leave_sends_absent_once(self):
        absence_type = self.absence_type.copy({"leave_validation_type": "no_validation"})
        now = datetime(2026, 10, 27, 10, 30)
        last_id = self.env["bus.bus"].sudo().search([], order="id desc", limit=1).id
        with self.mock_datetime_and_now(now):
            self.env["hr.leave"].create(
                {
                    "request_date_from": "2026-10-27",
                    "request_date_to": "2026-10-27",
                    "request_hour_from": 10,
                    "request_hour_to": 11,
                    "employee_id": self.employee.id,
                    "work_entry_type_id": absence_type.id,
                }
            )
            self.env.cr.precommit.run()
        sent = self.env["bus.bus"].sudo().search(
            [
                ("id", ">", last_id),
                ("channel", "ilike", "presence_internal"),
                ("message", "ilike", "is_absent"),
            ]
        )
        self.assertEqual(len(sent), 1)

    def test_edits_ending_ongoing_leave_send_back(self):
        for edit in (
            lambda leave: leave.unlink(),
            lambda leave: leave.write({"state": "refuse"}),
        ):
            with self.subTest(edit=edit):
                leave = self._create_leave(self.employee)
                now = leave.date_from + timedelta(minutes=30)
                with (
                    self.mock_datetime_and_now(now),
                    self.assertBus(lambda: self._expected(self.employee, now)),
                ):
                    edit(leave.with_context(leave_skip_state_check=True))
                expected = self._expected(self.employee, now)
                self.assertFalse(expected.payload["hr.employee"][0]["is_absent"])
