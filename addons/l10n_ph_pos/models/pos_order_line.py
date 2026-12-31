# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def _l10n_ph_filter_withholding(self):
        """ Return the lines with a withholding tax, applied directly or through a group of taxes. """
        return self.filtered(lambda line: line.tax_ids_after_fiscal_position._has_withholding_tax())
