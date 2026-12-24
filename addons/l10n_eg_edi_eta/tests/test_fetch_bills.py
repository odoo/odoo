import json
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.addons.l10n_eg_edi_eta.lib.eta_client import ETAClient

from .common import TestEGEdiCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestFetchBills(TestEGEdiCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.purchase_journal = cls.company_data['default_journal_purchase']
        cls.tax_14, cls.tax_withholding = cls.env['account.tax'].create([
            {'name': 'ETA purchase 14%', 'type_tax_use': 'purchase', 'amount': 14, 'l10n_eg_eta_code': 't1_v009'},
            {'name': 'ETA withholding 1%', 'type_tax_use': 'purchase', 'amount': -1, 'l10n_eg_eta_code': 't4_w002'},
        ])

    def _document(self, uuid, type_name='i', **line_vals):
        return {
            'uuid': uuid,
            'submissionUUID': f'SUB-{uuid}',
            'longId': f'LONG-{uuid}',
            'internalId': f'INV-{uuid}',
            'typeName': type_name,
            'issuerId': '123456789',
            'issuerName': 'partner_a',
            'dateTimeIssued': '2022-03-15T10:00:00Z',
            'document': json.dumps({'invoiceLines': [{
                'description': 'Service',
                'quantity': 2,
                'unitValue': {'amountEGP': 50.0},
                'salesTotal': 100.0,
                'netTotal': 90.0,
                'discount': {'rate': 0.0, 'amount': 10.0},
                'taxableItems': [
                    {'taxType': 'T1', 'subType': 'V009', 'rate': 14},
                    {'taxType': 'T4', 'subType': 'W002', 'rate': 1},
                    {'taxType': 'T2', 'subType': 'Tbl01', 'rate': 5},
                ],
                **line_vals,
            }]}),
        }

    def _fetch_bills(self, *pages, from_cron=False):
        """ Fetch with the ETA API mocked, each page being a list of documents.

        :return: the fetched bills, and the uuids of the downloaded documents.
        """
        documents = {document['uuid']: document for page in pages for document in page}

        def search_documents(client, params, headers):
            index = int(params.get('continuationToken', 0))
            return json.dumps({
                'result': pages[index],
                'metadata': {'continuationToken': index + 1 if index + 1 < len(pages) else 'EndofResultSet'},
            })

        with (
            patch.object(ETAClient, 'get_access_token', return_value='{"access_token": "token", "expires_in": 3600}'),
            patch.object(ETAClient, 'search_documents', search_documents),
            patch.object(
                ETAClient, 'get_document_raw', side_effect=lambda uuid, headers: json.dumps(documents[uuid]).encode(),
            ) as get_document_raw,
            patch('odoo.addons.l10n_eg_edi_eta.models.account_journal.time.sleep'),
        ):
            if from_cron:
                self.env['account.journal']._cron_l10n_eg_edi_fetch_bills()
            else:
                self.purchase_journal._l10n_eg_edi_fetch_bills()
        bills = self.env['account.move'].search([('journal_id', '=', self.purchase_journal.id)], order='id')
        return bills, [call.args[0] for call in get_document_raw.call_args_list]

    def test_fetch_bills(self):
        self.assertTrue(self.purchase_journal.show_fetch_in_einvoices_button)
        pages = [[self._document('UUID1')], [self._document('UUID2', type_name='C')]]
        bills, downloaded_uuids = self._fetch_bills(*pages)
        self.assertEqual(downloaded_uuids, ['UUID1', 'UUID2'])
        common_vals = {
            'state': 'draft',
            'partner_id': self.partner_a.id,
            'invoice_date': self.frozen_today.date(),
            'l10n_eg_edi_submission_state': 'accepted',
            'amount_untaxed': 90.0,
            'amount_total': 101.7,
        }
        self.assertRecordValues(bills, [
            {**common_vals, 'l10n_eg_uuid': 'UUID1', 'ref': 'INV-UUID1', 'move_type': 'in_invoice'},
            {**common_vals, 'l10n_eg_uuid': 'UUID2', 'ref': 'INV-UUID2', 'move_type': 'in_refund'},
        ])
        self.assertRecordValues(bills[0].invoice_line_ids, [{
            'name': 'Service',
            'quantity': 2,
            'price_unit': 50.0,
            'discount': 10.0,
            'tax_ids': (self.tax_14 + self.tax_withholding).ids,
        }])

        # Fetching again neither downloads nor creates the bills a second time.
        self.assertEqual(self._fetch_bills(*pages), (bills, []))

        bills.action_post()
        self.assertTrue(bills[0].show_reset_to_draft_button)

    def test_fetch_bills_cron(self):
        bills, _uuids = self._fetch_bills([self._document('UUID1')], from_cron=True)
        self.assertRecordValues(bills, [{'l10n_eg_uuid': 'UUID1', 'amount_total': 101.7}])

    def test_fetch_bills_import_error(self):
        """ A document that cannot be imported leaves a bill with its file, and is not fetched again. """
        pages = [[self._document('UUID1', unitValue=None), self._document('UUID2')]]
        with self.assertLogs('odoo.addons.account.models.account_document_import_mixin', 'ERROR'):
            bills, _uuids = self._fetch_bills(*pages)
        self.assertEqual(bills.mapped('invoice_line_ids.name'), ['Service'])
        self.assertEqual(bills[0].attachment_ids.name, 'UUID1.json')
        self.assertEqual(self._fetch_bills(*pages), (bills, []))

    def test_fetch_bills_api_error(self):
        for response in (
            {'error': {'code': 'Forbidden', 'message': 'No luck'}},
            {'error': 'Too many requests', 'message': 'No luck', 'code': 429},
        ):
            with (
                self.subTest(response=response),
                patch.object(ETAClient, 'get_access_token', return_value='{"access_token": "token", "expires_in": 3600}'),
                patch.object(ETAClient, 'search_documents', return_value=json.dumps(response)),
            ):
                with self.assertRaisesRegex(UserError, 'No luck'):
                    self.purchase_journal._l10n_eg_edi_fetch_bills()
                with self.assertLogs('odoo.addons.l10n_eg_edi_eta.models.account_journal', 'WARNING'):
                    self.env['account.journal']._cron_l10n_eg_edi_fetch_bills()
