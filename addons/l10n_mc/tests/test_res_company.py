# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nMcResCompany(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('mc')
    def setUpClass(cls):
        super().setUpClass()
        cls.ChartTemplate = cls.env['account.chart.template'].with_company(cls.company)

    def test_disable_vat(self):
        self.assertEqual(self.company.account_sale_tax_id, self.ChartTemplate.ref('tva_normale'))
        self.assertEqual(self.company.account_purchase_tax_id, self.ChartTemplate.ref('tva_acq_normale'))

        self.company.vat_disabled = True
        no_vat_fp = self.ChartTemplate.ref('fiscal_position_template_no_vat')
        self.assertRecordValues(self.company, [{
            'account_sale_tax_id': self.ChartTemplate.ref('tva_sale_non_assujetti_0_biens').id,
            'account_purchase_tax_id': self.ChartTemplate.ref('tva_purchase_na_normale_biens').id,
        }])
        self.assertTrue(no_vat_fp.active)
        self.assertFalse(self.ChartTemplate.ref('fiscal_position_template_domestic').active)

        self.company.vat_disabled = False
        self.assertRecordValues(self.company, [{
            'account_sale_tax_id': self.ChartTemplate.ref('tva_normale').id,
            'account_purchase_tax_id': self.ChartTemplate.ref('tva_acq_normale').id,
        }])
        self.assertFalse(no_vat_fp.active)
        self.assertTrue(self.ChartTemplate.ref('fiscal_position_template_domestic').active)
