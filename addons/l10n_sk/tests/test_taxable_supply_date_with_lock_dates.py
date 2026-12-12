from odoo import Command
from odoo.tests import freeze_time, tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.account.tests.taxable_supply_date_common import TestTaxableSupplyDateWithLockDatesMixin


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestTaxableSupplyDateWithLockDates(TestTaxableSupplyDateWithLockDatesMixin, AccountTestInvoicingCommon):
    other_currency_code = 'USD'
    accounting_date_from_taxable_supply_date = False

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sk')
    def setUpClass(cls):
        super().setUpClass()

    @freeze_time('2026-06-03')
    def test_currency_rate_from_invoice_date(self):
        """ The currency rate is taken at the invoice date, not at the taxable supply date. """
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'invoice_date': '2026-06-03',
            'taxable_supply_date': '2026-06-02',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({'quantity': 1, 'price_unit': 60, 'tax_ids': []})],
            'currency_id': self.other_currency.id,
        })
        self.assertEqual(invoice.invoice_currency_rate, 2.0)
