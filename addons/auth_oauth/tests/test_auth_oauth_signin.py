# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.exceptions import AccessDenied
from odoo.tests import TransactionCase
from odoo.tools import mute_logger


class TestAuthOAuthSignin(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.provider = cls.env['auth.oauth.provider'].create({
            'name': 'Test Provider',
            'client_id': 'test-client-id',
            'auth_endpoint': 'https://oauth.example.com/authorize',
            'validation_endpoint': 'https://oauth.example.com/userinfo',
            'body': 'Test Provider',
        })
        cls.archived_user = cls.env['res.users'].create({
            'name': 'Archived User',
            'login': 'archived@example.com',
            'oauth_provider_id': cls.provider.id,
            'oauth_uid': 'shared-oauth-uid',
            'active': False,
        })
        cls.user = cls.env['res.users'].create({
            'name': 'Active User',
            'login': 'active@example.com',
            'email': 'active@example.com',
        })

    def test_signin_with_token_oauth_uid_of_archived_user(self):
        """ Signing in from a reset password link with an OAuth identity
        that an archived user still holds must deny access and leave the
        transaction usable, instead of failing at the end of the request.
        """
        partner = self.user.partner_id
        partner.signup_prepare(signup_type='reset')
        token = partner._generate_signup_token()
        validation = {'user_id': 'shared-oauth-uid', 'email': 'active@example.com'}
        params = {'access_token': 'dummy-token', 'state': json.dumps({'t': token})}

        with self.assertRaises(AccessDenied), mute_logger('odoo.sql_db'), \
                self.assertLogs('odoo.addons.auth_oauth.models.res_users', level='WARNING'):
            self.env['res.users']._auth_oauth_signin(self.provider.id, validation, params)

        # the transaction must still accept queries
        self.env.flush_all()
        self.assertFalse(self.user.oauth_uid)
        self.assertEqual(self.archived_user.oauth_uid, 'shared-oauth-uid')
