# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models, fields
from odoo.tools.translate import _


class BarcodeRule(models.Model):
    _name = 'barcode.rule'
    _inherit = ['barcode.rule', 'pos.load.mixin']

    type = fields.Selection(selection_add=[
        ('weight', 'Weighted Product'),
        ('price', 'Priced Product'),
        ('discount', 'Discounted Product'),
        ('client', 'Client'),
        ('cashier', 'Cashier'),
        ('order', 'Order'),
    ], ondelete={
        'weight': 'set default',
        'price': 'set default',
        'discount': 'set default',
        'client': 'set default',
        'cashier': 'set default',
        'order': 'set default',
    })

    @api.model
    def _load_pos_data_domain(self, data):
        return [('barcode_nomenclature_id', 'in', data['barcode.nomenclature'].ids)]

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'name', 'barcode_nomenclature_id', 'sequence', 'type', 'encoding', 'pattern',
            'alias', 'gs1_content_type', 'gs1_decimal_usage', 'associated_uom_id',
        ]
