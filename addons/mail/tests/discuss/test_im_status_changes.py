from datetime import datetime

from odoo.addons.mail.tests.common import ImStatusCronCase, MailCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestImStatusChanges(ImStatusCronCase, MailCommon):
    def test_trigger_at_without_cron(self):
        self.im_status_cron.unlink()
        triggers = self.env["ir.cron.trigger"].sudo().search([])
        self.env["res.users"]._trigger_im_status_changes_at([datetime(2100, 1, 1)])
        self.assertEqual(self.env["ir.cron.trigger"].sudo().search([]), triggers)
