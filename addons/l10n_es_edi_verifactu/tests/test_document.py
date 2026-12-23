import copy
import datetime
import json
from freezegun import freeze_time
from unittest import mock

from odoo import _, Command
from odoo.exceptions import UserError, RedirectWarning, AccessError
from odoo.tests import tagged
from odoo.tools import zeep
from .common import TestL10nEsEdiVerifactuCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nEsEdiVerifactuDocument(TestL10nEsEdiVerifactuCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fakenow = datetime.datetime(2024, 12, 5)
        cls.startClassPatcher(freeze_time(cls.fakenow))

    @property
    def _company_issuer(self):
        return self.env['l10n_es_edi_verifactu.issuer'].sudo().search([
            ('company_id', '=', self.company.id),
            ('obligado_partner_id', '=', self.company.partner_id.id),
        ], limit=1)

    def test_record_identifier(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        expected_record_identifier = {
            'IDEmisorFactura': 'A39200019',
            'NumSerieFactura': 'INV/2019/00006',
            'FechaExpedicionFactura': '11-12-2024',
        }
        record_identifier = document._get_record_identifier()
        self.assertDictEqual(record_identifier, expected_record_identifier | record_identifier)

    def test_cannot_delete_chained_document(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self.assertRaises(UserError):
            document.unlink()

    def test_generation_error(self):
        check_function_path = 'odoo.addons.l10n_es_edi_verifactu.models.verifactu_document.L10nEsEdiVerifactuDocument._check_record_values'
        mock_errors = ["Problem 1", "Problem 2"]
        patched_render_xml_node = mock.patch(check_function_path, return_value=mock_errors)
        invoice = self._create_dummy_invoice()
        with self._mock_last_document(None), patched_render_xml_node:
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]

        expected_document_values = {
            'document_type': 'submission',
            'state': 'invalid',
            'errors': self._mock_format_document_generation_errors(mock_errors),
            'response_csv': False,
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'invalid',
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'],
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_refund_without_refunded_error(self):
        "Asserts no error is raised during the generation of the document."
        invoice = self._create_dummy_invoice(name='INV/2019/00026', invoice_date='2024-12-30')
        credit_note = invoice._reverse_moves()
        credit_note.action_post()

        wizard = self.env['account.move.send.wizard'].with_context(
            active_model='account.move',
            active_ids=credit_note.ids,
        ).create({
            'sending_methods': ['manual'],
        })
        with self._mock_last_document(None), self.assertRaisesRegex(RedirectWarning, r".*There is no Veri\*Factu document for the refunded record\..*"):
            wizard.action_send_and_print()

        with self._mock_last_document(None):
            credit_note._l10n_es_edi_verifactu_create_documents()

        errors = ["There is no Veri*Factu document for the refunded record."]
        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'invalid',
            'l10n_es_edi_verifactu_warning': self._mock_format_document_generation_errors(errors),
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(credit_note, [expected_record_values])

    def test_substitution_without_documents_errors(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00026', invoice_date='2019-01-30')

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((invoice.id,))],
                'date': '2019-02-10',
                'journal_id': invoice.journal_id.id,
            }
        ).reverse_moves(is_modify=True)
        credit_note = invoice.reversal_move_ids

        substitution_move = invoice.l10n_es_edi_verifactu_substitution_move_ids
        substitution_move.invoice_date = '2019-02-11'
        substitution_move.action_post()
        wizard = self.env['account.move.send.wizard'].with_context(
            active_model='account.move',
            active_ids=substitution_move.ids,
        ).create({
            'sending_methods': ['manual'],
        })

        with self.assertRaisesRegex(RedirectWarning, r".*There is no Veri\*Factu document for the substituted record\..*"):
            wizard.action_send_and_print()

        substitution_move._l10n_es_edi_verifactu_create_documents()
        errors = ["There is no Veri*Factu document for the substituted record.", "There is no Veri*Factu document for the reversal of the substituted record."]
        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'invalid',
            'l10n_es_edi_verifactu_warning': self._mock_format_document_generation_errors(errors),
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(substitution_move, [expected_record_values])

        with self._mock_last_document(None):
            invoice._l10n_es_edi_verifactu_create_documents()

        with self._mock_zeep_registration_operation_certificate_issue(), self.assertRaisesRegex(RedirectWarning, r".*There is no Veri\*Factu document for the reversal of the substituted record\..*"):
            wizard.action_send_and_print()

        substitution_move._l10n_es_edi_verifactu_create_documents()
        errors = ["There is no Veri*Factu document for the reversal of the substituted record."]
        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'invalid',
            'l10n_es_edi_verifactu_warning': self._mock_format_document_generation_errors(errors),
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(substitution_move, [expected_record_values])

        credit_note._l10n_es_edi_verifactu_create_documents()

        with self._mock_zeep_registration_operation_certificate_issue():
            wizard.action_send_and_print()

        self.assertTrue(substitution_move.l10n_es_edi_verifactu_document_ids.json_attachment_id)

    def test_substitution_simplified_keeps_r5(self):
        """The substitution of a simplified invoice stays R5 (not F2) when its lines are modified."""
        invoice = self._create_dummy_invoice(partner=self.env.ref('l10n_es.partner_simplified'))

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((invoice.id,))],
                'date': '2019-02-10',
                'journal_id': invoice.journal_id.id,
            }
        ).reverse_moves(is_modify=True)

        substitution_move = invoice.l10n_es_edi_verifactu_substitution_move_ids
        substitution_move.invoice_line_ids.price_unit = 50
        self.assertEqual(substitution_move.l10n_es_invoice_type, 'R5')

    def test_certificate_issue(self):
        invoice = self._create_dummy_invoice()
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation_certificate_issue():
            _batch_xml, info = document._send_as_batch()

        expected_response_info = {
            'errors': ["The document could not be sent; the access was denied due to a problem with the certificate."],
            'record_info': {},
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertFalse(self._company_issuer.next_batch_time)

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': False,
            'state': False,
            'errors': self._mock_format_document_generic_errors(expected_response_info['errors']),
        }
        self.assertRecordValues(document, [expected_document_values])

        waiting_warning = "A Veri*Factu document is waiting to be sent as soon as possible."
        expected_record_values = {
            'l10n_es_edi_verifactu_state': False,
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'] + "\n" + waiting_warning,
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_soapfault(self):
        def _raise_soapfault(*args, **kwargs):
            message = "Codigo[4102].El XML no cumple el esquema. Falta informar campo obligatorio.: NombreRazon"
            code = "env:Client"
            raise zeep.exceptions.Fault(message, code=code)

        invoice = self._create_dummy_invoice()
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]

        with self._mock_get_zeep_operation(registration_return_value=_raise_soapfault):
            _batch_xml, info = document._send_as_batch()

        expected_response_info = {
            'errors': [
                '[env:Client] Codigo[4102].El XML no cumple el esquema. Falta informar campo obligatorio.: NombreRazon',
            ],
            'record_info': {},
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertFalse(self._company_issuer.next_batch_time)

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': False,
            'state': 'rejected',
            'errors': self._mock_format_document_aeat_errors(expected_response_info['errors']),
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'rejected',
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'],
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_batch_single_accepted_registration(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00026', invoice_date='2024-12-30')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_accepted_registration.json'):
            _batch_xml, info = document._send_as_batch()

        expected_response_info = {
            'response_csv': 'A-YDSW8NLFLANWPM',
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00026')": {
                    'state': 'accepted',
                    'cancellation': False,
                    'errors': [],
                },
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': 'A-YDSW8NLFLANWPM',
            'state': 'accepted',
            'errors': False,
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'accepted',
            'l10n_es_edi_verifactu_warning': False,
            'l10n_es_edi_verifactu_warning_level': False,
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_batch_single_accepted_cancellation(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00026', invoice_date='2024-12-30')
        with self._mock_last_document(None):
            submission_document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        self.assertFalse(submission_document.errors)
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_accepted_registration.json'):
            submission_document._send_as_batch()
        self.assertEqual(invoice.l10n_es_edi_verifactu_state, 'accepted')
        document = invoice._l10n_es_edi_verifactu_create_documents(cancellation=True)[invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_accepted_cancellation.json'):
            _batch_xml, info = document._send_as_batch()

        expected_response_info = {
            'response_csv': 'A-JJ2XWTUCTVV3TQ',
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00047')": {
                    'state': 'accepted',
                    'cancellation': False,
                    'errors': [],
                },
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'cancellation',
            'response_csv': 'A-JJ2XWTUCTVV3TQ',
            'state': 'accepted',
            'errors': False,
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'cancelled',
            'l10n_es_edi_verifactu_warning': False,
            'l10n_es_edi_verifactu_warning_level': False,
            'state': 'cancel',  # The Veri*Factu cancellation cancels the move
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_batch_single_rejected_registration(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_rejected_registration.json'):
            _batch_xml, info = document._send_as_batch()

        record_info = {
            'state': 'rejected',
            'cancellation': False,
            'errors': [
                '[1244] El campo FechaHoraHusoGenRegistro tiene un formato incorrecto.',
            ],
        }
        expected_response_info = {
            'response_csv': False,
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00006')": record_info,
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': False,
            'state': 'rejected',
            'errors': self._mock_format_document_aeat_errors(record_info['errors']),
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'rejected',
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'],
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_batch_single_registered_with_errors_registration(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00007', invoice_date='2024-12-17')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_registered_with_errors_registration.json'):
            _batch_xml, info = document._send_as_batch()

        record_info = {
            'state': 'registered_with_errors',
            'cancellation': False,
            'errors': [
                '[2005] El campo ImporteTotal tiene un valor incorrecto para el valor de los campos BaseImponibleOimporteNoSujeto, CuotaRepercutida y CuotaRecargoEquivalencia suministrados.',
            ],
        }
        expected_response_info = {
            'response_csv': 'A-X2CPJ3HE3AFADY',
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00007')": record_info,
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': 'A-X2CPJ3HE3AFADY',
            'state': 'registered_with_errors',
            'errors': self._mock_format_document_aeat_errors(record_info['errors']),
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'registered_with_errors',
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'],
            'l10n_es_edi_verifactu_warning_level': 'warning',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_batch_single_duplicate_original_registered_with_errors_registration_without_timeout(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_duplicate_original_registered_with_errors.json'):
            _batch_xml, info = document._send_as_batch()

        # The original document was not in timeout; we do not use the duplicate information
        record_info = {
            'state': 'rejected',
            'cancellation': False,
            'errors': [
                '[3000] Registro de facturación duplicado.',
            ],
        }
        expected_response_info = {
            'response_csv': False,
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00007')": record_info,
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': False,
            'state': 'rejected',
            'errors': self._mock_format_document_aeat_errors(record_info['errors']),
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'rejected',
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'],
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_batch_single_duplicate_original_registered_with_errors_registration_with_timeout(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        # Simulate sending with read timeout
        document.errors = self._mock_format_document_generic_errors(
            ["[Read-Timeout] Timeout while waiting for the response from the server:\nHTTPSConnectionPool(host='prewww1.aeat.es', port=443): Read timed out. (read timeout=0.07)"]
        )
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_duplicate_original_registered_with_errors.json'):
            _batch_xml, info = document._send_as_batch()

        # The original document was in timeout; we use the duplicate information
        record_info = {
            'state': 'registered_with_errors',
            'cancellation': False,
            'errors': [
                '[2005] El campo ImporteTotal tiene un valor incorrecto para el valor de los campos BaseImponibleOimporteNoSujeto, CuotaRepercutida y CuotaRecargoEquivalencia suministrados.',
            ],
        }
        expected_response_info = {
            'response_csv': False,
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00007')": record_info,
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': False,
            'state': 'registered_with_errors',
            'errors': self._mock_format_document_aeat_errors(record_info['errors']),
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'registered_with_errors',
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'],
            'l10n_es_edi_verifactu_warning_level': 'warning',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_response_parsing_error_document_not_found(self):
        invoice = self._create_dummy_invoice(name='INV/2019/00500', invoice_date='2024-12-17')
        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_registered_with_errors_registration.json'):
            _batch_xml, info = document._send_as_batch()

        record_info = {
            'state': 'registered_with_errors',
            'cancellation': False,
            'errors': [
                '[2005] El campo ImporteTotal tiene un valor incorrecto para el valor de los campos BaseImponibleOimporteNoSujeto, CuotaRepercutida y CuotaRecargoEquivalencia suministrados.',
            ],
        }
        expected_response_info = {
            'waiting_time_seconds': 60,
            'errors': [],
            'record_info': {
                "('A39200019', 'INV/2019/00007')": record_info,  # Note: it is different than the record values
            },
        }
        self.assertDictEqual(info, expected_response_info | info)

        # Since we received a "waiting time" we still update the time for the next batch
        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        errors = [_("We could not find any information about the record in the linked batch document.")]
        expected_document_values = {
            'document_type': 'submission',
            'response_csv': 'A-X2CPJ3HE3AFADY',
            'state': False,
            'errors': self._mock_format_document_generic_errors(errors),
        }
        self.assertRecordValues(document, [expected_document_values])

        waiting_warning = "A Veri*Factu document is waiting to be sent as soon as possible."
        expected_record_values = {
            'l10n_es_edi_verifactu_state': False,
            'l10n_es_edi_verifactu_warning': expected_document_values['errors'] + "\n" + waiting_warning,
            'l10n_es_edi_verifactu_warning_level': 'danger',
        }
        self.assertRecordValues(invoice, [expected_record_values])

    def test_get_state_distinguishes_invalid_from_rejected(self):
        """A document that could never be generated (local error, no chain_index) must not be
        confused with a document that was actually sent and rejected by the AEAT: they are
        surfaced under different `l10n_es_edi_verifactu_state` values, but both should be
        reachable through the same dashboard/search domain.
        """
        rejected_invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None):
            rejected_document = rejected_invoice._l10n_es_edi_verifactu_create_documents()[rejected_invoice]
        with self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_rejected_registration.json'):
            rejected_document._send_as_batch()

        check_function_path = 'odoo.addons.l10n_es_edi_verifactu.models.verifactu_document.L10nEsEdiVerifactuDocument._check_record_values'
        invalid_invoice = self._create_dummy_invoice(name='INV/2019/00007', invoice_date='2024-12-17')
        with self._mock_last_document(None), mock.patch(check_function_path, return_value=["Problem"]):
            invalid_document = invalid_invoice._l10n_es_edi_verifactu_create_documents()[invalid_invoice]

        self.assertFalse(invalid_document.chain_index)
        self.assertEqual(invalid_document.state, 'invalid')
        self.assertRecordValues(rejected_invoice, [{'l10n_es_edi_verifactu_state': 'rejected'}])
        self.assertRecordValues(invalid_invoice, [{'l10n_es_edi_verifactu_state': 'invalid'}])

        dashboard_domain = [('l10n_es_edi_verifactu_state', 'in', ('rejected', 'invalid'))]
        moves_with_errors = self.env['account.move'].search(dashboard_domain)
        self.assertIn(rejected_invoice, moves_with_errors)
        self.assertIn(invalid_invoice, moves_with_errors)

    def test_generation_error_does_not_trigger_rejected_before(self):
        """A local generation error (nothing was ever sent to the AEAT) must not be treated as a
        previous rejection: the next submission attempt must not carry `Subsanacion: 'S'` /
        `RechazoPrevio: 'X'`, which are reserved for records that the AEAT actually rejected.
        """
        check_function_path = 'odoo.addons.l10n_es_edi_verifactu.models.verifactu_document.L10nEsEdiVerifactuDocument._check_record_values'
        invoice = self._create_dummy_invoice(name='INV/2019/00006', invoice_date='2024-12-11')
        with self._mock_last_document(None), mock.patch(check_function_path, return_value=["Problem"]):
            invoice._l10n_es_edi_verifactu_create_documents()

        self.assertEqual(invoice.l10n_es_edi_verifactu_state, 'invalid')

        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        with self._mock_zeep_registration_operation_certificate_issue():
            batch_dict, _info = document._send_as_batch()

        registro_alta = batch_dict['RegistroFactura'][0]['RegistroAlta']
        self.assertEqual(registro_alta['Subsanacion'], 'N')
        self.assertNotIn('RechazoPrevio', registro_alta)

    def test_mark_for_next_batch(self):
        # Check that we can send immediately
        self.assertFalse(self._company_issuer.next_batch_time)
        mock_accept = self._mock_zeep_registration_operation('l10n_es_edi_verifactu/tests/responses/batch_single_accepted_registration.json')

        invoice = self._create_dummy_invoice(name='INV/2019/00026', invoice_date='2024-12-30')
        with self._mock_last_document(None), mock_accept:
            created_documents = invoice._l10n_es_edi_verifactu_mark_for_next_batch()
        document = created_documents[invoice]

        expected_document_values = {
            'document_type': 'submission',
            'state': 'accepted',
            'errors': False,
            'response_csv': 'A-YDSW8NLFLANWPM',
        }
        self.assertRecordValues(document, [expected_document_values])

        expected_record_values = {
            'l10n_es_edi_verifactu_state': 'accepted',
            'l10n_es_edi_verifactu_warning': False,
            'l10n_es_edi_verifactu_warning_level': False,
        }
        self.assertRecordValues(invoice, [expected_record_values])

        # The last response indicated a waiting time of 60 seconds.
        # So the next batch should only be sent at self.fakenow + 60s
        self.assertEqual(self._company_issuer.next_batch_time,
                         datetime.datetime(2024, 12, 5, 0, 1, 0))

        # Try to send another invoice. Now we should not be able to send immediately.
        # Check that the cron will later be called again at the right time
        # (by checking that the trigger function was called with the right time).

        invoice = self._create_dummy_invoice(name='INV/2019/00027', invoice_date='2024-12-30')
        cron_trigger_result_dict = {}
        with mock_accept, self._mock_cron_trigger(cron_trigger_result_dict):
            created_documents = invoice._l10n_es_edi_verifactu_mark_for_next_batch()
        document = created_documents[invoice]
        self.assertEqual(cron_trigger_result_dict['at'], datetime.datetime(2024, 12, 5, 0, 1, 0))

        expected_document_values = {
            'document_type': 'submission',
            'response_csv': False,
            'state': False,
            'errors': False,
        }
        self.assertRecordValues(document, [expected_document_values])

    def test_response_issue(self):
        # We can send immediately
        self.assertFalse(self._company_issuer.next_batch_time)

        # Note: The record identifier of `invoice` is different than the one found in the response
        invoice = self._create_dummy_invoice(name='INV/2019/00500', invoice_date='2024-12-17')
        cron_trigger_result_dict = {}
        with self._mock_zeep_registration_operation_certificate_issue(), self._mock_cron_trigger(cron_trigger_result_dict):
            created_documents = invoice._l10n_es_edi_verifactu_mark_for_next_batch()
        document = created_documents[invoice]

        # We failed to send the document and there was no waiting time in the response since we got an access denied error
        self.assertFalse(document.state)
        self.assertFalse(self._company_issuer.next_batch_time)
        # So the cron has to be retriggered
        self.assertEqual(cron_trigger_result_dict['at'], datetime.datetime(2024, 12, 5, 0, 1, 0))

    def test_verifactu_document_reading_access_right(self):
        move = self.env['account.move'].create({})
        self.user.group_ids = self.env.ref('base.group_user')
        with self.assertRaises(AccessError):
            move.with_user(self.user).read(['l10n_es_edi_verifactu_document_ids'])
        for group in ('account.group_account_invoice', 'account.group_account_readonly'):
            self.user.group_ids = self.env.ref(group)
            # Should not raise an error for accounting users
            move.with_user(self.user).read(['l10n_es_edi_verifactu_document_ids'])

    def test_verifactu_sequence_with_prefix(self):
        """Ensure a non-numeric sequence value surfaces a user-friendly error."""
        issuer = self.env['l10n_es_edi_verifactu.issuer']._get_or_create(
            self.env.company, self.env.company.partner_id
        )
        sequence = issuer._get_chain_sequence()

        sequence.sudo().write({'prefix': 'F2T', 'suffix': False, 'padding': 6})
        invoice = self._create_dummy_invoice(name='INV/2019/00027', invoice_date='2024-12-30')
        document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]
        self.assertFalse(document.chain_index)
        self.assertEqual(document.state, 'invalid')
        self.assertIn("prefix or suffix", document.errors)

    # -----------------------------------------------------------------------
    # Self-billing / mixed-obligado batch splitting
    # -----------------------------------------------------------------------

    def test_trigger_next_batch_mixed_obligados(self):
        """Regression: when pending documents have different ObligadoEmision (e.g. one
        INV and one self-billing BILL), trigger_next_batch must send them in separate SOAP
        submissions — one per obligado — in strict chain_index order.

        Before the fix, both documents were bundled in a single SOAP call using the
        ObligadoEmision of self[0], causing the AEAT to reject whichever record had a
        different IDEmisorFactura.
        """
        if self._company_issuer:
            self._company_issuer.sudo().next_batch_time = False

        # Create INV (obligado = company) and BILL (obligado = partner_b / vendor)
        inv = self._create_dummy_invoice(name='INV/2019/00030')
        bill = self._create_dummy_self_billing_invoice()

        with self._mock_last_document(None):
            doc_inv = inv._l10n_es_edi_verifactu_create_documents()[inv]
            doc_bill = bill._l10n_es_edi_verifactu_create_documents()[bill]

        # Each document must be the first in its own SIF chain.
        # Cross-SIF chain_index comparison is meaningless: each SIF has an
        # independent sequence, so both can be 1.
        self.assertTrue(doc_inv.chain_index, "INV must have been chained")
        self.assertTrue(doc_bill.chain_index, "BILL must have been chained")
        self.assertNotEqual(
            doc_inv.obligado_partner_id, doc_bill.obligado_partner_id,
            "INV and BILL must belong to different SIFs (different obligado)",
        )

        # Mock the SOAP register call:
        #   • capture the Cabecera of each call (to verify correct ObligadoEmision)
        #   • return a no-wait 'accepted' response adapted to the submitted document
        soap_calls = []
        base_response = json.loads(
            self.file_read('l10n_es_edi_verifactu/tests/responses/batch_single_accepted_registration.json').content
        )
        base_response['TiempoEsperaEnvio'] = '0'  # no waiting time so the second group is sent immediately

        def _mock_register(cabecera, registro_factura):
            resp = copy.deepcopy(base_response)
            # Adapt the response IDFactura to match the submitted document so that
            # _send_batch can match the RespuestaLinea to the document record.
            submitted_id = registro_factura[0]['RegistroAlta']['IDFactura']
            resp['RespuestaLinea'][0]['IDFactura'].update(submitted_id)
            soap_calls.append({'cabecera': cabecera, 'registro_factura': registro_factura})
            return resp

        with self._mock_get_zeep_operation(registration_return_value=_mock_register):
            self.env['l10n_es_edi_verifactu.document'].trigger_next_batch()

        # Two separate SOAP calls must have been made (one per obligado)
        self.assertEqual(len(soap_calls), 2, "Expected two separate SOAP submissions (one per ObligadoEmision)")

        company_nif = self.company.partner_id._l10n_es_edi_verifactu_get_values()['NIF']
        vendor_nif = self.partner_b._l10n_es_edi_verifactu_get_values()['NIF']

        # First submission: INV → company is the obligado
        first_obligado = soap_calls[0]['cabecera']['ObligadoEmision']['NIF']
        self.assertEqual(first_obligado, company_nif,
                         f"First submission must use company NIF ({company_nif!r}) as ObligadoEmision, got {first_obligado!r}")

        # Second submission: BILL (self-billing) → vendor (partner_b) is the obligado
        second_obligado = soap_calls[1]['cabecera']['ObligadoEmision']['NIF']
        self.assertEqual(second_obligado, vendor_nif,
                         f"Second submission must use vendor NIF ({vendor_nif!r}) as ObligadoEmision, got {second_obligado!r}")

        # Both documents must have been accepted
        self.assertEqual(doc_inv.state, 'accepted')
        self.assertEqual(doc_bill.state, 'accepted')

    def test_oss_invoice(self):
        """ For OSS taxes, the tax amount should not be reported. """
        if not self.env['ir.module.module'].search([
            ('name', '=', 'l10n_eu_oss'),
            ('state', '=', 'installed'),
        ]):
            self.skipTest("l10n_eu_oss is not installed")

        self.company.sudo()._map_eu_taxes()
        self.partner_a.sudo().vat = False
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'invoice_date': '2019-01-30',
            'date': '2019-01-30',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [
                Command.create({
                    'product_id': self.product_1.id,
                    'price_unit': 1000.0,
                }),
            ],
        })
        invoice.action_post()
        tax = invoice.invoice_line_ids.tax_ids
        self.assertTrue(tax, "The invoice should have taxes applied after fiscal position mapping.")
        self.assertEqual(tax.l10n_es_type, 'no_sujeto_loc')
        self.assertEqual(tax.l10n_es_applicability, '01')

        with self._mock_last_document(None):
            document = invoice._l10n_es_edi_verifactu_create_documents()[invoice]

        self.assertFalse(document.errors)

        registro = document._get_document_dict()['RegistroAlta']
        desglose = registro['Desglose']['DetalleDesglose'][0]

        self.assertEqual(desglose['ClaveRegimen'], '17')
        self.assertEqual(desglose['CalificacionOperacion'], 'N2')
        self.assertEqual(desglose['Impuesto'], '01')
        self.assertEqual(registro['CuotaTotal'], '0.00')
        self.assertEqual(registro['ImporteTotal'], desglose['BaseImponibleOimporteNoSujeto'])
        self.assertNotIn('TipoImpositivo', desglose)
        self.assertNotIn('CuotaRepercutida', desglose)

    def test_switch_to_production_restarts_chain(self):
        # Allow the user to edit the company without bypassing the access rights on the issuers
        self.env.user.group_ids += self.env.ref('base.group_erp_manager')
        # Chain a document in the test environment and mark it as already sent
        test_invoice = self._create_dummy_invoice(name='INV/2019/00001')
        test_document = test_invoice._l10n_es_edi_verifactu_create_documents()[test_invoice]
        test_document.sudo().state = 'accepted'
        # The whole test runs in one transaction: backdate it so it predates the production chain
        # (the ORM ignores writes on `create_date`)
        self.env.cr.execute(
            "UPDATE l10n_es_edi_verifactu_document SET create_date = create_date - interval '1 day' WHERE id = %s",
            [test_document.id],
        )
        test_document.invalidate_recordset(['create_date'])

        self.company.l10n_es_edi_verifactu_test_environment = False

        invoices = [
            self._create_dummy_invoice(name=name)
            for name in ('INV/2019/00002', 'INV/2019/00003')
        ]
        first, second = (invoice._l10n_es_edi_verifactu_create_documents()[invoice] for invoice in invoices)

        self.assertEqual(first._get_document_dict()['RegistroAlta']['Encadenamiento'], {'PrimerRegistro': 'S'})
        previous = second._get_document_dict()['RegistroAlta']['Encadenamiento']['RegistroAnterior']
        self.assertEqual(previous['NumSerieFactura'], 'INV/2019/00002')

    def test_switch_to_production_blocked_by_pending_docs(self):
        test_invoice = self._create_dummy_invoice(name='INV/2019/00001')
        test_invoice._l10n_es_edi_verifactu_create_documents()

        with self.assertRaisesRegex(UserError, "waiting to be sent"):
            self.company.l10n_es_edi_verifactu_test_environment = False

        self.assertTrue(self.company.l10n_es_edi_verifactu_test_environment)

    def test_switch_to_test_blocked(self):
        self.env.user.group_ids += self.env.ref('base.group_erp_manager')
        self.company.l10n_es_edi_verifactu_test_environment = False
        invoice = self._create_dummy_invoice(name='INV/2019/00001', invoice_date='2024-12-11')
        invoice._l10n_es_edi_verifactu_create_documents()

        with self.assertRaises(UserError):
            self.company.l10n_es_edi_verifactu_test_environment = True

        self.assertFalse(self.company.l10n_es_edi_verifactu_test_environment)

    def test_switch_to_test_allowed(self):
        self.env.user.group_ids += self.env.ref('base.group_erp_manager')
        self.company.l10n_es_edi_verifactu_test_environment = False
        self.company.l10n_es_edi_verifactu_test_environment = True
        self.assertTrue(self.company.l10n_es_edi_verifactu_test_environment)

    def test_settings_warning_only_when_leaving_test(self):
        # Only administrators open the settings; the test user is not one
        Settings = self.env['res.config.settings'].sudo()
        fname = 'l10n_es_edi_verifactu_test_environment'
        spec = {'company_id': {}, fname: {}}
        unchecked = {'company_id': self.company.id, fname: False}

        # Saved in test: unchecking the box warns
        self.assertTrue(Settings.onchange(unchecked, [fname], spec).get('warning'))

        # Already in production: neither opening the form nor the onchange warn
        self.company.sudo().l10n_es_edi_verifactu_test_environment = False
        self.assertFalse(Settings.onchange({}, [], spec).get('warning'))
        self.assertFalse(Settings.onchange(unchecked, [fname], spec).get('warning'))
