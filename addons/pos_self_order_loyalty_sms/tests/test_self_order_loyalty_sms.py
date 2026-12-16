# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest.mock import patch
from uuid import uuid4

import odoo.tests
from odoo import fields
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest
from odoo.addons.sms.tests.common import SMSCase
from odoo.tools import mute_logger


@odoo.tests.tagged('post_install', '-at_install')
class TestSelfOrderLoyaltySms(SMSCase, SelfOrderCommonTest):
    """Identification by phone number: the code is sent by SMS when the POS has "SMS Enabled".

    The code is pinned to 111111 (secrets.choice) to stand for the one read in the SMS.
    """

    def setUp(self):
        super().setUp()
        self.pos_config.company_id.country_id = self.env.ref('base.be')
        self.pos_config.write({
            'self_ordering_mode': 'kiosk',
            'available_preset_ids': [(5, 0)],
            'use_presets': False,
            'module_pos_sms': True,
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")

    def _jsonrpc(self, url, params):
        response = self.url_open(
            url,
            headers={"Content-Type": "application/json"},
            data=json.dumps({
                "jsonrpc": "2.0",
                "method": "call",
                "id": str(uuid4()),
                "params": {"access_token": self.pos_config.access_token, **params},
            }),
        )
        return response.json()

    def _request_code(self, identifier):
        with self.mockSMSGateway(), patch('secrets.choice', return_value='1'):
            return self._jsonrpc('/pos-self-order/send-identification-code', {'identifier': identifier})

    def _validate_code(self, identifier, code):
        return self._jsonrpc('/pos-self-order/validate-partner-code', {'identifier': identifier, 'code': code})['result']

    def _signed(self, partner):
        return self.env['pos.order']._get_signed_self_partner_id(self.pos_config, partner.id)

    def test_code_is_sent_by_sms_to_a_local_number(self):
        result = self._request_code('0470 12 34 56')
        self.assertEqual(result['result'], {'code_sent': True})
        self.assertSMSIapSent(['+32470123456'], content='111111')

    def test_new_customer_is_created_with_the_phone_number(self):
        self._request_code('0470 12 34 56')
        result = self._validate_code('+32 470 12 34 56', '111111')
        partner = self.env['res.partner'].search([('phone_sanitized', '=', '+32470123456')])
        self.assertRecordValues(partner, [{'name': '+32470123456', 'phone': '+32470123456'}])
        self.assertEqual([p['id'] for p in result['res.partner']], [self._signed(partner)])

    def test_existing_customer_is_found_by_phone_number(self):
        customer = self.env['res.partner'].create({'name': 'Phone Customer', 'phone': '+32 470 12 34 56'})
        self._request_code('0470123456')
        result = self._validate_code('0470123456', '111111')
        self.assertEqual([p['id'] for p in result['res.partner']], [self._signed(customer)])
        self.assertEqual(self.env['res.partner'].search([('phone_sanitized', '=', '+32470123456')]), customer)

    def test_unproven_phones_never_identify(self):
        """The phones typed in the self-order forms aren't proven: the contact or the delivery
        address holding them would be shared with whoever typed them."""
        attacker = self.env['res.partner'].create({'name': 'Attacker', 'email': 'attacker@example.com'})
        squatted = (
            # delivery form: the victim's phone with the attacker's email
            self.env['res.partner'].with_context(default_self_order_unverified=True).create({
                'name': 'Attacker', 'email': 'attacker@example.com', 'phone': '+32 470 12 34 56',
            })
            # delivery address of the identified attacker
            | self.env['res.partner'].create({
                'name': 'Victim', 'phone': '+32 470 12 34 56', 'type': 'delivery',
                'parent_id': attacker.id, 'self_order_unverified': True,
            })
        )
        self._request_code('0470123456')
        result = self._validate_code('0470123456', '111111')
        victim = self.env['res.partner'].search([('phone_sanitized', '=', '+32470123456')]) - squatted
        self.assertEqual(len(victim), 1, "The victim gets a contact of their own")
        self.assertEqual([p['id'] for p in result['res.partner']], [self._signed(victim)])

    def test_wrong_code_is_refused(self):
        self._request_code('0470123456')
        self.assertEqual(self._validate_code('0470123456', '222222')['res.partner'], [])
        self.assertFalse(self.env['res.partner'].search([('phone_sanitized', '=', '+32470123456')]))

    def test_number_of_another_country_is_accepted_with_its_prefix(self):
        result = self._request_code('+33 6 12 34 56 78')
        self.assertEqual(result['result'], {'code_sent': True})
        self.assertSMSIapSent(['+33612345678'], content='111111')

    @mute_logger('odoo.http')
    def test_invalid_number_is_refused(self):
        # Without "+", in the company's country (Belgium), where it isn't a valid number
        result = self._request_code('06 12 34 56 78 9')
        self.assertEqual(result['error']['data']['message'], 'Email address or phone number is invalid.')
        self.assertEqual(self._sms, [])

    @mute_logger('odoo.http')
    def test_phone_number_is_refused_without_sms(self):
        self.pos_config.module_pos_sms = False
        result = self._request_code('0470123456')
        self.assertEqual(result['error']['data']['message'], 'Email address is invalid.')
        self.assertEqual(self._sms, [])

    def test_email_code_is_not_sent_by_sms(self):
        result = self._request_code('customer@example.com')
        self.assertEqual(result['result'], {'code_sent': True})
        self.assertEqual(self._sms, [])

    def test_sms_per_hour_are_limited(self):
        now = fields.Datetime.now()
        self.env['pos_self_order_loyalty.otp'].create([{
            'identifier': f'+3247000{index:04d}',
            'company_id': self.pos_config.company_id.id,
            'sent_at': now,
            'expires_at': now,
        } for index in range(100)])
        result = self._request_code('0470123456')
        self.assertEqual(result['result'], {'code_sent': False, 'too_many_attempts': True})
        self.assertEqual(self._sms, [])
        # Emails aren't limited
        self.assertEqual(self._request_code('customer@example.com')['result'], {'code_sent': True})
