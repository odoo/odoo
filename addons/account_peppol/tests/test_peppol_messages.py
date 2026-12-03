import json
from lxml import etree
from unittest.mock import patch

from odoo import Command
from odoo.tests.common import freeze_time, tagged

from odoo.addons.account.tests.test_account_move_send import TestAccountMoveSendCommon
from odoo.addons.account_peppol.tests.common import (
    mock_ack,
    mock_documents_retrieval,
    mock_lookup_not_found,
    mock_lookup_success,
    mock_send_document,
    mock_send_response,
)
from odoo.addons.mail.tests.common import MailCommon


@freeze_time('2023-01-01')
@tagged('-at_install', 'post_install')
class TestPeppolMessage(TestAccountMoveSendCommon, MailCommon):
    _test_user_groups = None  # FIXME list needed groups

    MESSAGE_UUID = '87b3d068-4da3-49c8-845c-ff2540e6b7d9'

    @classmethod
    def _activate_multi_company(cls):
        # Disable the MailCommon company creation that clashes with the accounting ones
        return

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_str('account_peppol.edi.mode', 'test')

        cls.env.company.write({
            'country_id': cls.env.ref('base.be').id,
            'routing_identifier': '0208:0477472701',
            'account_peppol_proxy_state': 'receiver',
        })

        edi_identification = cls.env['account_edi_proxy_client.user']._get_proxy_identification(cls.env.company, 'peppol')
        cls.private_key = cls.env['certificate.key'].create({
            'name': 'Test key PEPPOL',
            'content': cls.file_read('account_peppol/tests/assets/private_key.pem'),
        })
        cls.proxy_user = cls.env['account_edi_proxy_client.user'].create({
            'id_client': 'test_id_client',
            'proxy_type': 'peppol',
            'edi_mode': 'test',
            'edi_identification': edi_identification,
            'private_key_id': cls.private_key.id,
            'refresh_token': 'deadbeef-0000-0000-0000-000000000000',
        })

        cls.invalid_partner, cls.valid_partner, cls.incoming_invoice_partner = cls.env['res.partner'].create([{
            'name': 'Wintermute',
            'city': 'Charleroi',
            'country_id': cls.env.ref('base.be').id,
            'routing_identifier': '0208:0403019261',
        }, {
            'name': 'Molly',
            'city': 'Namur',
            'email': 'Namur@company.com',
            'country_id': cls.env.ref('base.be').id,
            'routing_identifier': '0208:0428759497',
        }, {
            'name': 'SupplierOfficialName Ltd',
            'vat': 'GB353868127',
            'country_id': cls.env.ref('base.uk').id,
            'routing_identifier': '0088:9780471117094',
        }])

        cls.env['res.partner.bank'].create({
            'account_number': '0144748555',
            'partner_id': cls.env.company.partner_id.id,
            'allow_out_payment': True,
        })

    def create_move(self, partner, company=None):
        return self.env['account.move'].create({
            'move_type': 'out_invoice',
            'company_id': (company or self.env.company).id,
            'partner_id': partner.id,
            'date': '2023-01-01',
            'ref': 'Test reference',
            'invoice_line_ids': [
                (0, 0, {
                    'name': 'line 1',
                    'product_id': self.product_a.id,
                }),
                (0, 0, {
                    'name': 'line 2',
                    'product_id': self.product_a.id,
                }),
            ],
        })

    def test_non_xml_compatible_characters(self):
        """
        Test that non xml compatible characters doesn't block Peppol Invoice sending
        """
        move = self.create_move(self.valid_partner)
        product_a = self._create_product(
            name='Test\x02Product',
            lst_price=1000.0,
            standard_price=800.0
        )
        move.invoice_line_ids[0].product_id = product_a
        move.action_post()

        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, sending_methods=['peppol'])
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')

        with mock_send_document():
            wizard.action_send_and_print()
        self.assertEqual(self._get_mail_message(move).preview, 'The invoice has been sent to the Peppol Access Point. The following attachments were sent with the XML:')

    @mock_lookup_success('0208:0428759497')
    def test_attachment_placeholders(self):
        move = self.create_move(self.valid_partner)
        move.action_post()

        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, default=True)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')

        # the ubl xml placeholder should be generated
        self._assert_mail_attachments_widget(wizard, [
            {
                'mimetype': 'application/pdf',
                'name': 'INV_2023_00001.pdf',
                'placeholder': True,
            },
            {
                'mimetype': 'application/xml',
                'name': 'INV_2023_00001_ubl_bis3.xml',
                'placeholder': True,
            },
        ])

        wizard.sending_methods = ['peppol']
        with mock_send_document():
            wizard.action_send_and_print()
        self.assertEqual(self._get_mail_message(move).preview, 'The invoice has been sent to the Peppol Access Point. The following attachments were sent with the XML:')

    def test_send_peppol_alerts_not_valid_partner(self):
        self.env = self.env(context={**self.env.context, 'lang': 'en_US'})
        move = self.create_move(self.invalid_partner)
        self.invalid_partner.invoice_edi_format = 'ubl_bis3'
        move.action_post()
        self.flush_tracking()  # only track messages generated by the send wizard

        with self.mock_mail_gateway(), self.mock_mail_app():
            with (
                mock_lookup_not_found('0208:0403019261'),
                mock_lookup_not_found('9925:be3141592654'),
            ):
                wizard = self.create_send_and_print(move, default=True)
            self.flush_tracking()
        # check manual tracking
        peppol_track_msg = self._new_msgs
        self.assertEqual(len(peppol_track_msg), 1)
        self.assertMessageFields(peppol_track_msg, {
            'body': '',
            'model': self.invalid_partner._name,
            'res_id': self.invalid_partner.id,
            'subtype_id': self.env.ref('mail.mt_note'),
            'tracking_values': [('peppol_verification_state', 'selection', 'Unchecked', 'Partner is not on Peppol', {'company': self.env.company})],
        })

        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        self.assertEqual(self.invalid_partner.peppol_verification_state, 'not_valid')  # not on peppol at all
        self.assertFalse(wizard.sending_methods and 'peppol' in wizard.sending_methods)  # peppol is not checked
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])  # peppol is not possible to select
        self.assertFalse(wizard.alerts)  # there is no alerts

    def test_send_peppol_alerts_not_valid_format_partner(self):
        self.valid_partner.invoice_edi_format = 'nlcius'
        move = self.create_move(self.valid_partner)
        move.action_post()
        with (
            mock_lookup_success('0208:0428759497', services=[]),
            mock_lookup_not_found('9925:be2718281828'),
        ):
            wizard = self.create_send_and_print(move, sending_methods=['peppol'])  # Peppol not checked by default, force it

        self.assertEqual(wizard.invoice_edi_format, 'nlcius')
        self.assertEqual(self.valid_partner.peppol_verification_state, 'not_valid_format')  # on peppol but can't receive bis3
        self.assertTrue('account_peppol_warning_partner' in wizard.alerts)

    def test_send_peppol_alerts_invalid_partner(self):
        """If there's already account_edi_ubl_cii_configure_partner, the warning should not appear."""
        move = self.create_move(self.invalid_partner)
        move.action_post()
        self.invalid_partner.routing_identifier = False
        with (
            mock_lookup_not_found('0208:0403019261'),
            mock_lookup_not_found('9925:be3141592654'),
        ):
            wizard = self.create_send_and_print(move, default=True)
        self.assertFalse(wizard.sending_methods and 'peppol' in wizard.sending_methods)  # by default peppol is not selected for non-valid partners
        wizard.sending_method_checkboxes = {**wizard.sending_method_checkboxes, 'peppol': {'checked': True}}
        self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)
        self.assertTrue('account_edi_ubl_cii_configure_partner' in wizard.alerts)
        self.assertFalse('account_peppol_warning_partner' in wizard.alerts)

    def test_resend_error_peppol_message(self):
        # should be able to resend error invoices
        move = self.create_move(self.valid_partner)
        move.action_post()

        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, default=True)

        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)
        with mock_send_document(messages=[{'message_uuid': self.MESSAGE_UUID}]):
            wizard.with_env(self.env).action_send_and_print()

        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'outgoing', 'state': 'error'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()

        self.assertRecordValues(
            move, [{
                'peppol_move_state': 'error',
                'peppol_message_uuid': self.MESSAGE_UUID,
            }])

        # we can't send the ubl document again unless we regenerate the pdf
        move.invoice_pdf_report_file = False
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, default=True)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)

        with mock_send_document(messages=[{'message_uuid': self.MESSAGE_UUID}]):
            wizard.action_send_and_print()

        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')

    def test_send_success_message(self):
        # should be able to send valid invoices correctly
        # attachment should be generated
        # peppol_move_state should be set to done
        move = self.create_move(self.valid_partner)
        move.action_post()

        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, default=True)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)

        with mock_send_document(messages=[{'message_uuid': self.MESSAGE_UUID}]):
            wizard.action_send_and_print()

        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'outgoing'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertRecordValues(move, [{
                'peppol_move_state': 'done',
                'peppol_message_uuid': self.MESSAGE_UUID,
            }],
        )
        self.assertTrue(bool(move.ubl_cii_xml_file))

    def test_send_invalid_edi_user(self):
        # an invalid edi user should not be able to send invoices via peppol
        self.env.company.account_peppol_proxy_state = 'rejected'

        move = self.create_move(self.valid_partner)
        move.action_post()
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, default=True)
        self.assertTrue('peppol' not in wizard.sending_method_checkboxes)

    def test_receive_error_peppol(self):
        # an error peppol message should be created
        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming', 'filename': 'incoming_invoice', 'state': 'error'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(
            move, [{
                'peppol_move_state': 'error',
                'move_type': 'in_invoice',
            }])

    def test_receive_success_peppol(self):
        # a correct move should be created
        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(
            move, [{
                'peppol_move_state': 'done',
                'move_type': 'in_invoice',
            }])

    def test_received_bill_notification(self):
        peppol_purchase_journal = self.env.company.peppol_purchase_journal_id
        peppol_purchase_journal.incoming_einvoice_notification_email = 'oops_another_bill@example.com'
        self.env.company.email = 'hq@example.com'

        with self.mock_mail_gateway(), mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        self.assertSentEmail(
            '"company_1_data" <hq@example.com>',
            ['oops_another_bill@example.com'],
            subject=f"{self.env.company.name} - New invoice in {peppol_purchase_journal.display_name} journal",
        )

    def test_receive_peppol_message_request_retry(self):
        """ A message whose import failed is tracked as 'error' and can be retried on its own. """
        with (
            patch.object(self.env.registry['account_edi_proxy_client.user'], '_peppol_import_invoice', return_value=False),
            mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]),
            mock_ack(),
        ):
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        request = self.env['peppol.message.request'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(request, [{'status': 'error', 'error_reason': 'Import failed', 'xml_filename': 'incoming_invoice.xml.xml'}])
        self.assertTrue(request.xml_file.content.startswith(b'<?xml'), "the decrypted document should be kept")
        self.assertFalse(self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)]))

        EdiUser = self.env.registry['account_edi_proxy_client.user']
        call_peppol_proxy = EdiUser._call_peppol_proxy
        sent_domains = []

        def mock_call_peppol_proxy(edi_user, endpoint, params=None):
            if endpoint.endswith('get_all_documents'):
                sent_domains.append(dict(params['domain']))
            return call_peppol_proxy(edi_user, endpoint, params=params)

        with (
            patch.object(EdiUser, '_call_peppol_proxy', mock_call_peppol_proxy),
            mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]),
            mock_ack(),
        ):
            request.action_retry()

        self.assertEqual([domain.get('message_uuids') for domain in sent_domains], [[self.MESSAGE_UUID]])
        self.assertRecordValues(request, [{'status': 'done', 'error_reason': False}])
        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(move, [{'peppol_move_state': 'done', 'move_type': 'in_invoice'}])

    def test_receive_peppol_message_request_not_returned(self):
        """ A message listed by `get_all_documents` but not returned by `get_document` is tracked as 'error'. """
        EdiUser = self.env.registry['account_edi_proxy_client.user']
        call_peppol_proxy = EdiUser._call_peppol_proxy

        def mock_call_peppol_proxy(edi_user, endpoint, params=None):
            if endpoint.endswith('get_document'):
                return {}
            return call_peppol_proxy(edi_user, endpoint, params=params)

        with (
            patch.object(EdiUser, '_call_peppol_proxy', mock_call_peppol_proxy),
            mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]),
        ):
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        request = self.env['peppol.message.request'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(request, [{'status': 'error', 'error_reason': 'Not returned by the proxy'}])

    def test_receive_peppol_document_parsing_failure_creates_empty_move(self):
        # return False to simulate an error during the parsing
        with patch(
            'odoo.addons.account.models.account_move.AccountMove._extend_with_attachments',
            return_value=False,
        ):
            with self.mock_mail_gateway(), mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]), mock_ack():
                self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertTrue(move, "the move should still have been created")

        # Move should be fully empty
        self.assertFalse(move.invoice_line_ids)
        self.assertFalse(move.partner_id)
        self.assertEqual(move.amount_total, 0)
        self.assertEqual(move.state, 'draft')
        self.assertEqual(move.peppol_move_state, 'done')

        messages = self.env['mail.message'].search([
            ('model', '=', 'account.move'),
            ('res_id', '=', move.id),
        ])
        self.assertTrue(
            messages.filtered(lambda m: 'error' in (m.body or '').lower()),
            "an error should be surfaced to the user on the failed import",
        )

        # document must be attached even if there's nothing
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'account.move'),
            ('res_id', '=', move.id),
        ])
        self.assertTrue(attachment, "the original document should still be attached to the move")

    def test_peppol_document_retrieval_with_company_context(self):
        # Ensure that the bill creation is done using the move company/proxy user context

        other_company = self.setup_other_company()['company']
        self.env["ir.default"].create({
            'company_id': other_company.id,
            'field_id': self.env['ir.model.fields']._get('res.partner', 'company_id').id,
            'json_value': other_company.id,
        })
        initial_company = self.env.company
        with (
            mock_documents_retrieval([{'uuid': '11111111-1111-4111-8111-111111111111'}]),
            mock_ack(),
        ):
            self.env['account_edi_proxy_client.user']\
                .with_company(other_company)\
                .with_context(allowed_company_ids=[other_company.id, self.env.company.id])\
                ._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', '11111111-1111-4111-8111-111111111111')])
        self.assertRecordValues(
            move, [{
                'company_id': initial_company.id,
                'peppol_move_state': 'done',
                'move_type': 'in_invoice',
            }])

    def test_validate_partner(self):
        new_partner = self.env['res.partner'].create({
            'name': 'Deanna Troi',
            'city': 'Namur',
            'country_id': self.env.ref('base.be').id,
        })
        self.assertRecordValues(
            new_partner, [{
                'peppol_verification_state': 'not_verified',
                'routing_identifier': False,
            }])

        new_partner.routing_identifier = '0208:0477472701'
        with mock_lookup_success('0208:0477472701'):
            new_partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(
            new_partner, [{
                'peppol_verification_state': 'valid',
                'routing_identifier': '0208:0477472701',
            }])

        new_partner.routing_identifier = '0208:0403019261'
        with (
            mock_lookup_not_found('0208:0403019261'),
            mock_lookup_not_found('9925:be3141592654'),
        ):
            new_partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(
            new_partner, [{
                'peppol_verification_state': 'not_valid',
                'routing_identifier': '0208:0403019261',
            }])

        # the participant exists on the network but cannot receive XRechnung
        new_partner.write({
            'invoice_edi_format': 'xrechnung',
            'routing_identifier': '0208:0477472701',
        })
        with (
            mock_lookup_success('0208:0477472701'),
            mock_lookup_not_found('9925:be0477472701'),
        ):
            new_partner.button_account_peppol_check_partner_endpoint()
            self.assertRecordValues(
                new_partner, [{
                    'peppol_verification_state': 'not_valid_format',
                    'routing_identifier': '0208:0477472701',
                }])

    def test_peppol_send_multi_async(self):
        company_2 = self.setup_other_company()['company']
        company_2.write({
            'routing_identifier': '0230:C2584563200',
            'country_id': self.env.ref('base.be').id,
        })
        with mock_lookup_success('0208:0477472701'):
            new_partner = self.env['res.partner'].create({
                'name': 'Deanna Troi',
                'city': 'Namur',
                'country_id': self.env.ref('base.be').id,
                'routing_identifier': '0208:0477472701',
                'invoice_edi_format': 'ubl_bis3',
            })

        # partner is valid for company 1
        self.assertRecordValues(new_partner, [{
            'peppol_verification_state': 'valid',
            'routing_identifier': '0208:0477472701',
            'invoice_edi_format': 'ubl_bis3',
        }])
        # but not valid for company 2
        new_partner.with_company(company_2).invoice_edi_format = 'nlcius'
        with (
            mock_lookup_success('0208:0477472701'),
            mock_lookup_not_found('9925:be0477472701'),
        ):
            new_partner.button_account_peppol_check_partner_endpoint(company=company_2)
        self.assertRecordValues(new_partner.with_company(company_2), [{
            'peppol_verification_state': 'not_valid_format',
            'routing_identifier': '0208:0477472701',
            'invoice_edi_format': 'nlcius',
        }])
        move_1 = self.create_move(new_partner)
        move_2 = self.create_move(new_partner)
        move_3 = self.create_move(new_partner, company_2)
        (move_1 + move_2 + move_3).action_post()

        with (
            mock_lookup_success('0208:0477472701'),
            mock_lookup_not_found('9925:be0477472701'),
        ):
            wizard = self.create_send_and_print(move_1 + move_2 + move_3)
        with mock_send_document():
            wizard.action_send_and_print()
        self.assertEqual((move_1 + move_2 + move_3).mapped('is_being_sent'), [True, True, True])
        # the cron is ran asynchronously and should be agnostic from the current self.env.company
        with (
            self.enter_registry_test_mode(),
            mock_send_document(),
        ):
            self.env.ref('account.ir_cron_account_move_send').with_company(company_2).method_direct_trigger()
        # only move 1 & 2 should be processed, move_3 is related to an invalid partner (with regard to company_2) thus should not be sent
        self.assertRecordValues((move_1 + move_2 + move_3), [
            {'peppol_move_state': 'processing', 'is_move_sent': True},
            {'peppol_move_state': 'processing', 'is_move_sent': True},
            {'peppol_move_state': False, 'is_move_sent': True},  # only sent by email
        ])

    def test_available_peppol_sending_methods(self):
        company_us = self.setup_other_company()['company']  # not a valid Peppol country
        self.assertTrue('peppol' in self.valid_partner.with_company(self.env.company).available_peppol_sending_methods)
        self.assertFalse('peppol' in self.valid_partner.with_company(company_us).available_peppol_sending_methods)

    def test_available_peppol_edi_formats(self):
        self.valid_partner.invoice_sending_method = 'peppol'
        self.assertFalse('facturx' in self.valid_partner.available_peppol_edi_formats)
        self.valid_partner.invoice_sending_method = 'email'
        self.assertTrue('facturx' in self.valid_partner.available_peppol_edi_formats)

    def test_peppol_default_ubl_bis3_single(self):
        """In single invoice sending, if a partner is set on 'by Peppol' sending method,
        and has no specific e-invoice format, we should default on BIS3
        and generate invoices without errors.
        """
        self.valid_partner.invoice_edi_format = False

        move = self.create_move(self.valid_partner)
        move.action_post()
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move, default=True)
        self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        with mock_send_document():
            wizard.action_send_and_print()
        self.assertTrue(move.ubl_cii_xml_file)
        self.assertEqual(move.peppol_move_state, 'processing')

    def test_peppol_default_ubl_bis3_multi(self):
        """In multi-sending, if a partner is set on 'by Peppol' sending method, and
        has no specific e-invoice format, we should default on BIS3
        and generate invoices without errors.
        """
        self.valid_partner.invoice_edi_format = False

        move_1 = self.create_move(self.valid_partner)
        move_2 = self.create_move(self.valid_partner)
        moves = (move_1 + move_2)
        moves.action_post()
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(moves, default=True)
        expected_result = {
            "peppol": {
                "count": 2,
                "label": "by Peppol",
                "moves": [
                    {"id": move_1.id, "name": move_1.name, "partner_name": "Molly"},
                    {"id": move_2.id, "name": move_2.name, "partner_name": "Molly"},
                ],
            },
        }
        self.assertEqual(wizard.summary_data, expected_result)
        wizard.action_send_and_print()
        with (
            mock_send_document(),
            self.enter_registry_test_mode(),
        ):
            self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()

        self.assertEqual(len(moves.filtered('ubl_cii_xml_file')), 2)
        self.assertEqual(moves.mapped('peppol_move_state'), ['processing', 'processing'])

    def test_peppol_multi_moves_without_email(self):
        """In multi-sending, the invoices that would only be sent by email to a partner without
        one are listed apart, but not the ones still sent by Peppol.
        """
        self.valid_partner.email = False
        self.partner_a.write({'email': False, 'invoice_sending_method': 'email'})
        self.partner_b.invoice_sending_method = 'email'
        peppol_move = self.create_move(self.valid_partner)
        no_email_move = self.create_move(self.partner_a)
        email_move = self.create_move(self.partner_b)
        moves = peppol_move + no_email_move + email_move
        moves.action_post()
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(moves, default=True)
        self.assertEqual(wizard.summary_data, {
            "peppol": {
                "count": 1,
                "label": "by Peppol",
                "moves": [{"id": peppol_move.id, "name": peppol_move.name, "partner_name": "Molly"}],
            },
            "email": {
                "count": 1,
                "label": "by Email",
                "moves": [{"id": email_move.id, "name": email_move.name, "partner_name": "partner_b"}],
            },
            "email_missing": {
                "count": 1,
                "label": "without email address",
                "moves": [{"id": no_email_move.id, "name": no_email_move.name, "partner_name": "partner_a"}],
                "is_error": True,
            },
        })

    def test_peppol_only_sending_method_batch_no_false_error(self):
        """ A move sent via Peppol as its only sending method must be considered as sent, not flagged
        as 'generated but not sent'.
        """
        self.valid_partner.invoice_edi_format = False
        self.valid_partner.email = False

        move_1 = self.create_move(self.valid_partner)
        move_2 = self.create_move(self.valid_partner)
        moves = (move_1 + move_2)
        moves.action_post()
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(moves, default=True)
        expected_result = {
            "peppol": {
                "count": 2,
                "label": "by Peppol",
                "moves": [
                    {"id": move_1.id, "name": move_1.name, "partner_name": "Molly"},
                    {"id": move_2.id, "name": move_2.name, "partner_name": "Molly"},
                ],
            },
        }
        self.assertEqual(wizard.summary_data, expected_result)
        wizard.action_send_and_print()
        with (
            mock_send_document(),
            self.enter_registry_test_mode(),
        ):
            self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()

        self.assertEqual(moves.mapped('peppol_move_state'), ['processing', 'processing'])
        self.assertTrue(all(move.peppol_is_sent for move in moves))
        self.assertFalse(moves.message_ids.filtered(lambda m: 'Invoice generated but not sent.' in (m.body or '')))

    def test_silent_error_while_creating_xml(self):
        """When in multi/async mode, the generation of XML can fail silently (without raising).
        This needs to be reflected as an error and put the move in Peppol Error state.
        """
        def mocked_export_document_node_constraints(self, vals):
            return {'test_error_key': 'test_error_description'}

        self.valid_partner.invoice_edi_format = 'ubl_bis3'
        move_1 = self.create_move(self.valid_partner)
        move_2 = self.create_move(self.valid_partner)
        (move_1 + move_2).action_post()

        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(move_1 + move_2)
        wizard.action_send_and_print()
        with (
            patch(
                'odoo.addons.account_edi_ubl_cii.models.account_edi_ubl.AccountEdiUBL._export_document_node_constraints',
                mocked_export_document_node_constraints,
            ),
            self.enter_registry_test_mode(),
        ):
            self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()
        self.assertEqual(move_1.peppol_move_state, 'error')

    def test_peppol_branch_company_send(self):
        branch_spoiled, branch_independent = self.env['res.company'].create([
            {
                'name': 'BE Spoiled Kid',
                'country_id': self.env.ref('base.be').id,
                'parent_id': self.env.company.id,
                'routing_identifier': '0208:0477472701',
                'account_peppol_proxy_state': 'receiver',
            },
            {
                'name': 'BE Independent Kid',
                'country_id': self.env.ref('base.be').id,
                'parent_id': self.env.company.id,
                'routing_identifier': '0208:0403019261',
                'account_peppol_proxy_state': 'receiver',
            },
        ])
        self.cr.precommit.run()  # load the COA
        with mock_lookup_success('0208:0428759497'):
            self.valid_partner.button_account_peppol_check_partner_endpoint()
        self.env['account_edi_proxy_client.user'].create([
            {
                'company_id': branch_spoiled.id,
                'id_client': 'test_id_client_spoiled',
                'proxy_type': 'peppol',
                'edi_mode': 'test',
                'edi_identification': self.env['account_edi_proxy_client.user']._get_proxy_identification(branch_spoiled, 'peppol'),
                'private_key_id': self.private_key.id,
                'refresh_token': '00000000-beef-4dad-0000-000000000000',
            },
            {
                'company_id': branch_independent.id,
                'id_client': 'test_id_client_independent',
                'proxy_type': 'peppol',
                'edi_mode': 'test',
                'edi_identification': self.env['account_edi_proxy_client.user']._get_proxy_identification(branch_independent, 'peppol'),
                'private_key_id': self.private_key.id,
                'refresh_token': '00000000-beef-4dad-0000-000000000000',
            }
        ])
        branch_user = self.env['res.users'].create({
            'name': 'User With Unprivileged Branch',
            'login': 'branch_user',
            'company_ids': [branch_spoiled.id],
            'company_id': branch_spoiled.id,
            'group_ids': self.get_default_groups().ids,
        })

        # Branch uses parent's active peppol connection
        with self.with_user(branch_user.login):
            spoiled_move = self.create_move(self.valid_partner, company=branch_spoiled)
            spoiled_move.action_post()
            with mock_lookup_success('0208:0428759497'):
                spoiled_move.action_send_and_print()
                wizard = self.env['account.move.send.wizard']\
                    .with_context(active_model='account.move', active_ids=spoiled_move.ids)\
                    .create({'sending_methods': ['peppol']})
            with mock_send_document():
                wizard.action_send_and_print()
            self.assertEqual(spoiled_move.peppol_move_state, 'processing')

        # Check that the supplier is the parent company in the xml (and not the branch company)
        tree = etree.fromstring(spoiled_move.ubl_cii_xml_file.content)
        namespaces = {
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
        }
        supplier_name = tree.xpath('//cac:AccountingSupplierParty/cac:Party/cac:PartyName/cbc:Name/text()', namespaces=namespaces)
        self.assertEqual(supplier_name[0], branch_spoiled.parent_id.name)

        # Branch uses peppol configuration independent of their parent
        independent_move = self.create_move(self.valid_partner, company=branch_independent)
        independent_move.action_post()
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(independent_move, sending_methods=['peppol'])

        with mock_send_document():
            wizard.action_send_and_print()
        self.assertEqual(independent_move.peppol_move_state, 'processing')

        # Check that the supplier is the branch company in the xml (and not the parent)
        tree_independent = etree.fromstring(independent_move.ubl_cii_xml_file.content)
        supplier_name_independent = tree_independent.xpath('//cac:AccountingSupplierParty/cac:Party/cac:PartyName/cbc:Name/text()', namespaces=namespaces)
        self.assertEqual(supplier_name_independent[0], branch_independent.name)

    def test_compute_available_routing_schemes(self):
        """Check _compute_available_routing_schemes works with multiple partners"""

        # Create multiple partners
        partners = self.env['res.partner'].create([
            {'name': 'Partner A'},
            {'name': 'Partner B'},
        ])
        partners._compute_available_routing_schemes()
        for partner in partners:
            self.assertFalse('odemo' in partner.available_routing_schemes)

    def test_send_self_billed_invoice_via_peppol(self):
        """Test sending a self-billed invoice (vendor bill) via Peppol.

        Self-billed invoices are vendor bills that can be sent via Peppol when
        the company has self-billing sending activated.
        """
        self.valid_partner.invoice_edi_format = 'ubl_bis3'

        self_billing_journal = self.env['account.journal'].create({
            'name': 'Self Billing',
            'code': 'SB',
            'type': 'purchase',
            'is_self_billing': True,
        })

        # Create a vendor bill (in_invoice) that can be sent as self-billed
        vendor_bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'journal_id': self_billing_journal.id,
            'company_id': self.env.company.id,
            'partner_id': self.valid_partner.id,
            'date': '2023-01-01',
            'invoice_date': '2023-01-01',
            'ref': 'Test vendor bill reference',
            'invoice_line_ids': [
                (0, 0, {
                    'name': 'vendor line 1',
                    'product_id': self.product_a.id,
                }),
                (0, 0, {
                    'name': 'vendor line 2',
                    'product_id': self.product_a.id,
                }),
            ],
        })
        vendor_bill.action_post()

        # Verify the bill is exportable as self-invoice
        self.assertTrue(vendor_bill._is_exportable_as_self_invoice())

        # Create and configure the send wizard
        with mock_lookup_success('0208:0428759497'):
            wizard = self.create_send_and_print(vendor_bill, default=True)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)

        # Send the self-billed invoice
        with mock_send_document(messages=[{'message_uuid': self.MESSAGE_UUID}]):
            wizard.action_send_and_print()

        # Verify the invoice was sent successfully
        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'outgoing'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertRecordValues(vendor_bill, [{
                'peppol_move_state': 'done',
                'peppol_message_uuid': self.MESSAGE_UUID,
            }],
        )
        self.assertTrue(bool(vendor_bill.ubl_cii_xml_file))

    def test_self_billing_sending_constraints(self):
        """Test that self-billing sending constraints are properly handled."""
        self.valid_partner.invoice_edi_format = 'ubl_bis3'

        self_billing_journal = self.env['account.journal'].create({
            'name': 'Self Billing',
            'code': 'SB',
            'type': 'purchase',
            'is_self_billing': True,
        })

        vendor_bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'journal_id': self_billing_journal.id,
            'company_id': self.env.company.id,
            'partner_id': self.valid_partner.id,
            'date': '2023-01-01',
            'invoice_date': '2023-01-01',
            'ref': 'Test vendor bill reference',
            'invoice_line_ids': [
                (0, 0, {
                    'name': 'vendor line 1',
                    'product_id': self.product_a.id,
                }),
            ],
        })
        vendor_bill.action_post()

        # Verify the bill is exportable as self-invoice
        self.assertTrue(vendor_bill._is_exportable_as_self_invoice())
        with mock_lookup_success('0208:0428759497') as (mocked_lookup, _mocked_service_groups):
            # Test that the constraint 'not_sale_document' is removed for self-billed invoices
            wizard = self.create_send_and_print(vendor_bill, default=True)
            response_module_installed = self.env['ir.module.module']._get('account_peppol_response').state == 'installed'
            if response_module_installed:
                mocked_lookup.assert_called(n_times=2)
            else:
                mocked_lookup.assert_called_once()
            self.assertTrue(wizard.sending_methods and 'peppol' in wizard.sending_methods)

            # Test that vendor bills can be sent as soon as the format allows (bis3) and the journal is in self-billing
            self.create_send_and_print(vendor_bill, default=True)
            if response_module_installed:
                mocked_lookup.assert_called(n_times=4)
            else:
                mocked_lookup.assert_called(n_times=2)

    def test_receive_self_billed_invoice_from_peppol(self):
        """Test receiving a self-billed invoice from Peppol.

        Self-billed invoices received via Peppol should be created as out_invoice
        in the self-billing reception journal.
        """
        # Set up the 21% VAT sale tax which should be put on the invoice line
        tax_21 = self.percent_tax(21.0, type_tax_use='sale')

        # Set up the self-billing reception journal
        self_billing_sale_journal = self.env['account.journal'].create({
            'name': "Self-Billing sales journal",
            'type': 'sale',
            'is_self_billing': True,
        })

        # Receive the self-billed invoice (using existing mock data)
        # The mock data already includes a document that will be processed
        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming', 'filename': 'incoming_self_billed_invoice'}], identifier='0208:0477472701'), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        # Verify the self-billed invoice was created correctly
        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(move, [{
            'peppol_move_state': 'done',
            'move_type': 'out_invoice',
            'journal_id': self_billing_sale_journal.id,
        }])

        self.assertRecordValues(move.line_ids, [
            {
                'name': 'product_a',
                'quantity': 1.0,
                'price_unit': 100.0,
                'tax_ids': tax_21.ids,
                'amount_currency': -100.0,
                'currency_id': self.env.ref('base.EUR').id,
            },
            {
                'name': 'percent_21.0_(1)',
                'quantity': False,
                'price_unit': False,
                'tax_ids': [],
                'amount_currency': -21.0,
                'currency_id': self.env.ref('base.EUR').id,
            },
            {
                'name': 'BILL/2017/01/0001',
                'quantity': False,
                'price_unit': False,
                'tax_ids': [],
                'amount_currency': 121.0,
                'currency_id': self.env.ref('base.EUR').id,
            },
        ])

    def test_automatic_invoicing_auto_update_partner_peppol_status(self):
        self.ensure_installed('sale')
        tax = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax)

        with mock_lookup_success('0208:0477472701'):
            partner = self.env['res.partner'].create({
                'name': 'partner_be',
                'street': "Rue des Bourlottes 9",
                'zip': "1367",
                'city': "Ramillies",
                'vat': 'BE0477472701',
                'additional_identifiers': {'BE_EN': '0477472701'},
                'invoice_sending_method': 'peppol',
                'invoice_edi_format': 'ubl_bis3',
                'company_id': self.env.company.id,
                'country_id': self.env.ref('base.be').id,
            })
        self.env.user.group_ids |= self.env.ref('sales_team.group_sale_salesman')

        self.env.company.sale_automatic_invoice = True
        so = self._create_sale_order_one_line(product_id=product, partner_id=partner)

        dummy_provider = self.env['payment.provider'].create({
            'name': "Dummy Provider",
            'code': 'none',
            'is_published': True,
            'allow_tokenization': True,
        })
        payment_method = self.env["payment.method"].create({
            "name": "Payment method",
            "code": "unknown",
            "provider_id": dummy_provider.id,
        })
        self._create_dummy_payment_method_for_provider(
            provider=dummy_provider,
            journal=self.company_data['default_journal_bank'],
        )
        transaction = self.env['payment.transaction'].create({
            'payment_method_id': payment_method.id,
            'amount': so.amount_total,
            'state': 'done',
            'provider_id': dummy_provider.id,
            'currency_id': so.currency_id.id,
            'reference': so.name,
            'partner_id': partner.id,
            'sale_order_ids': [Command.set(so.ids)],
        })
        with mock_send_document():
            transaction.sudo().with_context(payment_safe_write=True)._post_process()

        self.assertRecordValues(partner, [{'peppol_verification_state': 'valid'}])

    def test_send_email_then_peppol(self):
        """
        Test that the PDF is correctly embedded in the Peppol XML even if the PDF
        was already generated by a previous 'Send by Email' action.
        """
        move = self.create_move(self.valid_partner)
        move.action_post()
        with mock_lookup_not_found('0208:0428759497'), mock_lookup_not_found('9925:be2718281828'):
            wizard_email = self.create_send_and_print(move, sending_methods=['email'])
        wizard_email.action_send_and_print()
        self.assertTrue(move.invoice_pdf_report_file, "PDF should be generated after sending by email")

        with mock_lookup_success('0208:0428759497'):
            wizard_peppol = self.create_send_and_print(move, sending_methods=['peppol'])
        self.assertEqual(wizard_peppol.invoice_edi_format, 'ubl_bis3')
        with mock_send_document(messages=[{'message_uuid': self.MESSAGE_UUID}]):
            wizard_peppol.action_send_and_print()
        self.assertTrue(move.ubl_cii_xml_file, "UBL XML should be generated")

        root = etree.fromstring(move.ubl_cii_xml_file.content)
        embedded_pdfs = root.xpath(
            '//cbc:EmbeddedDocumentBinaryObject[@mimeCode="application/pdf"]',
            namespaces={
                'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            }
        )
        self.assertTrue(
            embedded_pdfs and embedded_pdfs[0].text,
            "Peppol XML must embed the already-generated PDF"
        )

    def test_receive_self_billed_invoice_from_peppol_multi_company(self):
        """Test that when two companies exist in the database and both are registered on Peppol, receiving a
        self-billed invoice from Peppol assigns the invoice to the correct company."""

        other_company = self.setup_other_company()['company']
        other_company.write(
            {
                "country_id": self.env.ref("base.be").id,
                "routing_identifier": "0208:0477472701",
                "account_peppol_proxy_state": "receiver",
            }
        )
        edi_identification = self.env["account_edi_proxy_client.user"]._get_proxy_identification(
            other_company, "peppol"
        )
        self.env["account_edi_proxy_client.user"].create(
            {
                "company_id": other_company.id,
                "id_client": "random-id",
                "proxy_type": "peppol",
                "edi_mode": "test",
                "edi_identification": edi_identification,
                "private_key_id": self.private_key.id,
                "refresh_token": "00000000-00000000-00000000-00000000",
            },
        )

        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming', 'filename': 'incoming_self_billed_invoice', 'state': 'done'}]), mock_ack():
            self.env["account_edi_proxy_client.user"]._cron_peppol_get_new_documents()

        # Verify that 1 invoice was received in each company
        moves = self.env["account.move"].search([("peppol_message_uuid", "=", self.MESSAGE_UUID)])
        self.assertEqual(len(moves), 2)
        self.assertEqual(len(moves.company_id), 2)
        self.assertEqual(len(moves.line_ids), 4)
        self.assertEqual(set(moves.mapped("move_type")), {"out_invoice"})

    def test_accept_response_peppol(self):
        """ Tests a basic flow of receiving a bill and accept it with the Business Level Response """
        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(
            move, [{
                'peppol_move_state': 'done',
                'move_type': 'in_invoice',
                'state': 'draft',
            }],
        )

        self.assertRecordValues(
            move.peppol_response_ids, [{
                'peppol_state': 'processing',
                'response_code': 'AB',
            }],
        )
        with mock_documents_retrieval([{'uuid': move.peppol_response_ids.peppol_message_uuid, 'document_type': 'ApplicationResponse'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_response_ids.peppol_state, 'done')
        self.assertEqual(move.peppol_move_state, 'AB')

        move.currency_id.active = True
        # Posting the bill should send an approval response
        with mock_send_response():
            move.action_post()
        peppol_accept_response = move.peppol_response_ids.filtered(lambda r: r.response_code == 'AP')
        self.assertRecordValues(
            peppol_accept_response, [{
                'peppol_state': 'processing',
                'response_code': 'AP',
            }],
        )
        with mock_documents_retrieval([{'uuid': peppol_accept_response.peppol_message_uuid, 'document_type': 'ApplicationResponse'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'AP')

    def test_reject_response_peppol(self):
        """ Tests a basic flow of receiving a bill and accept it with the Business Level Response """
        with mock_documents_retrieval([{'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', self.MESSAGE_UUID)])
        self.assertRecordValues(
            move, [{
                'peppol_move_state': 'done',
                'move_type': 'in_invoice',
                'state': 'draft',
            }],
        )

        self.assertRecordValues(
            move.peppol_response_ids, [{
                'peppol_state': 'processing',
                'response_code': 'AB',
            }],
        )
        with mock_documents_retrieval([{'uuid': move.peppol_response_ids.peppol_message_uuid, 'document_type': 'ApplicationResponse'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'AB')

        # Canceling the bill should return an action to open the rejection wizard
        res = move.button_cancel()
        self.assertEqual(res['res_model'], 'account.peppol.rejection.wizard')

        rejection_wizard = self.env[res['res_model']].browse(res['res_id'])
        with mock_send_response():
            rejection_wizard.button_send()
        peppol_reject_response = move.peppol_response_ids.filtered(lambda r: r.response_code == 'RE')
        self.assertRecordValues(
            peppol_reject_response, [{
                'peppol_state': 'processing',
                'response_code': 'RE',
            }],
        )
        with mock_documents_retrieval([{'uuid': peppol_reject_response.peppol_message_uuid, 'document_type': 'ApplicationResponse'}]), mock_ack():
            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'RE')

    def test_receive_response_to_inexisting_invoices(self):
        """ Tests the case where we receive responses to invoices that we don't have in DB.
            This can happen if a user send invoices from somewhere else than its receiver endpoint.
            We should just ack it, but not bind it to a wrong invoice.
        """
        self.create_move(self.valid_partner)
        imported_move_vals = {'uuid': self.MESSAGE_UUID, 'direction': 'incoming'}
        ap_response_vals = {
            'uuid': '22222222-2222-4222-8222-222222222222',
            'filename': 'response_document',
            'state': 'done',
            'direction': 'incoming',
            'document_type': 'ApplicationResponse',
            'origin_message_uuid': 'move_uuid_that_does_not_exist_on_user_db',
        }
        with mock_documents_retrieval([imported_move_vals, ap_response_vals]):
            with mock_ack() as mocked_ack:
                self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()
                mocked_ack.assert_called_once()
                mocked_body = json.loads(mocked_ack.calls[0].body)
                self.assertEqual(len(mocked_body.get('params', {}).get('message_uuids', [])), 2)

        # Even with an existing move and an imported move, the only response expected to exist at this point is the AB response
        # sent automatically at reception of the imported move.
        imported_move = self.env['account.move'].search([('peppol_message_uuid', '!=', False)])
        self.assertEqual(len(imported_move.peppol_response_ids), 1)
        self.assertEqual(imported_move.peppol_response_ids.response_code, 'AB')

        all_peppol_responses = self.env['account.peppol.response'].search([])
        self.assertEqual(len(all_peppol_responses), 1)

    @mock_lookup_success('0208:0428759497')
    def test_check_partner_endpoint_unchanged_documents(self):
        """ Test that we don't write on a partner or its contacts if the supported documents haven't changed. """
        self.valid_partner.button_account_peppol_check_partner_endpoint()
        self.assertTrue(self.valid_partner.peppol_supported_documents)
        with patch.object(self.registry['res.partner'], 'write', side_effect=AssertionError("The partner should not be written again")):
            self.valid_partner.button_account_peppol_check_partner_endpoint()

    def test_belgian_partner_eas_fallback(self):
        """ Test fallback between Belgian EAS 0208 and 9925 when sending via Peppol.
            If a partner is registered on Peppol under 0208 but configured with 9925 (or vice versa),
            checking Peppol applicability on send should fall back to the inverse scheme and update the partner.
        """
        partner_9925 = self.env['res.partner'].create({
            'name': 'Belgian Partner 9925',
            'country_id': self.env.ref('base.be').id,
            'routing_identifier': '9925:BE0477472701',
        })
        move_9925 = self.create_move(partner_9925)
        move_9925.action_post()

        # 9925 lookup fails, but 0208 succeeds -> should fallback to 0208
        with mock_lookup_not_found('9925:be0477472701'), mock_lookup_success('0208:0477472701'):
            self.create_send_and_print(move_9925, sending_methods=['peppol'])
        self.assertEqual(partner_9925.routing_identifier, '0208:0477472701')
        self.assertEqual(partner_9925.peppol_verification_state, 'valid')

        # Inverse case: partner configured with 0208, but registered on 9925
        partner_0208 = self.env['res.partner'].create({
            'name': 'Belgian Partner 0208',
            'country_id': self.env.ref('base.be').id,
            'routing_identifier': '0208:0428759497',
        })
        move_0208 = self.create_move(partner_0208)
        move_0208.action_post()

        with mock_lookup_not_found('0208:0428759497'), mock_lookup_success('9925:be0428759497'):
            self.create_send_and_print(move_0208, sending_methods=['peppol'])
        self.assertEqual(partner_0208.routing_identifier, '9925:BE0428759497')
        self.assertEqual(partner_0208.peppol_verification_state, 'valid')
