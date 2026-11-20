# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class ReportMrpReport_Bom_Structure(models.AbstractModel):
    _inherit = 'report.mrp.report_bom_structure'

    def _get_report_values(self, docids, data=None):
        if data and data.get('subcontractor_id'):
            self = self.with_context(bom_overview_subcontractor_id=int(data['subcontractor_id']))  # noqa: PLW0642
        return super()._get_report_values(docids, data)

    def _get_report_data(self, bom_id, searchQty=0, searchVariant=False):
        res = super()._get_report_data(bom_id, searchQty, searchVariant)
        lines = res['lines']
        bom, product = lines['bom'], lines['product']
        subcontractor_id = lines.get('subcontracting', {}).get('partner_id', False)
        if bom.type == 'subcontract' and len(subcontractors := self._get_priced_subcontractors(product, bom)) > 1:
            lines['subcontractors'] = [{'id': partner.id, 'name': partner.display_name} for partner in subcontractors]
        if lines['route_type'] == 'subcontract' and product.purchase_ok and self.env.user.has_group('purchase.group_purchase_user'):
            lines.update({
                'partner_id': subcontractor_id,
                'purchase_qty': bom.uom_id._compute_quantity(lines['quantity'], product.uom_id),
                'purchase_uom_id': product.uom_id.id,
            })
        return res

    def _get_priced_subcontractors(self, product, bom):
        if not product:
            return self.env['res.partner']
        return product._get_filtered_sellers(quantity=None, params={'subcontractor_ids': bom.subcontractor_ids}).partner_id

    def _get_subcontractors(self, product, bom):
        partner = self.env['res.partner'].browse(self.env.context.get('bom_overview_subcontractor_id'))
        if partner in self._get_priced_subcontractors(product, bom):
            return partner
        return super()._get_subcontractors(product, bom)

    @api.model
    def _is_buy_route(self, rules, product, bom):
        return super()._is_buy_route(rules, product, bom) and (not bom or bom.type != 'subcontract')

    @api.model
    def _get_resupply_availability(self, route_info, components):
        resupply_state, resupply_delay = super()._get_resupply_availability(route_info, components)
        if route_info.get('route_type') == 'subcontract' and resupply_delay:
            # always add `Days to Purchase`
            extra_delay = route_info['bom'].company_id.days_to_purchase
            route_info['lead_time'] += extra_delay
            route_info['manufacture_delay'] += extra_delay
            subcontract_delay = resupply_delay + extra_delay
            return ('estimated', subcontract_delay)
        return (resupply_state, resupply_delay)
