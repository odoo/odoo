# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    l10n_ma_vat_withholding = fields.Boolean(
        string="Subject to VAT Withholding",
        compute='_compute_l10n_ma_vat_withholding',
        store=True,
        readonly=False,
        help="Part of the VAT of this service is withheld when paying the supplier (CGI art. 117-V). "
             "Almost every service is on the list of decree 2-23-1118.",
    )

    @api.depends('type')
    def _compute_l10n_ma_vat_withholding(self):
        for product in self:
            product.l10n_ma_vat_withholding = product.type == 'service'

    @api.constrains('l10n_ma_vat_withholding', 'type')
    def _check_l10n_ma_vat_withholding(self):
        # The VAT of goods is withheld under other rules (CGI art. 117-IV), which are not supported, and the DGI
        # statements would report them as services.
        if products := self.filtered(lambda product: product.l10n_ma_vat_withholding and product.type != 'service'):
            raise ValidationError(self.env._(
                "Only services can be subject to VAT withholding: %(products)s",
                products=", ".join(products.mapped('display_name')),
            ))
