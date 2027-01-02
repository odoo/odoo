# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPa(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('pa')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['default_journal_sale'].l10n_latam_use_documents = True

    def test_numbering_per_document_type(self):
        first_invoice = self._create_invoice(l10n_latam_document_number='00000042', post=True)
        eight_digit_invoice = self._create_invoice(name='FE 00000050', post=True)
        refund = self._create_invoice(move_type='out_refund', post=True)
        second_invoice = self._create_invoice(post=True)
        third_invoice = self._create_invoice(post=True)
        self.assertEqual(
            [first_invoice.name, eight_digit_invoice.name, second_invoice.name, third_invoice.name, refund.name],
            ['FE 0000000042', 'FE 00000050', 'FE 0000000051', 'FE 0000000052', 'NCG 0000000001'],
        )
        for number in ('12345678901', '12A'):
            with self.subTest(number=number), self.assertRaisesRegex(UserError, "at most 10 digits"):
                self.env.ref('l10n_pa.document_type_01')._format_document_number(number)

    def test_vat_is_cedula(self):
        partner = self.env['res.partner'].create({'name': 'Ana Pérez', 'country_id': self.env.ref('base.pa').id})
        for vat, expected in (
            ('8-100-678', True),
            ('13-1-2', True),
            ('8AV-1001-96', True),
            ('PE-15-200', True),
            ('E-8-157481', True),
            ('N-19-1234', True),
            ('3-NT-3-33', False),
            ('14-100-678', False),
            ('155986022-2-2019', False),
            (False, False),
        ):
            with self.subTest(vat=vat):
                partner.vat = vat
                self.assertEqual(partner.l10n_pa_vat_is_cedula, expected)
        partner.write({'vat': '8-100-678', 'country_id': self.env.ref('base.us').id})
        self.assertFalse(partner.l10n_pa_vat_is_cedula)

    def test_withholdings_on_payment(self):
        """ITBMS and ISR withholdings don't reduce the invoice, they are applied when paying it."""
        ChartTemplate = self.env['account.chart.template']
        for document_number, (move_type, taxes, expected_total, withholding_account, expected_withheld) in enumerate((
            # large buyer withholding half of the ITBMS, and the ISR on remittances abroad
            ('in_invoice', ('itbms_7_purchase', 'itbms_7_withhold_purchase'), 107.0, '2_1_03_03', 3.5),
            ('in_invoice', ('itbms_10_purchase', 'itbms_10_withhold_purchase'), 110.0, '2_1_03_03', 5.0),
            ('in_invoice', ('itbms_15_purchase', 'itbms_15_withhold_purchase'), 115.0, '2_1_03_03', 7.5),
            ('in_invoice', ('isr_withhold_remesas_purchase',), 100.0, '2_1_03_04', 12.5),
            # customer (withholding agent, card issuer, the State) withholding our ITBMS
            ('out_invoice', ('itbms_7_sale', 'itbms_7_withhold_sale'), 107.0, '1_1_05_03', 3.5),
            ('out_invoice', ('itbms_7_sale', 'itbms_7_withhold_full_sale'), 107.0, '1_1_05_03', 7.0),
        ), start=1):
            with self.subTest(taxes=taxes):
                invoice = self._create_invoice(
                    move_type=move_type,
                    l10n_latam_document_number=str(document_number) if move_type == 'in_invoice' else None,
                    invoice_line_ids=[self._prepare_invoice_line(price_unit=100.0, tax_ids=[ChartTemplate.ref(tax).id for tax in taxes])],
                    post=True,
                )
                self.assertAlmostEqual(invoice.amount_total, expected_total)

                payment_register = self.env['account.payment.register'] \
                    .with_context(active_model='account.move', active_ids=invoice.ids) \
                    .create({})
                self.assertRecordValues(payment_register.withholding_line_ids, [{'amount': expected_withheld}])
                self.assertAlmostEqual(payment_register.withholding_net_amount, expected_total - expected_withheld)

                payment = payment_register._create_payments()
                withholding_line = payment.move_id.line_ids.filtered(lambda line: line.account_id == ChartTemplate.ref(withholding_account))
                # a liability to the DGI when we withhold, a credit against our ITBMS when we are withheld
                self.assertAlmostEqual(withholding_line.balance, -expected_withheld if move_type == 'in_invoice' else expected_withheld)
                self.assertEqual(invoice.payment_state, invoice._get_invoice_in_payment_state())

    def test_services_from_abroad(self):
        """The recipient of a service from abroad withholds and pays its whole ITBMS, and credits it."""
        ChartTemplate = self.env['account.chart.template']
        tax = ChartTemplate.ref('fp_foreign_services').map_tax(ChartTemplate.ref('itbms_7_purchase'))
        self.assertEqual(tax, ChartTemplate.ref('itbms_7_purchase_foreign_services'))

        bill = self._create_invoice(
            move_type='in_invoice',
            l10n_latam_document_number='1',
            invoice_line_ids=[self._prepare_invoice_line(price_unit=1000.0, tax_ids=tax.ids)],
            post=True,
        )
        self.assertAlmostEqual(bill.amount_total, 1000.0)
        self.assertRecordValues(
            bill.line_ids.filtered('tax_line_id').sorted('balance'),
            [
                {'account_id': ChartTemplate.ref('2_1_03_03').id, 'balance': -70.0},
                {'account_id': ChartTemplate.ref('1_1_05_02').id, 'balance': 70.0},
            ],
        )
