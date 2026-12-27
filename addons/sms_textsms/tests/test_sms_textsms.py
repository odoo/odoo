from unittest.mock import patch

import requests

from odoo.addons.iap_mail.models.iap_account import IapAccount
from odoo.addons.sms_textsms.tests.common import TEXTSMS_LOGGER, TextSMSCommon
from odoo.exceptions import AccessError
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestSmsTextSMS(TextSMSCommon):

    def test_request_content(self):
        sms = self._create_sms()
        with self.mock_textsms() as calls:
            sms.send(unlink_sent=False)
        self.assertEqual(len(calls), 1)
        service, params, request = calls[0]
        self.assertEqual(service, 'sendbulk')
        self.assertEqual(params, {
            'count': 1,
            'smslist': [{
                'apikey': 'fake-api-key-1',
                'clientsmsid': 1,
                'message': sms.body,
                'mobile': '254700000000',
                'partnerID': 'partner-1',
                'pass_type': 'plain',
                'shortcode': 'SENDER1',
            }],
        })
        self.assertNotIn('fake-api-key-1', request.url)
        self.assertEqual(sms.state, 'pending')

    def test_groups_of_20(self):
        """ Groups combine different contents, and are also made when the API class is
        called directly (e.g. when testing a mailing). """
        for same_body in (False, True):
            sms_all = self._create_sms(45, same_body=same_body)
            messages = [
                {'content': body, 'numbers': [{'number': sms.number, 'uuid': sms.uuid} for sms in sms_group]}
                for body, sms_group in sms_all.grouped('body').items()
            ]
            for send in (
                lambda sms_all=sms_all: sms_all.send(unlink_sent=False),
                lambda messages=messages: self.company._get_textsms_api()._send_sms_batch(messages),
            ):
                with self.subTest(same_body=same_body), self.mock_textsms() as calls:
                    send()
                    self.assertEqual([params['count'] for _service, params, _request in calls], [20, 20, 5])
                    sent = []
                    for _service, params, _request in calls:
                        smslist = params['smslist']
                        self.assertEqual([sms['clientsmsid'] for sms in smslist], list(range(1, len(smslist) + 1)))
                        sent += [('+' + sms['mobile'], sms['message']) for sms in smslist]
                    self.assertCountEqual(sent, [(sms.number, sms.body) for sms in sms_all])
            self.assertEqual(set(sms_all.mapped('state')), {'pending'})

    def test_match_replies(self):
        """ Replies in any order, with number or string references, under both spellings of
        the code: only the second SMS fails. """
        for code_key in ('response-code', 'respose-code'):
            for ref_type in (int, str):
                def handler(service, params):
                    replies = []
                    for sms in reversed(params['smslist']):
                        reply = self._get_textsms_sent(sms, clientsmsid=ref_type(sms['clientsmsid']))
                        code = reply.pop('response-code')
                        reply[code_key] = 1003 if sms['clientsmsid'] == 2 else code
                        replies.append(reply)
                    return {'responses': replies}

                with self.subTest(code_key=code_key, ref_type=ref_type), self.mock_textsms(handler):
                    sms_all = self._create_sms(3)
                    sms_all.send(unlink_sent=False)
                    self.assertEqual(sms_all.mapped('state'), ['pending', 'error', 'pending'])
                    self.assertEqual(sms_all[1].failure_type, 'sms_number_format')

    def test_codes(self):
        for code, sms_failure, notif_failure, notif_status in [
            (1001, 'textsms_invalid_sender', 'textsms_invalid_sender', 'exception'),
            (1002, 'unknown', 'sms_not_allowed', 'bounce'),
            (1003, 'sms_number_format', 'sms_number_format', 'exception'),
            (1004, 'sms_credit', 'sms_credit', 'exception'),
            (1005, 'sms_server', 'sms_server', 'exception'),
            (1006, 'textsms_wrong_credentials', 'textsms_wrong_credentials', 'exception'),
            (1007, 'sms_server', 'sms_server', 'exception'),
            (1009, 'unknown', 'unknown', 'exception'),
            (1010, 'unknown', 'unknown', 'exception'),
            (4090, 'sms_server', 'sms_server', 'exception'),
            (4091, 'textsms_wrong_credentials', 'textsms_wrong_credentials', 'exception'),
            (4092, 'textsms_wrong_credentials', 'textsms_wrong_credentials', 'exception'),
            (4093, 'unknown', 'unknown', 'exception'),
            (9999, 'unknown', 'unknown', 'exception'),
        ]:
            def handler(service, params):
                return {'responses': [
                    self._get_textsms_sent(sms, **{'response-code': code, 'response-description': 'Some text'})
                    for sms in params['smslist']
                ]}

            with (
                self.subTest(code=code),
                self.mock_textsms(handler),
                patch.object(IapAccount, '_send_no_credit_notification') as mock_no_credit,
            ):
                notification = self._send_to_partner()
                sms = self.env['sms.sms'].search([('uuid', '=', notification.sms_tracker_ids.sms_uuid)])
                self.assertEqual(sms.state, 'error')
                self.assertEqual(sms.failure_type, sms_failure)
                self.assertEqual(notification.failure_type, notif_failure)
                self.assertEqual(notification.notification_status, notif_status)
                self.assertTrue(notification.failure_reason)
                if notif_failure == 'unknown':
                    self.assertEqual(notification.failure_reason, 'Some text')
                self.assertFalse(notification.sms_tracker_ids.sms_textsms_next_check)
                mock_no_credit.assert_not_called()

    def test_group_error(self):
        """ An error without 'responses' applies to the whole group, and only to it. """
        replies = [(401, {'response-code': 1006, 'response-description': 'Invalid credentials'}), None]
        sms_all = self._create_sms(25)
        with self.mock_textsms(lambda service, params: replies.pop(0)) as calls:
            sms_all.send(unlink_sent=False)
        self.assertEqual(len(calls), 2)
        self.assertEqual(set(sms_all[:20].mapped('failure_type')), {'textsms_wrong_credentials'})
        self.assertEqual(set(sms_all[20:].mapped('state')), {'pending'})

    def test_missing_from_reply(self):
        def handler(service, params):
            return {'responses': [self._get_textsms_sent(sms) for sms in params['smslist'][1:]]}

        sms_all = self._create_sms(2)
        with self.mock_textsms(handler):
            sms_all.send(unlink_sent=False)
            self.assertEqual(sms_all.mapped('state'), ['error', 'pending'])
            self.assertEqual(sms_all[0].failure_type, 'unknown')
            notification = self._send_to_partner()
        self.assertEqual(notification.failure_type, 'unknown')
        self.assertIn('may have been sent, check TextSMS before resending', notification.failure_reason)

    def test_no_usable_reply(self):
        for reply in (
            requests.exceptions.ReadTimeout('timeout'),
            requests.exceptions.ConnectionError('unreachable'),
            (502, b'<html>Bad gateway</html>'),
            (200, b'[]'),
        ):
            with self.subTest(reply=reply), self.mock_textsms(lambda service, params: reply) as calls:
                with self.assertLogs(TEXTSMS_LOGGER, level='WARNING') as capture:
                    notification = self._send_to_partner()
                self.assertEqual(len(capture.output), 1)
                self.assertEqual(len(calls), 1, 'Never retry')
                self.assertEqual(notification.failure_type, 'sms_server')
                self.assertIn('may have been sent', notification.failure_reason)

    def test_missing_configuration(self):
        for field_name in ('sms_textsms_api_key', 'sms_textsms_partner_code'):
            with self.subTest(field_name=field_name), self.mock_textsms() as calls:
                self._setup_textsms(self.company, 1)
                self.company[field_name] = False
                sms = self._create_sms()
                sms.send(unlink_sent=False)
                self.assertFalse(calls)
                self.assertEqual(sms.failure_type, 'textsms_wrong_credentials')

    def test_sender_by_type(self):
        """ Both types are sent in one request, each with its own sender ID. """
        sms_marketing = self._create_sms(1, body='Advert', sms_type='marketing')
        sms_alert = self._create_sms(1, body='Order', sms_type='alert')
        sms_no_type = self._create_sms(1, body='Other')  # considered as an alert by SMS
        with self.mock_textsms() as calls:
            (sms_marketing + sms_alert + sms_no_type).send(unlink_sent=False)
        self.assertEqual(len(calls), 1)
        self.assertEqual({sms['message']: sms['shortcode'] for sms in calls[0][1]['smslist']}, {
            'Advert': 'PROMO1',
            'Order': 'SENDER1',
            'Other': 'SENDER1',
        })

    def test_sender_missing(self):
        """ Only SMS of the type without sender ID fail, the other one is never used. """
        for field_name, failing_type, sent_type, reason in [
            ('sms_textsms_sender_promotional', 'marketing', 'alert', 'No promotional sender ID is set for TextSMS.'),
            ('sms_textsms_sender_transactional', 'alert', 'marketing', 'No transactional sender ID is set for TextSMS.'),
        ]:
            with self.subTest(field_name=field_name), self.mock_textsms() as calls:
                self._setup_textsms(self.company, 1)
                self.company[field_name] = False
                sms_failing = self._create_sms(1, body='Failing', sms_type=failing_type)
                sms_failing.send(unlink_sent=False)
                self.assertFalse(calls)
                self.assertEqual(sms_failing.failure_type, 'textsms_invalid_sender')

                sms_failing, sms_sent = (
                    self._create_sms(1, body=sms_type, sms_type=sms_type) for sms_type in (failing_type, sent_type)
                )
                (sms_failing + sms_sent).send(unlink_sent=False)
                self.assertEqual(sms_failing.failure_type, 'textsms_invalid_sender')
                self.assertEqual(sms_sent.state, 'pending')
                self.assertEqual([[sms['message'] for sms in params['smslist']] for _service, params, _request in calls], [[sent_type]])

                [result] = self.company._get_textsms_api()._send_sms_batch([{
                    'content': 'Hello',
                    'numbers': [{'number': self.numbers[0], 'uuid': '1'}],
                    'sms_type': failing_type,
                }])
                self.assertEqual(result['failure_reason'], reason)

    def test_sender_without_type(self):
        """ The type is not given when testing a mailing. """
        messages = [{'content': 'Hello', 'numbers': [{'number': self.numbers[0], 'uuid': '1'}]}]
        sms_api = self.company._get_textsms_api()
        with self.mock_textsms() as calls:
            sms_api._send_sms_batch(messages)
            self.company.sms_textsms_sender_transactional = False
            sms_api._send_sms_batch(messages)
            self.company.sms_textsms_sender_promotional = False
            [result] = sms_api._send_sms_batch(messages)
        self.assertEqual([params['smslist'][0]['shortcode'] for _service, params, _request in calls], ['SENDER1', 'PROMO1'])
        self.assertEqual(result['state'], 'textsms_invalid_sender')
        self.assertEqual(result['failure_reason'], 'No sender ID is set for TextSMS.')

    def test_send_as_employee(self):
        """ Internal users can send SMS, without having access to the configuration. """
        partner = self.partner.with_user(self.user_employee)
        self.assertFalse(partner.env.user.has_group('base.group_system'))
        with self.mock_textsms() as calls:
            message = partner.env['sms.composer'].with_context(
                active_id=partner.id,
                active_model='res.partner',
            ).create({'body': 'Hello'})._action_send_sms()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1]['smslist'][0]['apikey'], 'fake-api-key-1')
        self.assertEqual(message.sudo().notification_ids.notification_status, 'pending')

        company = self.company.with_user(self.user_employee)
        for field_name in (
            'sms_textsms_api_key',
            'sms_textsms_partner_code',
            'sms_textsms_sender_promotional',
            'sms_textsms_sender_transactional',
        ):
            with self.subTest(field_name=field_name), self.assertRaises(AccessError):
                company.read([field_name])

    def test_multi_company(self):
        sms_all = (
            self._create_sms(1)
            + self._create_sms(1, company=self.company_textsms_2)
            + self._create_sms(1, company=self.company_iap)
        )
        with self.mockSMSGateway(), self.mock_textsms() as calls:
            sms_all.send()
            self.assertEqual(self._sms_api_contact_iap_mock.call_count, 1)
        self.assertEqual(
            [(params['smslist'][0]['apikey'], params['smslist'][0]['shortcode']) for _service, params, _request in calls],
            [('fake-api-key-1', 'SENDER1'), ('fake-api-key-2', 'SENDER2')],
        )
        self.assertEqual(set(sms_all.mapped('state')), {'pending'})

    def test_logs(self):
        """ Neither the API key nor phone numbers coming from TextSMS are logged or stored. """
        def handler(service, params):
            return {'responses': [self._get_textsms_sent(sms, **{
                'response-code': 9999,
                'response-description': f"Error {sms['apikey']} for {sms['mobile']}",
            }) for sms in params.get('smslist', [])]}

        error = requests.exceptions.ConnectionError('fake-api-key-1 254700000000')
        with self.assertLogs('odoo.addons', level='DEBUG') as capture:
            for reply in (handler, lambda service, params: error, None):
                with self.mock_textsms(reply):
                    notification = self._send_to_partner()
                    self.company._get_textsms_api()._get_balance()
                    self.company._get_textsms_api()._get_delivery_report('1')
                    self.assertNotIn('fake-api-key-1', notification.failure_reason or '')
                    self.assertNotIn('254700000000', notification.failure_reason or '')
        logs = '\n'.join(capture.output)
        self.assertNotIn('fake-api-key-1', logs)
        self.assertNotIn('Error *** for 254', logs)
