# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
from datetime import UTC, datetime
from unittest.mock import patch

from asn1crypto import cms, tsp, x509

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.base.tests.files import PDF_RAW


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestDocumentTimestamp(AccountTestInvoicingCommon):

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

    def _upload_document(self, name='invoice.pdf', raw=PDF_RAW):
        attachment = self.env['ir.attachment'].create({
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
        return {'status': 'done', 'token': base64.b64encode(token).decode()}

    def test_uploaded_document_is_preserved(self):
        attachment = self._upload_document()
        attachment._post_add_create()
        self.assertEqual(self.bill.l10n_jp_document_version_ids.source_attachment_id, attachment)

    def test_unsupported_file_is_noted(self):
        self._upload_document('invoice.csv', b'date,amount\n2026-12-01,1000\n')
        self.assertFalse(self.bill.l10n_jp_document_version_ids)
        self.assertIn('is not timestamped', self.bill.message_ids[0].body)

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
        unknown = {'status': 'reconcile', 'error': 'provider_outcome_unknown'}
        with self.registry_test_mode(), \
                patch.object(self.registry['iap.account'], '_l10n_jp_request_timestamp', return_value=unknown):
            document._process_timestamp()
        document.invalidate_recordset()
        self.assertEqual(document.state, 'reconcile')
        nonce = document.timestamp_nonce
        document.action_queue_timestamp()
        self.assertEqual(document.state, 'timestamp_queued')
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
            'state': 'timestamped',
            'timestamp_policy': '1.2.3.4',
            # The token has no TSA name: its signer certificate names the authority.
            'timestamp_tsa_name': 'Test TSA',
            'timestamp_serial': '0x01',
            'timestamp_certificate_serial': '0x80000000000000000000000000000005',
            'timestamp_valid_until': datetime(2036, 1, 1),
        }])
        self.assertEqual(document.action_check_integrity()['params']['type'], 'success')
