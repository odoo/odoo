import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from odoo.tests import HttpCase, MockHTTPClient


def _query_params(request):
    return parse_qs(urlsplit(request.url).query)


def _access_token(request):
    return _query_params(request)['access_token'][0]


class TestAuthOAuth(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env.ref('base.user_admin')

    def _signin(self, provider, access_token):
        state = json.dumps({
            'd': self.env.cr.dbname,
            'p': provider.id,
            'r': '/odoo',
            'c': {'no_user_creation': True},
        })
        return self.url_open(
            '/auth_oauth/signin',
            params={'access_token': access_token, 'state': state},
            allow_redirects=False,
        )

    def assertSigninAccepted(self, response):
        self.assertEqual(response.status_code, 303)
        self.assertNotIn('oauth_error', response.headers['Location'])

    def assertSigninRejected(self, response):
        self.assertEqual(response.status_code, 303)
        self.assertURLEqual(response.headers['Location'], '/web/login?oauth_error=3')

    def test_odoo_provider_audience(self):
        """Odoo tokens expose an audience that must match the provider client ID.

        The audience field is named ``audience``.
        """
        provider = self.env.ref('auth_oauth.provider_openerp')
        self.user.oauth_provider_id = provider.id
        self.user.oauth_uid = 123456
        responses = {
            'odoo-client-token': {
                'user_id': 123456,
                'scope': 'userinfo',
                'expires_in': 59,
                'audience': provider.client_id,
                'email': 'oauth-user@example.com',
            },
            'other-client-token': {
                'user_id': 123456,
                'scope': 'userinfo',
                'expires_in': 59,
                'audience': '00000000-0000-0000-0000-000000000002',
                'email': 'oauth-user@example.com',
            },
        }
        with MockHTTPClient(
            method='GET',
            url='https://accounts.odoo.com/oauth2/tokeninfo',
            return_json=lambda request: responses[_access_token(request)],
        ) as tokeninfo_mock:
            accepted = self._signin(provider, 'odoo-client-token')
            rejected = self._signin(provider, 'other-client-token')

        self.assertSigninAccepted(accepted)
        self.assertSigninRejected(rejected)
        tokeninfo_mock.assert_called(2)

    def test_google_provider_audience(self):
        """Google tokens expose an authorized party matching the provider client ID.

        The authorized party field is named ``azp``.
        """
        provider = self.env.ref('auth_oauth.provider_google')
        provider.enabled = True
        provider.client_id = '111111111111-client-a.apps.googleusercontent.com'
        self.user.oauth_provider_id = provider.id
        self.user.oauth_uid = 100000000000000000001
        tokeninfo_responses = {
            'google-client-a-token': {
                'azp': provider.client_id,
                'aud': provider.client_id,
                'sub': '100000000000000000001',
                'scope': 'openid email profile',
                'exp': '1793100000',
                'expires_in': '3599',
                'email': 'oauth-user@example.com',
                'email_verified': 'true',
                'access_type': 'offline',
            },
            'google-client-b-token': {
                'azp': '222222222222-client-b.apps.googleusercontent.com',
                'aud': '222222222222-client-b.apps.googleusercontent.com',
                'sub': '100000000000000000001',
                'scope': 'openid email profile',
                'exp': '1793100000',
                'expires_in': '3599',
                'email': 'oauth-user@example.com',
                'email_verified': 'true',
                'access_type': 'offline',
            },
        }
        userinfo_response = {
            'sub': '100000000000000000001',
            'name': 'OAuth User',
            'given_name': 'OAuth',
            'family_name': 'User',
            'picture': 'https://example.com/avatar.jpg',
            'email': 'oauth-user@example.com',
            'email_verified': True,
        }
        with (
            MockHTTPClient(
                method='GET',
                url='https://oauth2.googleapis.com/tokeninfo',
                return_json=lambda request: tokeninfo_responses[_access_token(request)],
            ) as tokeninfo_mock,
            MockHTTPClient(
                method='GET',
                url='https://www.googleapis.com/oauth2/v3/userinfo',
                return_json=userinfo_response,
            ) as userinfo_mock,
        ):
            accepted = self._signin(provider, 'google-client-a-token')
            rejected = self._signin(provider, 'google-client-b-token')

        self.assertSigninAccepted(accepted)
        self.assertSigninRejected(rejected)
        tokeninfo_mock.assert_called(2)
        userinfo_mock.assert_called_once()

    def test_facebook_provider_app_scoped_user_id(self):
        """Facebook has no client ID field, but returns an app-scoped user ID.

        A token issued to another app therefore cannot match the linked oauth_uid.
        """
        provider = self.env.ref('auth_oauth.provider_facebook')
        provider.enabled = True
        self.user.oauth_provider_id = provider.id
        self.user.oauth_uid = 100000000000001
        responses = {
            'facebook-app-a-token': {
                'id': '100000000000001',
                'name': 'OAuth User',
                'email': 'oauth-user@example.com',
            },
            'facebook-app-b-token': {
                'id': '200000000000002',
                'name': 'OAuth User',
                'email': 'oauth-user@example.com',
            },
        }

        def facebook_response(request):
            response = responses[_access_token(request)].copy()
            # The validation endpoint does not request fields, while the data endpoint does.
            if 'fields' not in _query_params(request):
                response.pop('email')
            return response

        with MockHTTPClient(
            method='GET',
            url='https://graph.facebook.com/me',
            return_json=facebook_response,
        ) as graph_mock:
            accepted = self._signin(provider, 'facebook-app-a-token')
            rejected = self._signin(provider, 'facebook-app-b-token')

        self.assertSigninAccepted(accepted)
        self.assertSigninRejected(rejected)
        graph_mock.assert_called(4)


class TestAuthOAuthSignup(HttpCase):

    def test_oauth_signup_does_not_clear_caches(self):
        from odoo.orm.environments import Transaction  # noqa: PLC0415

        self.env['ir.config_parameter'].sudo().set_str('auth_signup.invitation_scope', 'b2c')
        provider = self.env.ref('auth_oauth.provider_openerp')
        validation = {
            'user_id': 'cache_oauth_uid',
            'email': 'cache_oauth@example.com',
            'name': 'cache oauth',
        }

        self.authenticate(None, None)
        self.opener.cookies['tz'] = 'Europe/Brussels'
        params = {
            'access_token': 'cache_oauth_token',
            'state': json.dumps({'d': self.env.cr.dbname, 'p': provider.id}),
        }

        with (
            patch.object(self.registry['res.users'], '_auth_oauth_rpc', return_value=validation),
            patch.object(Transaction, 'invalidate_ormcache') as invalidate_ormcache,
        ):
            self.url_open(f'/auth_oauth/signin?{urlencode(params)}', allow_redirects=False)

        new_user = self.env['res.users'].search([('oauth_uid', '=', 'cache_oauth_uid')])
        self.assertTrue(new_user)
        self.assertEqual(new_user.tz, 'Europe/Brussels')
        self.assertTrue(new_user.login_date)
        invalidate_ormcache.assert_not_called()
