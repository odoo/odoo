# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class StockPutInPack(models.TransientModel):
    _name = 'stock.put.in.pack'
    _description = 'Put In Pack Wizard'

    location_dest_id = fields.Many2one('stock.location', 'Destination')
    move_line_ids = fields.Many2many('stock.move.line', string='Move lines')
    package_ids = fields.Many2many('stock.package', string='Packages')
    package_type_id = fields.Many2one('stock.package.type', 'Package Type', compute='_compute_package_type_id', store=True, readonly=False)
    result_package_id = fields.Many2one('stock.package', 'Package', compute='_compute_result_package_id', store=True, readonly=False)
    origin_package_ids = fields.Many2many('stock.package', compute='_compute_origin_package_ids')
    package_capacity = fields.Float('Package Size', compute='_compute_package_capacity', store=True, readonly=False)
    package_uom = fields.Char('Unit', compute='_compute_package_uom')
    show_package_capacity = fields.Boolean(compute='_compute_show_package_capacity')
    package_count = fields.Integer(compute='_compute_package_count')
    pack_in_pack_message = fields.Text(help="Pack-in-pack warning message", compute='_compute_pack_in_pack_message', readonly=True)

    @api.depends('move_line_ids')
    def _compute_package_type_id(self):
        self.package_type_id = None
        for wizard in self:
            if len(wizard.move_line_ids) == 1:
                move_line = wizard.move_line_ids[0]
                wizard.package_type_id = move_line.move_id.packaging_uom_id.package_type_id

    @api.depends('move_line_ids')
    def _compute_package_uom(self):
        self.package_uom = None
        for wizard in self:
            if len(wizard.move_line_ids) == 1:
                move_line = wizard.move_line_ids[0]
                wizard.package_uom = move_line.uom_id.name
    shipping_weight = fields.Float('Shipping Weight', compute='_compute_shipping_weight', store=True, readonly=False)

    def _compute_origin_package_ids(self):
        for wizard in self:
            packages = wizard.package_ids
            if wizard.move_line_ids:
                packages |= wizard.move_line_ids.result_package_id
            wizard.origin_package_ids = packages.parent_package_id

    @api.depends('package_type_id', 'result_package_id')
    def _compute_shipping_weight(self):
        for wizard in self:
            # Add package weights to shipping weight, package base weight is defined in package.type
            total_weight = wizard.package_type_id.base_weight or 0.0
            total_weight += sum(ml.quantity_product_uom * ml.product_id.weight for ml in wizard.move_line_ids)
            total_weight += wizard._get_packages_weight()
            wizard.shipping_weight = total_weight

    @api.onchange('package_type_id', 'result_package_id', 'shipping_weight')
    def _onchange_package_weight(self):
        package_type = self.package_type_id or self.result_package_id.package_type_id
        if package_type.max_weight and (self.move_line_ids | self.package_ids.move_line_ids)._origin._should_set_package():
            max_weight = package_type.max_weight + package_type.base_weight
            if self.shipping_weight > max_weight:
                if self.package_type_id:
                    message = self.env._("The weight of your package is higher than the maximum weight authorized for this package type. Please choose another package type.")
                else:
                    message = self.env._("The weight of your package is higher than the maximum weight authorized for its package type. Please choose another package.")
                return {
                    'warning': {
                        'type': 'dialog',
                        'title': self.env._("Package Too Heavy!"),
                        'message': message,
                    },
                }

    @api.depends('package_type_id')
    def _compute_result_package_id(self):
        for wizard in self:
            if wizard.package_type_id and wizard.result_package_id and wizard.result_package_id.package_type_id != wizard.package_type_id:
                wizard.result_package_id = False

    @api.depends('package_type_id', 'show_package_capacity')
    def _compute_package_capacity(self):
        # Recalculate package size to match the relative factor.
        for wizard in self:
            wizard.package_capacity = None

            if wizard.show_package_capacity:
                move_line = wizard.move_line_ids[0]
                # Set capacity as total quantity.
                wizard.package_capacity = move_line.quantity

                # If there is a package type linked to an UoM, set capacity as its relative factor.
                if wizard.package_type_id:
                    # Get the package type's UoM.
                    uom_id = self.env['uom.uom'].search([('package_type_id', '=', wizard.package_type_id.id)], limit=1)
                    if not uom_id or not move_line.uom_id:
                        continue
                    # Set capacity as relative factor.
                    wizard.package_capacity = uom_id._compute_quantity(1, move_line.uom_id, round=False)

    @api.depends('move_line_ids')
    def _compute_show_package_capacity(self):
        for wizard in self:
            wizard.show_package_capacity = len(wizard.move_line_ids) == 1

    @api.depends('package_count')
    def _compute_pack_in_pack_message(self):
        for wizard in self:
            if wizard.package_count == 1:
                wizard.pack_in_pack_message = self.env._(
                    "Are you sure you want to put %(package)s into another package?",
                    package=wizard.package_ids.name)
            else:
                wizard.pack_in_pack_message = self.env._(
                    "Are you sure you want to put the following packages into another package?")

    @api.depends('package_ids')
    def _compute_package_count(self):
        for wizard in self:
            wizard.package_count = len(wizard.package_ids)

    def action_put_in_pack(self):
        self.package_ids._check_nesting_package_type(self.result_package_id.package_type_id or self.package_type_id)
        if self.package_ids and self.env.context.get('confirm_pack_in_pack'):
            action = self.env["ir.actions.actions"]._for_xml_id("stock.action_pack_in_pack_wizard")
            action['res_id'] = self.id
            return action
        return self.with_context(self._get_put_in_pack_context())._put_in_pack()

    def _put_in_pack(self):
        if self.package_ids:
            return self.package_ids.action_put_in_pack(package_id=self.result_package_id.id, package_type_id=self.package_type_id.id)
        return self.move_line_ids.action_put_in_pack(
            package_id=self.result_package_id.id,
            package_type_id=self.package_type_id.id,
            package_capacity=self.package_capacity,
        )

    def _get_packages_weight(self):
        pickings = self.env['stock.picking'].browse(self.env.context.get('picking_ids') or self.env.context.get('active_ids'))
        packages = self.result_package_id._origin | self.package_ids._origin
        return sum(package._get_projected_weight(pickings) for package in packages)

    def _get_put_in_pack_context(self):
        return {
            **self.env.context,
            'from_package_wizard': True,
        }
