from odoo import models, _


class StockRule(models.Model):
    _inherit = 'stock.rule'

    def _get_lead_days(self, product, bypass_delay_description=False, **values):
        """For subcontracting, we need to consider both vendor lead time and
        manufacturing lead time, and DTPMO (Days To Prepare MO).
        Subcontracting delay =
            max(Vendor lead time, Manufacturing lead time + DTPMO) + Days to Purchase
        """
        if not product.sudo().bom_ids:
            return super()._get_lead_days(product, bypass_delay_description=bypass_delay_description, **values)

        buy_rule = self.filtered(lambda r: r.action == 'buy')
        seller_info = buy_rule and (
            'supplierinfo' in values and values['supplierinfo']._get_seller_info()
            or self.env['stock.rule']._pick_supplier(buy_rule.company_id, product)
        )
        if not buy_rule or not seller_info:
            return super()._get_lead_days(product, bypass_delay_description=bypass_delay_description, **values)
        bom = self.env['mrp.bom'].sudo()._bom_subcontract_find(
            product,
            company_id=buy_rule.picking_type_id.company_id.id,
            bom_type='subcontract',
            subcontractor=seller_info['partner_id'])
        if not bom:
            return super()._get_lead_days(product, bypass_delay_description=bypass_delay_description, **values)

        delays, delay_description = super(StockRule, self - buy_rule)._get_lead_days(product, bypass_delay_description=bypass_delay_description, **values)
        extra_delays, extra_delay_description = super(StockRule, buy_rule.with_context(ignore_vendor_lead_time=True, global_horizon_days=0))._get_lead_days(product, bypass_delay_description=bypass_delay_description, **values)
        if seller_info['delay'] >= bom.produce_delay + bom.days_to_prepare_mo:
            delays['total_delay'] += seller_info['delay']
            delays['purchase_delay'] += seller_info['delay']
            if not bypass_delay_description:
                if not self.env.context.get('bypass_global_horizon_days'):
                    delay_description.append((_('Receipt Date'), int(seller_info['delay'])))
                delay_description.append((_('Vendor Lead Time'), _('+ %d days', seller_info['delay'])))
        else:
            manufacture_delay = bom.produce_delay
            delays['total_delay'] += manufacture_delay
            # set manufacture_delay to purchase_delay so that PO can be created with correct date
            delays['purchase_delay'] += manufacture_delay
            if not bypass_delay_description:
                if not self.env.context.get('bypass_global_horizon_days'):
                    delay_description.append((_('Receipt Date'), manufacture_delay))
                delay_description.append((_('Manufacturing Lead Time'), _('+ %d days', manufacture_delay)))
            days_to_order = bom.days_to_prepare_mo
            delays['total_delay'] += days_to_order
            # add dtpmo to purchase_delay so that PO can be created with correct date
            delays['purchase_delay'] += days_to_order
            if not bypass_delay_description:
                delay_description.append((_('Production Start Date'), days_to_order))
                delay_description.append((_('Days to Supply Components'), _('+ %d days', days_to_order)))

        for key, value in extra_delays.items():
            delays[key] += value
        return delays, delay_description + extra_delay_description

    def _notify_responsible(self, procurement):
        super()._notify_responsible(procurement)
        origin_order = self.env.context.get('po_to_notify')
        if origin_order:
            notified_users = procurement.product_id.responsible_id.partner_id | origin_order.user_id.partner_id
            self._post_vendor_notification(origin_order, notified_users, procurement.product_id)
