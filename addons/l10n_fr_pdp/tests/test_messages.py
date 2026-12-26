import json
import requests

from base64 import b64encode
from contextlib import contextmanager
from requests import PreparedRequest, Response, Session
from unittest.mock import patch
from urllib.parse import parse_qs

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests.common import tagged
from odoo.tools.misc import file_open
from odoo.tools import mute_logger

from odoo.addons.account.tests.test_account_move_send import TestAccountMoveSendCommon
from odoo.addons.l10n_fr_pdp.models.account_edi_proxy_user import PROCESS_CONDITION_CODE_TO_RESPONSE_CODE

from .common import FAKE_UUID, FILE_PATH, TestL10nFrPdpCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestPdpMessage(TestL10nFrPdpCommon, TestAccountMoveSendCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.company.account_peppol_proxy_state = 'receiver'
        cls.invalid_partner = cls.env['res.partner'].create([{
            'name': 'Wintermute',
            'city': 'Copenhagen',
            'country_id': cls.env.ref('base.dk').id,
            'invoice_sending_method': 'peppol',
            'vat': 'DK12345674',
        }])

    @classmethod
    def _get_mock_data(cls, error=False, nr_invoices=1):
        proxy_documents = {
            FAKE_UUID[0]: {
                'accounting_supplier_party': False,
                'filename': 'test_outgoing.xml',
                'enc_key': '',
                'document': '',
                'state': 'done' if not error else 'error',
                'direction': 'outgoing',
                'document_type': 'Invoice',
                'origin_message_uuid': FAKE_UUID[0],
            },
            FAKE_UUID[1]: {
                'accounting_supplier_party': '0184:16356706',
                'filename': 'test_incoming',
                'enc_key': file_open(f'{FILE_PATH}/enc_key', mode='rb').read(),
                'document': b64encode(file_open(f'{FILE_PATH}/document', mode='rb').read()),
                'state': 'done' if not error else 'error',
                'direction': 'incoming',
                'document_type': 'Invoice',
                'origin_message_uuid': FAKE_UUID[1],
            },
        }
        proxy_documents[FAKE_UUID[2]] = {**proxy_documents[FAKE_UUID[0]], 'origin_message_uuid': FAKE_UUID[2]}

        responses = {
            '/api/pdp/1/send_tax_data_only': {'result': {'messages': [{'message_uuid': FAKE_UUID[2]}]}},
            '/api/pdp/1/send_document': {'result': {'messages': [{'message_uuid': FAKE_UUID[0]}] * nr_invoices}},
            '/api/pdp/1/send_response': {'result': {'messages': [{'message_uuid': FAKE_UUID[2]}] * nr_invoices}},
            # '/api/pdp/1/get_document' is handled separately in _request_handler
            '/api/pdp/1/ack': {'result': {}},
            '/api/pdp/1/get_all_documents': {'result': {
                'messages': [
                    {
                        'accounting_supplier_party': None,
                        'filename': 'test_incoming.xml',
                        'uuid': FAKE_UUID[1],
                        'origin_message_uuid': FAKE_UUID[1],
                        'state': 'done',
                        'direction': 'incoming',
                        'document_type': 'Invoice',
                        'sender': '0184:16356706',
                        'receiver': '0088:5798009811512',
                        'timestamp': '2022-12-30',
                        'error': False if not error else 'Test error',
                    }
                ],
            }},
            '/api/pdp/1/get_all_ppf_documents': {'result': {}},
        }
        return proxy_documents, responses

    @contextmanager
    def _set_context(self, other_context):
        previous_context = self.env.context
        self.env.context = dict(previous_context, **other_context)
        try:
            yield self
        finally:
            self.env.context = previous_context

    @classmethod
    def _request_handler(cls, s: Session, r: PreparedRequest, /, **kw):

        if r.path_url.startswith('/api/pdp/1/annuaire_lookup?pdp_identifier='):
            identifier = parse_qs(r.path_url.rsplit('?')[1])['pdp_identifier'][0]
            return cls._get_annuaire_lookup_response(identifier, "334175221_33417522105821")
        elif r.path_url.startswith('/api/pdp/1/lookup?peppol_identifier='):
            identifier = parse_qs(r.path_url.rsplit('?')[1])['peppol_identifier'][0]
            return cls._get_peppol_lookup_response(identifier, "0208:0239843188")
        elif r.path_url.startswith('/api/peppol/1/lookup?peppol_identifier='):
            identifier = parse_qs(r.path_url.rsplit('?')[1])['peppol_identifier'][0]
            return cls._get_peppol_lookup_response(identifier, "0225:968515759_96851575905899")

        response = Response()
        response.status_code = 200
        url = r.path_url
        body = json.loads(r.body)
        if url == '/api/pdp/1/send_document':
            if not body['params']['documents']:
                raise UserError('No documents were provided')
            proxy_documents, responses = cls._get_mock_data(cls.env.context.get('error'), nr_invoices=len(body['params']['documents']))
        elif url == '/api/pdp/1/send_response':
            if 'send_response_params' in cls.env.context:
                cls.env.context['send_response_params'] = body['params']
            proxy_documents, responses = cls._get_mock_data(cls.env.context.get('error'), nr_invoices=len(body['params']['reference_uuids']))
        else:
            proxy_documents, responses = cls._get_mock_data(cls.env.context.get('error'))

        if url == '/api/pdp/1/get_document':
            uuid = body['params']['message_uuids'][0]
            response.json = lambda: {'result': {uuid: proxy_documents[uuid]}}
            return response

        if url not in responses:
            return super()._request_handler(s, r, **kw)
        response.json = lambda: responses[url]
        return response

    def test_pdp_attachment_placeholders(self):
        move = self._create_french_invoice()
        move.action_post()

        wizard = self.create_send_and_print(move, sending_methods=['email', 'peppol'])
        self.assertEqual(wizard.invoice_edi_format, 'ubl_21_fr')

        # the ubl xml placeholder should be generated
        self._assert_mail_attachments_widget(wizard, [
            {
                'mimetype': 'application/pdf',
                'name': 'INV_2017_00001.pdf',
                'placeholder': True,
            },
            {
                'mimetype': 'application/xml',
                'name': 'INV_2017_00001_ubl_21_fr.xml',
                'placeholder': True,
            },
        ])

        wizard.sending_methods = ['peppol']
        wizard.action_send_and_print()
        self.assertEqual(self._get_mail_message(move).preview, 'The invoice has been sent to the Approved Platform. The following attachments were sent with the XML:')

    def test_send_pdp_not_receiver(self):
        self.env.company.account_peppol_proxy_state = False
        move = self._create_french_invoice()
        move.action_post()
        wizard = self.env['account.move.send.wizard'].create({
            'move_id': move.id,
        })
        self.assertEqual(move.partner_id.peppol_verification_state, 'valid')
        self.assertTrue('peppol' not in wizard.sending_method_checkboxes)  # peppol checkbox not shown
        self.assertTrue('peppol' not in wizard.sending_methods)  # peppol is not checked by default

    def test_send_pdp_not_valid_format(self):
        move = self._create_french_invoice()
        move.action_post()
        move.partner_id.invoice_edi_format = 'xrechnung'
        wizard = self.env['account.move.send.wizard'].create({
            'move_id': move.id,
        })
        self.assertEqual(move.partner_id.peppol_verification_state, 'not_valid_format')
        self.assertTrue('peppol' not in wizard.sending_methods)  # peppol is not checked by default
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])  # can't select peppol
        self.assertFalse(wizard.alerts)  # there is no alerts

    def test_send_pdp_not_valid_partner(self):
        partner = self.invalid_partner
        partner.write({
            'peppol_eas': '0225',
            'peppol_endpoint': '111111111',
            'invoice_edi_format': 'ubl_21_fr',
        })
        move = self._create_french_invoice()
        move.partner_id = partner
        move.action_post()
        wizard = self.env['account.move.send.wizard'].create({
            'move_id': move.id,
        })
        self.assertEqual(partner.peppol_verification_state, 'not_valid')
        self.assertTrue('peppol' not in wizard.sending_methods)  # peppol is not checked by default
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])  # can't select peppol
        self.assertFalse(wizard.alerts)  # there is no alerts

    def _create_unreachable_invoice(self):
        partner = self.env['res.partner'].create({
            'name': 'UNREACHABLE FRENCH PARTNER',
            'country_id': self.env.ref('base.fr').id,
            'email': 'unreachable@example.com',
            'vat': 'FR76100000199',
            'invoice_edi_format': 'ubl_21_fr',
            'peppol_eas': '0225',
            'peppol_endpoint': '100000199',
        })
        move = self._create_french_invoice()
        move.partner_id = partner
        move.action_post()
        return move

    def test_send_pdp_report_only(self):
        """ A domestic customer with a SIREN but not in the annuaire: the invoice is only reported to the PPF. """
        move = self._create_unreachable_invoice()
        wizard = self.create_send_and_print(move)
        self.assertEqual(move.partner_id.peppol_verification_state, 'not_valid')
        self.assertEqual(wizard.sending_method_checkboxes['peppol']['label'], "by the Approved Platform (tax reporting only) (Test)")
        self.assertFalse(wizard.sending_method_checkboxes['peppol'].get('readonly'))
        self.assertEqual(set(wizard.sending_methods), {'email', 'peppol'})

        wizard.action_send_and_print()
        self.assertRecordValues(move, [{
            'peppol_move_state': 'processing',
            'peppol_message_uuid': FAKE_UUID[2],
        }])
        self.assertTrue(move.message_ids.filtered(
            lambda m: m.preview == "Sent to the PPF only. The customer is not registered on the Approved Platform."
        ))

        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertRecordValues(move, [{'peppol_move_state': 'done', 'pdp_ppf_move_state': 'in_progress'}])

        rejection = {
            'response_code': 'RE',
            'issue_date': self.fakenow,
            'status_infos': [{'reason_code': 'DEST_INC', 'reason': 'Destinataire inconnu', 'note': ''}],
        }
        proxy_model = self.env.registry[self.proxy_user._name]
        with (
            patch.object(proxy_model, '_peppol_get_decoded_document', return_value=b''),
            patch.object(proxy_model, '_pdp_extract_response_info', return_value=rejection),
        ):
            self.proxy_user._pdp_process_regulatory_messages({FAKE_UUID[1]: {
                'document_type': 'CrossDomainAcknowledgementAndResponse',
                'direction': 'incoming',
                'state': 'done',
                'flow_number': '1',
                'origin_peppol_message_uuid': FAKE_UUID[2],
            }})
        self.assertEqual(move.pdp_ppf_move_state, 'error')
        self.assertIn('[DEST_INC] Destinataire inconnu', move.message_ids[0].body)

    def test_send_pdp_unreachable_without_vat(self):
        """ Without VAT number, the invoice stays in flow 10, as if the customer was a consumer. """
        move = self._create_unreachable_invoice()
        move.partner_id.write({'vat': False, 'siret': '10000019900010'})
        wizard = self.create_send_and_print(move)
        self.assertEqual(move._l10n_fr_pdp_get_transaction_type(), 'b2c')
        self.assertEqual(wizard.sending_methods, ['email'])
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])

    def test_batch_send_pdp_report_only(self):
        """ In batch, an invoice that is only reported is also sent by email. """
        move = self._create_unreachable_invoice()
        reachable_move = self._create_french_invoice()
        reachable_move.action_post()
        wizard = self.env['account.move.send.batch.wizard'].create({'move_ids': (move + reachable_move).ids})
        self.assertEqual(wizard.summary_data, {
            'email': {'count': 1, 'label': 'by Email'},
            'peppol': {'count': 1, 'label': 'by Peppol'},
            'peppol_report_only': {'count': 1, 'label': 'by the Approved Platform (tax reporting only)'},
        })
        wizard.action_send_and_print()
        self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()
        self.assertRecordValues(move + reachable_move, [
            {'peppol_move_state': 'processing', 'peppol_message_uuid': FAKE_UUID[2]},
            {'peppol_move_state': 'processing', 'peppol_message_uuid': FAKE_UUID[0]},
        ])
        self.assertIn(move.partner_id, move.message_ids.partner_ids)

    def test_send_pdp_annuaire_lookup_failure(self):
        """ When the annuaire does not answer, we don't know that the customer is unreachable: nothing must be reported. """
        move = self._create_unreachable_invoice()
        with patch.object(self.env.registry['res.partner'], '_pdp_annuaire_lookup_participant', return_value=None):
            wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.sending_methods, ['email'])
        self.assertTrue(wizard.sending_method_checkboxes['peppol']['readonly'])

    def test_batch_send_pdp_partner_want_peppol_alert(self):
        """ Test that the batch sending wizard computes the alerts of french invoices """
        self.partner_a.invoice_sending_method = 'email'
        moves = self._create_french_invoice() + self._create_french_invoice()
        moves.action_post()
        wizard = self.env['account.move.send.batch.wizard'].create({
            'move_ids': [Command.set(moves.ids)],
        })
        self.assertEqual(
            wizard.alerts['account_peppol_partner_want_peppol']['message'],
            'SUPER FRENCH PARTNER has requested electronic invoices reception via French E-Invoicing.',
        )

    def test_send_pdp_prod_valid_label(self):
        """
        The French e-invoicing label for Peppol should be shown even when there is nothing else
        to add to it: no mode suffix (we're in prod, not demo/test) and no reason to disable the
        checkbox (the customer is valid on Peppol).
        """
        self.proxy_user.edi_mode = 'prod'  # addendum_mode == ''
        move = self._create_french_invoice()
        move.action_post()
        move.partner_id.peppol_verification_state = 'valid'

        wizard = self.env['account.move.send.wizard'].create({'move_id': move.id})
        self.assertFalse(wizard._get_peppol_checkbox_addendum_disable_reason())  # addendum_disable_reason == ''
        self.assertEqual(
            wizard.sending_method_checkboxes['peppol']['label'],
            self.env._("by the Approved Platform"),
        )

    def test_resend_error_pdp_message(self):
        # should be able to resend error invoices
        move = self._create_french_invoice()
        move.action_post()

        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_21_fr')
        self.assertTrue('peppol' in wizard.sending_methods)
        with self._set_context({'error': True}):
            wizard.action_send_and_print()

            self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
            self.assertRecordValues(move, [{'peppol_move_state': 'error', 'peppol_message_uuid': FAKE_UUID[0]}])

        # we can't send the ubl document again unless we regenerate the pdf
        move.invoice_pdf_report_id.unlink()
        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_21_fr')
        self.assertTrue('peppol' in wizard.sending_methods)

        wizard.action_send_and_print()

        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')

    def test_pdp_send_success_message(self):
        # should be able to send valid invoices correctly
        # attachment should be generated
        # peppol_move_state should be set to done
        move = self._create_french_invoice()
        move.action_post()

        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_21_fr')
        self.assertTrue('peppol' in wizard.sending_methods)

        wizard.action_send_and_print()

        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertRecordValues(
            move,
            [{
                'peppol_move_state': 'done',
                'pdp_ppf_move_state': 'in_progress',
                'peppol_message_uuid': FAKE_UUID[0],
            }],
        )
        self.assertTrue(bool(move.ubl_cii_xml_id))

    def test_pdp_send_success_message_peppol(self):
        # should be able to send valid invoices correctly
        # attachment should be generated
        # peppol_move_state should be set to done
        # pdp_ppf_move_state should be `False`
        move = self._create_invoice(partner_id=self.belgian_partner.id)
        move.action_post()

        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_bis3')
        wizard.sending_methods = ['peppol']

        wizard.action_send_and_print()

        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertRecordValues(
            move,
            [{
                'peppol_move_state': 'done',
                'pdp_ppf_move_state': False,
                'peppol_message_uuid': FAKE_UUID[0],
            }],
        )
        self.assertTrue(bool(move.ubl_cii_xml_id))

    def test_pdp_einvoicing_chatter_keeps_last_status_in_fetch(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'
        self.assertEqual(move.pdp_ppf_move_state, 'in_progress')

        message_count = len(move.message_ids)
        proxy_user = self.proxy_user.with_context(pdp_einvoicing_chatter_messages={})
        move.peppol_move_state = 'made_available'
        proxy_user._pdp_log_einvoicing_chatter(move, details=['First lifecycle detail'])
        move.peppol_move_state = 'done'
        move.pdp_ppf_move_state = 'sent'
        proxy_user._pdp_log_einvoicing_chatter(move, details=['Second lifecycle detail'])
        proxy_user._pdp_log_einvoicing_chatter(move)

        self.assertEqual(len(move.message_ids), message_count + 1)
        body = move.message_ids[0].body
        self.assertIn('PA Status:</strong> Done', body)
        self.assertIn('PPF Status:</strong> Sent', body)
        self.assertIn('First lifecycle detail', body)
        self.assertIn('Second lifecycle detail', body)

    def test_pdp_message_status_logs_once_per_updated_move(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'
        responses = self.env['account.peppol.response'].create([
            {
                'peppol_message_uuid': FAKE_UUID[1],
                'response_code': 'AB',
                'peppol_state': 'processing',
                'move_id': move.id,
                'pdp_flow_number': '2',
            },
            {
                'peppol_message_uuid': FAKE_UUID[2],
                'response_code': 'AB',
                'peppol_state': 'processing',
                'move_id': move.id,
                'pdp_flow_number': '2',
            },
        ])
        messages = {
            response.peppol_message_uuid: {
                'state': 'done',
                'document_type': 'CrossDomainAcknowledgementAndResponse',
            }
            for response in responses
        }
        uuid_to_record = {
            response.peppol_message_uuid: response
            for response in responses
        }

        message_count = len(move.message_ids)
        self.proxy_user._peppol_process_messages_status(messages, uuid_to_record)

        self.assertRecordValues(responses, [
            {'peppol_state': 'done'},
            {'peppol_state': 'done'},
        ])
        self.assertEqual(len(move.message_ids), message_count + 1)
        self.assertIn('E-Invoicing Status Update', move.message_ids[0].body)

    def test_pdp_einvoicing_chatter_error_keeps_status_update(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'
        self.assertEqual(move.pdp_ppf_move_state, 'in_progress')

        message_count = len(move.message_ids)
        proxy_user = self.proxy_user.with_context(pdp_einvoicing_chatter_messages={})
        proxy_user._pdp_log_einvoicing_chatter(move)
        proxy_user._pdp_log_einvoicing_chatter(
            move,
            ppf_status='error',
            errors=['The detailed PPF error message'],
            error_source='PPF Invoice',
        )

        self.assertEqual(len(move.message_ids), message_count + 2)
        body = move.message_ids[0].body
        self.assertIn('PPF Status:</strong> Error', body)
        self.assertIn('PPF Invoice:', body)
        self.assertIn('The detailed PPF error message', body)
        self.assertIn('PA Status:</strong> Done', move.message_ids[1].body)

    def test_pdp_einvoicing_chatter_keeps_distinct_errors(self):
        move = self._create_french_invoice()
        move.action_post()
        proxy_user = self.proxy_user.with_context(pdp_einvoicing_chatter_messages={})

        message_count = len(move.message_ids)
        proxy_user._pdp_log_einvoicing_chatter(
            move,
            pa_status='error',
            errors=['The detailed PA error message'],
            error_source='PA Lifecycle',
        )
        proxy_user._pdp_log_einvoicing_chatter(
            move,
            ppf_status='error',
            errors=['The detailed PPF error message'],
            error_source='PPF Lifecycle',
        )

        self.assertEqual(len(move.message_ids), message_count + 2)
        self.assertIn('PPF Lifecycle:', move.message_ids[0].body)
        self.assertIn('The detailed PPF error message', move.message_ids[0].body)
        self.assertIn('PA Lifecycle:', move.message_ids[1].body)
        self.assertIn('The detailed PA error message', move.message_ids[1].body)

    def test_pdp_einvoicing_chatter_empty_error_keeps_source(self):
        move = self._create_french_invoice()
        move.action_post()

        self.proxy_user._pdp_log_einvoicing_chatter(
            move,
            pa_status='error',
            errors=[],
            error_source='PA Lifecycle',
        )

        self.assertIn('PA Lifecycle:', move.message_ids[0].body)

    def test_pdp_einvoicing_pa_error_does_not_start_ppf(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'error'

        self.assertFalse(move.pdp_ppf_move_state)
        body = self.proxy_user._peppol_get_message_status_error_body(move, {
            'subject': 'Tax Extraction Error',
            'message': 'The detailed IAP error message',
        })
        self.assertIn('E-Invoicing Status Update', body)
        self.assertIn('PA Status:', body)
        self.assertIn('Error', body)
        self.assertNotIn('PPF Status:', body)
        self.assertIn('PA Invoice:', body)
        self.assertIn('The detailed IAP error message', body)
        self.assertNotIn('Tax Extraction Error', body)

    def test_pdp_einvoicing_ppf_invoice_error(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'

        self.proxy_user._pdp_import_tax_extract(FAKE_UUID[1], {
            'error': {
                'subject': 'Tax Extraction Error',
                'message': 'The detailed PPF error message',
            },
        }, move)

        self.assertEqual(move.pdp_ppf_move_state, 'error')
        body = move.message_ids[0].body
        self.assertIn('PPF Status:', body)
        self.assertNotIn('PA Status:', body)
        self.assertIn('PPF Invoice:', body)
        self.assertIn('The detailed PPF error message', body)

    def test_pdp_einvoicing_ppf_lifecycle_error(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'
        response = self.env['account.peppol.response'].create({
            'peppol_message_uuid': FAKE_UUID[1],
            'response_code': 'PD',
            'peppol_state': 'processing',
            'move_id': move.id,
            'pdp_flow_number': '2',
        })

        self.proxy_user._pdp_import_outgoing_response(FAKE_UUID[2], {
            'error': {'message': 'The detailed lifecycle error message'},
            'flow_number': '6',
            'origin_peppol_lifecycle_uuid': response.peppol_message_uuid,
        }, move)

        self.assertEqual(response.pdp_ppf_state, 'error')
        body = move.message_ids[0].body
        self.assertIn('PPF Lifecycle:', body)
        self.assertNotIn('PA Status:', body)
        self.assertIn('The detailed lifecycle error message', body)

    def test_pdp_einvoicing_refused_lifecycle_is_detail(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'
        response_info = {
            'response_code': 'refused',
            'issue_date': self.fakenow,
            'status_infos': [{
                'reason_code': 'TRANSAC_INC',
                'reason': 'Unknown transaction',
                'note': 'Lifecycle note',
            }],
        }
        proxy_model = self.env.registry[self.proxy_user._name]
        with (
            patch.object(proxy_model, '_peppol_get_decoded_document', return_value=b''),
            patch.object(proxy_model, '_pdp_extract_response_info', return_value=response_info),
        ):
            self.proxy_user._pdp_import_incoming_response(FAKE_UUID[1], {
                'flow_number': '2',
                'origin_ref_status_code': None,
                'origin_peppol_lifecycle_uuid': None,
                'state': 'done',
            }, move)

        body = move.message_ids[0].body
        self.assertIn('Details:', body)
        self.assertNotIn('Errors:', body)
        self.assertIn('[TRANSAC_INC] Unknown transaction', body)
        self.assertIn('Lifecycle note', body)

    def test_pdp_receive_every_lifecycle_status_code(self):
        # All the status codes allowed by the CDAR schematron (BR-FR-CDV-CL-06)
        pa_codes = [
            '200', '201', '202', '203', '204', '205', '206', '207', '208', '209', '210', '211', '212', '213', '214',
            '220', '221', '224', '225', '226', '227', '228',
        ]
        ppf_codes = ['250', '251', '300', '301', '400', '401', '500', '501', '601']
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'
        proxy_model = self.env.registry[self.proxy_user._name]

        for code in pa_codes + ppf_codes:
            with self.subTest(code=code):
                document = f'''<?xml version="1.0" encoding="UTF-8"?>
                    <rsm:CrossDomainAcknowledgementAndResponse
                        xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossDomainAcknowledgementAndResponse:100"
                        xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
                        xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
                        <rsm:AcknowledgementDocument>
                            <ram:IssueDateTime>
                                <udt:DateTimeString format="204">20241205000000</udt:DateTimeString>
                            </ram:IssueDateTime>
                            <ram:ReferenceReferencedDocument>
                                <ram:ProcessConditionCode>{code}</ram:ProcessConditionCode>
                            </ram:ReferenceReferencedDocument>
                        </rsm:AcknowledgementDocument>
                    </rsm:CrossDomainAcknowledgementAndResponse>'''.encode()
                with patch.object(proxy_model, '_peppol_get_decoded_document', return_value=document):
                    response = self.proxy_user._pdp_import_incoming_response(f'lifecycle-{code}', {
                        'flow_number': '2' if code in pa_codes else '6',
                        'origin_ref_status_code': None if code in pa_codes else '210',
                        'origin_peppol_lifecycle_uuid': None,
                        'state': 'done',
                    }, move)
                self.env.flush_all()

                self.assertTrue(response)
                self.assertEqual(response.response_code, PROCESS_CONDITION_CODE_TO_RESPONSE_CODE[code])
                self.assertNotIn('Failed to process incoming response', move.message_ids[0].body)
                self.assertNotIn('PA Status:</strong> Error', move.message_ids[0].body)

    def test_pdp_ppf_responses_do_not_set_pa_status(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'

        # The PPF responses do not come from the customer
        self.env['account.peppol.response'].create([
            {'move_id': move.id, 'pdp_flow_number': '6', 'response_code': 'AB', 'peppol_state': 'done'},
            {'move_id': move.id, 'pdp_flow_number': '1', 'response_code': 'AP', 'peppol_state': 'done'},
            {'move_id': move.id, 'pdp_flow_number': '10', 'response_code': 'AP', 'peppol_state': 'done'},
        ])
        self.assertEqual(move.peppol_move_state, 'done')

        # The regular Peppol responses have no flow number
        self.env['account.peppol.response'].create({'move_id': move.id, 'response_code': 'AP', 'peppol_state': 'done'})
        self.assertEqual(move.peppol_move_state, 'AP')

        # The customer platform rejects the invoice (with flow 2)
        self.env['account.peppol.response'].create({'move_id': move.id, 'pdp_flow_number': '2', 'response_code': 'RE', 'peppol_state': 'done'})
        self.assertEqual(move.peppol_move_state, 'RE')

    def test_pdp_send_invalid_edi_user(self):
        # an invalid edi user should not be able to send invoices via pdp
        self.env.company.account_peppol_proxy_state = 'rejected'

        move = self._create_french_invoice()
        move.action_post()

        wizard = self.create_send_and_print(move)
        self.assertTrue('peppol' not in wizard.sending_method_checkboxes)

    def test_receive_error_pdp(self):
        # an error pdp message should be created
        with self._set_context({'error': True}):
            self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

            move = self.env['account.move'].search([('peppol_message_uuid', '=', FAKE_UUID[1])])
            self.assertRecordValues(move, [{'peppol_move_state': 'error', 'move_type': 'in_invoice'}])

    def test_receive_success_pdp(self):
        # a correct move should be created
        self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', FAKE_UUID[1])])
        self.assertRecordValues(move, [{'peppol_move_state': 'done', 'move_type': 'in_invoice'}])

    def test_silent_error_while_creating_xml(self):
        """When in multi/async mode, the generation of XML can fail silently (without raising).
        This needs to be reflected as an error and put the move in 'error' peppol state.
        """
        def mocked_export_invoice_constraints(self, invoice, vals):
            return {'test_error_key': 'test_error_description'}

        self.partner_a.invoice_edi_format = 'ubl_21_fr'
        move_1 = self._create_french_invoice()
        move_2 = self._create_french_invoice()
        (move_1 + move_2).action_post()

        wizard = self.create_send_and_print(move_1 + move_2)
        with patch(
            'odoo.addons.l10n_fr_pdp.models.account_edi_xml_ubl_21_fr.AccountEdiXmlUbl21Fr._export_invoice_constraints_new',
            mocked_export_invoice_constraints
        ):
            wizard.action_send_and_print()
            self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()
        self.assertEqual(move_1.peppol_move_state, 'error')

    def _pay(self, move, amount=None):
        payment = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=move.ids).create({
            'payment_date': '2020-01-02',
            **({'amount': amount} if amount else {}),
        })._create_payments()
        self.assertTrue(payment.is_reconciled)
        self.assertFalse(payment.is_matched)
        payment.action_post()
        liquidity_lines, _counterpart_lines, _writeoff_lines = payment._seek_for_lines()

        statement_line = self.env['account.bank.statement.line'].create({
            'payment_ref': 'test',
            'journal_id': self.company_data['default_journal_bank'].id,
            'partner_id': move.partner_id.id,
            'amount': -move.direction_sign * (amount or payment.amount),
        })

        _st_liquidity_lines, st_suspense_lines, _st_other_lines = statement_line._seek_for_lines()
        st_suspense_lines.account_id = liquidity_lines.account_id
        (st_suspense_lines + liquidity_lines).reconcile()

    def test_paid_lifecycle_credit_note_without_payment(self):
        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((move.id,))],
                'journal_id': move.journal_id.id,
            }
        ).reverse_moves()
        credit_note = move.reversal_move_ids
        credit_note.action_post()

        send_wizard2 = self.create_send_and_print(credit_note)
        send_wizard2.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(credit_note.peppol_move_state, 'done')
        credit_note.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.amount_residual)
        self.assertEqual(move.payment_state, 'reversed')
        self.assertFalse(move.pdp_lifecycle_residual)

        self.assertFalse(credit_note.amount_residual)
        self.assertEqual(credit_note.payment_state, 'paid')
        self.assertFalse(credit_note.pdp_lifecycle_residual)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self.assertRaises(UserError):
            wizard.button_send()

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': credit_note.ids,
        })
        with self.assertRaises(UserError):
            wizard.button_send()

    def test_paid_lifecycle_in_payment(self):
        if self.env['account.move']._get_invoice_in_payment_state() != 'in_payment':
            # The 'in_payment' state does not exist; and it is just 'paid'
            self.skipTest('Accounting not installed')

        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.pdp_lifecycle_residual)
        payment = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=move.ids).create({
            'payment_date': '2020-01-02',
        })._create_payments()
        self.assertTrue(payment.is_reconciled)
        self.assertFalse(payment.is_matched)
        payment.action_post()
        self.assertEqual(move.payment_state, 'in_payment')
        self.assertEqual(move.pdp_lifecycle_residual, 0)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self.assertRaises(UserError):
            wizard.button_send()

    def test_paid_lifecycle_fully_paid(self):
        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.pdp_lifecycle_residual)
        self._pay(move)
        self.assertEqual(move.payment_state, 'paid')
        self.assertEqual(move.pdp_lifecycle_residual, move.amount_total)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '1085.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        self.assertFalse(move.pdp_lifecycle_residual)

    def test_paid_lifecycle_fully_paid_credit_note(self):
        invoice = self._create_french_invoice()
        invoice.action_post()

        self._pay(invoice)

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((invoice.id,))],
                'date': self.fakenow.date(),
                'journal_id': invoice.journal_id.id,
            },
        ).reverse_moves()
        move = invoice.reversal_move_ids
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.pdp_lifecycle_residual)
        self._pay(move)
        self.assertEqual(move.payment_state, 'paid')
        self.assertEqual(move.pdp_lifecycle_residual, 1685.0)
        self.assertEqual(move.pdp_lifecycle_residual, move.amount_total)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-1085.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1685.0)
        self.assertFalse(move.pdp_lifecycle_residual)

    def test_paid_lifecycle_partially_paid(self):
        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.pdp_lifecycle_residual)
        self._pay(move, 1000)
        self.assertEqual(move.payment_state, 'partial')
        self.assertEqual(move.pdp_lifecycle_residual, 1000)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '400.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        paid_response = move.peppol_response_ids
        self.assertRecordValues(paid_response, [{
            'peppol_state': 'processing',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '400.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertFalse(move.pdp_lifecycle_residual)
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1000)
        self.assertEqual(move._pdp_get_paid_lifecycle_amounts(), {
            20.0: 600,
            8.5: 400,
        })

        self._pay(move, 200)
        self.assertEqual(move.payment_state, 'partial')
        self.assertEqual(move.pdp_lifecycle_residual, 200)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '200.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                }
            }})
        paid_response_2 = move.peppol_response_ids - paid_response
        self.assertRecordValues(paid_response_2, [{
            'peppol_state': 'processing',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '200.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertFalse(move.pdp_lifecycle_residual)
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1200)
        self.assertEqual(move._pdp_get_paid_lifecycle_amounts(), {
            20.0: 600,
            8.5: 600,
        })

        move._get_reconciled_amls().remove_move_reconcile()
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1200)
        self.assertEqual(move.pdp_lifecycle_residual, -1200)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-600.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 0)
        self.assertFalse(move.pdp_lifecycle_residual)

    def test_paid_lifecycle_partially_paid_credit_note(self):
        invoice = self._create_french_invoice()
        invoice.action_post()
        self._pay(invoice)

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((invoice.id,))],
                'date': self.fakenow.date(),
                'journal_id': invoice.journal_id.id,
            },
        ).reverse_moves()
        move = invoice.reversal_move_ids
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.pdp_lifecycle_residual)
        self._pay(move, 1000)
        self.assertEqual(move.payment_state, 'partial')
        self.assertEqual(move.pdp_lifecycle_residual, 1000)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-400.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        paid_response = move.peppol_response_ids
        self.assertRecordValues(paid_response, [{
            'peppol_state': 'processing',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '-600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '-400.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertFalse(move.pdp_lifecycle_residual)
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1000)
        self.assertEqual(move._pdp_get_paid_lifecycle_amounts(), {
            20.0: -600,
            8.5: -400,
        })

        self._pay(move, 200)
        self.assertEqual(move.payment_state, 'partial')
        self.assertEqual(move.pdp_lifecycle_residual, 200)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '-200.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                }
            }})
        paid_response_2 = move.peppol_response_ids - paid_response
        self.assertRecordValues(paid_response_2, [{
            'peppol_state': 'processing',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '-200.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertFalse(move.pdp_lifecycle_residual)
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1200)
        self.assertEqual(move._pdp_get_paid_lifecycle_amounts(), {
            20.0: -600,
            8.5: -600,
        })

        move._get_reconciled_amls().remove_move_reconcile()
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1200)
        self.assertEqual(move.pdp_lifecycle_residual, -1200)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 0)
        self.assertFalse(move.pdp_lifecycle_residual)

    def test_paid_lifecycle_fully_paid_partially_by_credit_note(self):
        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        move.pdp_ppf_move_state = 'sent'

        self.assertFalse(move.pdp_lifecycle_residual)
        self._pay(move, 1000)
        self.assertEqual(move.payment_state, 'partial')
        self.assertEqual(move.pdp_lifecycle_residual, 1000)

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((move.id,))],
                'journal_id': move.journal_id.id,
            }
        ).reverse_moves()
        credit_note = move.reversal_move_ids
        credit_note.action_post()

        self.assertEqual(move.payment_state, 'paid')
        self.assertEqual(move.pdp_lifecycle_residual, 1000)

        wizard = self.env['pdp.response.wizard'].create({
            'status': 'PD',
            'move_ids': move.ids,
        })
        with self._set_context({'send_response_params': None}) as self_with_context:
            wizard.button_send()
            self.assertEqual(self_with_context.env.context['send_response_params'], {
                'lifecycle': True,
                'reference_uuids': ['yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy'],
                'status': 'paid',
                'additional_info': {
                    move.peppol_message_uuid: {
                        'payments': [
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                            {'amount_changed': False, 'type_code': 'MEN', 'amount': '400.00', 'currency': 'EUR', 'tax_percent': '8.50'},
                        ],
                        'issue_datetime': '2024-12-05 00:00:00',
                    }
                }})
        paid_response = move.peppol_response_ids
        self.assertRecordValues(paid_response, [{
            'peppol_state': 'processing',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '400.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertFalse(move.pdp_lifecycle_residual)
        self.assertEqual(move._pdp_get_paid_lifecycle_total_amount(), 1000)

    def test_paid_lifecycle_cron(self):
        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')

        self.assertFalse(move.pdp_lifecycle_residual)
        self._pay(move)
        self.assertEqual(move.payment_state, 'paid')
        self.assertEqual(move.pdp_lifecycle_residual, move.amount_total)

        # We only sent the payment lifecycle automatically in case the Flow 1 succeeded
        self.assertEqual(move.pdp_ppf_move_state, 'in_progress')
        self.env.ref('l10n_fr_pdp.ir_cron_pdp_send_lifecycles').method_direct_trigger()
        self.assertFalse(move.peppol_response_ids)

        move.pdp_ppf_move_state = 'sent'
        self.env.ref('l10n_fr_pdp.ir_cron_pdp_send_lifecycles').method_direct_trigger()
        paid_response = move.peppol_response_ids
        self.assertRecordValues(paid_response, [{
            'peppol_state': 'processing',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '1085.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])

    def test_paid_lifecycle_cron_response_not_created(self):
        def mocked_pdp_send_response(self, reference_moves, status, additional_info=None):
            # Do not do anything; i.e. do not create responses
            return None

        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        self._pay(move)
        # We only sent the payment lifecycle automatically in case the Flow 1 succeeded
        move.pdp_ppf_move_state = 'sent'
        self.assertEqual(move.payment_state, 'paid')
        self.assertEqual(move.pdp_lifecycle_residual, move.amount_total)
        self.assertFalse(move.peppol_response_ids)

        with patch(
            'odoo.addons.l10n_fr_pdp.models.account_edi_proxy_user.AccountEdiProxyClientUser._pdp_send_response',
            mocked_pdp_send_response,
        ):
            self.env.ref('l10n_fr_pdp.ir_cron_pdp_send_lifecycles').method_direct_trigger()

        paid_response = move.peppol_response_ids
        self.assertRecordValues(paid_response, [{
            'peppol_state': 'error',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '1085.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertEqual(move.pdp_lifecycle_residual, 0)
        self.assertFalse(self.env['account_edi_proxy_client.user']._pdp_get_send_lifecycles_moves(move.company_id, 100))

        with patch(
            'odoo.addons.l10n_fr_pdp.wizard.pdp_response_wizard.PdpResponseWizard.button_send',
        ) as button_send:
            self.env.ref('l10n_fr_pdp.ir_cron_pdp_send_lifecycles').method_direct_trigger()
            self.assertFalse(button_send.called)

    def test_paid_lifecycle_cron_sending_exception(self):
        def mocked_button_send_raises(self):
            raise Exception("test")

        move = self._create_french_invoice()
        move.action_post()

        send_wizard = self.create_send_and_print(move)
        send_wizard.action_send_and_print()
        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertEqual(move.peppol_move_state, 'done')
        self._pay(move)
        # We only sent the payment lifecycle automatically in case the Flow 1 succeeded
        move.pdp_ppf_move_state = 'sent'
        self.assertEqual(move.payment_state, 'paid')
        self.assertEqual(move.pdp_lifecycle_residual, move.amount_total)
        self.assertFalse(move.peppol_response_ids)

        with mute_logger('odoo.addons.l10n_fr_pdp.models.account_edi_proxy_user'), patch(
            'odoo.addons.l10n_fr_pdp.wizard.pdp_response_wizard.PdpResponseWizard.button_send',
            mocked_button_send_raises,
        ):
            self.env.ref('l10n_fr_pdp.ir_cron_pdp_send_lifecycles').method_direct_trigger()

        paid_response = move.peppol_response_ids
        self.assertRecordValues(paid_response, [{
            'peppol_state': 'error',
            'pdp_flow_number': '2',
            'response_code': 'PD',
            'pdp_ppf_state': False,
            'pdp_payment_info': [
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '600.00', 'currency': 'EUR', 'tax_percent': '20.00'},
                {'amount_changed': False, 'type_code': 'MEN', 'amount': '1085.00', 'currency': 'EUR', 'tax_percent': '8.50'},
            ],
            'move_id': move.id,
        }])
        self.assertEqual(move.pdp_lifecycle_residual, 0)
        self.assertFalse(self.env['account_edi_proxy_client.user']._pdp_get_send_lifecycles_moves(move.company_id, 100))

        with patch(
            'odoo.addons.l10n_fr_pdp.wizard.pdp_response_wizard.PdpResponseWizard.button_send',
        ) as button_send:
            self.env.ref('l10n_fr_pdp.ir_cron_pdp_send_lifecycles').method_direct_trigger()
            self.assertFalse(button_send.called)

    def test_pdp_send_to_contact_can_send_response(self):
        # We should be able to send invoices to a contact of a partner and then send responses
        move = self._create_french_invoice()
        commercial_partner = move.partner_id
        contact = commercial_partner.copy({'parent_id': commercial_partner.id})
        contact.write({'peppol_eas': False, 'peppol_endpoint': False, 'invoice_edi_format': False})
        move.partner_id = contact
        self.assertEqual(contact.commercial_partner_id, commercial_partner)
        move.action_post()

        wizard = self.create_send_and_print(move)
        self.assertEqual(wizard.invoice_edi_format, 'ubl_21_fr')
        self.assertTrue('peppol' in wizard.sending_methods)

        wizard.action_send_and_print()

        self.env['account_edi_proxy_client.user']._cron_peppol_get_message_status()
        self.assertRecordValues(
            move,
            [{
                'peppol_move_state': 'done',
                'pdp_ppf_move_state': 'in_progress',
                'peppol_message_uuid': FAKE_UUID[0],
            }],
        )
        self.assertTrue(bool(move.ubl_cii_xml_id))
        self.assertTrue(move.pdp_can_send_response)

    def test_receive_success_pdp_standalone_cii_self_billed(self):
        filename = 'l10n_fr_pdp/tests/test_files/export/facturx/invoice/fr/test_invoice_profile_id_services.xml'
        with file_open(filename, 'rb') as invoice:
            content = invoice.read().replace(b'<ram:TypeCode>380</ram:TypeCode>', b'<ram:TypeCode>389</ram:TypeCode>', 1)

        move = self._import_invoice_from_pdp('self_billed_invoice', FAKE_UUID[1], file_content=content)

        self.assertRecordValues(move, [{
            'move_type': 'out_invoice',
            'journal_id': self.company_data['default_journal_sale'].id,
            'partner_id': self.partner_a.id,
        }])


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestPdpMessageFacturX(TestPdpMessage):

    @classmethod
    def _get_mock_data(cls, error=False, nr_invoices=1):
        proxy_documents = {
            FAKE_UUID[0]: {
                'accounting_supplier_party': '0184:16356706',
                'filename': 'test_incoming',
                'enc_key': file_open(f'{FILE_PATH}/enc_key', mode='rb').read(),
                'document': b64encode(file_open(f'{FILE_PATH}/document_factur_x_self_bill', mode='rb').read()),
                'state': 'done' if not error else 'error',
                'direction': 'incoming',
                'document_type': 'Factur-X',
                'origin_message_uuid': FAKE_UUID[0],
            }
        }

        responses = {
            '/api/pdp/1/ack': {'result': {}},
            '/api/pdp/1/get_all_documents': {'result': {
                'messages': [
                    {
                        'accounting_supplier_party': None,
                        'filename': 'test_incoming.pdf',
                        'uuid': FAKE_UUID[0],
                        'origin_message_uuid': FAKE_UUID[0],
                        'state': 'done',
                        'direction': 'incoming',
                        'document_type': 'Factur-X',
                        'sender': '0184:16356706',
                        'receiver': '0088:5798009811512',
                        'timestamp': '2022-12-30',
                        'error': False if not error else 'Test error',
                    }
                ],
            }},
        }
        return proxy_documents, responses

    def test_receive_success_pdp_factur_x_self_billed(self):
        # An outgoing invoice should be created from the Factur-X format when it is self-billed.
        self.env['account_edi_proxy_client.user']._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', FAKE_UUID[0])])
        self.assertRecordValues(move, [{
            'peppol_move_state': 'done',
            'move_type': 'out_invoice',
            'amount_total': 24,
        }])
        self.assertNotEqual(move.partner_id.id, move.company_id.id)
        self.assertRecordValues(move.partner_id, [{
            'name': 'SUPER FRENCH PARTNER',
            'vat': 'FR23334175221',
        }])

    def test_receive_self_billed_keeps_peppol_state_with_tracking(self):
        """ A received self-billed invoice keeps its `peppol_move_state`.
        The bug only happens with tracking enabled (it's not by default here in tests), so enable it here
        """
        self.env['account_edi_proxy_client.user'].with_context(
            tracking_disable=False,
            mail_notrack=False
        )._cron_peppol_get_new_documents()

        move = self.env['account.move'].search([('peppol_message_uuid', '=', FAKE_UUID[0])])
        self.assertRecordValues(move, [{
            'move_type': 'out_invoice',
            'state': 'draft',
            'peppol_move_state': 'done',
            'peppol_is_sent': True,
        }])

    def test_pdp_import_flow1_500_and_501(self):
        move = self._create_french_invoice()
        move.action_post()
        move.peppol_message_uuid = FAKE_UUID[0]
        move.peppol_move_state = 'done'

        self.proxy_user._pdp_import_tax_extract(
            FAKE_UUID[1],
            {
                "filename": "",
                "enc_key": "",
                "document": "",
                "state": "done",
                "error": False,
                "direction": "outgoing",
                "document_type": "Invoice",
                "flow_id": "FFE0111A_PPF262_PPF2620111000000000060018",
                "flow_number": "1",
                "ref_status_code": False,
                "origin_ref_status_code": False,
                "origin_ppf_message_uuid": "e92b25f7-f0ba-4e1b-91af-83ce90b31b03",
                "origin_peppol_message_uuid": FAKE_UUID[0],
                "origin_peppol_lifecycle_uuid": False,
            },
            move,
        )

        ProxyUser = self.env['account_edi_proxy_client.user'].with_context(
            tracking_disable=False, mail_notrack=False,
        )

        cdv_500 = file_open(f'{FILE_PATH}/cdv_500.xml', mode='rb').read()
        with patch.object(requests.sessions.Session, 'send', self._get_ppf_document_request_handler(FAKE_UUID[0], cdv_500)):
            ProxyUser._cron_pdp_get_regulatory_documents()

        self.assertRecordValues(move.peppol_response_ids, [{
            'peppol_state': 'done',
            'pdp_flow_number': '1',
            'response_code': 'AB',
            'pdp_ppf_state': False,
            'move_id': move.id,
        }])

        self.assertEqual(move.pdp_ppf_move_state, 'sent')
        messages_before_501 = move.message_ids
        responses_before_501 = move.peppol_response_ids

        cdv_501 = file_open(f'{FILE_PATH}/cdv_501.xml', mode='rb').read()
        with patch.object(requests.sessions.Session, 'send', self._get_ppf_document_request_handler(FAKE_UUID[0], cdv_501)):
            ProxyUser._cron_pdp_get_regulatory_documents()

        self.assertRecordValues(move.peppol_response_ids - responses_before_501, [{
            'peppol_state': 'done',
            'pdp_flow_number': '1',
            'response_code': 'RE',
            'pdp_ppf_state': False,
            'move_id': move.id,
        }])

        self.assertEqual(move.pdp_ppf_move_state, 'sent')  # unchanged
        self.assertFalse(move.message_ids - messages_before_501)  # unchanged
