from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestIgicTaxes(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('es')
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data['company']
        cls.company.write({
            'country_id': cls.env.ref('base.es').id,
            'state_id': cls.env.ref('base.state_es_gc').id,
        })
        cls.partner_canary = cls.env['res.partner'].create({
            'name': 'Canary partner',
            'country_id': cls.env.ref('base.es').id,
            'state_id': cls.env.ref('base.state_es_tf').id,
            'vat': 'ESF35999705',
        })
        cls.ChartTemplate = cls.env['account.chart.template'].with_company(cls.company)

    def test_bills(self):
        """Bill of 1,000.00 at 7% with every fiscal position of the purchases."""
        self.ChartTemplate.ref('account_tax_template_p_irpf15').active = True
        product = self.env['product.product'].create({'name': 'Product', 'standard_price': 1000.0})
        for position, tax, untaxed, total in (
            ('fp_canary_1', 'igic_sop_7', 1000.0, 1070.0),
            ('fp_irpf15_canary', 'igic_sop_7_s', 1000.0, 920.0),
            # The burden included in the price is 70% of the rate, applied to the price paid
            ('fp_retailer_canary', 'igic_sop_7', 951.0, 1000.0),
            ('fp_retailer_canary', 'igic_sop_7_inv', 951.0, 1000.0),
            # Only the goods for resale pay the surcharge
            ('fp_recargo_canary', 'igic_sop_7_inv', 1000.0, 1070.0),
            # The base is reported, but not paid to the customs agent
            ('fp_dua', 'igic_sop_7', 1000.0, 70.0),
        ):
            with self.subTest(position=position, tax=tax):
                product.supplier_taxes_id = self.ChartTemplate.ref(f'account_tax_template_{tax}')
                bill = self.env['account.move'].create({
                    'move_type': 'in_invoice',
                    'partner_id': self.partner_canary.id,
                    'fiscal_position_id': self.ChartTemplate.ref(position).id,
                    'invoice_line_ids': [Command.create({'product_id': product.id})],
                })
                self.assertRecordValues(bill, [{'amount_untaxed': untaxed, 'amount_total': total}])

    def test_special_regime_code(self):
        """The code of the VAT equivalence surcharge means something else in the IGIC."""
        self.company.l10n_es_special_vat_regime = 'equivalence_surcharge'
        invoice = self._create_invoice_one_line(
            partner_id=self.partner_canary,
            price_unit=1000.0,
            tax_ids=self.ChartTemplate.ref('account_tax_template_igic_r_7'),
        )
        self.assertEqual(invoice.l10n_es_regime_code, '01')
