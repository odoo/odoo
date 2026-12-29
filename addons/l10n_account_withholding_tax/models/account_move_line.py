# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _can_update_posted_taxes(self, vals):
        """Allow editing withholding taxes on posted invoices/bills.

        Withholding taxes are only realised on payment entries and do not affect the
        invoice journal entry, so adding or removing them doesn't require resetting to draft.
        """
        self.ensure_one()
        if self.move_id.is_invoice(include_receipts=True):
            current_tax_ids = set(self.tax_ids.ids)
            after_write_tax_ids = set(self._fields['tax_ids'].convert_to_cache(vals['tax_ids'], self))
            changed_taxes = self.env['account.tax'].browse(current_tax_ids ^ after_write_tax_ids)
            if changed_taxes and all(changed_taxes.mapped('is_withholding_tax')):
                return True

        return super()._can_update_posted_taxes(vals)
