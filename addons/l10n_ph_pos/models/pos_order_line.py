# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def _l10n_ph_filter_withholding(self):
        """ Return the lines with a withholding tax, applied directly or through a group of taxes. """
        return self.filtered(
            lambda line: any(line.tax_ids_after_fiscal_position.flatten_taxes_hierarchy().mapped('is_withholding_tax')),
        )
