# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.fields import Domain


class PosSalesDetailReport(models.AbstractModel):
    _inherit = 'pos.sales.detail.report'

    def _get_sale_line_domain(self, options, is_refund=None):
        # Discount rewards are shown with the discounts, not as products sold.
        domain = super()._get_sale_line_domain(options, is_refund)
        return domain & (Domain('is_reward_line', '=', False) | Domain('reward_id.reward_type', '!=', 'discount'))
