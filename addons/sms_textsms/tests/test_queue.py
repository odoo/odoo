import requests

from odoo.addons.sms_textsms.tests.common import TEXTSMS_LOGGER, TextSMSCommon
from odoo.tests import tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestTextSMSQueue(TextSMSCommon):

    def _set_batch_sizes(self):
        """ Use default sizes, whatever the configuration of the database. """
        self.env['ir.config_parameter'].sudo().search([
            ('key', 'in', ('sms.session.batch.size', 'sms_twilio.session.batch.size')),
        ]).unlink()

    def setUp(self):
        super().setUp()
        self._set_batch_sizes()

    def test_batch_size(self):
        SmsSms = self.env['sms.sms']
        self.assertEqual(SmsSms._get_send_batch_size(), 500, 'No TextSMS SMS is waiting')
        sms_iap = self._create_sms(1, company=self.company_iap)
        self.assertEqual(SmsSms._get_send_batch_size(), 500)
        self.assertEqual(sms_iap._get_send_batch_size(), 500)

        sms_textsms = self._create_sms(1, company=self.company_textsms_2)
        self.assertEqual(sms_textsms._get_send_batch_size(), 20)
        self.assertEqual(sms_iap._get_send_batch_size(), 500)
        self.assertEqual(SmsSms.with_company(self.company_iap)._get_send_batch_size(), 20, 'Current company uses IAP')

        sms_textsms.state = 'error'
        self.assertEqual(SmsSms._get_send_batch_size(), 500)

    def test_batch_size_message_company(self):
        """ The company of the message has priority on the one of the SMS. """
        message = self.partner.message_post(body='Hello')
        message.record_company_id = self.company_textsms_2
        sms = self._create_sms(1, company=self.company_iap)
        sms.mail_message_id = message
        self.assertEqual(self.env['sms.sms'].with_company(self.company_iap)._get_send_batch_size(), 20)
        message.record_company_id = self.company_iap
        sms.record_company_id = self.company_textsms_2
        self.assertEqual(self.env['sms.sms'].with_company(self.company_iap)._get_send_batch_size(), 500)

    def test_batch_size_twilio(self):
        if 'twilio' not in self.env['res.company']._fields['sms_provider'].get_values(self.env):
            self.skipTest('sms_twilio is not installed')
        self.company_iap.sms_provider = 'twilio'
        SmsSms = self.env['sms.sms'].with_company(self.company_iap)
        sms_twilio = self._create_sms(1, company=self.company_iap)
        self.assertEqual(SmsSms._get_send_batch_size(), 10)
        self._create_sms(1, company=self.company_textsms_2)
        self.assertEqual(SmsSms._get_send_batch_size(), 10)
        self.assertEqual(sms_twilio._get_send_batch_size(), 10)

    def test_queue_commits_each_group(self):
        """ Current company uses IAP, 45 SMS of another one are waiting. """
        self._create_sms(45, company=self.company_textsms_2)
        SmsSms = self.env['sms.sms'].with_company(self.company_iap)
        with self.mock_textsms() as calls:
            for expected_count, expected_remaining in ((20, 25), (20, 5), (5, 0)):
                self.commit_calls.clear()
                calls.clear()
                SmsSms._process_queue()
                self.assertEqual([params['count'] for _service, params, _request in calls], [expected_count])
                self.assertEqual(self.commit_calls, [(expected_count, expected_remaining)])

    @mute_logger(TEXTSMS_LOGGER)
    def test_queue_timeout_not_retried(self):
        sms_all = self._create_sms(2)
        with self.mock_textsms(lambda service, params: requests.exceptions.ReadTimeout()) as calls:
            self.env['sms.sms']._process_queue()
            self.env['sms.sms']._process_queue()
        self.assertEqual(len(calls), 1)
        self.assertEqual(sms_all.mapped('failure_type'), ['sms_server', 'sms_server'])
