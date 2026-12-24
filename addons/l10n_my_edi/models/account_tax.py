# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class AccountTax(models.Model):
    _inherit = 'account.tax'

    # ------------------
    # Fields declaration
    # ------------------

    l10n_my_tax_exemption_reason = fields.Char(
        string="Malaysian Tax Exemption Reason",
        help="The reason for tax exemption, used when submitting consolidated invoices including this tax.",
    )

    # --------------------------------
    # Compute, inverse, search methods
    # --------------------------------

    @api.model
    def _get_tax_category_label(self, country_code):
        # EXTENDS 'account'
        if country_code == 'MY':
            return self.env._("Malaysian Tax Type")
        return super()._get_tax_category_label(country_code)

    @api.depends('amount', 'tax_scope')
    def _compute_tax_category_id(self):
        """ Compute default tax type based on a few factors. """
        # EXTENDS 'account'
        super()._compute_tax_category_id()
        for tax in self.filtered(lambda t: t.country_code == 'MY'):
            if tax.amount == 0 and tax.tax_scope:
                code = 'E'
            elif tax.tax_scope == 'consu':
                code = '01'
            elif tax.tax_scope == 'service':
                code = '02'
            else:
                code = '06'
            tax.tax_category_id = self.env.ref(f'l10n_my_edi.tax_category_{code}')
