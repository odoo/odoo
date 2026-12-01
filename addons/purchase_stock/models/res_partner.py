# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta, datetime, time
from collections import defaultdict

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    purchase_line_ids = fields.One2many('purchase.order.line', 'partner_id', string="Purchase Lines")
    on_time_rate = fields.Float(
        "On-Time Delivery Rate", compute='_compute_on_time_rate',
        help="Over the past x days; the number of products received on time divided by the number of ordered products."\
            "x is either the System Parameter purchase_stock.on_time_delivery_days or the default 365")

    @api.depends('purchase_line_ids')
    def _compute_on_time_rate(self):
        date_order_days_delta = int(self.env['ir.config_parameter'].sudo().get_param('purchase_stock.on_time_delivery_days', default='365'))
        line_domain = [
            ('partner_id', 'in', self.ids),
            ('date_order', '>', fields.Date.today() - timedelta(date_order_days_delta)),
            ('qty_received', '!=', 0),
            ('order_id.state', 'in', ['done', 'purchase']),
            ('product_id', 'in', self.env['product.product'].sudo()._search([('type', '!=', 'service')])),
        ]
        # Aggregate in SQL: a partner can have a huge number of lines/moves, and
        # fetching them all as records exhausts the memory (cache insertion).
        PurchaseLine = self.env['purchase.order.line'].with_context(tz='UTC')
        ordered_by_partner = defaultdict(float)
        line_info = {}  # line id -> (partner, planned day)
        for partner, planned_day, quantity, line_ids in PurchaseLine._read_group(
            line_domain, ['partner_id', 'date_planned:day'], ['product_uom_qty:sum', 'id:array_agg'],
        ):
            ordered_by_partner[partner] += quantity
            line_info.update(dict.fromkeys(line_ids, (partner, planned_day)))
        on_time_by_partner = defaultdict(float)
        for line, done_day, quantity in self.env['stock.move'].with_context(tz='UTC')._read_group(
            [('purchase_line_id', 'in', PurchaseLine._search(line_domain)), ('state', '=', 'done')],
            ['purchase_line_id', 'date:day'], ['quantity:sum'],
        ):
            partner, planned_day = line_info[line.id]
            if planned_day and done_day <= planned_day:
                on_time_by_partner[partner] += quantity
        for partner in self:
            ordered = ordered_by_partner.get(partner)
            # use negative number to indicate no data
            partner.on_time_rate = on_time_by_partner[partner] / ordered * 100 if ordered else -1
