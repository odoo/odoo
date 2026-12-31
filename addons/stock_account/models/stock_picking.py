# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models, fields
from odoo.exceptions import ValidationError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    country_code = fields.Char(related="company_id.account_fiscal_country_id.code")

    def write(self, vals):
        redated_pickings = self.filtered('date_done') if vals.get('date_done') else self.env['stock.picking']
        res = super().write(vals)
        moves_to_revalue = redated_pickings.move_ids.filtered(lambda m:
            (m.is_in or m.is_out)
            and m.product_id.with_company(m.company_id).cost_method == 'average',
        )
        for company, moves in moves_to_revalue.grouped('company_id').items():
            moves = moves.with_company(company)
            if lots := moves.move_line_ids.lot_id.filtered('lot_valuated'):
                lots._update_standard_price()
            moves.product_id._update_standard_price()
        return res

    @api.constrains("date_done")
    def _check_backdate_allowed(self):
        if self.env['ir.config_parameter'].sudo().get_param('stock_account.skip_lock_date_check'):
            return
        for picking in self:
            if picking._is_date_in_lock_period():
                raise ValidationError(self.env._("You cannot modify the scheduled date of operation %s because it falls within a locked fiscal period.", picking.display_name))

    def _compute_is_date_editable(self):
        super()._compute_is_date_editable()
        for picking in self:
            if picking.is_date_editable and picking.state in ['done', 'cancel'] and picking.ids:
                picking.is_date_editable = not picking._is_date_in_lock_period()

    def _is_date_in_lock_period(self):
        self.ensure_one()
        lock = []
        if self.date_done:
            lock += self.company_id._get_lock_date_violations(self.date_done.date(), fiscalyear=True, sale=False, purchase=False, tax=False, hard=True)
        return bool(lock)
