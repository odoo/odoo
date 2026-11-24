# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.tools.float_utils import float_is_zero
from collections import defaultdict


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
                if not line._eligible_for_stock_account():
                    line._compute_account_id()
        return res

    def _get_price_unit_val_dif_and_relevant_qty(self):
        self.ensure_one()

        # Valuation_price unit is always expressed in invoice currency, so that it can always be computed with the good rate
        valuation_price_unit = self.product_id.uom_id._compute_price(self.product_id.standard_price, self.product_uom_id)
        valuation_price_unit = -valuation_price_unit if self.move_id.move_type == 'in_refund' else valuation_price_unit
        valuation_date = self.date
        valuation_price_unit = self.company_currency_id._convert(
            valuation_price_unit,
            self.currency_id, self.company_id, valuation_date, round=False
        )

        price_unit = self._get_gross_unit_price()

        price_unit_val_dif = price_unit - valuation_price_unit
        # If there are some valued moves, we only consider their quantity already used
        relevant_qty = self.quantity

        return price_unit_val_dif, relevant_qty

    def _get_stock_moves(self):
        return super()._get_stock_moves() | self.purchase_line_id.move_ids
