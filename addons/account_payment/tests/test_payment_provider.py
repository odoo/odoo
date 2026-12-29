# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.account_payment.tests.common import AccountPaymentCommon


@tagged('-at_install', 'post_install')
class TestPaymentProvider(AccountPaymentCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_duplicate_provider_child_company_no_journal_id(self):
        """
        When you duplicate a payment provider from a parent company and set it to a child company,
        if you don't set the journal (only possible if the provider is disabled), it should not raise an error when trying to reopen it.
        We want the journal to be set only if the company has a Bank journal defined in it.
        """
        child_company = self.env['res.company'].create({
            'name': 'Child Company',
            'parent_id': self.env.company.id,
        })
        with self.mocked_get_payment_method_information():
            provider_duplicated = self.dummy_provider.copy(default={
                'name': 'Duplicated Provider',
                'company_id': child_company.id,
            })
            self.assertFalse(provider_duplicated.journal_id)

            bank_journal = self.env['account.journal'].create({
                'name': 'Bank Journal',
                'type': 'bank',
                'company_id': child_company.id,
            })
            provider_duplicated.invalidate_recordset(fnames=['journal_id'])
            self.assertEqual(provider_duplicated.journal_id, bank_journal)

    def test_provider_not_available_for_unavailable_pricelists(self):
        """Test that the provider is not compatible with a pricelist that is not available."""
        pricelist_10 = self.env['product.pricelist'].create({
            'name': 'EUR 10',
            'currency_id': self.currency_euro.id,
        })
        pricelist_20 = self.env['product.pricelist'].create({
            'name': 'EUR 20',
            'currency_id': self.currency_euro.id,
        })
        self.partner.property_product_pricelist = pricelist_10
        self.provider.available_pricelist_ids = pricelist_20

        available_providers = self.env['payment.provider']._find_available_providers(
            self.company.id, self.partner.id, self.amount,
        )
        self.assertNotIn(self.provider, available_providers)

    def test_no_payment_method_line_for_provider_without_journal(self):
        """A provider of a company without bank journal must not get a payment method line."""
        company = self.env['res.company'].create({'name': 'Company Without Bank'})
        with self.mocked_get_payment_method_information():
            provider = self.dummy_provider.copy({'company_id': company.id})
            self.assertFalse(provider.journal_id)
            self.assertFalse(self.env['account.payment.method.line'].search([
                ('payment_provider_id', '=', provider.id),
            ]))

    def test_payment_method_line_ignores_lines_without_outstanding_account(self):
        """A new payment method line must not copy an empty outstanding account from another line."""
        with self.mocked_get_payment_method_information():
            self.env['account.payment.method.line'].create({
                'payment_method_id': self.dummy_provider_method.id,
                'sequence': 1,
            })
            provider = self.dummy_provider.copy()
            self.assertTrue(provider.journal_id)
            self.assertTrue(self.env['account.payment.method.line'].search([
                ('payment_provider_id', '=', provider.id),
            ]).payment_account_id)
