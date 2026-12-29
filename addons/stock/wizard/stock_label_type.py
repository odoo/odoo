# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class PickingLabelType(models.TransientModel):
    _name = 'picking.label.type'
    _description = 'Choose whether to print product or lot/sn labels'

    picking_ids = fields.Many2many('stock.picking')
    quant_ids = fields.Many2many('stock.quant')
    label_type = fields.Selection([
        ('products', 'Product Labels'),
        ('lots', 'Lot/SN Labels')], string="Labels to print", required=True, default='products')

    def _get_source_records(self):
        return self.picking_ids or self.quant_ids

    def _get_lot_layout_context(self):
        if self.picking_ids:
            return {'default_move_line_ids': self.picking_ids.move_line_ids.ids}
        return {'default_quant_ids': self.quant_ids.ids}

    def process(self):
        records = self._get_source_records()
        if not records:
            return
        if self.label_type == 'products':
            return records.action_open_label_layout()
        view = self.env.ref('stock.lot_label_layout_form_picking')
        return {
            'name': self.env._('Choose Labels Layout'),
            'type': 'ir.actions.act_window',
            'res_model': 'lot.label.layout',
            'views': [(view.id, 'form')],
            'target': 'new',
            'context': self._get_lot_layout_context(),
        }
