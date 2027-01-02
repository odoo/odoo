import requests

from odoo.addons.sms_textsms.tests.common import TEXTSMS_LOGGER, TextSMSCommon
from odoo.exceptions import AccessError
from odoo.tests import Form, tagged
from odoo.tools import file_open, mute_logger


@tagged('post_install', '-at_install')
class TestTextSMSSettings(TextSMSCommon):

    def _check_balance(self, handler=None):
        with self.mock_textsms(handler) as calls:
            params = self.env['res.config.settings'].create({}).action_sms_textsms_check_balance()['params']
        for service, request_params, request in calls:
            self.assertEqual(service, 'getbalance')
            self.assertEqual(request_params, {'apikey': 'fake-api-key-1', 'partnerID': 'partner-1'})
            self.assertNotIn('fake-api-key-1', request.url)
        return params['type'], params['message']

    def test_balance(self):
        self.assertEqual(self._check_balance(), ('success', 'Remaining balance: 174.00'))

    def test_balance_wrong_credentials(self):
        reply = (401, {'response-code': 1006, 'response-description': 'Invalid credentials'})
        self.assertEqual(
            self._check_balance(lambda service, params: reply),
            ('danger', 'The TextSMS API key or partner ID is missing or wrong.'),
        )

    @mute_logger(TEXTSMS_LOGGER)
    def test_balance_unexpected(self):
        for reply in (
            {'response-code': 200, 'secret': 'raw'},
            {'response-code': 200, 'credit': 'raw'},
            {'response-code': 9999, 'response-description': 'raw'},
            (500, b'raw'),
            requests.exceptions.ReadTimeout('raw'),
        ):
            with self.subTest(reply=reply):
                self.assertEqual(
                    self._check_balance(lambda service, params: reply),
                    ('danger', 'The TextSMS balance could not be read. Please try again later.'),
                )

    def test_sender_required(self):
        """ At least one sender ID is required. """
        self.company.write({'sms_textsms_sender_promotional': False, 'sms_textsms_sender_transactional': False})
        with self.assertRaisesRegex(AssertionError, 'sms_textsms_sender'):
            Form(self.env['res.config.settings']).save()
        for field_name in ('sms_textsms_sender_promotional', 'sms_textsms_sender_transactional'):
            with self.subTest(field_name=field_name):
                self.company.write({'sms_textsms_sender_promotional': False, 'sms_textsms_sender_transactional': False})
                form = Form(self.env['res.config.settings'])
                setattr(form, field_name, 'SENDER')
                form.save()
                self.assertEqual(self.company[field_name], 'SENDER')

    def test_api_key_access(self):
        company = self.company.with_user(self.user_employee)
        with self.assertRaises(AccessError):
            company.read(['sms_textsms_api_key'])
        self.assertNotIn('sms_textsms_api_key', company.fields_get())

    def test_neutralize(self):
        self.env.flush_all()
        with file_open('sms_textsms/data/neutralize.sql') as file:
            self.env.cr.execute(file.read())
        self.env.invalidate_all()
        self.assertEqual(self.company.sms_textsms_api_key, 'dummykey')
        self.assertEqual(self.company_textsms_2.sms_textsms_api_key, 'dummykey')

    def test_uninstall(self):
        """ Apply what is done on selection values when uninstalling the module. """
        def process_ondelete(model_name, field_name, value):
            selection = self.env['ir.model.fields.selection'].search([
                ('field_id.model', '=', model_name),
                ('field_id.name', '=', field_name),
                ('value', '=', value),
            ])
            self.assertEqual(len(selection), 1)
            selection._process_ondelete()

        process_ondelete('res.company', 'sms_provider', 'textsms')
        self.assertEqual(self.company.sms_provider, 'iap')
        self.assertEqual(self.company_textsms_2.sms_provider, 'iap')

        for failure_type in ('textsms_invalid_sender', 'textsms_wrong_credentials'):
            with self.subTest(failure_type=failure_type):
                sms = self._create_sms()
                sms.write({'failure_type': failure_type, 'state': 'error'})
                notification = self.env['mail.notification'].create({
                    'failure_type': failure_type,
                    'mail_message_id': self.partner.message_post(body='Hello').id,
                    'notification_status': 'exception',
                    'notification_type': 'sms',
                    'res_partner_id': self.partner.id,
                })
                process_ondelete('sms.sms', 'failure_type', failure_type)
                process_ondelete('mail.notification', 'failure_type', failure_type)
                self.assertEqual(sms.failure_type, 'unknown')
                self.assertEqual(notification.failure_type, 'unknown')
