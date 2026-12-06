# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.addons.microsoft_calendar.models.res_users import ResUsers
from odoo.addons.microsoft_calendar.tests.common import TestCommon, mock_get_token, patch_api
from odoo.addons.microsoft_calendar.utils.microsoft_calendar import MicrosoftCalendarService


@patch.object(ResUsers, '_get_microsoft_calendar_token', mock_get_token)
class TestResetAccount(TestCommon):

    @patch_api
    def setUp(self):
        super().setUp()
        self.create_events_for_tests()

    @patch.object(MicrosoftCalendarService, 'delete')
    def test_reset_account_delete_from_odoo_sends_no_request(self, mock_delete):
        events = self.simple_event | self.recurrent_events
        wizard = self.env['microsoft.calendar.account.reset'].create({
            'user_id': self.organizer_user.id,
            'delete_events': True,
        })
        wizard.reset_account()
        self.call_post_commit_hooks()

        self.assertFalse(events.exists())
        mock_delete.assert_not_called()

    def test_stop_synchronization_clears_the_sync_token(self):
        user = self.organizer_user
        user.res_users_settings_id.sudo().microsoft_calendar_sync_token = 'old-sync-token'

        user.with_user(user).stop_microsoft_synchronization()

        # Read the value back from the database: the cache alone would hide
        # a write that was never saved.
        self.env.invalidate_all()
        self.assertFalse(user.res_users_settings_id.sudo().microsoft_calendar_sync_token)
