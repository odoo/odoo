import json
from datetime import datetime
from unittest.mock import patch

import requests

from odoo.tests import TransactionCase, freeze_time, tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.test_ir_cron import CronMixinCase

MODULE = 'odoo.addons.website.models.website_instagram_account'
REFRESH_CRON = 'website.website_instagram_account_refresh_access_tokens'


def _instagram_get(url, params, timeout):
    """ Mock of the Instagram Graph API, which only accepts the access tokens
    starting with "valid".
    """
    response = requests.Response()
    token = params['access_token']
    if token.startswith('valid'):
        response.status_code = 200
        payload = {
            'me': {
                'id': '1784',
                'username': 'odoo',
                'media': {'data': [
                    {'media_type': 'IMAGE', 'media_url': 'https://cdn/1.jpg'},
                    {'media_type': 'VIDEO', 'media_url': 'https://cdn/2.mp4', 'thumbnail_url': 'https://cdn/2.jpg'},
                    {'media_type': 'IMAGE'},
                    {'media_type': 'IMAGE', 'media_url': 'https://cdn/4.jpg'},
                    {'media_type': 'IMAGE', 'media_url': 'https://cdn/5.jpg'},
                ]},
            },
            'refresh_access_token': {'access_token': f'{token}_refreshed', 'expires_in': 60 * 86400},
        }[url.removeprefix('https://graph.instagram.com/')]
    else:
        response.status_code = 400
        payload = {'error': {'message': 'Invalid OAuth access token'}}
    response._content = json.dumps(payload).encode()
    return response


@tagged('post_install', '-at_install')
@freeze_time('2026-01-01 10:00:00')
class TestWebsiteInstagramAccount(TransactionCase, CronMixinCase):

    def setUp(self):
        super().setUp()
        self.Account = self.env['website.instagram.account']
        # Accounts connected on the database would change the cron schedule.
        self.Account.search([]).unlink()
        self.instagram_get = self.startPatcher(patch(f'{MODULE}.requests.get', side_effect=_instagram_get))
        self.startPatcher(patch(f'{MODULE}.requests.Session.get', side_effect=_instagram_get))

    def _create_account(self, token, expiration):
        return self.Account.create({
            'name': token,
            'instagram_id': token,
            'access_token': token,
            'access_token_expiration': expiration,
        })

    def test_connect(self):
        with mute_logger(MODULE):
            self.assertFalse(self.Account.connect('wrong_token'))

        with self.capture_triggers(REFRESH_CRON) as triggers:
            account = self.Account.browse(self.Account.connect('valid_token'))
        self.assertRecordValues(account.sudo(), [{
            'name': 'odoo',
            'instagram_id': '1784',
            'access_token': 'valid_token_refreshed',
            'access_token_expiration': datetime(2026, 3, 2, 10),
        }])
        # The token is refreshed a week before it expires.
        self.assertEqual(triggers.records.call_at, datetime(2026, 2, 23, 10))
        self.assertEqual(account._get_feed(3)['username'], 'odoo')
        self.assertEqual(self.instagram_get.call_count, 3, "The feed should not be fetched again")

        # Connecting the account again only updates its token.
        self.assertEqual(self.Account.connect('valid_new_token'), account.id)
        self.assertEqual(account.sudo().access_token, 'valid_new_token_refreshed')

    def test_get_feed(self):
        account = self._create_account('valid_token', datetime(2026, 1, 31))
        feed = account._get_feed(3)
        self.assertEqual(feed['username'], 'odoo')
        # Videos show their thumbnail, and media without URL are skipped.
        self.assertEqual(
            [post['image_url'] for post in feed['posts']],
            ['https://cdn/1.jpg', 'https://cdn/2.jpg', 'https://cdn/4.jpg'],
        )
        self.instagram_get.assert_called_once_with('https://graph.instagram.com/me', params={
            'access_token': 'valid_token',
            'fields': (
                'username,profile_picture_url,media.limit(16){'
                'caption,comments_count,like_count,media_type,media_url,permalink,thumbnail_url}'
            ),
        }, timeout=5)

        account._get_feed(3)
        self.assertEqual(self.instagram_get.call_count, 1, "The feed should be cached during the hour")
        with freeze_time('2026-01-01 11:00:00'):
            account._get_feed(3)
        self.assertEqual(self.instagram_get.call_count, 2, "The feed should be fetched again the next hour")

        with freeze_time('2026-02-01'):
            self.assertEqual(account._get_feed(3), {'posts': ()})
        self.assertEqual(self.instagram_get.call_count, 2, "Expired tokens should not be used")

    def test_cron_refresh_access_tokens(self):
        refreshed = self._create_account('valid_token', datetime(2026, 1, 5))
        refused = self._create_account('revoked_token', datetime(2026, 1, 5))
        not_due = self._create_account('valid_later_token', datetime(2026, 1, 20))

        with (
            # Outside a cron, _commit_progress commits, which the test cursor forbids
            patch.object(self.env.registry['ir.cron'], '_commit_progress', return_value=float('inf')),
            mute_logger(MODULE),
            self.capture_triggers(REFRESH_CRON) as triggers,
        ):
            self.Account._cron_refresh_access_tokens()

        self.assertRecordValues((refreshed + refused + not_due).sudo(), [
            {'access_token': 'valid_token_refreshed', 'access_token_expiration': datetime(2026, 3, 2, 10)},
            {'access_token': 'revoked_token', 'access_token_expiration': datetime(2026, 1, 5)},
            {'access_token': 'valid_later_token', 'access_token_expiration': datetime(2026, 1, 20)},
        ])
        # The failed refresh is retried tomorrow.
        self.assertEqual(triggers.records.call_at, datetime(2026, 1, 2, 10))
