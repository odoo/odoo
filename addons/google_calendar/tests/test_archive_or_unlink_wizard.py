# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from unittest.mock import patch

from odoo.addons.calendar.wizard.calendar_event_multi_archive_or_unlink_wizard import (
    CalendarEventMultiArchiveOrUnlinkWizard,
)
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestArchiveOrUnlinkWizardSync(TransactionCase):

    def test_archive_wizard_mails_depending_on_organizer_sync(self):
        """ Test that Odoo only sends cancellation mails for events whose organizer is not synced,
        as Google Calendar already notifies the attendees of the synced ones. """
        self.env['ir.config_parameter'].set_str('google_calendar_client_id', 'test-id')
        self.env['ir.config_parameter'].set_str('google_calendar_client_secret', 'test-secret')
        synced = mail_new_test_user(self.env, login='synced_user')
        synced.res_users_settings_id.google_calendar_rtoken = 'test-rtoken'
        unsynced = mail_new_test_user(self.env, login='unsynced_user')

        for organizers, expected_block_mail in [
            ((unsynced, unsynced), False),
            ((synced, synced), True),
            ((synced, unsynced), False),
        ]:
            with self.subTest(organizers=[user.login for user in organizers]):
                start = datetime.now() + timedelta(days=1)
                events = self.env['calendar.event'].create([{
                    'name': 'Event',
                    'user_id': user.id,
                    'partner_ids': user.partner_id.ids,
                    'start': start,
                    'stop': start + timedelta(hours=1),
                } for user in organizers])
                action = events.action_open_archive_or_unlink_wizard('archive')
                wizard = self.env[action['res_model']].with_context(action['context']).create({})
                self.assertEqual(wizard.block_mail, expected_block_mail)

                with patch.object(CalendarEventMultiArchiveOrUnlinkWizard, '_send_mails_from_template') as send_mails:
                    wizard._send_mails()
                send_mails.assert_called_once_with(events.filtered(lambda e: e.user_id == unsynced))
