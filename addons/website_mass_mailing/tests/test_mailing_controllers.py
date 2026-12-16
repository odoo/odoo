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
        return response.json().get('result', {'toast_type': 'error'})

    def test_private_list_requires_internal_user(self):
        private_list = self.env['mailing.list'].create({'name': 'Private', 'is_public': False})

        self.assertEqual(self._subscribe(private_list)['toast_type'], 'danger')
        self.assertFalse(private_list.contact_ids)

        self.authenticate('admin', 'admin')
        self.assertEqual(self._subscribe(private_list)['toast_type'], 'success')
        self.assertTrue(private_list.contact_ids)

    def test_public_list_accepts_public_user(self):
        public_list = self.env['mailing.list'].create({'name': 'Public', 'is_public': True})
        self.assertEqual(self._subscribe(public_list)['toast_type'], 'success')

    def test_subscribe_matches_contact_email_case_insensitively(self):
        public_list = self.env['mailing.list'].create({'name': 'Public', 'is_public': True})
        contact = self.env['mailing.contact'].create({'name': 'Joe', 'email': 'Joe@Example.com'})
        subscription = self.env['mailing.subscription'].create({
            'contact_id': contact.id,
            'list_id': public_list.id,
            'opt_out': True,
        })
        self.authenticate(None, None)

        self.assertEqual(self._subscribe(public_list)['toast_type'], 'success')
        self.assertEqual(public_list.contact_ids, contact, 'The existing contact should be reused')
        self.assertFalse(subscription.opt_out, 'The existing subscription should be opted in again')

        response = self.url_open(
            '/website_mass_mailing/is_subscriber',
            data=json.dumps({'params': {'list_id': public_list.id, 'subscription_type': 'email'}}),
            headers={'Content-Type': 'application/json'},
        )
        self.assertTrue(response.json()['result']['is_subscriber'])


@tagged('-at_install', 'post_install')
class TestMassMailingWebsiteForm(HttpCase):

    def test_malformed_list_ids(self):
        response = self.url_open('/website/form/mailing.contact', data={
            'email': 'joe@example.com',
            'list_ids': 'abc',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'error': 'Mailing List(s) not found!'})
