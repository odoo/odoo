from odoo.addons.l10n_in.tests.common import L10nInTestInvoicingCommon
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestHsnAutocomplete(L10nInTestInvoicingCommon):

    def test_invoice_hsn_columns_use_autocomplete_widget(self):
        """The HSN/SAC columns of the invoice lines and journal items use the same
        searchable selection list as the product form."""
        for move_type in ('out_invoice', 'out_refund', 'in_invoice', 'in_refund'):
            with self.subTest(move_type=move_type):
                arch = self.env['account.move'].with_context(default_move_type=move_type).get_view(
                    self.env.ref('account.view_move_form').id, 'form',
                )['arch']
                self.assertEqual(arch.count('name="l10n_in_hsn_code" widget="l10n_in_hsn_autocomplete"'), 2, arch)
