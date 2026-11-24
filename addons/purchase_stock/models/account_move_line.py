# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def write(self, vals):
        res = super().write(vals)
        if vals.get('purchase_line_id'):
            for line in self:
                if line.parent_state != 'draft' or not line.product_id or line.account_id.internal_group == 'expense':
                    continue
                product = line.product_id.with_company(line.company_id)
                if not product.is_storable or product.valuation != 'real_time':
                    continue
                # Without purchase line, a dropship line was wrongly eligible to the stock valuation account
                if not line.with_company(line.company_id)._use_inventory_valuation():
                    line._compute_account_id()
        return res

    @api.depends('purchase_line_id.move_ids.state')
    def _compute_cogs_move_ids(self):
        super()._compute_cogs_move_ids()
        for aml in self:
            if aml.purchase_line_id:
                aml.cogs_move_ids = aml.purchase_line_id.move_ids.filtered(lambda m: m.is_valued)
