# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged
from odoo import fields, Command
from freezegun import freeze_time


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestAccountMoveDE(AccountTestInvoicingCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    @AccountTestInvoicingCommon.setup_chart_template('de_skr03')
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Helmut',
            'country_id': cls.env.ref('base.de').id,
        })

    @freeze_time('2025-01-01')
    def test_missing_invoice_delivery_date(self):
        ''' Test that confirming an Account Move sets a value for delivery_date if none present
        '''
        move = self.env['account.move'].with_context(company_id=self.company_data['company'].id).create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_line_ids': [Command.create({
                'quantity': 1.0,
                'price_unit': 1000.0,
            })],
        })
        move.action_post()
        self.assertEqual(fields.Date.from_string('2025-01-01'), move.invoice_date)
        self.assertEqual(fields.Date.from_string('2025-01-01'), move.delivery_date)

    def test_out_invoice_custom_currency_rate_with_missing_delivery_date(self):

        if not self.env['ir.module.module'].search([('name', '=', 'l10n_hu_edi'), ('state', '=', 'installed')]):
            self.skipTest("This test requires the installation of the l10n_hu_edi module.")

        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'currency_id': self.env['res.currency'].create({'name': "XYZ", 'symbol': 'X'}).id,
            'invoice_currency_rate': 5,
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
        })
        expected_lines_vals = [
            {'balance': -200.0, 'amount_currency': -1000.0},
            {'balance': -38.0, 'amount_currency': -190.0},
            {'balance': 238.0, 'amount_currency': 1190.0},
        ]
        self.assertRecordValues(move.line_ids, expected_lines_vals)
        move.action_post()
        self.assertRecordValues(move.line_ids, expected_lines_vals)

    def test_fiscal_positions_goods_and_services(self):
        """ One fiscal position maps goods and services to their own taxes and accounts. """
        chart = self.env['account.chart.template'].with_company(self.company_data['company'])
        for fiscal_position, tax, expected_tax, account, expected_account in (
            ('eu_vat_id_partner', 'tax_ust_19', 'tax_eu_sale', '8400', '8125'),
            ('eu_vat_id_partner', 'tax_ust_19_service', 'tax_free_eu', '8410', '8336'),
            ('eu_vat_id_partner', 'tax_vst_19', 'tax_eu_19_purchase', '3400', '3425'),
            ('eu_vat_id_partner', 'tax_vst_19_service', 'tax_eu_19_purchase_goods', '3106', '3123'),
            ('eu_no_id_partner', 'tax_ust_19_service', 'tax_ust_19_service', '8410', '8410'),
            ('non_eu_partner', 'tax_ust_19', 'tax_export', '8400', '8120'),
            ('non_eu_partner', 'tax_ust_19_service', 'tax_free_third_country', '8410', '8338'),
            ('non_eu_partner', 'tax_vst_19_service', 'tax_vst_ust_19_purchase_13b_werk_ausland', '3106', '3125'),
        ):
            with self.subTest(fiscal_position=fiscal_position, tax=tax):
                position = chart.ref(f'fiscal_position_{fiscal_position}_skr03')
                self.assertEqual(position.map_tax(chart.ref(f'{tax}_skr03')), chart.ref(f'{expected_tax}_skr03'))
                self.assertEqual(position.map_account(chart.ref(f'account_{account}')), chart.ref(f'account_{expected_account}'))
