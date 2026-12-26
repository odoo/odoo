from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import freeze_time, tagged

from odoo.addons.l10n_pt_certification.tests.common import (
    AT_DEMO_PUBLIC_KEY,
    REAL_SIGNING,
)
from odoo.addons.l10n_pt_sale.tests.common import TestL10nPtSaleCommon

# Working documents of the AT's demo SAF-T, saft_idemo599999999.xml, one chain, signed with the AT's demo
# key: (document number, date, SystemEntryDate, gross total, signature).
AT_SAMPLE_WORKING_DOCUMENTS = [
    ('COF E1/1', '2017-09-13', '2017-09-13 16:34:56', 56.54, "0Z5205QyulzTiunymKhw4QY98kKWfohYzd+79pMujoRBItru0uDWtj6vQyLumInI5kUsvnGB/SMjRU1iqj1iEaumPwqqpgeZReEgH/9b2pOfoahBAt8vocnFOM/NxvDOoiYa61vz9zGdWZzWjDv1NWxQpYSNercF8PrQm0m0UtA="),
    ('COF E1/2', '2017-09-14', '2017-09-14 09:23:23', 548.10, "rzdj0UZfMWjUMTq+Ge1LUK3YeGxDTPEcUUTH9lVzizFnM6PB9fHpYxS7IvLc5CbBHZlldAEOv/6CcxFoE8RNoa8XOGaQbYAptHD0hEsUvMxlh23CuHiKRQVac9bDMiS1FAjrBcXA29w6DHpaVRO285PAR1RZBhnGC3j4DPzcyCo="),
]


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtSaleSignature(TestL10nPtSaleCommon):
    """
    An order is signed when issued, over its date, SystemEntryDate, number and gross total, chained to the
    signature of the previous document of its series (Despacho 8632/2014 2.1; Portaria 302/2016 4.3.4.3.5).
    Once signed, nothing it was signed over can change (Despacho 8632/2014 1.11).
    """

    extra_companies = ('branch', 'foreign')

    # -------------------------------------------------------------------------
    # Signature and integrity
    # -------------------------------------------------------------------------

    def test_signed_payload(self):
        """
        The date signed is the order date, SystemEntryDate the issuing time in UTC; the first document of a
        series chains to nothing. Issuing also records who issued the order, and when (Portaria 302/2016 4.3.4.3.4).
        """
        quotation = self.make_order(date_order=datetime(2026, 6, 10, 9, 0))
        with freeze_time('2026-06-15 23:30:00'):
            self.issue(quotation)
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(self.signing.payloads, [{
            'model': 'sale.order',
            'id': quotation.id,
            'sorting_key': 1,
            'date': '2026-06-10',
            'system_entry_date': '2026-06-15T23:30:00',
            'name': 'OR 2026/00001',
            'gross_total': '123.00',
            'previous_signature': '',
        }])
        self.assertRecordValues(quotation, [{
            'l10n_pt_document_number': 'OR 2026/00001',
            'l10n_pt_atcud': f'{self.series_or.at_code}-00001',
            'l10n_pt_issue_user_id': self.env.user.id,
            'l10n_pt_issued_on': datetime(2026, 6, 15, 23, 30),
            'l10n_pt_hashed_on': datetime(2026, 6, 15, 23, 30),
        }])
        self.assertFalse(quotation.env.su)
        self.assertSignatureValid(quotation)
        self.assertQrFields(quotation, {'D': 'OR', 'F': '20260610', 'O': '123.00'})

    def test_signed_gross_total_in_eur(self):
        """An order in another currency signs its gross total in EUR, as its QR code shows it."""
        usd = self.setup_other_currency('USD', rates=[('2026-01-01', 2.0)])
        pricelist = self.env['product.pricelist'].create({'name': 'USD', 'currency_id': usd.id})
        quotation = self.issue(self.make_order(pricelist=pricelist))
        self.assertEqual(quotation.amount_total, 123.0)
        self.assertEqual(self.signing.payloads[0]['gross_total'], '61.50')
        self.assertSignatureValid(quotation)
        self.assertQrFields(quotation, {'O': '61.50'})

    def test_quotations_and_orders_chained_apart(self):
        """
        Quotations and sales orders are numbered, chained and reported in their own series, each signed in one call
        when issued together.
        """
        quotation_1 = self.issue(self.make_order(date_order=datetime(2026, 6, 3, 9, 0)))
        sales_order_1 = self.issue(self.confirm(quotation_1))
        quotation_2 = self.issue(self.make_order())
        sales_order_2 = self.confirm(quotation_2)
        quotation_3 = self.make_order()
        self.signing.reset()
        self.issue(sales_order_2 + quotation_3)
        self.assertEqual(self.signing.calls['sign_records'], 2)

        quotations = quotation_1 + quotation_2 + quotation_3
        sales_orders = sales_order_1 + sales_order_2
        self.assertEqual(quotations.mapped('l10n_pt_document_number'), ['OR 2026/00001', 'OR 2026/00002', 'OR 2026/00003'])
        self.assertEqual(sales_orders.mapped('l10n_pt_document_number'), ['NE 2026/00001', 'NE 2026/00002'])
        self.assertEqual(quotations.l10n_pt_at_series_id, self.series_or)
        self.assertEqual(sales_orders.l10n_pt_at_series_id, self.series_ne)
        self.assertEqual(self._previous_signed(quotation_2), quotation_1)
        self.assertEqual(self._previous_signed(sales_order_2), sales_order_1)
        for order in quotations + sales_orders:
            self.assertSignatureValid(order)
        self.assertQrFields(sales_order_1, {'D': 'NE', 'E': 'N', 'G': 'NE 2026/00001', 'H': f'{self.series_ne.at_code}-00001'})

        action = self.company_pt.with_context(discard_logo_check=True)._l10n_pt_sale_action_check_hash_integrity()
        self.assertEqual(action['report_name'], 'l10n_pt_sale.report_hash_integrity')
        values = self.env['report.l10n_pt_sale.report_hash_integrity'].with_company(self.company_pt)._get_report_values(self.company_pt.ids)
        results = {result['series_document_identifier']: result for result in values['data']['results']}
        self.assertEqual(results.keys(), {'OR 2026', 'NE 2026'})
        for identifier, message, orders in (
            ('OR 2026', "Quotations are correctly hashed", quotations),
            ('NE 2026', "Sales Orders are correctly hashed", sales_orders),
        ):
            with self.subTest(series=identifier):
                result = results[identifier]
                self.assertEqual((result['status'], result['msg_cover']), ('verified', message))
                self.assertEqual(result['first_document_number'], orders[0].l10n_pt_document_number)
                self.assertEqual(result['last_document_number'], orders[-1].l10n_pt_document_number)

    def test_batch_chained_in_number_order(self):
        """
        Orders issued together are numbered by date and chained by number: the service chains the batch
        (`sorting_key`) from the series' last signature, in one call. Exempt lines are checked for each order.
        """
        exempt = {'tax_ids': self.tax_sale_exempt}
        quotations = (
            self.make_order(date_order=datetime(2026, 6, 12, 9, 0), lines=[exempt])
            + self.make_order(date_order=datetime(2026, 6, 10, 9, 0), lines=[exempt, {}])
            + self.make_order(date_order=datetime(2026, 6, 11, 9, 0))
        )
        self.issue(quotations)
        self.assertIssued(quotations)
        self.assertEqual(quotations.mapped('l10n_pt_document_number'), ['OR 2026/00003', 'OR 2026/00001', 'OR 2026/00002'])
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(sorted(p['sorting_key'] for p in self.signing.payloads), [1, 2, 3])
        self.assertEqual({p['previous_signature'] for p in self.signing.payloads}, {''})
        next_quotation = self.issue(self.make_order())
        self.assertEqual(self._previous_signed(next_quotation), quotations[0])
        self.assertEqual(self.signing.payloads[-1]['previous_signature'], self.signature_of(quotations[0]))
        self.assertChainVerified(quotations + next_quotation)

    def test_chain_crosses_99999(self):
        """The chain follows the number in the series, not its text: …/100000 comes after …/99999."""
        self.series_or._l10n_pt_get_document_number_sequence().sudo().number_next = 99999
        quotations = self.issue(self.make_order() + self.make_order())
        self.assertEqual(quotations.mapped('l10n_pt_document_number'), ['OR 2026/99999', 'OR 2026/100000'])
        self.assertEqual(quotations.mapped('l10n_pt_sequence_number'), [99999, 100000])
        next_quotation = self.issue(self.make_order())
        self.assertEqual(self._previous_signed(next_quotation), quotations[1])
        self.assertSignatureValid(next_quotation)
        self.assertChainVerified(quotations + next_quotation)

    def test_signed_fields_locked(self):
        """
        The signed values, series, lines and global discount cannot change once an order is signed; other
        fields can. An issued order cannot be unlocked, over RPC included (Despacho 8632/2014 1.11).
        """
        quotation = self.issue(self.make_order())
        self.assertTrue(quotation.locked)
        with self.assertRaisesRegex(UserError, "cannot be unlocked"):
            quotation.action_unlock()
        for field_name, value in (
            ('date_order', datetime(2026, 6, 1, 10, 0)),
            ('l10n_pt_hashed_on', datetime(2026, 6, 1, 10, 0)),
            ('name', 'S99999'),
            ('l10n_pt_document_number', 'OR 2026/00009'),
            ('amount_total', 1.0),
            ('partner_id', self.partner_foreign.id),
            ('company_id', self.branch_pt.id),
            ('l10n_pt_at_series_id', self.series_factory(name='2026B', document_type='quotation').id),
            ('l10n_pt_inalterable_hash', '$1$forged'),
        ):
            with self.subTest(field=field_name), self.assertRaisesRegex(UserError, "protected by a hash"):
                quotation.write({field_name: value})
        with self.assertRaisesRegex(UserError, "locked order"):
            quotation.order_line.product_uom_qty = 2
        with self.assertRaisesRegex(UserError, "locked order"):
            quotation.l10n_pt_global_discount = 10.0
        quotation.write({'validity_date': '2026-07-15', 'note': 'Obrigado'})
        self.assertEqual(quotation.amount_total, 123.0)
        self.assertSignatureValid(quotation)

    # -------------------------------------------------------------------------
    # Multi-company
    # -------------------------------------------------------------------------

    def test_signed_in_own_company_chain(self):
        """An order printed while another company is active is issued in its own company's series."""
        self.issue(self.make_order())
        quotation = self.make_order()
        self.print_pdf(quotation.with_company(self.company_foreign))
        self.assertIssued(quotation)
        self.assertEqual(quotation.l10n_pt_at_series_id, self.series_or)
        self.assertEqual(quotation.l10n_pt_document_number, 'OR 2026/00002')
        self.assertSignatureValid(quotation)

    def test_branch_shares_root_chain(self):
        """A shared series chains the orders of the root and its branches, in one verified chain."""
        quotations = self.issue(self.make_order())
        quotations += self.issue(self.make_order(company=self.branch_pt))
        quotations += self.issue(self.make_order())
        self.assertEqual(quotations.l10n_pt_at_series_id, self.series_or)
        self.assertEqual(quotations.mapped('l10n_pt_document_number'), ['OR 2026/00001', 'OR 2026/00002', 'OR 2026/00003'])
        self.assertEqual(self._previous_signed(quotations[2]), quotations[1])
        self.assertChainVerified(quotations)

    # -------------------------------------------------------------------------
    # AT vectors
    # -------------------------------------------------------------------------

    @contextmanager
    def at_sample_orders(self):
        """
        ``AT_SAMPLE_WORKING_DOCUMENTS`` as quotations of a 2017 OR series, each issued at its SystemEntryDate
        and exempt of VAT, so that its gross total is its price. Yields ``{quotation: published signature}``;
        within the context, what is signed carries the AT's number, which the module formats differently.
        """
        signatures = {}
        with self.patch_document_values('sale.order', '_l10n_pt_get_document_number') as at_numbers:
            series = self.series_factory(name='2017', document_type='quotation', date_start='2017-01-01', date_end='2017-12-31')
            for number, document_date, system_entry_date, gross_total, signature in AT_SAMPLE_WORKING_DOCUMENTS:
                with freeze_time(system_entry_date):
                    quotation = self.make_order(
                        date_order=f'{document_date} 00:00:00',
                        lines=[{'price_unit': gross_total, 'tax_ids': self.tax_sale_exempt}],
                        l10n_pt_at_series_id=series.id,
                    )
                    at_numbers[quotation.id] = number
                    self.issue(quotation)
                signatures[quotation] = signature
            yield signatures

    def test_at_sample_orders_verify(self):
        """
        The AT's demo SAF-T documents, rebuilt as quotations, verify under the AT's demo public key against the
        signatures the AT published (Despacho 8632/2014 2.1), stored rather than asked of the signing service. A
        signed value changed since is reported.
        """
        with (
            self.at_sample_orders() as signatures,
            patch('odoo.addons.l10n_pt_certification.utils.hashing.verify_integrity', REAL_SIGNING['verify_integrity']),
        ):
            quotations = self.env['sale.order'].concat(*signatures)
            self.assertEqual([p['gross_total'] for p in self.signing.payloads], ['56.54', '548.10'])
            for quotation, signature in signatures.items():
                self.tamper(quotation, 'l10n_pt_inalterable_hash', f'$1${signature}')
            self.signing.public_keys = {1: AT_DEMO_PUBLIC_KEY}
            self.assertChainVerified(quotations)

            for field_name, value in (('amount_total', 56.55), ('date_order', '2017-09-12 00:00:00')):
                with self.subTest(field=field_name), self.env.cr.savepoint() as savepoint:
                    self.tamper(quotations[0], field_name, value)
                    result = self.integrity_results(quotations)[quotations.l10n_pt_at_series_id]
                    self.assertEqual(result['status'], 'corrupted')
                    self.assertIn(f"quotation with id {quotations[0].id}", result['msg_cover'])
                    savepoint.rollback()
