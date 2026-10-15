from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', 'post_install_l10n', '-at_install')
class TestRgsTags(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('nl')
    def setUpClass(cls):
        super().setUpClass()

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
