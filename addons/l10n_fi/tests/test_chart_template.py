# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestFiChartTemplate(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('fi')
    def setUpClass(cls):
        super().setUpClass()

    def test_company_default_accounts(self):
        company = self.env.company
        # A discount granted to a customer reduces sales; one received from a vendor reduces purchases.
        self.assertEqual(company.account_journal_early_pay_discount_loss_account_id.code, '3500')
        self.assertEqual(company.account_journal_early_pay_discount_gain_account_id.code, '4230')
        self.assertEqual(company.income_currency_exchange_account_id.code, '9260')
        self.assertEqual(company.expense_currency_exchange_account_id.code, '9620')
