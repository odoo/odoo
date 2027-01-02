# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestAccountMoveSK(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sk')
    def setUpClass(cls):
        super().setUpClass()
        cls.other_currency = cls.setup_other_currency('USD', rates=[
            ('2026-05-29', 1.5),  # Friday
            ('2026-06-01', 2.0),  # Monday
            ('2026-06-02', 4.0),  # Tuesday
        ])

    def _create_invoice(self, move_type='out_invoice', **kwargs):
        return self.env['account.move'].create({
            'move_type': move_type,
            'partner_id': self.partner_a.id,
            'currency_id': self.other_currency.id,
            'invoice_line_ids': [Command.create({'quantity': 1, 'price_unit': 100, 'tax_ids': []})],
            **kwargs,
        })

    def test_currency_rate_day_before_taxable_supply_date(self):
        invoice = self._create_invoice(invoice_date='2026-06-10', taxable_supply_date='2026-06-02')
        self.assertEqual(invoice.invoice_currency_rate, 2.0)
        self.assertEqual(invoice.invoice_line_ids.balance, -50.0)

    def test_currency_rate_last_announced_before_taxable_supply_date(self):
        invoice = self._create_invoice(invoice_date='2026-06-10', taxable_supply_date='2026-06-01')
        self.assertEqual(invoice.invoice_currency_rate, 1.5)

    def test_currency_rate_day_before_invoice_date_without_taxable_supply_date(self):
        invoice = self._create_invoice(invoice_date='2026-06-02')
        self.assertEqual(invoice.invoice_currency_rate, 2.0)

    def test_currency_rate_vendor_bill(self):
        bill = self._create_invoice(move_type='in_invoice', invoice_date='2026-06-10', taxable_supply_date='2026-06-02')
        self.assertEqual(bill.invoice_currency_rate, 2.0)
        self.assertEqual(bill.invoice_line_ids.balance, 50.0)

    def test_currency_rate_follows_taxable_supply_date(self):
        invoice = self._create_invoice(invoice_date='2026-06-10', taxable_supply_date='2026-06-02')
        invoice.taxable_supply_date = '2026-06-01'
        self.assertEqual(invoice.invoice_currency_rate, 1.5)
        self.assertEqual(invoice.invoice_line_ids.balance, -66.67)
