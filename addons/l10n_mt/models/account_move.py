from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _l10n_mt_is_fiscal_receipt(self):
        invoice_lines = self.line_ids.filtered(
            lambda line: line.display_type in ("product", False)
        )

        only_non_taxable = bool(invoice_lines) and all(
            all(tax.amount == 0 for tax in line.tax_ids)
            for line in invoice_lines
        )
        return (
            self.company_id.account_fiscal_country_id.code == 'MT'
            and self.move_type == 'out_invoice'
            and not self.commercial_partner_id.vat
            and not self.is_debit_note()
            and not only_non_taxable
            and self.fiscal_position_id.is_domestic
            and self.partner_shipping_id.country_code == 'MT'
        )

    def _get_base_document_title(self):
        self.ensure_one()
        if self._l10n_mt_is_fiscal_receipt():
            return self.env._("Fiscal Receipt")

        return super()._get_base_document_title()
