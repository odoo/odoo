# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.fields import Domain


class StockForecasted_Product_Product(models.AbstractModel):
    _inherit = 'stock.forecasted_product_product'

    def _get_report_header(self, product_template_ids, product_ids, wh_location_ids):
        res = super()._get_report_header(product_template_ids, product_ids, wh_location_ids)
        domain = Domain([
            ('state', 'in', ['draft', 'sent', 'to approve']),
            ('order_id.picking_type_id.warehouse_id', '!=', False),
        ])
        if product_ids:
            domain &= Domain('product_id', 'in', product_ids)
        elif product_template_ids:
            domain &= Domain('product_id.product_tmpl_id', 'in', product_template_ids)
        po_lines = self.env['purchase.order.line'].sudo()._read_group(
            domain,
            groupby=['product_id', 'order_id.picking_type_id.warehouse_id'],
            aggregates=['product_uom_qty:sum', 'id:recordset'],
        )
        in_qty = {}
        for product, warehouse, qty, lines in po_lines:
            key = self._product_warehouse_key(product.id, warehouse.id)
            if key not in res['product']:
                continue
            product_data = res['product'][key]
            in_qty[key] = qty
            product_data['draft_purchase_orders'] = lines.order_id.sorted(key=lambda po: po.name).read(['id', 'name'])
            product_data['draft_purchase_orders_matched'] = self.env.context.get('purchase_line_to_match_id') in lines.ids
        self._add_product_quantities(res, 'draft_purchase_qty', in_qty)
        return res
