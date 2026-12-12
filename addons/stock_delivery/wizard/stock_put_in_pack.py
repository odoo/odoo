# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class StockPutInPack(models.TransientModel):
    _inherit = 'stock.put.in.pack'

    shipping_weight = fields.Float('Shipping Weight', compute='_compute_shipping_weight', store=True, readonly=False)
    weight_uom_name = fields.Char(string='Weight unit of measure label', compute='_compute_weight_uom_name')
    package_carrier_type = fields.Char('Carrier Type')

    def _compute_weight_uom_name(self):
        self.weight_uom_name = self.env['product.template']._get_weight_uom_id_from_ir_config_parameter().name

    @api.depends('package_type_id', 'result_package_id', 'package_capacity')
    def _compute_shipping_weight(self):
        for wizard in self:
            # Add package weights to shipping weight, package base weight is defined in package.type
            total_weight = wizard.package_type_id.base_weight or 0.0

            if wizard.result_package_id:
                # If we use an existing package, we need to use the weight of the package as base weight
                total_weight = wizard.result_package_id.shipping_weight

            for ml in wizard.move_line_ids:
                qty = ml.uom_id._compute_quantity(ml.quantity, ml.product_id.uom_id)
                if wizard.package_capacity:
                    qty = min(qty, wizard.package_capacity)
                total_weight += qty * ml.product_id.weight
            for package in wizard.package_ids:
                total_weight += package.shipping_weight

            wizard.shipping_weight = total_weight

    @api.onchange('package_type_id', 'result_package_id', 'shipping_weight')
    def _onchange_package_type_weight(self):
        max_weight = self.package_type_id.max_weight if self.package_type_id else self.result_package_id.package_type_id.max_weight
        if self.package_carrier_type and max_weight and self.shipping_weight > max_weight:
            if self.package_type_id:
                message = self.env._('The weight of your package is higher than the maximum weight authorized for this package type. Please choose another package type.')
            else:
                message = self.env._('The weight of your package is higher than the maximum weight authorized for its package type. Please choose another package.')
            return {
                'warning': {
                    'title': self.env._('Package too heavy!'),
                    'message': message,
                }
            }

    def _get_weight_per_package(self):
        weights_per_package = []
        for ml in self.move_line_ids:
            qty = ml.uom_id._compute_quantity(ml.quantity, ml.product_id.uom_id)
            if self.package_capacity:
                package_type_weight = self.package_type_id.base_weight if self.package_type_id else 0.0
                full_packages = int(qty / self.package_capacity)
                weights_per_package.extend([self.shipping_weight] * full_packages)
                if qty_last_package := qty % self.package_capacity:
                    weight_per_unit = (self.shipping_weight - package_type_weight) / self.package_capacity
                    weights_per_package.append(qty_last_package * weight_per_unit + package_type_weight)

        if not weights_per_package:
            weights_per_package = [self.shipping_weight]

        return weights_per_package

    def _get_put_in_pack_context(self):
        context = super()._get_put_in_pack_context()
        if not self.package_carrier_type:
            return context
        ctx = {**context, 'weights': self._get_weight_per_package()}
        if self.package_ids:
            ctx['weight'] = self.shipping_weight
        return ctx
