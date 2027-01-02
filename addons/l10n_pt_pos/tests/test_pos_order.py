import base64

from odoo.tests import freeze_time, tagged

from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER
from odoo.addons.l10n_pt_certification.models.account_tax import (
    L10N_PT_TAX_EXEMPTION_PRINTED_REASONS,
)
from odoo.addons.l10n_pt_certification.tests.common import REPRINT
from odoo.addons.l10n_pt_pos.tests.common import TestL10nPtPosCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtPosOrder(TestL10nPtPosCommon):
    """
    The fiscal document of a PT PoS sale is its invoice, issued and signed as the order is synced: an FR to an
    identified customer, an FS (CIVA art. 40) to an anonymous one within the FS limit, an NC against the original
    document for a refund (Despacho 8632/2014 2.1.1; FAQ 0899). It is chained to the previous document of its series,
    shared with the back office (Despacho 8632/2014 2.1; Portaria 302/2016 4.3.4.3.5).

    The till's receipt is a print of that invoice: it carries its designation, number, ATCUD, signature's four
    characters and QR code (Despacho 8632/2014 2.2.4, Portaria 195/2020 art. 6), and counts towards its prints, one
    Original, then copies marked '2ª Via' (Despacho 8632/2014 2.2.15).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.session = cls.open_session()

    # -------------------------------------------------------------------------
    # Documents
    # -------------------------------------------------------------------------

    def test_documents_chained_by_series(self):
        """
        A sale to an anonymous customer is an FS, one to an identified customer an FR, a refund an NC against the
        document it refunds, all issued at sync as the cashier. Each chains in its own series, shared with the back
        office's documents.
        """
        back_office = self.issue(self.post(self.make_invoice('out_receipt', partner=False)))
        simplified = self.sell([(self.product_goods, 3)]).account_move
        invoice_receipt = self.sell(partner=self.partner_pt).account_move
        refund = self.refund(simplified.pos_order_ids, qty=1).account_move
        self.assertRecordValues(back_office + simplified + invoice_receipt + refund, [
            {'name': 'FS 2026/00001', 'l10n_pt_document_type': 'out_receipt'},
            {'name': 'FS 2026/00002', 'l10n_pt_document_type': 'out_receipt'},
            {'name': 'FR 2026/00001', 'l10n_pt_document_type': 'out_invoice_receipt'},
            {'name': 'NC 2026/00001', 'l10n_pt_document_type': 'out_refund'},
        ])
        self.assertRecordValues(invoice_receipt, [{
            'move_type': 'out_invoice',
            'l10n_pt_at_series_id': self.series_fr.id,
            'partner_id': self.partner_pt.id,
            'amount_total': 12.3,
            'l10n_pt_issue_user_id': self.cashier.id,
        }])
        self.assertIn(invoice_receipt.payment_state, ('paid', 'in_payment'))
        self.assertRecordValues(refund, [{
            'move_type': 'out_refund',
            'l10n_pt_at_series_id': self.series_nc.id,
            'reversed_entry_id': simplified.id,
            'partner_id': simplified.partner_id.id,
            'amount_total': 12.3,
        }])

        self.assertEqual(self._previous_signed(simplified), back_office)
        invoices = back_office + simplified + invoice_receipt + refund
        self.assertIssued(invoices)
        for invoice in invoices:
            self.assertSignatureValid(invoice)
        self.assertChainVerified(invoices)

    def test_simplified_invoice_limit(self):
        """
        An anonymous sale, without customer or to the generic 'Consumidor final', is an FS, or an FR to 'Consumidor
        final' above the FS limit: 1000 EUR for goods, 100 EUR as soon as a service is sold (CIVA art. 40(1)). Every
        sale is invoiced, whatever the till sends (CIVA art. 29(1)(b)).
        """
        simplified = {'move_type': 'out_receipt', 'l10n_pt_document_type': 'out_receipt', 'l10n_pt_at_series_id': self.series_fs.id}
        invoice_receipt = {'move_type': 'out_invoice', 'l10n_pt_document_type': 'out_invoice_receipt', 'l10n_pt_at_series_id': self.series_fr.id}
        goods, service = self.product_goods, self.product_pos_service
        for sale, lines, partner, to_invoice, expected in (
            ("not asked to be invoiced", [(goods, 1)], None, False, {'name': 'FS 2026/00001', **simplified}),
            ("to the final consumer", [(goods, 1)], self.final_consumer, True, {'name': 'FS 2026/00002', **simplified}),
            ("goods for 1008.60", [(goods, 82)], None, True, {'name': 'FR 2026/00001', **invoice_receipt}),
            ("goods and a service for 110.70", [(goods, 8), (service, 1)], None, True, {'name': 'FR 2026/00002', **invoice_receipt}),
        ):
            with self.subTest(sale=sale):
                order = self.sell(lines, partner, to_invoice=to_invoice)
                self.assertEqual(order.partner_id, self.final_consumer)
                self.assertRecordValues(order.account_move, [{**expected, 'partner_id': self.final_consumer.id}])
                self.assertIssued(order.account_move)

    def test_pay_later_invoice(self):
        """A sale charged to the customer's account is not paid at issue: an FT, not an FR (FAQ 0899)."""
        order = self.sell(partner=self.partner_pt, payments=[(self.customer_account_method, 12.3)])
        self.assertRecordValues(order.account_move, [{
            'l10n_pt_document_type': 'out_invoice',
            'l10n_pt_at_series_id': self.series_ft.id,
            'payment_state': 'not_paid',
        }])
        self.assertIssued(order.account_move)

    def test_line_discount_kept(self):
        """The invoice of a discounted sale totals what was paid: the line discount is its own."""
        order = self.sell([(self.product_goods, 2, 10.0)])
        self.assertAlmostEqual(order.amount_total, 22.14)
        self.assertRecordValues(order.account_move, [{'amount_total': 22.14}])
        self.assertRecordValues(order.account_move.invoice_line_ids, [{'l10n_pt_line_discount': 10.0, 'discount': 10.0}])

    def test_signed_payload(self):
        """
        An order paid while its till was offline is signed over the day it was paid, though synced the next day, and
        over the time of the sync in UTC, chained after the documents issued meanwhile.
        """
        offline = self.order_data(date_order='2026-06-14 18:00:00')
        with freeze_time('2026-06-14 20:00:00'):
            online = self.sell().account_move
        self.assertEqual(self.signing.payloads[0]['previous_signature'], '')
        self.signing.reset()
        with freeze_time('2026-06-15 10:30:00'):
            invoice = self.sync(offline).account_move
        self.assertEqual(self.signing.calls['sign_records'], 1)
        self.assertEqual(self.signing.payloads, [{
            'model': 'account.move',
            'id': invoice.id,
            'sorting_key': 2,
            'date': '2026-06-14',
            'system_entry_date': '2026-06-15T10:30:00',
            'name': 'FS 2026/00002',
            'gross_total': '12.30',
            'previous_signature': self.signature_of(online),
        }])
        self.assertEqual(self._previous_signed(invoice), online)
        self.assertSignatureValid(invoice)
        self.assertChainVerified(invoice)
        self.assertQrFields(invoice, {'B': '999999990', 'C': 'PT', 'D': 'FS', 'F': '20260614', 'O': '12.30'})

    # -------------------------------------------------------------------------
    # Receipt
    # -------------------------------------------------------------------------

    def test_receipt_values(self):
        """
        The receipt shows the invoice's designation, number, ATCUD, short signature and QR code, marked when its series
        is for training; an order still open at the till has nothing to print. The cashier, without accounting rights,
        prints the Original; any later print, at the till or in the back office, is a reprint, with its reason logged.
        """
        draft = self.sync(self.order_data(state='draft', payment_ids=[]))
        self.assertFalse(draft.account_move)
        self.assertEqual(self.receipt(draft), {})

        self.series_fs.training_series = True
        order = self.sell()
        invoice = order.account_move
        self.assertEqual(self.receipt(order), {
            'hash_short': invoice.l10n_pt_inalterable_hash_short,
            'atcud': f'{self.series_fs.at_code}-00001',
            'document_identifier': 'FS 2026/00001',
            'reversed_document': False,
            'qr_code_image': f"data:image/svg+xml;base64,{base64.b64encode(invoice._l10n_pt_qr_code_svg().encode()).decode()}",
            'is_reprint': False,
            'document_type': 'Fatura simplificada',
            'training_mode': True,
        })
        self.assertEqual(len(invoice.l10n_pt_inalterable_hash_short), 4)

        self.print_receipt(order)
        self.assertEqual(invoice.l10n_pt_print_version, 'original')
        self.assertTrue(self.receipt(order)['is_reprint'])
        order.with_user(self.cashier).l10n_pt_post_reprint_reason("Papel encravado")
        self.assertIn("Papel encravado", order.message_ids[0].body)
        self.assertIn(order.name, order.message_ids[0].body)
        self.assertIn(REPRINT, self.print_pdf(invoice))

    # -------------------------------------------------------------------------
    # Session
    # -------------------------------------------------------------------------

    def test_loaded_data(self):
        """A PT till loads the final consumer, exemption reasons and mentions, and the certification number."""
        self.assertIn((self.final_consumer.id,), self.config.get_limited_partners_loading())
        self.assertEqual(
            self.config._load_pos_data_read(self.config, self.config)[0]['_l10n_pt_final_consumer_id'],
            self.final_consumer.id,
        )
        self.assertEqual(
            self.session._load_pos_data_read(self.session, self.config)[0]['_l10n_pt_tax_exemption_reasons'],
            L10N_PT_TAX_EXEMPTION_PRINTED_REASONS,
        )
        self.assertIn('l10n_pt_tax_exemption_reason', self.env['account.tax']._load_pos_data_fields(self.config))
        self.assertEqual(
            self.session._load_pos_data_read(self.session, self.config)[0]['_l10n_pt_certification_number'],
            PT_CERTIFICATION_NUMBER,
        )

    def test_session_closing(self):
        """
        Closing the session books the card takings as one payment, without a receipt (RG): the FR and FS handed
        out are their receipt.
        """
        orders = self.sell() + self.sell(partner=self.partner_pt, payments=[(self.card_method, 12.3)])
        signatures = orders.account_move.mapped('inalterable_hash')
        self.session.action_pos_session_closing_control()
        self.assertEqual(self.session.state, 'closed')
        self.assertEqual(orders.account_move.mapped('inalterable_hash'), signatures)
        self.assertChainVerified(orders.account_move)
        self.assertRecordValues(self.env['account.payment'].search([('pos_session_id', '=', self.session.id)]), [{
            'pos_payment_method_id': self.card_method.id,
            'amount': 12.3,
            'partner_id': False,
            'l10n_pt_at_series_id': False,
            'l10n_pt_document_number': False,
        }])
