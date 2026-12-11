from odoo import models


class AccountTax(models.Model):
    _inherit = 'account.tax'

    def _compute_l10n_vn_sinvoice_tax_percentage(self):
        # Sale taxes are sent to SInvoice: their tax percentage must be set by the user, not defaulted.
        super()._compute_l10n_vn_sinvoice_tax_percentage()
        for tax in self.filtered(lambda tax: tax.type_tax_use == 'sale'):
            tax.l10n_vn_sinvoice_tax_percentage = False
