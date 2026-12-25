from odoo.tests import Form, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nSkTaxableSupplyDate(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('sk')
    def setUpClass(cls):
        super().setUpClass()

    def test_taxable_supply_date(self):
        bill = self.env['account.move'].create({'move_type': 'in_invoice'})
        bill.write({'invoice_date': '2026-12-05', 'delivery_date': '2026-12-01'})
        self.assertEqual(str(bill.taxable_supply_date), '2026-12-01')

        bill = self.env['account.move'].create({'move_type': 'in_invoice', 'invoice_date': '2026-12-05'})
        self.assertEqual(str(bill.taxable_supply_date), '2026-12-05')

        # A date set by hand is kept
        with Form(self.env['account.move'].with_context(default_move_type='in_invoice')) as bill_form:
            bill_form.taxable_supply_date = '2026-11-30'
            bill_form.invoice_date = '2026-12-05'
        self.assertEqual(str(bill_form.record.taxable_supply_date), '2026-11-30')
