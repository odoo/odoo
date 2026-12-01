from datetime import date, datetime

from freezegun import freeze_time

from odoo import Command
from odoo.addons.bus.tests.common import BusResult
from odoo.addons.mail.tests.common import ImStatusCronCase, MailCommon
from odoo.addons.mail.tools.discuss import Store
from odoo.tests import tagged


def dt(hour, minute=0):
    return datetime(2026, 10, 27, hour, minute)


@tagged("post_install", "-at_install")
class TestImStatusChanges(ImStatusCronCase, MailCommon):
    def _create_event(self, start, stop, users=None, state="accepted", **vals):
        users = users or self.user_employee
        event = self.env["calendar.event"].create(
            {
                "name": "meeting",
                "start": start,
                "stop": stop,
                "show_as": "busy",
                "partner_ids": [Command.set(users.partner_id.ids)],
                **vals,
            }
        )
        event.attendee_ids.filtered(
            lambda a: a.partner_id in users.partner_id
        ).state = state
        return event

    def _expected(self, users, value):
        return BusResult(
            (users, "presence_internal"),
            "mail.record/insert",
            Store().add(users, lambda res: res.attr("is_in_meeting", value, version=False)),
        )

    def test_meeting_start_sends_true(self):
        self._create_event(dt(14), dt(15))
        with self.assertBus(self._expected(self.user_employee, True)):
            self._run_cron(dt(13, 59), dt(14, 1))

    def test_meeting_end_sends_false(self):
        self._create_event(dt(14), dt(15))
        with self.assertBus(self._expected(self.user_employee, False)):
            self._run_cron(dt(14, 59), dt(15, 1))

    def test_back_to_back_sends_nothing(self):
        self._create_event(dt(13), dt(14))
        self._create_event(dt(14), dt(15))
        with self.assertBus([]):
            self._run_cron(dt(13, 59), dt(14, 1))

    def test_stop_on_window_edge(self):
        self._create_event(dt(14), dt(15))
        with self.assertBus([]):
            self._run_cron(dt(14, 59), dt(15))
        with self.assertBus(self._expected(self.user_employee, False)):
            self._run_cron(dt(15), dt(15, 1))

    def test_late_cron_net_change_only(self):
        self._create_event(dt(13), dt(14))
        with self.assertBus([]):
            self._run_cron(dt(12), dt(15))

    def test_declined_draft_free_ignored(self):
        self._create_event(dt(14), dt(15), state="declined")
        self._create_event(dt(14), dt(15), is_draft=True)
        self._create_event(dt(14), dt(15), show_as="free")
        with self.assertBus([]):
            self._run_cron(dt(13, 59), dt(14, 1))

    def _meeting_changes(self, until):
        return self._let_time_pass(until, self.user_employee, "is_in_meeting")

    def test_cron_follows_meetings(self):
        self._create_event(dt(14), dt(15))
        self._create_event(dt(16), dt(17), show_as="free")
        self._create_event(dt(18), dt(19))
        self._run_im_status_cron(dt(13))
        self.assertEqual(
            self._meeting_changes(dt(20)),
            [(dt(14), True), (dt(15), False), (dt(18), True), (dt(19), False)],
        )

    def _create_allday_event(self, day, **vals):
        return self._create_event(day, day, allday=True, start_date=day, stop_date=day, **vals)

    def test_cron_follows_allday_events_in_attendee_tz(self):
        self.user_employee.tz = "Asia/Tokyo"
        self._create_allday_event(date(2026, 10, 28))
        self._create_allday_event(date(2026, 11, 2))
        self._run_im_status_cron(dt(10))
        # Tokyo is UTC+9: its days start at 15:00 UTC the day before
        self.assertEqual(
            self._meeting_changes(datetime(2026, 11, 3)),
            [
                (dt(15), True),
                (datetime(2026, 10, 28, 15), False),
                (datetime(2026, 11, 1, 15), True),
                (datetime(2026, 11, 2, 15), False),
            ],
        )

    def test_accept_ongoing_allday_event_sends_true(self):
        self.user_employee.tz = "Asia/Tokyo"
        event = self._create_allday_event(date(2026, 10, 28), state="needsAction")
        with (
            self.mock_datetime_and_now(dt(16)),  # Oct 28, 01:00 in Tokyo
            self.assertBus(self._expected(self.user_employee, True)),
        ):
            event.attendee_ids.state = "accepted"

    def test_cron_follows_meeting_moved_earlier(self):
        event = self._create_event(dt(14), dt(15))
        self._run_im_status_cron(dt(13))
        with self.mock_datetime_and_now(dt(13, 10)):
            event.write({"start": dt(13, 30), "stop": dt(13, 45)})
        self.assertEqual(
            self._meeting_changes(dt(16)), [(dt(13, 30), True), (dt(13, 45), False)]
        )

    def test_cron_follows_accepted_invitation(self):
        event = self._create_event(dt(14), dt(15), state="needsAction")
        self._run_im_status_cron(dt(13))
        with self.mock_datetime_and_now(dt(13, 10)):
            event.attendee_ids.state = "accepted"
        self.assertEqual(self._meeting_changes(dt(16)), [(dt(14), True), (dt(15), False)])

    def test_create_ongoing_event_sends_true(self):
        with (
            self.mock_datetime_and_now(dt(14, 30)),
            self.assertBus(
                [
                    BusResult(self.user_employee, "calendar.alarm", []),
                    self._expected(self.user_employee, True),
                ]
            ),
        ):
            self._create_event(dt(14), dt(15))

    def test_edits_ending_ongoing_meeting_send_false(self):
        ended = self._expected(self.user_employee, False)
        alarm = BusResult(self.user_employee, "calendar.alarm", [])
        for edit, notifications in (
            (lambda event: event.unlink(), [ended, alarm]),
            (lambda event: event.write({"active": False}), [ended]),
            (lambda event: event.write({"stop": dt(14, 15)}), [ended]),
            (lambda event: event.write({"show_as": "free"}), [ended]),
            (lambda event: event.attendee_ids.write({"state": "declined"}), [ended]),
            (lambda event: event.attendee_ids.unlink(), [ended]),
        ):
            with self.subTest(edit=edit), self.mock_datetime_and_now(dt(14, 30)):
                event = self._create_event(dt(14), dt(15))
                with self.assertBus(notifications):
                    edit(event)

    def test_confirm_ongoing_draft_event_sends_true(self):
        with self.mock_datetime_and_now(dt(14, 30)):
            event = self._create_event(dt(14), dt(15), is_draft=True, show_as="free")
            with self.assertBus([self._expected(self.user_employee, True)]):
                event.action_confirm()

    def test_next_change_during_the_run_is_triggered(self):
        self._create_event(datetime(2026, 10, 27, 14, 0, 10), dt(15))
        # the run started at 14:00 (transaction time) and ends at 14:00:30
        with self.mock_datetime_and_now(dt(14)), freeze_time("2026-10-27 14:00:30"):
            self.env["res.users"]._cron_send_im_status_changes()
        triggers = self.env["ir.cron.trigger"].sudo().search([("cron_id", "=", self.im_status_cron.id)])
        self.assertEqual(triggers.mapped("call_at"), [datetime(2026, 10, 27, 14, 0, 11)])
