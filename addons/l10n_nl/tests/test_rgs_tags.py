from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', 'post_install_l10n', '-at_install')
class TestRgsTags(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('nl')
    def setUpClass(cls):
        super().setUpClass()

    def _rgs_tag(self, code):
        return self.env.ref(f'l10n_nl.l10n_nl_account_tag_rgs_{code}')

    def test_new_bank_and_cash_journal_accounts(self):
        for journal_type, code in (('bank', 'BLimBanRba'), ('cash', 'BLimKasKas')):
            journal = self.env['account.journal'].create({
                'name': f'New {journal_type}',
                'type': journal_type,
                'code': 'NEWB' if journal_type == 'bank' else 'NEWC',
            })
            self.assertIn(self._rgs_tag(code), journal.default_account_id.tag_ids)

    def test_rgs_tags_not_loaded_yet(self):
        """Without the RGS tags (the NL chart template isn't loaded), bank and cash accounts are created without them"""
        self.env['ir.model.data'].search([
            ('module', '=', 'l10n_nl'),
            ('name', 'in', ('l10n_nl_account_tag_rgs_BLimBanRba', 'l10n_nl_account_tag_rgs_BLimKasKas', 'l10n_nl_account_tag_rgs_BLimKruSto')),
        ]).unlink()
        self.env.registry.clear_cache()

        journal = self.env['account.journal'].create({'name': 'New bank', 'type': 'bank', 'code': 'NEWB'})
        self.assertTrue(journal.default_account_id)
        self.env['account.account']._l10n_nl_apply_default_rgs_tags(self.env.company)

    def test_transfer_account(self):
        self.assertIn(self._rgs_tag('BLimKruSto'), self.env.company.transfer_account_id.tag_ids)

    def test_utility_accounts(self):
        """The accounts created in code when loading the chart get their own RGS tag, not the inherited one"""
        company = self.env.company
        ChartTemplate = self.env['account.chart.template']
        expected_codes = {
            company.account_journal_suspense_account_id: 'BVorTusTov',
            ChartTemplate.ref('account_journal_payment_debit_account_id'): 'BVorDebTus',
            ChartTemplate.ref('account_journal_payment_credit_account_id'): 'BSchCreTus',
            company.default_cash_difference_income_account_id: 'WBedAdlKav',
            company.default_cash_difference_expense_account_id: 'WBedAdlKav',
            company.transfer_account_id: 'BLimKruSto',
        }
        rgs_tags = self.env['account.account.tag'].browse(
            self.env['ir.model.data'].search([
                ('module', '=', 'l10n_nl'),
                ('model', '=', 'account.account.tag'),
                ('name', '=like', 'l10n_nl_account_tag_rgs_%'),
            ]).mapped('res_id')
        )
        for account, code in expected_codes.items():
            with self.subTest(account=account.name):
                self.assertEqual(account.tag_ids & rgs_tags, self._rgs_tag(code))

    def test_apply_default_rgs_tags_keeps_user_choice(self):
        bank_account = self.company_data['default_journal_bank'].default_account_id
        cash_account = self.company_data['default_journal_cash'].default_account_id
        user_tag = self._rgs_tag('BLimKruSto')
        bank_account.tag_ids = user_tag
        cash_account.tag_ids -= self._rgs_tag('BLimKasKas')
        transfer_account = self.env.company.transfer_account_id
        transfer_account.tag_ids -= self._rgs_tag('BLimKruSto')

        self.env['account.account']._l10n_nl_apply_default_rgs_tags(self.env.company)

        self.assertEqual(bank_account.tag_ids & user_tag, user_tag)
        self.assertNotIn(self._rgs_tag('BLimBanRba'), bank_account.tag_ids)
        self.assertIn(self._rgs_tag('BLimKasKas'), cash_account.tag_ids)
        self.assertIn(self._rgs_tag('BLimKruSto'), transfer_account.tag_ids)

    def test_rgs_tags_protection(self):
        """Only accounting administrators can delete or archive RGS tags"""
        bookkeeper = new_test_user(self.env, login='bookkeeper', groups='account.group_account_user')
        # The database already refuses to delete a tag used on accounts: take an unused one
        used_tags = self.env['account.account'].search([]).tag_ids
        rgs_tag_ids = self.env['ir.model.data'].search([
            ('module', '=', 'l10n_nl'),
            ('model', '=', 'account.account.tag'),
            ('name', '=like', 'l10n_nl_account_tag_rgs_%'),
            ('res_id', 'not in', used_tags.ids),
        ], limit=1).mapped('res_id')
        rgs_tag = self.env['account.account.tag'].browse(rgs_tag_ids).with_user(bookkeeper)
        other_tag = self.env['account.account.tag'].create({'name': 'Not RGS', 'applicability': 'accounts'})
        self.assertTrue(rgs_tag._l10n_nl_is_rgs_tags())
        self.assertTrue((rgs_tag | other_tag)._l10n_nl_is_rgs_tags())
        self.assertFalse(other_tag._l10n_nl_is_rgs_tags())

        with self.assertRaises(AccessError):
            rgs_tag.action_archive()
        with self.assertRaises(AccessError):
            rgs_tag.unlink()
        with self.assertRaises(AccessError):
            (rgs_tag | other_tag.with_user(bookkeeper)).unlink()

        # Other tags and other changes are not restricted
        rgs_tag.name = f"{rgs_tag.name} (renamed)"
        other_tag.with_user(bookkeeper).action_archive()
        other_tag.with_user(bookkeeper).unlink()

        # Accounting administrators can delete them
        self.assertTrue(self.env.user.has_group('account.group_account_manager'))
        rgs_tag.with_user(self.env.user).unlink()
        self.assertFalse(rgs_tag.exists())
