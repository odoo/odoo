# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
from ast import literal_eval
from collections import defaultdict

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools import float_is_zero, float_round


class MrpProduction(models.Model):
    _name = 'mrp.production'
    _inherit = ['mrp.production', 'res.currency.rate.consolidation.mixin']

    extra_cost = fields.Float(copy=False, string='Extra Unit Cost')
    show_valuation = fields.Boolean(compute='_compute_show_valuation')
    wip_move_ids = fields.Many2many('account.move', 'wip_move_production_rel', 'production_id', 'move_id', copy=False)
    wip_move_count = fields.Integer("WIP Journal Entry Count", compute='_compute_wip_move_count')

    def _compute_show_valuation(self):
        for order in self:
            order.show_valuation = any(m.state == 'done' for m in order.move_finished_ids)

    @api.depends('wip_move_ids')
    def _compute_wip_move_count(self):
        for account in self:
            account.wip_move_count = len(account.wip_move_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('bom_id'):
                bom = self.env['mrp.bom'].browse(vals['bom_id'])
                vals['extra_cost'] = bom.extra_cost
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('bom_id') and 'extra_cost' not in vals:
            vals['extra_cost'] = self.env['mrp.bom'].browse(vals['bom_id']).extra_cost
        if 'date_finished' in vals and 'state' not in vals:
            date_finished = fields.Datetime.to_datetime(vals['date_finished'])
            productions = self.filtered(lambda p: p.state == 'done' and p.date_finished != date_finished)
            stock_moves = productions.move_raw_ids | productions.move_finished_ids
            if stock_moves.sudo().account_move_id or productions.workorder_ids.time_ids.sudo().account_move_line_id:
                raise UserError(_("You cannot change the end date of a manufacturing order with associated journal entries."))
        res = super().write(vals)
        for production in self.sudo():
            if vals.get('date_finished'):
                production._update_date_finished_analytic_lines()
            if vals.get('name'):
                production.move_raw_ids.analytic_account_line_ids.ref = production.display_name
                for workorder in production.workorder_ids:
                    workorder.mo_analytic_account_line_ids.ref = production.display_name
                    workorder.mo_analytic_account_line_ids.name = _("[WC] %s", workorder.display_name)
        return res

    def action_cancel(self):
        res = super().action_cancel()
        (self.move_raw_ids | self.move_finished_ids).analytic_account_line_ids.sudo().unlink()
        return res

    def _update_date_finished_analytic_lines(self):
        for production in self:
            analytic_date = fields.Date.context_today(production, timestamp=production.date_finished)
            stock_moves = production.move_raw_ids | production.move_finished_ids
            analytic_lines = (
                stock_moves.analytic_account_line_ids
                | production.workorder_ids.mo_analytic_account_line_ids
                | production.workorder_ids.wc_analytic_account_line_ids
            )
            analytic_lines.sudo().write({'date': analytic_date})

    def action_view_move_wip(self):
        self.ensure_one()
        action = {
            'res_model': 'account.move',
            'type': 'ir.actions.act_window',
        }
        if len(self.wip_move_ids) == 1:
            action.update({
                'view_mode': 'form',
                'res_id': self.wip_move_ids.id,
            })
        else:
            action.update({
                'name': _("WIP Entries of %s", self.name),
                'domain': [('id', 'in', self.wip_move_ids.ids)],
                'view_mode': 'list,form',
                'views': [(self.env.ref('account.view_move_tree').id, 'list')],
            })
        return action

    def _cal_price(self, consumed_moves):
        """Set a price unit on the finished move according to `consumed_moves`.
        """
        super()._cal_price(consumed_moves)
        work_center_cost = 0
        # A production can have several finished moves.
        finished_moves = self.move_finished_ids.filtered(
            lambda m: m.product_id == self.product_id and m.state not in ('done', 'cancel')
            and m.uom_id.compare(m.quantity, 0) > 0)
        if finished_moves:
            for work_order in self.workorder_ids:
                work_center_cost += work_order._cal_cost()
            quantity = sum(
                move.uom_id._compute_quantity(move.quantity, move.product_id.uom_id)
                for move in finished_moves)
            extra_cost = self.extra_cost * quantity

            total_cost = abs(sum(consumed_moves.mapped('value'))) + work_center_cost + extra_cost
            byproduct_moves = self.move_byproduct_ids.filtered(
                lambda m: m.state not in ('done', 'cancel')
                          and m.uom_id.compare(m.quantity, 0) > 0)
            byproduct_cost_share = 0
            for byproduct in byproduct_moves:
                byproduct_cost_share += byproduct.cost_share
                if byproduct.product_id.cost_method in ('fifo', 'average'):
                    if float_is_zero(byproduct.cost_share, precision_digits=2):
                        continue
                    byproduct_qty = byproduct.uom_id._compute_quantity(byproduct.quantity, byproduct.product_id.uom_id)
                    byproduct.price_unit = total_cost * byproduct.cost_share / 100 / byproduct_qty if byproduct_qty else 0
                else:
                    byproduct.price_unit = byproduct.product_id.standard_price

            if finished_moves.product_id.cost_method not in ('fifo', 'average'):
                finished_moves.price_unit = finished_moves.product_id.standard_price
            else:
                finished_moves.price_unit = total_cost * float_round(1 - byproduct_cost_share / 100, precision_rounding=0.0001) / quantity
        return True

    def _get_backorder_mo_vals(self):
        res = super()._get_backorder_mo_vals()
        res['extra_cost'] = self.extra_cost
        return res

    def _post_labour(self):
        for mo in self:
            production_location = mo.product_id.with_company(mo.company_id).property_stock_production
            if mo.with_company(mo.company_id).product_id.valuation != 'real_time' or not production_location.valuation_account_id:
                continue

            if mo.workorder_ids.time_ids.account_move_line_id:
                continue

            product_accounts = mo.product_id.product_tmpl_id.get_product_accounts()
            labour_amounts = defaultdict(float)
            workorders = defaultdict(self.env['mrp.workorder'].browse)
            for wo in mo.workorder_ids:
                account = wo.workcenter_id.expense_account_id or product_accounts['expense']
                labour_amounts[account] += wo.company_id.currency_id.round(wo._cal_cost())
                workorders[account] |= wo
            workcenter_cost = sum(labour_amounts.values())

            if mo.company_id.currency_id.is_zero(workcenter_cost):
                continue

            desc = _('%s - Labour', mo.name)
            account = production_location.valuation_account_id
            labour_amounts[account] -= workcenter_cost
            account_move = self.env['account.move'].sudo().create({
                'journal_id': product_accounts['stock_journal'].id,
                'date': fields.Date.context_today(self),
                'ref': desc,
                'move_type': 'entry',
                'line_ids': [(0, 0, {
                    'name': desc,
                    'ref': desc,
                    'balance': -amt,
                    'account_id': acc.id,
                }) for acc, amt in labour_amounts.items()]
            })
            account_move._post()
            for line in account_move.line_ids[:-1]:
                workorders[line.account_id].time_ids.write({'account_move_line_id': line.id})

    def _post_inventory(self, cancel_backorder=False):
        res = super()._post_inventory(cancel_backorder=cancel_backorder)
        self.filtered(lambda mo: mo.state == 'done')._post_labour()
        return res
