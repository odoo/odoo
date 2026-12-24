# coding: utf-8
from odoo import models, fields, api


class AccountTax(models.Model):
    _inherit = 'account.tax'

    l10n_mx_factor_type = fields.Selection(
        selection=[
            ('Tasa', "Tasa"),
            ('Cuota', "Cuota"),
            ('Exento', "Exento"),
        ],
        string="Factor Type",
        default='Tasa',
        help="Mexico: 'TipoFactor' is an attribute for CFDI 4.0. This indicates the factor type that is applied to the base of the tax.",
    )

    @api.model
    def _get_tax_category_label(self, country_code):
        # EXTENDS 'account'
        if country_code == 'MX':
            return self.env._("SAT Tax Type")
        return super()._get_tax_category_label(country_code)

    def _compute_tax_category_id(self):
        # EXTENDS 'account'
        super()._compute_tax_category_id()
        for tax in self:
            if tax.country_code == 'MX' and not tax.tax_category_id:
                tax.tax_category_id = self.env.ref('l10n_mx.tax_category_iva')
