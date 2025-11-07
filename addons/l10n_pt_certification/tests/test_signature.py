import json
from datetime import date, datetime
from unittest.mock import patch

import requests

from odoo.exceptions import UserError
from odoo.tests import freeze_time, tagged

from odoo.addons.l10n_pt_certification.tests.common import (
    AT_DEMO_PUBLIC_KEY,
    TestL10nPtCommon,
)

# The real functions, bound before the test classes patch the module with the signing fake.
from odoo.addons.l10n_pt_certification.utils.hashing import (
    get_message_to_hash,
    get_public_keys,
    sign_records,
    verify_integrity,
)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtSignature(TestL10nPtCommon):
    """
    Every invoice is signed when issued, over its date, SystemEntryDate, number and gross total, chained to the
    previous document of its series (Despacho 8632/2014 2.1; FAQ R23). Most tests sign through a fake of the
    signing service.
    """

    # -------------------------------------------------------------------------
    # Signature and integrity
    # -------------------------------------------------------------------------

    def test_signed_payload(self):
        """An invoice is signed over its invoice date, not its accounting date, and its issuing time in UTC."""
        invoice = self.post(self.make_invoice(invoice_date=date(2026, 6, 10), date=date(2026, 6, 12)))
        self.assertNotEqual(invoice.date, invoice.invoice_date)
        with freeze_time('2026-06-15 23:30:00'):
            self.issue(invoice)
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(self.signing.payloads, [{
            'model': 'account.move',
            'id': invoice.id,
            'sorting_key': 1,
            'date': '2026-06-10',
            'system_entry_date': '2026-06-15T23:30:00',
            'name': 'FT 2026/00001',
            'gross_total': '123.00',
            'previous_signature': '',
        }])
        self.assertSignatureValid(invoice)
        self.assertQrFields(invoice, {'F': '20260610'})

    def test_batch_chained_in_number_order(self):
        """Invoices issued together are numbered by date and chained by number, after the series' last signature."""
        invoices = self.post(
            self.make_invoice(invoice_date=date(2026, 6, 12))
            + self.make_invoice(invoice_date=date(2026, 6, 10))
            + self.make_invoice(invoice_date=date(2026, 6, 11)),
        )
        self.assertEqual(invoices.mapped('name'), ['FT 2026/00003', 'FT 2026/00001', 'FT 2026/00002'])
        self.issue(invoices)
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(sorted(p['sorting_key'] for p in self.signing.payloads), [1, 2, 3])
        self.assertEqual(min(self.signing.payloads, key=lambda p: p['sorting_key'])['previous_signature'], '')
        for invoice in invoices:
            self.assertSignatureValid(invoice)

        # A second batch chains after the first.
        self.signing.reset()
        batch = self.issue(self.post(self.make_invoice() + self.make_invoice()))
        first_payload = min(self.signing.payloads, key=lambda p: p['sorting_key'])
        self.assertEqual(first_payload['id'], batch[0].id)
        self.assertEqual(first_payload['previous_signature'], self.signature_of(invoices[0]))
        self.assertEqual(self._previous_signed(batch[0]), invoices[0])
        self.assertEqual(self._previous_signed(batch[1]), batch[0])
        for invoice in batch:
            self.assertSignatureValid(invoice)
        self.assertChainVerified(invoices + batch)

    def test_chain_crosses_99999(self):
        """The chain follows the number in the series, not its text: …/100000 comes after …/99999."""
        self.series_ft._l10n_pt_get_document_number_sequence().sudo().number_next = 99999
        invoices = self.post(self.make_invoice() + self.make_invoice())
        self.assertEqual(invoices.mapped('name'), ['FT 2026/99999', 'FT 2026/100000'])
        # Issuing refuses the 99,998 numbers this test skips; the chain is what is under test.
        with patch.object(self.registry['account.move'], '_l10n_pt_check_series_continuity', lambda self: None):
            self.issue(invoices)
        self.assertEqual(sorted(p['sorting_key'] for p in self.signing.payloads), [99999, 100000])
        self.assertSignatureValid(invoices[1])
        self.assertEqual(self._previous_signed(invoices[1]), invoices[0])
        self.assertChainVerified(invoices)

    def test_received_documents_hashed_by_core(self):
        """Only the documents a PT company issues are signed for the AT: vendor bills are hashed by core."""
        journal = self.company_data['default_journal_purchase']
        journal.restrict_mode_hash_table = True
        bills = self.post(self.make_invoice(move_type='in_invoice') + self.make_invoice(move_type='in_invoice'))
        self.assertTrue(all(bills.mapped('inalterable_hash')))
        self.assertFalse(any(bills.mapped('l10n_pt_hashed_on')))
        self.assertFalse(self.signing.calls['sign_records'])
        result = next(r for r in self.company_pt._check_hash_integrity()['results'] if r['journal_name'].startswith(journal.name))
        self.assertEqual(result['status'], 'verified', result['msg_cover'])

    def test_signed_invoice_locked(self):
        """
        Once an invoice is signed, neither the values it is signed over nor what its lines sell can change; other fields
        can, and rewriting the same values is no change.
        """
        invoice = self.issue(self.post(self.make_invoice()))
        for field_name, value in (
            ('invoice_date', date(2026, 6, 1)),
            ('l10n_pt_hashed_on', datetime(2026, 6, 1, 10, 0)),
            ('amount_total_signed', 1.0),
            ('move_type', 'out_refund'),
            ('l10n_pt_document_number', 'FT 2026/00009'),
            ('inalterable_hash', '$1$forged'),
        ):
            with self.subTest(field=field_name), self.assertRaisesRegex(UserError, "protected by a hash"):
                invoice.write({field_name: value})
        with self.assertRaisesRegex(UserError, "cannot be changed"):
            invoice.name = 'FT 2026/00009'

        line = invoice.invoice_line_ids
        for field_name, value in (
            ('product_id', self.product_b.id),
            ('product_uom_id', self.env.ref('uom.product_uom_dozen').id),
            ('quantity', 2.0),
            ('price_unit', 1.0),
            ('discount', 50.0),
        ):
            with self.subTest(line_field=field_name), self.assertRaisesRegex(UserError, "issued Portuguese document"):
                line.write({field_name: value})
        with self.assertRaisesRegex(UserError, "issued Portuguese document"):
            invoice.l10n_pt_global_discount = 10.0

        invoice.write({'ref': 'PO 42', 'narration': 'Obrigado'})
        line.write({'quantity': line.quantity, 'price_unit': line.price_unit})
        self.assertSignatureValid(invoice)

    def test_integrity_verified_and_tampering_detected(self):
        """Changing any signed value, or the signature, of an issued invoice is reported."""
        invoices = self.issue(self.post(self.make_invoice() + self.make_invoice()))
        self.assertChainVerified(invoices)
        for field_name, value in (
            ('amount_total_signed', 1.0),
            ('invoice_date', '2026-06-01'),
            ('l10n_pt_document_number', 'FT 2026/00009'),
            ('inalterable_hash', invoices[0].inalterable_hash.replace('$1$', '$1$A')),
        ):
            with self.subTest(field=field_name), self.env.cr.savepoint() as savepoint:
                self.tamper(invoices[1], field_name, value)
                result = self.integrity_results(invoices)[self.series_ft]
                self.assertEqual(result['status'], 'corrupted')
                self.assertIn(invoices[1].name, result['msg_cover'])
                # Rolling back to the savepoint also clears the cache.
                savepoint.rollback()

    def test_integrity_report_signs_missing_hashes(self):
        """The integrity report first signs the unsigned issued invoices; its docids are companies, not invoices, or none."""
        issued = self.issue(self.post(self.make_invoice()))
        self.tamper(issued, 'inalterable_hash', None)
        unissued = self.post(self.make_invoice())
        self.env['ir.actions.report']._render_qweb_html('account.action_report_account_hash_integrity', self.company_pt.ids)
        self.assertTrue(issued.inalterable_hash)
        self.assertSignatureValid(issued)
        self.assertNotIssued(unissued)
        self.assertChainVerified(issued)
        content, _report_type = self.env['ir.actions.report']._pre_render_qweb_pdf(
            'account.action_report_account_hash_integrity', res_ids=None, data={},
        )
        self.assertTrue(content)

    def test_older_key_version_still_verifies(self):
        """After a key rotation, invoices signed under either key verify in one chain."""
        first = self.issue(self.post(self.make_invoice()))
        self.signing.public_keys[2] = 'test-v2'
        self.signing.signing_version = 2
        second = self.issue(self.post(self.make_invoice()))
        self.assertTrue(second.inalterable_hash.startswith('$2$'))
        self.assertChainVerified(first + second)

    # -------------------------------------------------------------------------
    # Cryptography
    # -------------------------------------------------------------------------

    def test_verify_integrity(self):
        """
        The rebuilt message verifies against a fixed RSA key and signature (RSA-SHA1, PKCS#1 v1.5, Despacho 8632/2014
        2.1); a changed message, signature or format does not.
        """
        FIXTURE_PUBLIC_KEY = (
            "-----BEGIN PUBLIC KEY-----\n"
            "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDLkocpHm45WrPN5MQ1ILoQ+qZL\n"
            "InQJzUyn7WqXuJ3VTJa11c/AcySeER3mQPrKRtFCfrA4rYuNaczIaRoHvIM/sLBM\n"
            "JZxaSpmHlraw21k0Snjg6jmV9dLVO0KgZcy0cyAwI2SGJLyRYbaKc8hI1er+nZTm\n"
            "Agvjbnk0eHP+G1+O7QIDAQAB\n"
            "-----END PUBLIC KEY-----\n"
        )
        FIXTURE_MESSAGE = "2026-06-15;2026-06-15T10:00:00;FT 2026/1;123.00;"
        # RSA-1024 / SHA-1 / PKCS#1 v1.5 signature of FIXTURE_MESSAGE, as the signing service makes it.
        FIXTURE_SIGNATURE = (
            "nxdevPDT2etn8WVwxro78ftiwAz5iOkmvhxfPft97u4EkDxdzDoq24QTWrR9OPKRv5x9YVgZQSP2QQEYzR0Whbm0gHpc"
            "gUv17sckd7grMQFA5Pd6eBj8wgQKeuFRHBJRcijSaYrf0xCBDx/B8oFWW2LelyqgU69VNmHmhVbzurw="
        )

        message = get_message_to_hash({
            'date': date(2026, 6, 15),
            'system_entry_date': datetime(2026, 6, 15, 10, 0),
            'document_number': 'FT 2026/1',
            'gross_total': 123.0,
        }, '')
        self.assertEqual(message, FIXTURE_MESSAGE)
        self.assertTrue(verify_integrity(message, f'$1${FIXTURE_SIGNATURE}', FIXTURE_PUBLIC_KEY))
        self.assertFalse(verify_integrity(message.replace('123.00', '124.00'), f'$1${FIXTURE_SIGNATURE}', FIXTURE_PUBLIC_KEY))
        self.assertFalse(verify_integrity(message, f'$1$A{FIXTURE_SIGNATURE[1:]}', FIXTURE_PUBLIC_KEY))
        self.assertFalse(verify_integrity(message, FIXTURE_SIGNATURE, FIXTURE_PUBLIC_KEY))
        self.assertFalse(verify_integrity(message, '$1$not base64!', FIXTURE_PUBLIC_KEY))

    def test_at_sample_documents_verify(self):
        """
        The documents of the AT's demo SAF-T (saft_idemo599999999.xml), rebuilt as invoices, verify against the
        signatures and the public key the AT published (Despacho 8632/2014 2.1). Checking their two series, both ended,
        fetches the public keys once.
        """
        with (
            self.at_sample_documents() as signatures,
            patch('odoo.addons.l10n_pt_certification.utils.hashing.verify_integrity', verify_integrity),
        ):
            invoices = self.env['account.move'].concat(*signatures)
            for invoice, signature in signatures.items():
                self.tamper(invoice, 'inalterable_hash', f'$1${signature}')
            self.signing.public_keys = {1: AT_DEMO_PUBLIC_KEY}
            self.signing.calls.clear()
            self.assertChainVerified(invoices)
            self.assertEqual(self.signing.calls['get_public_keys'], 1)

            self.tamper(invoices[1], 'amount_total_signed', 235.16)
            results = self.integrity_results(invoices)
            self.assertEqual(results[invoices[0].l10n_pt_at_series_id]['status'], 'corrupted')
            self.assertEqual(results[invoices[3].l10n_pt_at_series_id]['status'], 'verified')

    # -------------------------------------------------------------------------
    # Signing service client
    # -------------------------------------------------------------------------
    # With the HTTP layer mocked.

    def _iap_answer(self, result=None, status=200, body=None, side_effect=None):
        """The service answering ``result`` as JSON, or the raw ``body``, or raising ``side_effect``."""
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps({'result': result or {}}).encode() if body is None else body
        return patch.object(requests, 'post', return_value=response, side_effect=side_effect)

    def test_service_answers(self):
        """The service's signatures are returned with their key version, by record; its public keys by version."""
        invoice = self.env['account.move'].browse(1)
        with self._iap_answer({str(invoice.id): {'signature': 'c2lnbmF0dXJl', 'signature_version': 2}}) as post:
            result = sign_records(self.env, [{'id': invoice.id, 'sorting_key': 1, 'previous_signature': ''}], 'account.move')
        self.assertEqual(result, {invoice: '$2$c2lnbmF0dXJl'})
        self.assertTrue(post.call_args.args[0].endswith('/sign_documents'))
        self.assertEqual(post.call_args.kwargs['json']['params']['model'], 'account.move')
        with self._iap_answer({'1': 'KEY1', '2': 'KEY2'}):
            self.assertEqual(get_public_keys(self.env), {1: 'KEY1', 2: 'KEY2'})

    def test_service_errors(self):
        """
        A connection failure, a timeout, an HTTP error or an answer that is not JSON raises the "try later" error. An
        error the service returns is explained, or named when unknown.
        """
        for name, answer, message in (
            ("connection error", {'side_effect': requests.exceptions.ConnectionError()}, "Unable to connect"),
            ("timeout", {'side_effect': requests.exceptions.Timeout()}, "Unable to connect"),
            ("HTTP error", {'status': 502, 'body': b''}, "Unable to connect"),
            ("not JSON", {'body': b'<html><body>Service unavailable</body></html>'}, "Unable to connect"),
            ("known error", {'result': {'error': 'error_db_unknown'}}, "This database is not known by Odoo"),
            ("unknown error", {'result': {'error': 'error_brand_new'}}, "Unknown error error_brand_new"),
        ):
            with self.subTest(answer=name), self._iap_answer(**answer), self.assertRaisesRegex(UserError, message):
                get_public_keys(self.env)
