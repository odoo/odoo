# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _compute_is_print(self):
        """Override of `l10n_tw_edi_ecpay_sale` to print the invoice when the customer asks."""
        super()._compute_is_print()
        for order in self.filtered('partner_invoice_id.l10n_tw_edi_require_paper_format'):
            order.l10n_tw_edi_is_print = order.company_id._is_ecpay_enabled()
