# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import UTC, datetime
from io import BytesIO
from unittest.mock import patch

from asn1crypto import cms, tsp, x509

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import file_open
from odoo.tools.binary import BinaryBytes
from odoo.tools.pdf import OdooPdfFileReader

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.account.tests.test_account_incoming_supplier_invoice import (
    TestAccountInvoiceImportMixin,
)
from odoo.addons.base.tests.files import PDF_RAW


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestDocumentTimestamp(AccountTestInvoicingCommon, TestAccountInvoiceImportMixin):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('jp')
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].set_bool('l10n_jp_account_timestamp.timestamp_enabled', True)
        cls.bill = cls.init_invoice('in_invoice', products=cls.product_a)
        # Only the structure of the authority's certificate: the IAP service verifies it.
        cls.tsa_certificate = x509.Certificate({
            'tbs_certificate': {
                'version': 'v3',
                'serial_number': 2 ** 127 + 5,
                'signature': {'algorithm': 'sha256_rsa'},
                'issuer': x509.Name.build({'common_name': 'Test TSA CA'}),
                'validity': {
                    'not_before': x509.Time({'utc_time': datetime(2026, 1, 1, tzinfo=UTC)}),
                    'not_after': x509.Time({'utc_time': datetime(2036, 1, 1, tzinfo=UTC)}),
                },
                'subject': x509.Name.build({'common_name': 'Test TSA'}),
                'subject_public_key_info': {
                    'algorithm': {'algorithm': 'rsa'},
                    'public_key': {'modulus': 3, 'public_exponent': 65537},
                },
            },
            'signature_algorithm': {'algorithm': 'sha256_rsa'},
            'signature_value': b'\x00' * 256,
        })

    def _upload_document(self, name='invoice.pdf', raw=PDF_RAW, **context):
        attachment = self.env['ir.attachment'].with_context(**context).create({
            'name': name,
            'raw': raw,
            'res_model': 'account.move',
            'res_id': self.bill.id,
        })
        # Called by the upload controllers after creating the attachment.
        attachment._post_add_create()
        return attachment

    def _issue(self, digest, nonce, **kwargs):
        """Answer a timestamp request as the IAP service does once it verified the token."""
        info = tsp.TSTInfo({
            'version': 'v1',
            'policy': '1.2.3.4',
            'message_imprint': {'hash_algorithm': {'algorithm': 'sha256'}, 'hashed_message': bytes.fromhex(digest)},
            'serial_number': 1,
            'gen_time': datetime.now(UTC),
            'nonce': int(nonce, 16),
        })
        token = cms.ContentInfo({
            'content_type': 'signed_data',
            'content': cms.SignedData({
                'version': 'v3',
                'digest_algorithms': [{'algorithm': 'sha256'}],
                'encap_content_info': {'content_type': 'tst_info', 'content': info},
                'certificates': [self.tsa_certificate],
                'signer_infos': [{
                    'version': 'v1',
                    'sid': {'issuer_and_serial_number': {
                        'issuer': self.tsa_certificate.issuer,
                        'serial_number': self.tsa_certificate.serial_number,
                    }},
                    'digest_algorithm': {'algorithm': 'sha256'},
                    'signature_algorithm': {'algorithm': 'sha256_rsa'},
                    'signature': b'\x00' * 256,
                }],
            }),
        }).dump()
        return {'status': 'done', 'token': token}

    def test_uploaded_document_is_preserved(self):
        attachment = self._upload_document()
        attachment._post_add_create()
        document = self.bill.l10n_jp_document_version_ids
        self.assertEqual(document.source_attachment_id, attachment)
        # The preserved copy is a field attachment: an accountant cannot change it directly.
        accountant = self.env['res.users'].create({
            'name': 'Accountant',
            'login': 'jp_accountant',
            'company_id': self.bill.company_id.id,
            'company_ids': [Command.set(self.bill.company_id.ids)],
            'group_ids': [Command.set(self.env.ref('account.group_account_invoice').ids)],
        })
        preserved = self.env['ir.attachment'].with_user(accountant).search([
            ('res_model', '=', document._name), ('res_id', '=', document.id), ('res_field', '=', 'source_file'),
        ])
        self.assertEqual(preserved.sudo().checksum, attachment.checksum, 'The preserved copy shares the uploaded file.')
        with self.assertRaisesRegex(UserError, 'cannot be changed or deleted'):
            preserved.write({'raw': b'%PDF-1.4 tampered'})
        with self.assertRaisesRegex(UserError, 'cannot be changed or deleted'):
            preserved.unlink()
        # Evidence is kept: a bill created by mistake is cancelled, not deleted.
        with self.assertRaisesRegex(UserError, 'Cancel the entry instead'):
            self.bill.unlink()
        self.bill.button_cancel()
        self.assertEqual(self.bill.state, 'cancel')
        # Deleting the bill's attachment keeps the document and its own copy of the file.
        attachment.unlink()
        self.assertFalse(document.source_attachment_id)
        self.assertEqual(document.source_file.content, PDF_RAW)
        self.assertEqual(self.bill.l10n_jp_document_version_ids, document)

    def test_file_moved_onto_bill_is_registered(self):
        attachment = self.env['ir.attachment'].create({
            'name': 'scan.pdf', 'raw': PDF_RAW, 'res_model': 'res.partner', 'res_id': self.partner_a.id,
        })
        self.assertFalse(self.bill.l10n_jp_document_version_ids)
        attachment.write({'res_model': 'account.move', 'res_id': self.bill.id})
        self.assertEqual(self.bill.l10n_jp_document_version_ids.source_attachment_id, attachment)

    def test_unsupported_file_is_noted(self):
        self._upload_document('invoice.csv', b'date,amount\n2026-12-01,1000\n')
        self.assertFalse(self.bill.l10n_jp_document_version_ids)
        self.assertIn('is not timestamped', self.bill.message_ids[0].body)

    def test_incoming_email_notes_unsupported_files_once(self):
        journal = self.company_data['default_journal_purchase']
        pdf = {'name': 'invoice.pdf', 'raw': PDF_RAW, 'mimetype': 'application/pdf'}
        csv = {'name': 'details.csv', 'raw': b'date,amount\n2026-12-01,1000\n', 'mimetype': 'text/csv'}
        notes = [('model', '=', 'account.move'), ('body', 'ilike', 'is not timestamped')]
        # A new bill from the journal alias registers its files when it decodes them, an existing
        # bill after the post: each unsupported file is noted once either way.
        bill = self.env['mail.thread'].message_process(
            'account.move', self._get_raw_mail_message_str([pdf, csv], email_to=journal.alias_id.display_name),
            custom_values={'move_type': 'in_invoice', 'journal_id': journal.id},
        )
        self.assertEqual(self.env['mail.message'].search_count(notes), 1)
        self.assertEqual(bill.l10n_jp_document_version_ids.name, 'invoice.pdf')
        self.env['mail.thread'].message_process(
            'account.move', self._get_raw_mail_message_str([{**csv, 'name': 'details2.csv'}], email_to='someone@example.com'),
            thread_id=bill.id,
        )
        self.assertEqual(self.env['mail.message'].search_count(notes), 2)

    def test_embedded_electronic_originals(self):
        samples = [
            ('請求書.XML', b'<?xml version="1.0"?>\r\n<Invoice>42</Invoice>\r\n'),
            ('message.eml', b'From: vendor@example.test\r\nSubject: Invoice\r\n\r\nPaid.\r\n'),
            ('receipt.html', b'<!doctype html>\r\n<p>Receipt &amp; details</p>\n'),
        ]
        for name, original in samples:
            with self.subTest(name=name):
                # XML and HTML can be stored as text/plain for ordinary uploaders.
                attachment = self._upload_document(name, original, attachments_mime_plainxml=True)
                document = self.env['l10n_jp.account.document.version'].search([('source_attachment_id', '=', attachment.id)])
                self.assertTrue(document.embedded_mimetype)
                if name.endswith(('.XML', '.html')):
                    self.assertEqual(attachment.mimetype, 'text/plain')
                document._prepare_document()
                self.env.flush_all()
                with self.registry_test_mode(), patch.object(
                    self.registry['iap.account'], '_l10n_jp_request_timestamp', side_effect=self._issue,
                ):
                    document._process_timestamp()
                document.invalidate_recordset()
                self.assertEqual(document.state, 'done')
                self.assertEqual(document.source_file.content, original)
                reader = OdooPdfFileReader(BytesIO(document.timestamp_file.content))
                self.assertEqual(len(reader.pages), 1)
                self.assertEqual(list(reader.get_attachments()), [(name, original)])
                self.assertIn(b'<pdfaid:part>3</pdfaid:part>', document.timestamp_file.content)
                self.assertEqual(document.action_check_integrity()['params']['type'], 'success')

    def test_electronic_original_from_chatter_and_replacement(self):
        original = b'From: billing@example.test\r\nSubject: Tax invoice\r\n\r\nInvoice 42.'
        message = self.bill.message_post(attachments=[('invoice.eml', original)], message_type='comment')
        document = self.bill.l10n_jp_document_version_ids
        self.assertEqual(document.source_attachment_id, message.attachment_ids)
        replacement = self.env[document._name].create({
            'previous_version_id': document.id,
            'move_id': self.bill.id,
            'source_file': BinaryBytes(b'<p>Corrected receipt</p>'),
            'name': 'receipt.htm',
        })
        replacement._prepare_document()
        self.assertEqual(replacement.embedded_mimetype, 'text/html')
        reader = OdooPdfFileReader(BytesIO(replacement.prepared_file.content))
        self.assertEqual(list(reader.get_attachments()), [('receipt.htm', b'<p>Corrected receipt</p>')])
        self.assertEqual(document.source_file.content, original)

    def test_incoming_peppol_xml_is_preserved(self):
        if 'peppol_message_uuid' not in self.bill._fields:
            self.skipTest('Peppol is not installed')
        with file_open('l10n_jp_ubl_pint/tests/expected_xmls/invoice.xml', 'rb') as source:
            original = source.read()
        attachment = self.env['ir.attachment'].create({'name': 'invoice.xml', 'raw': original})
        proxy_user = self.env['account_edi_proxy_client.user'].new({'company_id': self.bill.company_id.id})
        result = proxy_user._peppol_import_invoice(attachment, 'done', 'jp-test-invoice', journal=self.bill.journal_id)
        document = result['move'].l10n_jp_document_version_ids
        self.assertEqual(document.source_attachment_id, attachment)
        document._prepare_document()
        reader = OdooPdfFileReader(BytesIO(document.prepared_file.content))
        self.assertEqual(list(reader.get_attachments()), [(attachment.name, original)])

    def test_refused_timestamp_shows_its_reason(self):
        self._upload_document()
        document = self.bill.l10n_jp_document_version_ids
        document._prepare_document()
        self.assertEqual(document.state, 'prepared')
        self.env.flush_all()
        refused = {'status': 'error', 'error': 'monthly_limit_reached'}
        with self.registry_test_mode(), \
                patch.object(self.registry['iap.account'], '_l10n_jp_request_timestamp', return_value=refused):
            document._process_timestamp()
        document.invalidate_recordset()
        self.assertEqual(document.state, 'error')
        self.assertEqual(document.last_error, document._timestamp_error_message('monthly_limit_reached'))

    def test_unknown_outcome_can_be_queued_again(self):
        self._upload_document()
        document = self.bill.l10n_jp_document_version_ids
        document._prepare_document()
        self.env.flush_all()
        unknown = {'status': 'error', 'error': 'provider_outcome_unknown'}
        with self.registry_test_mode(), \
                patch.object(self.registry['iap.account'], '_l10n_jp_request_timestamp', return_value=unknown):
            document._process_timestamp()
        document.invalidate_recordset()
        self.assertEqual(document.state, 'error')
        nonce = document.timestamp_nonce
        document.action_queue_timestamp()
        self.assertEqual(document.state, 'to_send')
        # The same nonce lets IAP retry its existing job.
        self.assertEqual(document.timestamp_nonce, nonce)

    def test_issued_timestamp_is_embedded(self):
        self._upload_document()
        document = self.bill.l10n_jp_document_version_ids
        document._prepare_document()
        self.env.flush_all()
        with self.registry_test_mode(), \
                patch.object(self.registry['iap.account'], '_l10n_jp_request_timestamp', side_effect=self._issue):
            document._process_timestamp()
        document.invalidate_recordset()
        self.assertTrue(document.timestamp_file.content.startswith(PDF_RAW))
        self.assertTrue(document.timestamp_token)
        self.assertRecordValues(document, [{
            'state': 'done',
            'timestamp_policy': '1.2.3.4',
            # The token has no TSA name: its signer certificate names the authority.
            'timestamp_tsa_name': 'Test TSA',
            'timestamp_serial': '0x01',
            'timestamp_certificate_serial': '0x80000000000000000000000000000005',
            'timestamp_valid_until': datetime(2036, 1, 1),
        }])
        self.assertEqual(document.action_check_integrity()['params']['type'], 'success')
