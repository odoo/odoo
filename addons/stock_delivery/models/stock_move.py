# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain


class StockRoute(models.Model):
    _inherit = "stock.route"

    shipping_selectable = fields.Boolean("Applicable on Delivery Methods")
    delivery_carrier_ids = fields.Many2many('delivery.carrier', 'stock_route_shipping', 'route_id', 'shipping_id', 'Delivery Methods')
    delivery_carrier_count = fields.Integer('Delivery Carrier count', compute='_compute_delivery_carrier_count')

    @api.depends('delivery_carrier_ids')
    def _compute_delivery_carrier_count(self):
        for route in self:
            route.delivery_carrier_count = len(route.delivery_carrier_ids)

    def action_show_delivery_carriers(self):
        action = self.env["ir.actions.actions"]._for_xml_id("delivery.action_delivery_carrier_form")
        action['domain'] = [('id', 'in', self.delivery_carrier_ids.ids)]
        return action


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _get_new_picking_values(self):
        vals = super(StockMove, self)._get_new_picking_values()
        if not any(rule.propagate_carrier for rule in self.rule_id):
            return vals
        carrier_id = len(self.reference_ids.sale_ids.carrier_id) == 1 and self.reference_ids.sale_ids.carrier_id.id
        carrier_tracking_ref = self.move_orig_ids.picking_id.filtered('carrier_tracking_ref')[:1].carrier_tracking_ref
        # check if the previous picking have a carrier_id, then take carrier from that
        # earlier we were taking carrier from sale but since carrier can be changed or updated in next steps so now we take carrier from prev picking
        if len(self.move_orig_ids.picking_id.carrier_id) == 1:
            carrier_id = self.move_orig_ids.picking_id.carrier_id.id
        if carrier_id:
            vals['carrier_id'] = carrier_id
        if carrier_tracking_ref:
            vals['carrier_tracking_ref'] = carrier_tracking_ref
        return vals

    def _key_assign_picking(self):
        keys = super(StockMove, self)._key_assign_picking()
        return keys + (self.sale_line_id.order_id.carrier_id,)

    def _prepare_return_data(self):
        """Override of `sale.stock` to include label url if set on the delivery method."""
        data = super()._prepare_return_data()
        if (
            self.picking_id.carrier_id.get_return_label_from_portal
            and self.picking_id.return_label_ids
        ):
            label = self.picking_id.return_label_ids[:1]
            data["shipping_label_url"] = (
                f"/web/content/{label.id}?access_token={label.access_token or ''}"
            )
        return data


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    sale_price = fields.Float(compute='_compute_sale_price')
    destination_country_code = fields.Char(related='picking_id.destination_country_code')
    carrier_id = fields.Many2one(related='picking_id.carrier_id')

    @api.depends('quantity', 'uom_id', 'product_id', 'move_id.sale_line_id', 'move_id.sale_line_id.price_reduce_taxinc', 'move_id.sale_line_id.product_uom_id')
    def _compute_sale_price(self):
        for move_line in self:
            sale_line_id = move_line.move_id.sale_line_id
            if sale_line_id and sale_line_id.product_id == move_line.product_id:
                # Compute the total price (tax included) for the actually delivered quantity
                # using the same tax logic as the sale order line and purchase order line.
                base_line = sale_line_id._prepare_base_line_for_taxes_computation()
                qty = move_line.uom_id._compute_quantity(move_line.quantity, sale_line_id.product_uom_id)
                base_line.update({'quantity': qty})
                self.env['account.tax']._add_tax_details_in_base_line(base_line, sale_line_id.company_id)
                tax_results = base_line['tax_details']
                move_line.sale_price = sale_line_id.currency_id.round(tax_results['raw_total_included_currency'])
            else:
                unit_price = move_line.product_id.list_price
                qty = move_line.uom_id._compute_quantity(move_line.quantity, move_line.product_id.uom_id)
                move_line.sale_price = unit_price * qty
        super(StockMoveLine, self)._compute_sale_price()

    def _get_aggregated_product_quantities(self, **kwargs):
        """Returns dictionary of products and corresponding values of interest + hs_code

        Unfortunately because we are working with aggregated data, we have to loop through the
        aggregation to add more values to each datum. This extension adds on the hs_code value.

        returns: dictionary {same_key_as_super: {same_values_as_super, hs_code}, ...}
        """
        aggregated_move_lines = super()._get_aggregated_product_quantities(**kwargs)
        for aggregated_move_line in aggregated_move_lines:
            hs_code = aggregated_move_lines[aggregated_move_line]['product'].hs_code
            aggregated_move_lines[aggregated_move_line]['hs_code'] = hs_code
        return aggregated_move_lines

    def _pre_put_in_pack_hook(self, all_lines=False, package_id=False, package_type_id=False, package_name=False, from_package_wizard=False):
        res = super()._pre_put_in_pack_hook(all_lines, package_id, package_type_id, package_name, from_package_wizard)
        if res and not from_package_wizard and self.carrier_id:
            context = res.get('context', {})
            context['default_package_carrier_type'] = self._get_package_carrier_type_for_pack()
            res['context'] = context
        return res

    def _post_put_in_pack_hook(self, packages):
        if weight := self.env.context.get('weight'):
            packages.shipping_weight = weight
        elif self.carrier_id:
            picking = self.picking_id[:1]
            relevant_packages = picking.move_line_ids.result_package_id.outermost_package_id
            __, all_pack_ids = relevant_packages._get_all_children_package_dest_ids()
            in_scope_pack_ids = set(self.env['stock.package'].search_fetch([('id', 'in', all_pack_ids), ('picking_ids', 'in', picking.id)]).ids)
            defined_weights_per_pack = self.env['stock.package']._get_defined_weights_per_package(in_scope_pack_ids)
            content_weight_per_picking = picking._get_content_weight_per_pickings(in_scope_pack_ids)
            for package in packages:
                if weight := package._get_effective_weight_in_pickings(picking, defined_weights_per_pack, content_weight_per_picking, in_scope_pack_ids):
                    package.shipping_weight = weight
        return super()._post_put_in_pack_hook(packages)

    def _get_package_carrier_type_for_pack(self):
        if len(self.carrier_id) > 1 or any(not ml.carrier_id for ml in self):
            # avoid (duplicate) costs for products
            raise UserError(self.env._("You cannot pack products into the same package when they have different carriers (i.e. check that all of their transfers have a carrier assigned and are using the same carrier)."))

        # As we pass the `delivery_type` ('in_house' by default) in a key that
        # corresponds to the `package_carrier_type` (defaults to 'none'), we do a conversion.
        # No need to convert for other carriers as the `delivery_type` and
        # `package_carrier_type` will be the same in these cases.
        package_carrier_type = self.carrier_id.delivery_type
        if package_carrier_type == 'in_house':
            package_carrier_type = 'none'
        return package_carrier_type

    def _should_set_package(self):
        if self.carrier_id:
            return True
        return super()._should_set_package()

    def _get_potential_existing_waves_extra_domain(self, domain_list, picking_type):
        domain_list = super()._get_potential_existing_waves_extra_domain(domain_list, picking_type)
        if picking_type.batch_group_by_carrier:
            carrier_ids = self.carrier_id.ids
            if any(not line.carrier_id for line in self):
                carrier_ids += [False]
            domain_list.append(Domain('picking_ids.carrier_id', 'in', carrier_ids))
        return domain_list

    def _is_potential_existing_wave_extra(self, wave):
        res = super()._is_potential_existing_wave_extra(wave)
        return res and (
            not self.picking_type_id.batch_group_by_carrier
            or self.carrier_id == wave.picking_ids.carrier_id
        )

    def _is_new_potential_line_extra(self, potential_line, picking_type):
        res = super()._is_new_potential_line_extra(potential_line, picking_type)
        return res and (
            not picking_type.batch_group_by_carrier
            or self.carrier_id == potential_line.carrier_id
        )
