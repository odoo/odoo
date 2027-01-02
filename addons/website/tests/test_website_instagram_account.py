import json
from unittest.mock import patch

import requests

from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, freeze_time, tagged
from odoo.tools import mute_logger

MODULE = 'odoo.addons.website.models.website_instagram_account'
GRAPH_API_URL = 'https://graph.facebook.com/v27.0/'


def _graph_api_get(url, params, timeout):
    """ Mock of the Graph API, which only accepts the access tokens starting
    with "valid". The tokens with "shared" share two Instagram accounts.
    """
    response = requests.Response()
    token = params['access_token']
    if token.startswith('valid'):
        response.status_code = 200
        payload = {
            'me/assigned_instagram_accounts': {'data': [
                {'id': '1784', 'username': 'odoo'},
                *([{'id': '1785', 'username': 'odoo_shop'}] if 'shared' in token else []),
            ]},
            '1784': {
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
        }[url.removeprefix(GRAPH_API_URL)]
    else:
        response.status_code = 400
        payload = {'error': {'message': 'Invalid OAuth access token', 'code': 190}}
    response._content = json.dumps(payload).encode()
    return response


@tagged('post_install', '-at_install')
@freeze_time('2026-01-01 10:00:00')
class TestWebsiteInstagramAccount(TransactionCase):

    def setUp(self):
        super().setUp()
        self.Account = self.env['website.instagram.account']
        self.graph_api_get = self.startPatcher(patch(f'{MODULE}.requests.get', side_effect=_graph_api_get))

    @mute_logger(MODULE)
    def test_connect(self):
        with self.assertRaisesRegex(UserError, "Meta did not accept this access token."):
            self.Account.connect('wrong_token')
        with (
            patch(f'{MODULE}.requests.get', side_effect=requests.ConnectTimeout),
            self.assertRaisesRegex(UserError, "Meta is unreachable"),
        ):
            self.Account.connect('valid_token')
        self.assertFalse(self.Account.search([('instagram_id', 'in', ['1784', '1785'])]))

        account = self.Account.browse(self.Account.connect('valid_token'))
        self.assertRecordValues(account.sudo(), [{
            'name': 'odoo',
            'instagram_id': '1784',
            'access_token': 'valid_token',
        }])

        # Connecting the account again updates its token. A token can share
        # several accounts, which are all connected.
        self.assertEqual(self.Account.connect('valid_shared_token'), account.id)
        self.assertRecordValues(self.Account.search([('instagram_id', 'in', ['1784', '1785'])], order='id').sudo(), [
            {'name': 'odoo', 'access_token': 'valid_shared_token'},
            {'name': 'odoo_shop', 'access_token': 'valid_shared_token'},
        ])

    def test_get_feed(self):
        account = self.Account.create({'name': 'odoo', 'instagram_id': '1784', 'access_token': 'valid_token'})
        feed = account._get_feed(3)
        self.assertEqual(feed['username'], 'odoo')
        # Videos show their thumbnail, and media without URL are skipped.
        self.assertEqual(
            [post['image_url'] for post in feed['posts']],
            ['https://cdn/1.jpg', 'https://cdn/2.jpg', 'https://cdn/4.jpg'],
        )
        self.graph_api_get.assert_called_once_with(f'{GRAPH_API_URL}1784', params={
            'access_token': 'valid_token',
            'fields': (
                'username,profile_picture_url,media.limit(16){'
                'caption,comments_count,like_count,media_type,media_url,permalink,thumbnail_url}'
            ),
        }, timeout=5)

        account._get_feed(3)
        self.assertEqual(self.graph_api_get.call_count, 1, "The feed should be cached during the hour")
        with freeze_time('2026-01-01 11:00:00'):
            account._get_feed(3)
        self.assertEqual(self.graph_api_get.call_count, 2, "The feed should be fetched again the next hour")


@tagged('post_install', '-at_install')
class TestWebsiteInstagramLogin(HttpCase):

    def setUp(self):
        super().setUp()
        self.authenticate('admin', 'admin')
        self.iap_response = requests.Response()
        self.iap_response.status_code = 200
        self.iap_post = self.startPatcher(patch(f'{MODULE}.requests.post', return_value=self.iap_response))

    @mute_logger(MODULE)
    def test_login(self):
        self.iap_response._content = b'https://www.facebook.com/dialog/oauth'
        response = self.url_open('/website/instagram/login', allow_redirects=False)
        self.assertEqual(response.headers['Location'], 'https://www.facebook.com/dialog/oauth')
        self.assertEqual(
            self.iap_post.call_args.kwargs['data']['returning_url'],
            f'{self.base_url()}/website/instagram/callback',
        )

        self.iap_response._content = b'instagram_missing_configuration'
        self.assertIn("login is unavailable", self.url_open('/website/instagram/login').text)
        self.iap_response.status_code = 404
        self.assertIn("login is unavailable", self.url_open('/website/instagram/login').text)

    @mute_logger(MODULE)
    def test_login_callback(self):
        self.startPatcher(patch(f'{MODULE}.requests.get', side_effect=_graph_api_get))

        def callback(**params):
            return self.url_open('/website/instagram/callback', params=params).text

        self.assertIn("login failed", callback(state=self.csrf_token(), error='login_failed'))
        self.assertIn("login failed", callback(state='wrong', code='code'))
        self.iap_post.assert_not_called()
        self.iap_response._content = b'{"error": "login_failed"}'
        self.assertIn("login failed", callback(state=self.csrf_token(), code='code'))

        self.iap_response._content = b'{"access_token": "valid_token"}'
        page = callback(state=self.csrf_token(), code='code')
        account = self.env['website.instagram.account'].search([('instagram_id', '=', '1784')])
        self.assertEqual(account.sudo().access_token, 'valid_token')
        self.assertIn(f"postMessage({account.id})", page)
