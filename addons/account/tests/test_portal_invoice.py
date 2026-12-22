from odoo import fields
from odoo.fields import Command
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon


@tagged('post_install', '-at_install')
class TestPortalInvoice(AccountTestInvoicingHttpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls._create_new_portal_user()
        cls.portal_partner = cls.user_portal.partner_id
        cls.early_payment_term = cls.env['account.payment.term'].create({
            'name': '2% 10 Net 30',
            'early_discount': True,
            'discount_days': 10,
            'discount_percentage': 2,
            'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 30})],
        })

    def test_portal_my_invoice_detail_not_his_invoice(self):
        not_his_invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({'price_unit': 100})]
        })
        not_his_invoice.action_post()
        url = f'/my/invoices/{not_his_invoice.id}?report_type=pdf&download=True'
        self.authenticate(self.user_portal.login, self.user_portal.login)
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200)

    def test_portal_my_invoice_detail_download_pdf(self):
        invoice_with_pdf = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.portal_partner.id,
            'invoice_line_ids': [Command.create({'price_unit': 100})]
        })
        invoice_with_pdf.action_post()
        invoice_with_pdf._generate_and_send()
        self.assertTrue(invoice_with_pdf.invoice_pdf_report_id)

        url = f'/my/invoices/{invoice_with_pdf.id}?report_type=pdf&download=True'
        self.authenticate(self.user_portal.login, self.user_portal.login)
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.content, invoice_with_pdf.invoice_pdf_report_id.raw)

    def test_portal_my_invoices_with_matched_payment(self):
        """Portal users must be able to list their invoices even when a payment
        is linked via matched_payment_ids. Reading reconciled_payment_ids (which
        internally reads matched_payment_ids -> account.payment) was done without
        sudo, causing a 403 for portal users who have no read access on account.payment."""
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.portal_partner.id,
            'invoice_line_ids': [Command.create({'price_unit': 100})],
        })
        invoice.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({})._create_payments()
        self.authenticate(self.user_portal.login, self.user_portal.login)
        res = self.url_open('/my/invoices')
        self.assertEqual(res.status_code, 200)

    def test_portal_my_invoice_detail_download_proforma(self):
        invoice_no_pdf = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.portal_partner.id,
            'invoice_line_ids': [Command.create({'price_unit': 100})]
        })
        invoice_no_pdf.action_post()
        self.assertFalse(invoice_no_pdf.invoice_pdf_report_id)

        url = f'/my/invoices/{invoice_no_pdf.id}?report_type=pdf&download=True'
        self.authenticate(self.user_portal.login, self.user_portal.login)
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Proforma", res.content.decode('utf-8'))

    def _register_unreconciled_payment(self, invoice, **values):
        """ Register a payment for the invoice without reconciling it (no outstanding account). """
        self.inbound_payment_method_line.payment_account_id = False
        self.env['account.payment.register'] \
            .with_context(active_model='account.move', active_ids=invoice.ids) \
            .create({'payment_method_line_id': self.inbound_payment_method_line.id, **values}) \
            ._create_payments()

    def test_portal_pay_with_installments_unreconciled_payment(self):
        term_0_5_10_days = self.env['account.payment.term'].create({
            'name': 'term_0_5_10_days',
            'line_ids': [
                Command.create({'value': 'percent', 'value_amount': 10.0, 'nb_days': 0}),
                Command.create({'value': 'percent', 'value_amount': 30.0, 'nb_days': 5}),
                Command.create({'value': 'percent', 'value_amount': 60.0, 'nb_days': 10}),
            ],
        })
        invoice = self._create_invoice_one_line(
            product_id=self.product_a,  # Price = 1150
            invoice_date=fields.Date.today(),
            partner_id=self.partner_a,
            invoice_payment_term_id=term_0_5_10_days.id,
            post=True,
        )

        # Pay the first installment (115) without reconciling it.
        self._register_unreconciled_payment(invoice)

        # The first installment is already paid: nothing remains to pay for it,
        # but the remaining full amount must still be proposed.
        values = invoice._get_invoice_next_payment_values()
        self.assertEqual(values['installment_state'], 'next')
        self.assertEqual(values['unreconciled_paid_amount'], 115.0)
        self.assertEqual(values['next_amount_to_pay'], 0.0)
        self.assertEqual(values['amount_due'], 1035.0)

        # Reconcile the payment with the first installment (e.g. once the bank statement is received).
        receivable_account = self.company_data['default_account_receivable']
        counterpart = self.env['account.move'].create({
            'line_ids': [
                Command.create({'account_id': receivable_account.id, 'partner_id': self.partner_a.id, 'balance': -115.0}),
                Command.create({'account_id': self.company_data['default_account_revenue'].id, 'balance': 115.0}),
            ],
        })
        counterpart.action_post()
        (invoice + counterpart).line_ids.filtered(lambda line: line.account_id == receivable_account).reconcile()

        # The payment is now reconciled: the next installment (30% of 1150) must be proposed.
        values = invoice._get_invoice_next_payment_values()
        self.assertEqual(values['installment_state'], 'next')
        self.assertEqual(values['unreconciled_paid_amount'], 0.0)
        self.assertEqual(values['next_amount_to_pay'], 345.0)
        self.assertEqual(values['amount_due'], 1035.0)

    def test_portal_pay_epd_unreconciled_partial_payment(self):
        invoice = self._create_invoice_one_line(
            price_unit=100,
            invoice_date=fields.Date.today(),
            partner_id=self.partner_a,
            invoice_payment_term_id=self.early_payment_term.id,
            post=True,
        )
        values = invoice._get_invoice_next_payment_values()
        self.assertEqual(values['installment_state'], 'epd')
        self.assertEqual(values['amount_due'], 98.0)

        # A payment in several parts loses the discount.
        self._register_unreconciled_payment(invoice, amount=50.0)

        values = invoice._get_invoice_next_payment_values()
        self.assertFalse(values['installment_state'])
        self.assertNotIn('epd_discount_amount_currency', values)
        self.assertEqual(values['unreconciled_paid_amount'], 50.0)
        self.assertEqual(values['next_amount_to_pay'], 50.0)
        self.assertEqual(values['amount_due'], 50.0)

    def test_portal_pay_epd_unreconciled_full_payment(self):
        invoice = self._create_invoice_one_line(
            price_unit=100,
            invoice_date=fields.Date.today(),
            partner_id=self.partner_a,
            invoice_payment_term_id=self.early_payment_term.id,
            post=True,
        )

        # A single payment of the discounted amount keeps the discount.
        self._register_unreconciled_payment(invoice)

        values = invoice._get_invoice_next_payment_values()
        self.assertFalse(values['installment_state'])
        self.assertEqual(values['unreconciled_paid_amount'], 100.0)
        self.assertEqual(values['amount_due'], 0.0)
