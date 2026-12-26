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

    def _ref(self, xmlid):
        return self.env['account.chart.template'].with_company(self.company).ref(xmlid)

    def _tax(self, *names):
        return self.env['account.tax'].union([self._ref(f'account_tax_template_{name}') for name in names])

    def _map(self, position, name):
        return self._ref(position).map_tax(self._tax(name))

    def _create_move(self, tax, move_type='in_invoice', price=1000.0, partner=None):
        return self.env['account.move'].create({
            'move_type': move_type,
            'partner_id': (partner or self.partner_canary).id,
            'invoice_date': '2026-12-01',
            'invoice_line_ids': [Command.create({
                'name': 'line',
                'price_unit': price,
                'tax_ids': [Command.set(tax.ids)],
            })],
        })

    def test_domestic_position_keeps_the_tax(self):
        """Goods, services and investment goods bought in the islands keep their own tax, and only that one."""
        for rate in ('0', '3', '5', '7', '9_5', '15', '20'):
            for suffix in ('', '_s', '_inv'):
                name = f'igic_sop_{rate}{suffix}'
                with self.subTest(tax=name):
                    self.assertEqual(self._map('fp_canary_1', name), self._tax(name))

    def test_bill_of_goods(self):
        product = self.env['product.product'].create({
            'name': 'Goods',
            'standard_price': 1000.0,
            'supplier_taxes_id': [Command.set(self._tax('igic_sop_7').ids)],
        })
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.partner_canary.id,
            'invoice_date': '2026-12-01',
            'invoice_line_ids': [Command.create({'product_id': product.id})],
        })
        self.assertEqual(bill.fiscal_position_id, self._ref('fp_canary_1'))
        self.assertRecordValues(bill, [{'amount_untaxed': 1000.0, 'amount_tax': 70.0, 'amount_total': 1070.0}])

    def test_withholding_positions(self):
        for position, withholding in (
            ('fp_irpf9_canary', 'irpf9'), ('fp_irpf15_canary', 'irpf15'), ('fp_irpf19a_canary', 'irpf19a'),
        ):
            self._tax(f's_{withholding}', f'p_{withholding}').active = True
            with self.subTest(position=position):
                self.assertEqual(self._map(position, 'igic_r_7'), self._tax('igic_r_7', f's_{withholding}'))
                self.assertEqual(self._map(position, 'igic_sop_7_s'), self._tax('igic_sop_7_s', f'p_{withholding}'))
                self.assertEqual(self._map(position, 'igic_re_ex'), self._tax('igic_re_ex', f's_{withholding}'))
                self.assertEqual(self._map(position, 'igic_p_ex'), self._tax('igic_p_ex', f'p_{withholding}'))

    def test_outside_the_islands(self):
        for rate in ('0', '3', '5', '7', '9_5', '15', '20'):
            with self.subTest(rate=rate):
                self.assertEqual(self._map('fp_extra_canary', f'igic_r_{rate}'), self._tax('igic_ex_0'))
                self.assertEqual(self._map('fp_extra_canary', f'igic_sop_{rate}'), self._tax('p_dua_exempt'))

    def test_domestic_reverse_charge_on_goods(self):
        for rate in ('3', '5', '7', '9_5', '15', '20'):
            code = rate.replace('_', '')
            # There are no investment goods at 5% (soft drinks) or 20% (tobacco)
            investment = 'b' if rate in ('5', '20') else 'inv'
            self.assertEqual(self._map('fp_ispn_canary', f'igic_sop_{rate}'), self._tax(f'igic_ISP{code}_b'))
            self.assertEqual(self._map('fp_ispn_canary', f'igic_sop_{rate}_inv'), self._tax(f'igic_ISP{code}_{investment}'))
        self.assertEqual(self._map('fp_ispn_canary', 'igic_sop_7_s'), self._tax('igic_ISP7'))
        self.assertEqual(self._map('fp_ispn_canary', 'igic_r_5'), self._tax('igic_s_ISP0'))

    def test_purchase_from_retailer(self):
        """The burden included in the price is 70% of the rate, applied to the price paid."""
        tax = self._map('fp_retailer_canary', 'igic_sop_7')
        self.assertEqual(tax, self._tax('igic_sop_7_cmino'))
        for move_type in ('in_invoice', 'in_refund'):
            with self.subTest(move_type=move_type):
                self.assertRecordValues(self._create_move(tax, move_type), [{
                    'amount_untaxed': 951.0, 'amount_tax': 49.0, 'amount_total': 1000.0,
                }])

    def test_investment_goods_from_retailer(self):
        """The burden is deducted in the boxes of the investment goods."""
        for rate in ('0', '3', '5', '7', '9_5', '15', '20'):
            with self.subTest(rate=rate):
                self.assertEqual(len(self._map('fp_retailer_canary', f'igic_sop_{rate}_inv')), 1)
        tax = self._map('fp_retailer_canary', 'igic_sop_7_inv')
        self.assertEqual(tax, self._tax('igic_sop_7_inv_cmino'))
        self.assertTrue(tax.l10n_es_bien_inversion)
        bill = self._create_move(tax)
        self.assertRecordValues(bill, [{'amount_untaxed': 951.0, 'amount_tax': 49.0, 'amount_total': 1000.0}])
        self.assertEqual(bill.invoice_line_ids.tax_tag_ids.mapped('name'), ['mod420[28]'])
        self.assertEqual(bill.line_ids.filtered('tax_line_id').tax_tag_ids.mapped('name'), ['mod420[29]'])

    def test_import_surcharge(self):
        """Only goods for resale pay the surcharge, which is not deductible."""
        taxes = self._map('fp_recargo_canary', 'igic_sop_7')
        self.assertEqual(taxes, self._tax('igic_sop_i_7', 'igic_p_re07'))
        self.assertEqual(self._map('fp_recargo_canary', 'igic_sop_5_inv'), self._tax('igic_sop_i_5_inv'))
        bill = self._create_move(taxes)
        surcharge_line = bill.line_ids.filtered(lambda line: line.tax_line_id == self._tax('igic_p_re07'))
        self.assertRecordValues(surcharge_line, [{'balance': 7.0, 'account_id': bill.invoice_line_ids.account_id.id}])
        self.assertFalse(surcharge_line.tax_tag_ids)

    def test_customs_document(self):
        """The base of the customs document is reported but not paid to the customs agent."""
        tax = self._map('fp_dua', 'igic_sop_7')
        self.assertEqual(tax, self._tax('igic_sop_i_7_group'))
        bill = self._create_move(tax)
        self.assertRecordValues(bill, [{'amount_total': 70.0, 'l10n_es_invoice_type': 'F5'}])

    def test_electronic_invoicing_data(self):
        for name, values in {
            'igic_r_7': {'l10n_es_type': 'sujeto', 'l10n_es_exempt_reason': False, 'l10n_es_regime_code': False},
            'igic_ex_0': {'l10n_es_type': 'exento', 'l10n_es_exempt_reason': 'E2', 'l10n_es_regime_code': '02_sale'},
            'igic_re_ex': {'l10n_es_type': 'exento', 'l10n_es_exempt_reason': 'E1', 'l10n_es_regime_code': False},
            'igic_cmino': {'l10n_es_type': 'exento', 'l10n_es_exempt_reason': 'E1', 'l10n_es_regime_code': '17_igic_sale'},
            's_igic_ns': {'l10n_es_type': 'no_sujeto_loc', 'l10n_es_exempt_reason': False, 'l10n_es_regime_code': False},
            'igic_s_ISP0': {'l10n_es_type': 'sujeto_isp', 'l10n_es_exempt_reason': False, 'l10n_es_regime_code': False},
        }.items():
            with self.subTest(tax=name):
                self.assertRecordValues(self._tax(name), [values])
        invoice = self._create_move(self._tax('igic_cmino'), 'out_invoice')
        self.assertEqual(invoice.l10n_es_regime_code, '17_igic_sale')
        self.assertIn('Comerciante minorista', str(invoice.taxes_legal_notes))

    def test_special_regime_codes(self):
        """The codes of the VAT special regimes mean something else in the IGIC."""
        self.company.l10n_es_special_vat_regime = 'equivalence_surcharge'
        self.assertEqual(self._create_move(self._tax('igic_r_7'), 'out_invoice').l10n_es_regime_code, '01')
        self.company.l10n_es_special_vat_regime = 'cash_basis'
        self.assertEqual(self._create_move(self._tax('igic_r_7'), 'out_invoice').l10n_es_regime_code, '07')

    def test_mod420_information_boxes(self):
        for name, box in (('igic_ex_0', '46'), ('s_igic_ns', '47'), ('igic_s_ISP0', '47')):
            with self.subTest(tax=name):
                invoice = self._create_move(self._tax(name), 'out_invoice')
                self.assertEqual(invoice.invoice_line_ids.tax_tag_ids.mapped('name'), [f'mod420[{box}]'])
