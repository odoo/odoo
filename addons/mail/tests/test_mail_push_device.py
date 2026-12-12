# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from datetime import timedelta
from urllib.parse import urljoin

from odoo import fields
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase, JsonRpcException
from odoo.tools import mute_logger

COOKIE = 'push_refresh_token'
KEYS = {
    'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
    'auth': 'DJFdtAgZwrT6yYkUMgUqow',
}


@tagged('post_install', '-at_install')
class TestMailPushDeviceRoutes(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = mail_new_test_user(cls.env, login='push_user', groups='base.group_user')
        cls.vapid_public_key = cls.env['mail.push.device'].get_web_push_vapid_public_key()

    def _post(self, route, params, cookies=None):
        self.env.flush_all()
        response = self.opener.post(urljoin(self.base_url(), route), json={
            'id': 0,
            'jsonrpc': '2.0',
            'method': 'call',
            'params': params,
        }, cookies=cookies, timeout=12)
        response.raise_for_status()
        self.env.invalidate_all()
        return response.json().get('result'), response

    def _create_device(self, endpoint, with_token=True):
        device = self.env['mail.push.device'].sudo().create({
            'endpoint': endpoint,
            'keys': json.dumps(KEYS),
            'partner_id': self.user.partner_id.id,
        })
        token = device._issue_refresh_token() if with_token else None
        return device, token

    def _register(self, endpoint, previous_endpoint=None, cookies=None):
        params = {'endpoint': endpoint, 'keys': KEYS, 'vapid_public_key': self.vapid_public_key}
        if previous_endpoint:
            params['previousEndpoint'] = previous_endpoint
        return self._post('/web/push/device/register', params, cookies=cookies)

    def _refresh(self, previous_endpoint, endpoint, token):
        return self._post('/web/push/device/refresh', {
            'endpoint': endpoint,
            'keys': KEYS,
            'vapid_public_key': self.vapid_public_key,
            'previousEndpoint': previous_endpoint,
        }, cookies={COOKIE: token} if token is not None else None)

    def test_register_sets_cookie(self):
        self.authenticate('push_user', 'push_user')
        result, response = self._register('https://push.example.com/a')
        self.assertIsNone(result, "The refresh token must not be returned in the body")
        token = response.cookies.get(COOKIE)
        self.assertTrue(token)
        set_cookie = response.headers['Set-Cookie']
        self.assertIn('HttpOnly', set_cookie)
        self.assertIn('Path=/web/push/device/', set_cookie)
        device = self.env['mail.push.device'].sudo().search([('endpoint', '=', 'https://push.example.com/a')])
        self.assertEqual(device.partner_id, self.user.partner_id)
        self.assertTrue(device._check_refresh_token(token))
        self.assertNotEqual(device.refresh_token_hash, token, "Only a hash of the token is stored")

    def test_register_after_refresh(self):
        """The web client still sends the endpoint from before a refresh as previousEndpoint."""
        device, token = self._create_device('https://push.example.com/a')
        result, _response = self._refresh('https://push.example.com/a', 'https://push.example.com/b', token)
        self.assertEqual(result, {'success': True})
        self.authenticate('push_user', 'push_user')
        _result, response = self._register('https://push.example.com/b', 'https://push.example.com/a')
        self.assertTrue(response.cookies.get(COOKIE))
        self.assertEqual(self.env['mail.push.device'].sudo().search_count([]), 1)
        self.assertTrue(device._check_refresh_token(response.cookies.get(COOKIE)))

    def test_register_saves_new_endpoint(self):
        """The service worker falls back to /register with the endpoint from before the change."""
        device, _token = self._create_device('https://push.example.com/a')
        self.authenticate('push_user', 'push_user')
        self._register('https://push.example.com/b', 'https://push.example.com/a')
        self.assertEqual(device.endpoint, 'https://push.example.com/b')

    def test_register_not_callable_through_call_kw(self):
        self.authenticate('push_user', 'push_user')
        with self.assertRaises(JsonRpcException), mute_logger('odoo.http'):
            self.make_jsonrpc_request('/web/dataset/call_kw/mail.push.device/_register_devices', {
                'model': 'mail.push.device',
                'method': '_register_devices',
                'args': [],
                'kwargs': {
                    'endpoint': 'https://push.example.com/a',
                    'keys': KEYS,
                    'vapid_public_key': self.vapid_public_key,
                },
            })

    def test_refresh_valid_token(self):
        device, token = self._create_device('https://push.example.com/a')
        result, response = self._refresh('https://push.example.com/a', 'https://push.example.com/b', token)
        self.assertEqual(result, {'success': True})
        new_token = response.cookies.get(COOKIE)
        self.assertTrue(new_token)
        self.assertNotEqual(new_token, token)
        self.assertEqual(device.endpoint, 'https://push.example.com/b')
        self.assertTrue(device._check_refresh_token(new_token))
        self.assertFalse(device._check_refresh_token(token))

    def test_refresh_keeps_expiry(self):
        """Without a session the token cannot extend itself past 30 days after the last login."""
        device, token = self._create_device('https://push.example.com/a')
        expiry = fields.Datetime.now() + timedelta(days=2)
        device.refresh_token_expiry = expiry
        result, _response = self._refresh('https://push.example.com/a', 'https://push.example.com/b', token)
        self.assertEqual(result, {'success': True})
        self.assertEqual(device.refresh_token_expiry, expiry)

    def test_refresh_rejected_for_archived_user(self):
        device, token = self._create_device('https://push.example.com/a')
        self.user.active = False
        result, response = self._refresh('https://push.example.com/a', 'https://push.example.com/b', token)
        self.assertEqual(result, {'success': False})
        self.assertNotIn(COOKIE, response.cookies)
        self.assertEqual(device.endpoint, 'https://push.example.com/a')

    def test_register_keeps_recent_cookie(self):
        """Page loads register on every visit: a valid, recent cookie is not replaced."""
        device, token = self._create_device('https://push.example.com/a')
        token_hash = device.refresh_token_hash
        self.authenticate('push_user', 'push_user')
        _result, response = self._register('https://push.example.com/a', cookies={COOKIE: token})
        self.assertNotIn(COOKIE, response.cookies)
        self.assertEqual(device.refresh_token_hash, token_hash)

    def test_register_extends_old_cookie(self):
        device, token = self._create_device('https://push.example.com/a')
        device.refresh_token_expiry = fields.Datetime.now() + timedelta(days=5)
        self.authenticate('push_user', 'push_user')
        _result, response = self._register('https://push.example.com/a', cookies={COOKIE: token})
        new_token = response.cookies.get(COOKIE)
        self.assertTrue(new_token)
        self.assertTrue(device._check_refresh_token(new_token))
        self.assertGreater(device.refresh_token_expiry, fields.Datetime.now() + timedelta(days=29))

    def test_register_lifetime_from_system_parameter(self):
        self.env['ir.config_parameter'].sudo().set_int('mail.web_push_refresh_token_days', 7)
        self.authenticate('push_user', 'push_user')
        _result, response = self._register('https://push.example.com/a')
        self.assertIn('Max-Age=604800', response.headers['Set-Cookie'])
        device = self.env['mail.push.device'].sudo().search([('endpoint', '=', 'https://push.example.com/a')])
        self.assertLess(device.refresh_token_expiry, fields.Datetime.now() + timedelta(days=8))
        self.assertGreater(device.refresh_token_expiry, fields.Datetime.now() + timedelta(days=6))
        for value in ('0', '-1', 'abc'):
            with self.subTest(value=value), mute_logger('odoo.addons.base.models.ir_config_parameter'):
                self.env['ir.config_parameter'].sudo().set_str('mail.web_push_refresh_token_days', value)
                self.assertEqual(self.env['mail.push.device']._get_refresh_token_lifetime(), timedelta(days=30))

    def test_register_replaces_unknown_cookie(self):
        device, _token = self._create_device('https://push.example.com/a')
        self.authenticate('push_user', 'push_user')
        _result, response = self._register('https://push.example.com/a', cookies={COOKIE: 'stale'})
        self.assertTrue(device._check_refresh_token(response.cookies.get(COOKIE)))

    def test_register_other_user_replaces_cookie(self):
        """Another user logging in on the same browser takes over the device and gets a new token."""
        device, token = self._create_device('https://push.example.com/a')
        mail_new_test_user(self.env, login='push_user2', groups='base.group_user')
        self.authenticate('push_user2', 'push_user2')
        _result, response = self._register('https://push.example.com/a', cookies={COOKIE: token})
        self.assertTrue(response.cookies.get(COOKIE))
        self.assertEqual(device.partner_id.user_ids.login, 'push_user2')
        self.assertFalse(device._check_refresh_token(token))

    def test_refresh_token_is_single_use(self):
        _device, token = self._create_device('https://push.example.com/a')
        result, _response = self._refresh('https://push.example.com/a', 'https://push.example.com/b', token)
        self.assertEqual(result, {'success': True})
        result, _response = self._refresh('https://push.example.com/b', 'https://push.example.com/c', token)
        self.assertEqual(result, {'success': False})

    def test_refresh_rejected(self):
        for idx, (name, with_token, expired, cookie) in enumerate([
            ('wrong token', True, False, 'wrong'),
            ('expired token', True, True, None),
            ('missing cookie', True, False, False),
            ('device without token, empty cookie', False, False, ''),
            ('device without token, any cookie', False, False, 'anything'),
        ]):
            with self.subTest(name):
                endpoint = f'https://push.example.com/rejected{idx}'
                device, token = self._create_device(endpoint, with_token)
                if expired:
                    device.refresh_token_expiry = fields.Datetime.now() - timedelta(days=1)
                if cookie is None:
                    cookie = token
                result, response = self._refresh(endpoint, f'{endpoint}/new', None if cookie is False else cookie)
                self.assertEqual(result, {'success': False})
                self.assertNotIn(COOKIE, response.cookies)
                self.assertEqual(device.endpoint, endpoint)
