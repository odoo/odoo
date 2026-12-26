# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import models


class StockForecasted_Product_Product(models.AbstractModel):
    _inherit = 'stock.forecasted_product_product'

    def _get_report_header(self, product_template_ids, product_ids, wh_location_ids):
        """ Overrides to computes the valuations of the stock. """
        res = super()._get_report_header(product_template_ids, product_ids, wh_location_ids)
        is_stock_manager = self.env.user.has_group('stock.group_stock_manager')
        res['is_stock_manager'] = is_stock_manager
        if not is_stock_manager or not wh_location_ids:
            return res
        locations = self.env['stock.location'].browse(wh_location_ids)
        domain_quants = [('location_id', 'in', wh_location_ids)]
        if product_template_ids:
            domain_quants += [('product_id.product_tmpl_id', 'in', product_template_ids)]
        else:
            domain_quants += [('product_id', 'in', product_ids)]
        quants = self.env['stock.quant'].search_fetch(
            domain_quants,
            ['company_id', 'location_id', 'owner_id', 'product_id', 'quantity', 'lot_id'],
        )
        warehouses = locations.warehouse_id

        currency = self.env.company.currency_id
        values_per_warehouse = defaultdict(float)
        for company, company_quants in quants.grouped('company_id').items():
            company_quants = company_quants.with_context(
                allowed_company_ids=company.ids,
                warehouse_id=False,
            ).with_prefetch(company_quants._ids)
            for quant in company_quants:
                values_per_warehouse[self._product_warehouse_key(quant.product_id.id, quant.warehouse_id.id)] += quant.value

        res['values_per_warehouse'] = {}

        for product in self._get_products(product_template_ids, product_ids):
            for warehouse in warehouses:
                key = self._product_warehouse_key(product.id, warehouse.id)
                value = values_per_warehouse[key]
                warehouse_currency = warehouse.company_id.currency_id
                converted_value = warehouse_currency._convert(value, currency)
                res['values_per_warehouse'][key] = {
                    'value': value,
                    'converted_value': converted_value,
                }
        res['currency_id'] = currency.id
        res['warehouse_currency_ids'] = {warehouse.id: warehouse.company_id.currency_id.id for warehouse in warehouses}

        return res
