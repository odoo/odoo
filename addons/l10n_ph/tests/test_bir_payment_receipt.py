from odoo.tests import tagged

from odoo.addons.l10n_ph.tests.common import TestPhCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestBirPaymentReceipt(TestPhCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.invoice = cls._create_invoice(
            partner_id=cls.partner_a,
            post=True,
            invoice_line_ids=[cls._prepare_invoice_line(product_id=cls.product_a)],
        )
        cls.payment = cls._register_payment(cls.invoice, payment_date='2026-11-23')
        bill = cls._create_invoice(
            move_type='in_invoice',
            partner_id=cls.partner_a,
            post=True,
            invoice_line_ids=[cls._prepare_invoice_line(product_id=cls.product_a)],
        )
        cls.vendor_payment = cls._register_payment(bill)

    def test_bir_receipt_content(self):
        """ The standard receipt is the BIR one for customer payments of PH companies, unchanged for other payments. """
        html = self._render(self.payment, report='account.report_payment_receipt')
        self.assertIn('Received From:', html)
        self.assertIn('NOT VALID FOR CLAIM', html)
        self.assertIn('Total Paid Amount', html)
        expected_total_paid_amount = self.env['ir.qweb.field.monetary'].value_to_html(
            self.payment.amount, {'display_currency': self.payment.currency_id},
        )
        self.assertIn(expected_total_paid_amount, html)

        html = self._render(self.vendor_payment, report='account.report_payment_receipt')
        self.assertNotIn('Received From:', html)
