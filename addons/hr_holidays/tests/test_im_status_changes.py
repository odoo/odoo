import json
from datetime import datetime

from odoo import Command
from odoo.addons.bus.models.bus import channel_with_db, json_dump
from odoo.addons.mail.tests.common import MailCommon
from odoo.tests import tagged


def dt(hour, minute=0):
    return datetime(2026, 10, 27, hour, minute)


@tagged("post_install", "-at_install")
class TestImStatusChanges(MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        tuesday = Command.create({"dayofweek": "1", "hour_from": 7, "hour_to": 17})
        calendar = cls.env["resource.calendar"].create({"name": "Tuesdays", "attendance_ids": [tuesday]})
        cls.employee = cls.env["hr.employee"].create(
            {"user_id": cls.user_employee.id, "tz": "UTC", "resource_calendar_id": calendar.id}
        )
        cls.absence_type = cls.env["hr.work.entry.type"].create(
            {
                "name": "Time off",
                "code": "TIMEOFF",
                "requires_allocation": False,
                "count_as": "absence",
                "request_unit": "hour",
            }
        )

    def _create_leave(self, hour, state):
        leave = self.env["hr.leave"].create(
            {
                "request_date_from": dt(hour).date(),
                "request_date_to": dt(hour).date(),
                "request_hour_from": hour,
                "request_hour_to": hour + 1,
                "employee_id": self.employee.id,
                "work_entry_type_id": self.absence_type.id,
            }
        )
        leave.state = state
        return leave

    def _create_event(self, hour, state):
        partner_ids = self.user_employee.partner_id.ids
        event = self.env["calendar.event"].create(
            {"name": "Meeting", "start": dt(hour), "stop": dt(hour + 1), "partner_ids": partner_ids}
        )
        event.attendee_ids.state = state
        return event

    def _pop_sent_flags(self):
        """Return the flags sent to the internal presence channel of the employee's user."""
        self.env.cr.precommit.run()
        channel = json_dump(channel_with_db(self.cr.dbname, (self.user_employee, "presence_internal")))
        flags = {}
        for notification in self.env["bus.bus"].sudo().search([("channel", "=", channel)]):
            payload = json.loads(notification.message)["payload"]
            for values in payload.get("hr.employee", []) + payload.get("res.users", []):
                flags.update(values)
        self._reset_bus()
        return {name: flags[name] for name in ("is_absent", "is_in_meeting", "is_off_hours") if name in flags}

    def test_cron_sends_each_status_change_of_the_day_when_it_happens(self):
        self._create_leave(10, "validate")
        self._create_leave(12, "confirm")
        self._create_event(13, "declined")
        self._create_event(14, "accepted")
        self._pop_sent_flags()
        self.env["ir.config_parameter"].sudo().set_str("mail.im_status_changes_until", "")
        cron = self.env.ref("mail.ir_cron_send_im_status_changes")
        now, sent = dt(6), []
        while now < dt(18):
            with self.mock_datetime_and_now(now):
                self.env["res.users"]._cron_send_im_status_changes()
                if flags := self._pop_sent_flags():
                    sent.append((now.hour, flags))
            triggers = self.env["ir.cron.trigger"].sudo().search([("cron_id", "=", cron.id), ("call_at", ">", now)])
            now = min(triggers.mapped("call_at"))
        self.assertEqual(
            sent,
            [
                (7, {"is_off_hours": False}),
                (10, {"is_absent": True}),
                (11, {"is_absent": False}),
                (14, {"is_in_meeting": True}),
                (15, {"is_in_meeting": False}),
                (17, {"is_off_hours": True}),
            ],
        )

    def test_editing_an_ongoing_meeting_or_leave_sends_the_new_status(self):
        with self.mock_datetime_and_now(dt(10, 30)):
            event = self._create_event(10, "needsAction")
            leave = self._create_leave(10, "confirm")
            self._pop_sent_flags()
            for edit, expected in (
                (lambda: event.attendee_ids.write({"state": "accepted"}), {"is_in_meeting": True}),
                (lambda: leave.write({"state": "validate"}), {"is_absent": True}),
                (lambda: leave.write({"state": "refuse"}), {"is_absent": False}),
                (lambda: event.unlink(), {"is_in_meeting": False}),
            ):
                edit()
                self.assertEqual(self._pop_sent_flags(), expected)
