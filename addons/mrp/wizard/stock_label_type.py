# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class PickingLabelType(models.TransientModel):
    _inherit = 'picking.label.type'

    production_ids = fields.Many2many('mrp.production')

    def _get_source_records(self):
        return self.production_ids or super()._get_source_records()

    def _get_lot_layout_context(self):
        if self.production_ids:
            return {'default_move_line_ids': self.production_ids.move_finished_ids.move_line_ids.ids}
        return super()._get_lot_layout_context()
