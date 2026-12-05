# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.tests.common import HttpCase, tagged


@tagged('-at_install', 'post_install')
class TestMassMailingSubscribeController(HttpCase):

    def _subscribe(self, mailing_list):
        payload = {'params': {
            'list_id': mailing_list.id,
            'value': 'joe@example.com',
            'subscription_type': 'email',
        }}
        response = self.url_open(
            '/website_mass_mailing/subscribe',
            data=json.dumps(payload),
            headers={'Content-Type': 'application/json'},
        )
        return response.json().get('result', {'status': 'error'})

    def test_private_list_requires_internal_user(self):
        private_list = self.env['mailing.list'].create({'name': 'Private', 'is_public': False})

        self.assertEqual(self._subscribe(private_list)['toast_type'], 'danger')
        self.assertFalse(private_list.contact_ids)

        self.authenticate('admin', 'admin')
        self.assertEqual(self._subscribe(private_list)['status'], 'success')
        self.assertTrue(private_list.contact_ids)

    def test_public_list_accepts_public_user(self):
        public_list = self.env['mailing.list'].create({'name': 'Public', 'is_public': True})
<<<<<<< 724114019c99840fd7263e0f5e9bde44b96fbd56
        self.assertEqual(self._subscribe(public_list)['status'], 'success')
||||||| 5a76952489b7838a2a109b012962ba4c4868d24c
        self.assertEqual(self._subscribe(public_list)['toast_type'], 'success')
=======
        self.assertEqual(self._subscribe(public_list)['toast_type'], 'success')


@tagged('-at_install', 'post_install')
class TestMassMailingWebsiteForm(HttpCase):

    def test_malformed_list_ids(self):
        response = self.url_open('/website/form/mailing.contact', data={
            'email': 'joe@example.com',
            'list_ids': 'abc',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'error': 'Mailing List(s) not found!'})
>>>>>>> 73a460c1df9c05e80decf8ed8cce1e3276cb51e1
