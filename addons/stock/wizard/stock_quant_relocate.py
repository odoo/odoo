# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from ast import literal_eval

from odoo import fields, models, api, Command
from odoo.exceptions import UserError
from odoo.tools import format_list


class StockQuantRelocate(models.TransientModel):
    _name = 'stock.quant.relocate'
    _description = 'Stock Quantity Relocation'

    quant_ids = fields.Many2many('stock.quant')
    company_id = fields.Many2one(related="quant_ids.company_id")
    dest_location_id = fields.Many2one('stock.location', ui_domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]")
    dest_package_id_domain = fields.Char(compute="_compute_dest_package_id_domain")
    dest_package_id = fields.Many2one('stock.package', ui_domain="dest_package_id_domain", compute="_compute_dest_package_id", store=True)
    message = fields.Text('Reason for relocation')
    is_partial_package = fields.Boolean(compute='_compute_is_partial_package')
    partial_package_names = fields.Char(compute="_compute_is_partial_package")
    is_multi_location = fields.Boolean(compute='_compute_is_multi_location')

    @api.depends('quant_ids')
    def _compute_is_partial_package(self):
        self.is_partial_package = False
        self.partial_package_names = ''
        for wizard in self:
            packages = wizard.quant_ids.package_id
            incomplete_packages = packages.filtered(lambda p: any(q not in wizard.quant_ids.ids for q in p.quant_ids.ids))
            if packages and incomplete_packages:
                wizard.is_partial_package = True
                wizard.partial_package_names = ', '.join(incomplete_packages.mapped('display_name'))

    @api.depends('dest_location_id', 'quant_ids')
    def _compute_is_multi_location(self):
        self.is_multi_location = False
        for wizard in self:
            if len(wizard.quant_ids.location_id) > 1 and not wizard.dest_location_id:
                wizard.is_multi_location = True

    @api.depends('dest_location_id', 'quant_ids')
    def _compute_dest_package_id_domain(self):
        for wizard in self:
            domain = ['|', ('company_id', '=', wizard.company_id.id), ('company_id', '=', False)]
            if wizard.dest_location_id:
                domain += ['|', ('location_id', '=', False), ('location_id', '=', wizard.dest_location_id.id)]
            elif len(wizard.quant_ids.location_id) == 1:
                domain += ['|', ('location_id', '=', False), ('location_id', '=', wizard.quant_ids.location_id.id)]
            wizard.dest_package_id_domain = domain

    @api.depends('dest_package_id_domain')
    def _compute_dest_package_id(self):
        for wizard in self:
            if wizard.dest_package_id and not wizard.dest_package_id.search_count([('id', '=', wizard.dest_package_id.id)] + literal_eval(wizard.dest_package_id_domain), limit=1):
                wizard.dest_package_id = False

    def action_relocate_quants(self):
        self.ensure_one()
        lot_ids = self.quant_ids.lot_id
        product_ids = self.quant_ids.product_id

        if not self.dest_location_id and not self.dest_package_id:
            return
        self.quant_ids.action_clear_inventory_quantity()

        if self.is_partial_package and not self.dest_package_id:
            quants_to_unpack = self.quant_ids.filtered(lambda q: not all(sub_q in self.quant_ids.ids for sub_q in q.package_id.quant_ids.ids))
            quants_to_unpack.move_quants(location_dest_id=self.dest_location_id, message=self.message, unpack=True)
            self.quant_ids -= quants_to_unpack
        self.quant_ids.move_quants(location_dest_id=self.dest_location_id, package_dest_id=self.dest_package_id, message=self.message)

        if self.env.context.get('default_lot_id', False) and len(lot_ids) == 1:
            return lot_ids.action_lot_open_quants()
        elif self.env.context.get('single_product', False) and len(product_ids) == 1:
            return product_ids.action_open_quants()
        return self.quant_ids.with_context(always_show_loc=1).action_view_quants()

    def action_request_quants_relocation(self):
        self.ensure_one()
        if not (self.dest_location_id or self.dest_package_id):
            return

        pickings = []
        quants = self.quant_ids.filtered(
            lambda q: q.location_id != self.dest_location_id or q.package_id != self.dest_package_id
        )
        if not quants:
            if self.env.user.has_group('stock.group_tracking_lot'):
                raise UserError(self.env._("Nothing to relocate: please check the selected quantities' locations and packages."))
            raise UserError(self.env._("Nothing to relocate: please check the selected quantities' locations."))
        warehouses = quants.location_id.warehouse_id | self.dest_location_id.warehouse_id
        fallback_whs = warehouses.filtered(lambda w: not w.int_type_id.active)
        fallback_types = {}
        if fallback_whs:
            picking_types_by_wh = self.env['stock.picking.type']._read_group(
                [
                    ('code', '=', 'internal'),
                    ('warehouse_id', 'in', fallback_whs.ids),
                    ('default_location_dest_id.warehouse_id', '!=', False),
                ],
                ['warehouse_id'],
                ['id:min']
            )
            fallback_types = {wh: self.env['stock.picking.type'].browse(pt_id) for wh, pt_id in picking_types_by_wh}
        # Iterate through the dictionary to create one picking per location
        quants_by_location = quants.grouped('location_id')
        for location, quants in quants_by_location.items():
            warehouse = location.warehouse_id or self.dest_location_id.warehouse_id
            picking_type = warehouse.int_type_id if warehouse.int_type_id.active else fallback_types.get(warehouse)
            if not picking_type:
                raise UserError(self.env._('You need to create an internal operation type for your warehouse.'))
            pickings.append(self._create_moves_and_picking(quants, location.id, picking_type))

        links = self._generate_links(pickings)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.env._('The transfer request has been created'),
                'message': format_list(self.env, ['%s' for _ in pickings]),
                'links': links,
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def _create_moves_and_picking(self, quants, source_location, picking_type):
        dest_location_id = self.dest_location_id.id or source_location
        moves = []
        quants_by_product = quants.grouped('product_id')
        for product, prod_quants in quants_by_product.items():
            move_vals = {
                'product_id': product.id,
                'product_uom_qty': sum(prod_quants.mapped('quantity')),
                'uom_id': prod_quants[0].uom_id.id,
                'location_id': source_location,
                'location_dest_id': dest_location_id,
            }

            move_lines = []
            for quant in prod_quants:
                move_lines.append(
                    Command.create({
                        'product_id': product.id,
                        'quantity': quant.quantity,
                        'uom_id': quant.uom_id.id,
                        'location_id': quant.location_id.id,
                        'location_dest_id': dest_location_id,
                        'company_id': quant.company_id.id,
                        'package_id': quant.package_id.id,
                        'result_package_id': self.dest_package_id.id,
                        'lot_id': quant.lot_id.id,
                    })
                )
            move_vals['move_line_ids'] = move_lines
            moves.append(Command.create(move_vals))

        if self.message:
            origin = self.env._("Relocation Request: %(message)s", message=self.message)
        else:
            origin = self.env._("Relocation Request")
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'origin': origin,
            'location_id': source_location,
            'location_dest_id': dest_location_id,
            'move_ids': moves,
        })
        picking.action_confirm()
        # Link move_line_ids to the picking
        picking.move_ids.move_line_ids.picking_id = picking
        return picking

    def _generate_links(self, pickings):
        links = []
        for picking in pickings:
            links.append({
                'label': picking.name,
                'url': f'/odoo/action-stock.stock_picking_action_picking_type/{picking.id}'
            })
        return links
