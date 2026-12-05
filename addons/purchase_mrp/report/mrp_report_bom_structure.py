# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class ReportMrpReport_Bom_Structure(models.AbstractModel):
    _inherit = 'report.mrp.report_bom_structure'

    def _get_report_data(self, bom_id, searchQty=0, searchVariant=False):
        res = super()._get_report_data(bom_id, searchQty, searchVariant)
        lines = res['lines']
        bom, product = lines['bom'], lines['product']
        if bom.type == 'phantom' and product and product.purchase_ok and self.env.user.has_group('purchase.group_purchase_user') and (
            seller := product._select_seller(quantity=lines['quantity'], uom_id=bom.uom_id)
                    or product._select_seller(quantity=None, uom_id=bom.uom_id)
        ):
            lines.update({
                'partner_id': seller['partner_id'].id,
                'purchase_qty': bom.uom_id._compute_quantity(lines['quantity'], product.uom_id),
                'purchase_uom_id': product.uom_id.id,
            })
        return res

    @api.model
    def _format_route_info(self, rules, rules_delay, warehouse, product, bom, quantity):
        res = super()._format_route_info(rules, rules_delay, warehouse, product, bom, quantity)
        if self._is_buy_route(rules, product, bom):
            buy_rules = [rule for rule in rules if rule.action == 'buy']
            seller_info = product._select_seller(quantity=quantity, uom_id=product.uom_id)
            if not seller_info:
                # If no vendor found for the right quantity, we still want to display a vendor for the lead times
                seller_info = product._select_seller(quantity=None, uom_id=product.uom_id)
            parent_bom = self.env.context.get('parent_bom')
            purchase_lead = parent_bom.company_id.days_to_purchase if parent_bom and parent_bom.company_id else 0
            if seller_info:
                qty_supplier_uom = product.uom_id._compute_quantity(quantity, seller_info['uom_id'])
                return {
                    'route_type': 'buy',
                    'route_name': buy_rules[0].route_id.display_name,
                    'route_detail': seller_info['partner_id'].display_name,
                    'lead_time': seller_info['delay'] + rules_delay + purchase_lead,
                    'supplier_delay': seller_info['delay'] + rules_delay + purchase_lead,
                    'supplier': seller_info['supplierinfo'],
                    'route_alert': product.uom_id.compare(qty_supplier_uom, seller_info['min_qty']) < 0,
                    'qty_checked': quantity,
                }
        return res

    @api.model
    def _is_resupply_rules(self, rules, bom):
        return super()._is_resupply_rules(rules, bom) or any(rule.action == 'buy' for rule in rules)

    @api.model
    def _is_buy_route(self, rules, product, bom):
        return any(rule for rule in rules if rule.action == 'buy' and product.seller_ids)

    @api.model
    def _get_resupply_availability(self, route_info, components):
        if route_info.get('route_type') == 'buy':
            supplier_delay = route_info.get('supplier_delay', 0)
            return ('expected', supplier_delay)
        return super()._get_resupply_availability(route_info, components)
