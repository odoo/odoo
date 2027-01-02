# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def write(self, vals):
        """Override of `website_sale` to also update the paper copy of the open carts."""
        res = super().write(vals)
        if {'l10n_tw_edi_require_paper_format', 'vat'} & vals.keys():
            self.env['sale.order'].sudo().search([
                ('state', '=', 'draft'),
                ('website_id', '!=', False),
                ('partner_invoice_id', 'in', self.ids),
            ]).mark_to_compute(['l10n_tw_edi_is_print'])
        return res
