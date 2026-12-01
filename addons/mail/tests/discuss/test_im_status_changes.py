from datetime import datetime
from unittest.mock import patch

from freezegun import freeze_time

from odoo.addons.mail.tests.common import MailCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestImStatusChanges(MailCommon):
    def test_next_change_during_the_run_is_triggered(self):
        def get_next_im_status_change(self, after):
            return datetime(2026, 10, 27, 14, 0, 10)

        # the run started at 14:00 (transaction time) and ends at 14:00:30
        with (
            patch.object(
                self.registry["res.users"],
                "_get_next_im_status_change",
                get_next_im_status_change,
            ),
            freeze_time("2026-10-27 14:00:30"),
            patch.object(self.env.cr, "now", lambda: datetime(2026, 10, 27, 14)),
        ):
            self.env["res.users"]._cron_send_im_status_changes()
        cron = self.env.ref("mail.ir_cron_send_im_status_changes")
        triggers = self.env["ir.cron.trigger"].sudo().search([("cron_id", "=", cron.id)])
        self.assertEqual(triggers.mapped("call_at"), [datetime(2026, 10, 27, 14, 0, 11)])

    def test_trigger_at_without_cron(self):
        self.env.ref("mail.ir_cron_send_im_status_changes").unlink()
        self.env["res.users"]._trigger_im_status_changes_at([datetime(2100, 1, 1)])
