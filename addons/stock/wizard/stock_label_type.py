# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class StockLabelType(models.TransientModel):
    _name = 'stock.label.type'
    _description = 'Choose whether to print product or lot/sn labels'

    label_type = fields.Selection([
        ('products', 'Product Labels'),
        ('lots', 'Lot/SN Labels'),
    ], string="Labels to print", required=True, default='products')

    def process(self):
        active_model = self.env.context.get('active_model')
        records = self.env[active_model].browse(self.env.context.get('active_ids', []))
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
            'context': self.env.context.get('lot_label_context', {}),
        }
