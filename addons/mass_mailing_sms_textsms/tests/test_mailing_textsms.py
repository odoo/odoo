from odoo.addons.sms_textsms.tests.common import TextSMSCommon
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestMailingTextSMS(TextSMSCommon):

    def _send_mailing(self):
        partner = self.env['res.partner'].create({'name': 'Customer', 'phone': self.numbers[0]})
        mailing = self.env['mailing.mailing'].create({
            'body_plaintext': 'Hello',
            'mailing_domain': repr([('id', '=', partner.id)]),
            'mailing_model_id': self.env['ir.model']._get_id('res.partner'),
            'mailing_type': 'sms',
            'sms_force_send': True,
            'subject': 'TextSMS',
        })
        mailing.action_send_sms()
        return self.env['mailing.trace'].search([('mass_mailing_id', '=', mailing.id)])

    def test_failure_types(self):
        for code, failure_type, trace_status in [
            (1001, 'textsms_invalid_sender', 'error'),
            (1006, 'textsms_wrong_credentials', 'error'),
            (1002, 'sms_not_allowed', 'bounce'),
        ]:
            with self.subTest(code=code), self.mock_textsms(lambda service, params: {'response-code': code}):
                trace = self._send_mailing()
                self.assertEqual(len(trace), 1)
                self.assertEqual(trace.failure_type, failure_type)
                self.assertEqual(trace.trace_status, trace_status)

    def test_sender(self):
        """ Mailings only use the promotional sender ID. """
        with self.mock_textsms() as calls:
            self._send_mailing()
            self.assertEqual([sms['shortcode'] for sms in calls[0][1]['smslist']], ['PROMO1'])
            calls.clear()
            self.company.sms_textsms_sender_promotional = False
            trace = self._send_mailing()
        self.assertFalse(calls)
        self.assertEqual(trace.failure_type, 'textsms_invalid_sender')
        self.assertEqual(trace.failure_reason, 'No promotional sender ID is set for TextSMS.')

    def test_delivered(self):
        with self.mock_textsms():
            trace = self._send_mailing()
        self.assertEqual(trace.trace_status, 'pending')
        tracker = trace.sms_tracker_ids
        self.assertTrue(tracker.sms_textsms_message_id)
        tracker._update_from_textsms_report('delivered', '')
        self.assertEqual(trace.trace_status, 'sent')

    def test_failure_types_ondelete(self):
        field = self.env['mailing.trace']._fields['failure_type']
        self.assertEqual(field.ondelete['textsms_invalid_sender'], 'set unknown')
        self.assertEqual(field.ondelete['textsms_wrong_credentials'], 'set unknown')
