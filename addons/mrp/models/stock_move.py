# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from markupsafe import Markup

from odoo import _, api, Command, fields, models
from odoo.tools import OrderedSet, float_is_zero
from odoo.exceptions import ValidationError


# To change a scrap move of a component without changing its quantity to consume, procuring it, nor its state
SCRAP_MOVE_WRITE_CONTEXT = {
    'skip_scrap_demand_update': True,
    'no_procurement': True,
    'preserve_state': True,
    'do_not_unreserve': True,
}


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        if self.env.context.get('default_raw_material_production_id') or self.env.context.get('default_production_id'):
            production_id = self.env['mrp.production'].browse(self.env.context.get('default_raw_material_production_id') or self.env.context.get('default_production_id'))

            if production_id.state not in ('draft', 'cancel') and 'state' not in defaults:
                if production_id.state != 'done':
                    defaults['state'] = 'draft'
                else:
                    defaults['state'] = 'done'
                    defaults['additional'] = True
                defaults['product_uom_qty'] = 0.0
            elif production_id.state == 'draft':
                defaults['reference_ids'] = production_id.reference_ids.ids
                defaults['reference'] = production_id.name
        return defaults

    created_production_id = fields.Many2one('mrp.production', 'Created Production Order', check_company=True, index=True)
    production_id = fields.Many2one(
        'mrp.production', 'Production Order for finished products', check_company=True, index='btree_not_null', ondelete="cascade")
    raw_material_production_id = fields.Many2one(
        'mrp.production', 'Production Order for components', check_company=True, index='btree_not_null', ondelete="cascade")
    production_group_id = fields.Many2one(
        'mrp.production.group', 'Used for Productions')
    unbuild_id = fields.Many2one(
        'mrp.unbuild', 'Disassembly Order', check_company=True, index='btree_not_null')
    consume_unbuild_id = fields.Many2one(
        'mrp.unbuild', 'Consumed Disassembly Order', check_company=True, index='btree_not_null')
    allowed_operation_ids = fields.One2many(
        'mrp.routing.workcenter', related='raw_material_production_id.bom_id.operation_ids')
    operation_id = fields.Many2one(
        'mrp.routing.workcenter', 'Operation To Consume', check_company=True,
        ui_domain="[('id', 'in', allowed_operation_ids)]")
    workorder_id = fields.Many2one(
        'mrp.workorder', 'Work Order To Consume', copy=False, check_company=True, index='btree_not_null')
    # Quantities to process, in normalized UoMs
    bom_line_id = fields.Many2one('mrp.bom.line', 'BoM Line', check_company=True)
    byproduct_id = fields.Many2one(
        'mrp.bom.byproduct', 'By-products', check_company=True,
        help="By-product line that generated the move in a manufacturing order")
    unit_factor = fields.Float('Unit Factor', compute='_compute_unit_factor', store=True,
        init_storage=lambda self: self.env.cr.execute("UPDATE stock_move SET unit_factor = 1 WHERE unit_factor IS NULL"))
    should_consume_qty = fields.Float('Quantity To Consume', compute='_compute_should_consume_qty', digits='Product Unit')
    scrap_qty = fields.Float(
        'Scrap', digits='Product Unit', compute='_compute_scrap_qty', readonly=False, store=True,
        init_storage=lambda model: None,  # existing moves have no scrap, don't compute it for all of them
        help="Part of the quantity to consume of this component that is lost as scrap.")
    is_expected_scrap = fields.Boolean(
        'Is Expected Scrap',
        help='Technical field to check whether scrap was created from BoM expected scrap.',
    )
    without_scrap_qty = fields.Float('Without Scrap', compute='_compute_without_scrap_qty', digits='Product Unit', help="Quantity to consume without scrap.")
    scrap_move_ids = fields.One2many(
        'stock.move', 'scrap_component_move_id', 'Scrap Moves', readonly=True, copy=False,
        help="Scrap moves of this component. Their total quantity is the scrap of the component once it is confirmed.")
    scrap_component_move_id = fields.Many2one(
        'stock.move', 'Component Scrap Move', readonly=True, copy=False, index='btree_not_null',
        help="Component of a manufacturing order of which this move scraps a part.")
    cost_share = fields.Float(
        "Cost Share (%)", digits=0,
        help="The percentage of the final production cost for this by-product. The total of all by-products' cost share must be smaller or equal to 100.")
    product_qty_available = fields.Float('Product On Hand Quantity', related='product_id.qty_available', depends=['product_id'])
    product_virtual_available = fields.Float('Product Forecasted Quantity', related='product_id.virtual_available', depends=['product_id'])

    @api.depends('product_id.bom_ids', 'product_id.bom_ids.uom_id')
    def _compute_allowed_uom_ids(self):
        super()._compute_allowed_uom_ids()
        for move in self:
            move.allowed_uom_ids |= move.product_id.bom_ids.uom_id

    @api.depends('production_id')
    def _compute_packaging_uom_id(self):
        super()._compute_packaging_uom_id()
        for move in self:
            if move.production_id:
                move.packaging_uom_id = move.production_id.uom_id

    @api.depends('raw_material_production_id.location_src_id', 'production_id.location_src_id', 'product_id')
    def _compute_location_id(self):
        ids_to_super = set()
        for move in self:
            if move.is_scrap:
                production = move.production_id
                if production and move.product_id and not move.id:
                    if move.product_id in production.move_finished_ids.product_id:
                        move.location_id = production.location_dest_id
                    else:
                        move.location_id = production.location_src_id
                elif move.id or not move.location_id:
                    ids_to_super.add(move.id)
            elif move.production_id:
                move.location_id = move.product_id.with_company(move.company_id).property_stock_production.id
            elif move.raw_material_production_id:
                move.location_id = move.raw_material_production_id.location_src_id
            else:
                ids_to_super.add(move.id)
        return super(StockMove, self.browse(ids_to_super))._compute_location_id()

    @api.depends('raw_material_production_id.location_dest_id', 'production_id.location_dest_id')
    def _compute_location_dest_id(self):
        ids_to_super = set()
        for move in self:
            if move.is_scrap or (not move.production_id and not move.raw_material_production_id):
                ids_to_super.add(move.id)
                continue
            if move.production_id:
                move.location_dest_id = move.production_id.location_dest_id
            elif move.raw_material_production_id:
                move.location_dest_id = move.product_id.with_company(move.company_id).property_stock_production.id
        return super(StockMove, self.browse(ids_to_super))._compute_location_dest_id()

    @api.depends('bom_line_id')
    def _compute_description_picking(self):
        super()._compute_description_picking()
        bom_line_description = {}
        for bom in self.bom_line_id.bom_id:
            if bom.type != 'phantom':
                continue
            # mapped('id') to keep NewId
            line_ids = self.bom_line_id.filtered(lambda line: line.bom_id == bom).mapped('id')
            total = len(line_ids)
            for i, line_id in enumerate(line_ids):
                bom_line_description[line_id] = '%s - %d/%d' % (bom.display_name, i + 1, total)

        for move in self:
            if not move.description_picking_manual and move.bom_line_id.id in bom_line_description:
                if move.description_picking == move.product_id.display_name:
                    move.description_picking = ''
                move.description_picking += ('\n' if move.description_picking else '') + bom_line_description.get(move.bom_line_id.id)

    @api.depends('raw_material_production_id.priority')
    def _compute_priority(self):
        super()._compute_priority()
        for move in self:
            move.priority = move.raw_material_production_id.priority or move.priority or '0'

    @api.depends('raw_material_production_id.picking_type_id', 'production_id.picking_type_id')
    def _compute_picking_type_id(self):
        super()._compute_picking_type_id()
        for move in self:
            if move.raw_material_production_id or move.production_id:
                move.picking_type_id = (move.raw_material_production_id or move.production_id).picking_type_id

    @api.depends('raw_material_production_id.is_locked', 'production_id.is_locked')
    def _compute_is_locked(self):
        super(StockMove, self)._compute_is_locked()
        for move in self:
            if move.raw_material_production_id:
                move.is_locked = move.raw_material_production_id.is_locked
            if move.production_id:
                move.is_locked = move.production_id.is_locked

    @api.depends('product_uom_qty',
        'raw_material_production_id', 'raw_material_production_id.product_qty', 'raw_material_production_id.qty_produced',
        'production_id', 'production_id.product_qty', 'production_id.qty_produced')
    def _compute_unit_factor(self):
        for move in self:
            mo = move.raw_material_production_id or move.production_id
            if mo:
                move.unit_factor = move.product_uom_qty / ((mo.product_qty - mo.qty_produced) or 1)
            else:
                move.unit_factor = 1.0

    @api.depends('raw_material_production_id', 'raw_material_production_id.name', 'production_id', 'production_id.name', 'unbuild_id', 'unbuild_id.name')
    def _compute_reference(self):
        moves_with_reference = self.env['stock.move']
        for move in self:
            if move.raw_material_production_id and move.raw_material_production_id.name:
                move.reference = move.raw_material_production_id.name
                moves_with_reference |= move
            if move.production_id and move.production_id.name:
                move.reference = move.production_id.name
                moves_with_reference |= move
            if move.unbuild_id and move.unbuild_id.name:
                move.reference = move.unbuild_id.name
                moves_with_reference |= move
        super(StockMove, self - moves_with_reference)._compute_reference()

    @api.depends('uom_id', 'scrap_move_ids.state', 'scrap_move_ids.quantity', 'scrap_move_ids.uom_id')
    def _compute_scrap_qty(self):
        for move in self:
            if move.state in ('draft', 'cancel'):
                continue

            move.scrap_qty = sum(
                scrap.uom_id._compute_quantity(scrap.quantity, move.uom_id)
                for scrap in move.scrap_move_ids if scrap.state != 'cancel'
            )

    @api.depends('product_uom_qty')
    def _compute_without_scrap_qty(self):
        for move in self:
            move.without_scrap_qty = move.product_uom_qty - move.scrap_qty

    @api.onchange('scrap_qty')
    def _onchange_scrap_qty(self):
        self.product_uom_qty = self.without_scrap_qty + self.scrap_qty

    def _set_references(self):
        super()._set_references()
        for move in self:
            if move.reference_ids:
                continue
            production = move.raw_material_production_id or move.production_id
            if production:
                move.reference_ids = [Command.set(production.reference_ids.ids)]

    @api.depends('raw_material_production_id.qty_producing', 'product_uom_qty', 'uom_id')
    def _compute_should_consume_qty(self):
        for move in self:
            mo = move.raw_material_production_id
            if not mo or not move.uom_id:
                move.should_consume_qty = 0
                continue
            move.should_consume_qty = move.uom_id.round((mo.qty_producing - mo.qty_produced) * move.unit_factor)

    @api.depends('byproduct_id')
    def _compute_show_info(self):
        super()._compute_show_info()
        byproduct_moves = self.filtered(lambda m: m.byproduct_id or m in self.production_id.move_finished_ids)
        byproduct_moves.show_quant = False
        byproduct_moves.show_lots_m2o = True

    @api.depends('picking_type_id.use_create_components_lots')
    def _compute_display_assign_serial(self):
        super()._compute_display_assign_serial()
        for move in self:
            if move.display_import_lot \
                    and move.raw_material_production_id \
                    and not move.raw_material_production_id.picking_type_id.use_create_components_lots:
                move.display_import_lot = False
                move.display_assign_serial = False

    @api.onchange('product_uom_qty', 'uom_id')
    def _onchange_product_uom_qty(self):
        if self.uom_id and self.raw_material_production_id \
            and (self.has_tracking not in ['lot', 'serial']) \
            and self.state not in ('draft', 'cancel', 'done') and not self.picked:
            mo = self.raw_material_production_id
            new_qty = self.uom_id.round((mo.qty_producing - mo.qty_produced) * self.unit_factor)
            self.env = self.env(context=dict(self.env.context, skip_mark_picked=True))
            self.quantity = new_qty

    @api.onchange('quantity')
    def _onchange_quantity(self):
        if (self.raw_material_production_id and self.uom_id
            and not self.env.context.get('skip_mark_picked')
            and (self.uom_id.compare(self.product_uom_qty, self.quantity)
                 or self.uom_id.compare(self._origin.quantity, self.quantity))):
            self.picked = True

    @api.constrains('quantity', 'raw_material_production_id')
    def _check_negative_quantity(self):
        for move in self:
            if move.raw_material_production_id and move.uom_id.compare(move.quantity, 0) < 0:
                raise ValidationError(_("Please enter a positive quantity."))

    @api.model_create_multi
    def create(self, vals_list):
        """ Enforce consistent values (i.e. match _get_move_raw_values/_get_move_finished_values) for:
        - Manually added components/byproducts specifically values we can't set via view with "default_"
        - Moves from a copied MO
        - Backorders
        """
        if self.env.context.get('force_move_picked'):
            for vals in vals_list:
                vals['picked'] = True
        mo_id_to_mo = defaultdict(lambda: self.env['mrp.production'])
        product_id_to_product = defaultdict(lambda: self.env['product.product'])
        for values in vals_list:
            mo_id = values.get('raw_material_production_id', False) or values.get('production_id', False)
            location_dest = self.env['stock.location'].browse(values.get('location_dest_id'))
            if mo_id and location_dest.usage != 'inventory':
                mo = mo_id_to_mo[mo_id]
                if not mo:
                    mo = mo.browse(mo_id)
                    mo_id_to_mo[mo_id] = mo
                values['origin'] = mo._get_origin()
                values['propagate_cancel'] = mo.propagate_cancel
                values['reference_ids'] = mo.reference_ids.ids
                values['production_group_id'] = mo.production_group_id.id
                if values.get('raw_material_production_id', False):
                    product = product_id_to_product[values['product_id']]
                    if not product:
                        product = product.browse(values['product_id'])
                    product_id_to_product[values['product_id']] = product
                    values['location_dest_id'] = mo.production_location_id.id
                    if not values.get('location_id'):
                        values['location_id'] = mo.location_src_id.id
                    values['warehouse_id'] = self.env['stock.location'].browse(values['location_id']).warehouse_id.id
                    if mo.state in ('progress', 'to_close', 'done') and mo.qty_producing > 0:
                        values['picked'] = True
                    if mo.state == 'done':
                        values['state'] = 'done'
                        values['date'] = mo.date_finished
                    continue
                # produced products + byproducts
                values['location_id'] = mo.production_location_id.id
                values['date'] = mo.date_finished
                values['date_deadline'] = mo.date_deadline
                if not values.get('location_dest_id'):
                    values['location_dest_id'] = mo.location_dest_id.id
                if not values.get('forecasted_location_id'):
                    warehouse = mo.location_dest_id.warehouse_id
                    if warehouse.sam_loc_id and mo.location_dest_id._child_of(warehouse.sam_loc_id):
                        # in 3 steps, the finished product is pushed afterwards
                        sam_rule = warehouse.pbm_route_id.rule_ids.filtered(lambda r: r.picking_type_id == warehouse.sam_type_id)[:1]
                        values['forecasted_location_id'] = sam_rule.location_dest_id.id or mo.location_dest_id.id
                    else:
                        values['forecasted_location_id'] = mo.location_dest_id.id
        # get previous scrap quantities to update product_uom_qty after the new ones are linked
        scrap_qties = self.browse({
            vals['scrap_component_move_id'] for vals in vals_list if vals.get('scrap_component_move_id')
        })._get_scrap_qties()
        moves = super().create(vals_list)
        self._update_demand_from_scrap(scrap_qties)
        # components created with a scrap on a running MO, e.g. the ones of a backorder
        moves.filtered(lambda m: m.raw_material_production_id and m.scrap_qty)._create_expected_scrap_moves()
        return moves

    def write(self, vals):
        # the scrap of the components of these scrap moves, before this change
        scrap_qties = (
            self.scrap_component_move_id | self.browse(vals.get('scrap_component_move_id') or [])
        )._get_scrap_qties()
        moves_to_update = False
        if self.env.context.get('force_move_picked') and 'quantity' in vals:
            moves_to_update = self.filtered(lambda move: move.uom_id.compare(move.quantity, vals['quantity']))
        if 'product_uom_qty' in vals and 'move_line_ids' in vals:
            # first update lines then product_uom_qty as the later will unreserve
            # so possibly unlink lines
            move_line_vals = vals.pop('move_line_ids')
            super().write({'move_line_ids': move_line_vals})
        old_demand = {move.id: move.product_uom_qty for move in self}
        res = super().write(vals)
        self._update_demand_from_scrap(scrap_qties)
        if moves_to_update:
            moves_to_update.write({'picked': True})
        if 'product_uom_qty' in vals and not self.env.context.get('no_procurement', False):
            # when updating consumed qty need to update related pickings
            # context no_procurement means we don't want the qty update to modify stock i.e create new pickings
            # ex. when spliting MO to backorders we don't want to move qty from pre prod to stock in 2/3 step config
            self.filtered(lambda m: m.raw_material_production_id.state in ('confirmed', 'progress', 'to_close'))._run_procurement(old_demand)
        if vals.get('date_deadline'):
            for production in self.production_id:
                deadline = min(production.move_finished_ids.filtered('date_deadline').mapped('date_deadline'), default=False)
                if deadline and production.date_deadline != deadline:
                    production.date_deadline = deadline
        return res

    def unlink(self):
        scrap_qties = self.scrap_component_move_id._get_scrap_qties()
        res = super().unlink()
        self._update_demand_from_scrap(scrap_qties)
        return res

    def _get_scrap_qties(self):
        """ Snapshot of the scrap of these components, to update their quantity to consume by as much
        as their scrap changes (see `_update_demand_from_scrap`). """
        if self.env.context.get('skip_scrap_demand_update'):
            return {}
        return {move: move.scrap_qty for move in self}

    @api.model
    def _update_demand_from_scrap(self, old_scrap_qties):
        """ Change the quantity to consume of the components by as much as their scrap changed since
        `old_scrap_qties`, so that their quantity without scrap doesn't change.
        In draft, the onchange of the scrap does it instead. """
        for move, old_scrap_qty in old_scrap_qties.items():
            if not move.exists() or move.state in ('draft', 'done', 'cancel') \
                    or move.raw_material_production_id.state not in ('confirmed', 'progress', 'to_close'):
                continue
            delta = move.scrap_qty - old_scrap_qty
            if not move.uom_id.is_zero(delta):
                move.product_uom_qty += delta

    def _get_expected_scrap_qty(self):
        """ Quantity of this component expected to be scrapped and not scrapped yet, in its unit. """
        self.ensure_one()
        if self.state == 'draft':
            return self.scrap_qty
        return sum(
            scrap.uom_id._compute_quantity(scrap.quantity, self.uom_id)
            for scrap in self.scrap_move_ids if scrap.is_expected_scrap and scrap.state not in ('done', 'cancel')
        )

    def _set_expected_scrap_qty(self, quantity):
        """ Set the quantity of this component expected to be scrapped: on the move itself while it's draft,
        on its open expected scrap move otherwise. It doesn't change the quantity to consume. """
        self.ensure_one()
        if self.state == 'draft':
            if self.uom_id.compare(self.scrap_qty, quantity):
                self.scrap_qty = quantity
            return
        if self.state in ('done', 'cancel'):
            return
        scrap_move = self.scrap_move_ids.filtered(lambda m: m.is_expected_scrap and m.state not in ('done', 'cancel'))
        if self.uom_id.is_zero(quantity):
            scrap_move.with_context(skip_scrap_demand_update=True)._action_cancel_expected_scrap()
        elif scrap_move:
            scrap_move.with_context(**SCRAP_MOVE_WRITE_CONTEXT).write({
                'uom_id': self.uom_id.id,
                'product_uom_qty': quantity,
                'quantity': quantity,
            })
        elif self.raw_material_production_id.state in ('confirmed', 'progress', 'to_close'):
            scrap_move_vals = self._prepare_expected_scrap_move_vals()
            scrap_move_vals['product_uom_qty'] = quantity
            scrap_move_vals['quantity'] = quantity
            self.env['stock.move'].with_context(skip_scrap_demand_update=True).create(scrap_move_vals)

    def _prepare_expected_scrap_move_vals(self):
        self.ensure_one()
        production = self.raw_material_production_id
        return {
            'is_scrap': True,
            'product_id': self.product_id.id,
            'uom_id': self.uom_id.id,
            'product_uom_qty': self.scrap_qty,
            'quantity': self.scrap_qty,
            'location_id': self.location_dest_id.id,
            'location_dest_id': production.company_id.scrap_location_id.id,
            'raw_material_production_id': production.id,
            'company_id': self.company_id.id,
            'origin': production.name,
            'is_expected_scrap': True,
            'scrap_component_move_id': self.id,
        }

    def _create_expected_scrap_moves(self):
        """ Create the draft expected scrap move of the components with a scrap once their MO is confirmed.
        It is validated with its component when the MO is done. """
        moves = self.filtered(lambda m: not m.is_scrap and m.state not in ('done', 'cancel')
                              and m.raw_material_production_id.state in ('confirmed', 'progress', 'to_close')
                              and not m.scrap_move_ids and not m.uom_id.is_zero(m.scrap_qty))
        if moves:
            self.env['stock.move'].create([move._prepare_expected_scrap_move_vals() for move in moves])

    def _action_expected_scrap_done(self):
        """ Validate the expected scrap of the consumed components along with them. """
        scrap_moves = self.scrap_move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
        for scrap_move in scrap_moves:
            scrap_move._action_scrap()
        scrap_moves.filtered(lambda m: m.state == 'done')._post_expected_scrap_message()

    def _action_cancel_expected_scrap(self):
        """ Cancel these scrap moves. All of them, as they are all validated with their component. """
        scrap_moves = self.filtered(lambda m: m.state not in ('done', 'cancel'))
        if not scrap_moves:
            return
        scrap_moves.with_context(skip_mo_check=True)._action_cancel()
        scrap_moves._post_expected_scrap_message(status='cancel')

    def _action_reset_expected_scrap(self):
        """ Reverse the validated expected scrap moves and set them back to draft. """
        scrap_moves = self.filtered(lambda m: m.state == 'done' and m.is_expected_scrap)
        if not scrap_moves:
            return
        scrap_moves._action_reset_to_progress()
        scrap_moves.write({'state': 'draft', 'picked': False})
        scrap_moves._post_expected_scrap_message(status='reset')

    def _post_expected_scrap_message(self, status='done'):
        """
        Log in the chatter of their MO that these expected scrap moves were validated,
        cancelled or reverted automatically.
        """
        messages = {
            'done': self.env._('%(quantity)s %(uom)s of %(product)s scrapped automatically (expected process loss).'),
            'cancel': self.env._('Expected scrap of %(quantity)s %(uom)s of %(product)s cancelled.'),
            'reset': self.env._('Expected scrap of %(quantity)s %(uom)s of %(product)s reverted and set back to draft.'),
        }
        for production, scrap_moves in self.grouped('raw_material_production_id').items():
            if not production:
                continue
            lines = [
                messages[status] % {
                    'quantity': scrap_move.product_uom_qty,
                    'uom': scrap_move.uom_id.name,
                    'product': scrap_move.product_id.display_name,
                }
                for scrap_move in scrap_moves
            ]
            production.message_post(body=Markup('<br/>').join(lines))

    def _run_procurement(self, old_qties=False):
        procurements = []
        old_qties = old_qties or {}
        to_assign = self.env['stock.move']
        proc_move = set()
        self._adjust_procure_method()
        for move in self:
            if move.uom_id.compare(move.product_uom_qty - old_qties.get(move.id, 0), 0) < 0\
                    and move.procure_method == 'make_to_order'\
                    and move.move_orig_ids and all(m.state == 'done' for m in move.move_orig_ids):
                continue
            if move.uom_id.compare(move.product_uom_qty, 0) > 0:
                if move._should_assign_at_confirm():
                    to_assign |= move
            proc_move.add(move.id)

        # Save quantity on each move before assignment
        before_assign_qties = {move.id: move.quantity for move in to_assign}
        to_assign._action_assign()
        # Compute the delta (newly assigned quantity) per move
        delta_qties = {move.id: (move.quantity - before_assign_qties.get(move.id, 0)) if move.product_id.is_storable else 0 for move in to_assign}

        proc_move = self.browse(proc_move)
        for move in proc_move:
            if move.procure_method == 'make_to_order' or move.rule_id.procure_method == 'mts_else_mto':
                procurement_qty = move.product_uom_qty - old_qties.get(move.id, 0) - delta_qties.get(move.id, 0)
                if move.move_orig_ids:
                    possible_reduceable_qty = -sum(move.move_orig_ids.filtered(lambda m: m.state not in ('done', 'cancel') and m.product_uom_qty).mapped('product_uom_qty'))
                    procurement_qty = max(procurement_qty, possible_reduceable_qty)
                values = move._prepare_procurement_values()
                procurements.append(self.env['stock.rule'].Procurement(
                    move.product_id, procurement_qty, move.uom_id,
                    move.location_id, move.reference, move.origin, move.company_id, values))

        if procurements:
            self.env['stock.rule'].run(procurements)

    def _do_unreserve(self):
        # Moves with a quantity should be protected from unreservation (similar to picked).
        # This override is to do that for moves which got updated from updating qty_producing as
        # they are not marked as picked any more
        if not self.env.context.get('skip_mo_check'):
            protected = self.filtered(
                lambda m: m.raw_material_production_id
                and not m.picked
                and m.quantity
                and m.raw_material_production_id.qty_producing > 0
            )
            return super(StockMove, self - protected)._do_unreserve()
        return super()._do_unreserve()

    def _action_assign(self, force_qty=False):
        # Moves with a quantity should be protected from re-assignation (similar to picked).
        # This override is to do that for moves which got updated from updating qty_producing as
        # they are not marked as picked any more
        if not self.env.context.get('skip_mo_check'):
            protected = self.filtered(
                lambda m: m.raw_material_production_id
                and not m.picked
                and m.quantity
                and m.raw_material_production_id.qty_producing > 0
            )
            res = super(StockMove, self - protected)._action_assign(force_qty=force_qty)
        else:
            res = super()._action_assign(force_qty=force_qty)
        for move in self.filtered(lambda x: x.production_id or x.raw_material_production_id):
            if move.move_line_ids:
                move.move_line_ids.write({'production_id': move.raw_material_production_id.id,
                                               'workorder_id': move.workorder_id.id,})
        return res

    def _action_confirm(self, merge=True, merge_into=False, create_proc=True):
        moves = self.action_explode()
        merge_into = merge_into and merge_into.action_explode()
        # we go further with the list of ids potentially changed by action_explode
        return super(StockMove, moves)._action_confirm(merge=merge, merge_into=merge_into, create_proc=create_proc)

    def _action_done(self, cancel_backorder=False):
        # explode kit moves that avoided the action_explode of any confirmation process
        moves_to_explode = self.filtered(lambda m: m.product_id.is_kits and m.state not in ('draft', 'cancel'))
        exploded_moves = moves_to_explode.action_explode()
        moves = (self - moves_to_explode) | exploded_moves
        return super(StockMove, moves)._action_done(cancel_backorder)

    def _action_scrap(self):
        self.ensure_one()
        production = self.production_id
        if production and production.state not in ('done', 'cancel') and self.product_id in production.move_finished_ids.product_id:
            self.write(self._prepare_scrap_move_vals())
            return self
        return super()._action_scrap()

    def _should_bypass_reservation(self, forced_location=False):
        return super()._should_bypass_reservation(forced_location) or self.product_id.with_company(self.company_id).is_kits

    def action_explode(self):
        """ Explodes pickings """
        # in order to explode a move, we must have a picking_type_id on that move because otherwise the move
        # won't be assigned to a picking and it would be weird to explode a move into several if they aren't
        # all grouped in the same picking.
        moves_ids_to_return = OrderedSet()
        moves_ids_to_unlink = OrderedSet()
        phantom_moves_vals_list = []
        for move in self:
            if (not move.picking_type_id and not (move.is_scrap or self.env.context.get('skip_picking_assignation'))) or (move.production_id and move.production_id.product_id == move.product_id):
                moves_ids_to_return.add(move.id)
                continue
            bom = self.env['mrp.bom'].sudo()._bom_find(move.product_id, company_id=move.company_id.id, bom_type='phantom')[move.product_id]
            if not bom:
                moves_ids_to_return.add(move.id)
                continue
            if move.uom_id.is_zero(move.product_uom_qty):
                factor = move.uom_id._compute_quantity(move.quantity, bom.uom_id) / bom.product_qty
            else:
                factor = move.uom_id._compute_quantity(move.product_uom_qty, bom.uom_id) / bom.product_qty
            _dummy, lines = bom.sudo().explode(move.product_id, factor, picking_type=bom.picking_type_id, never_attribute_values=move.never_product_template_attribute_value_ids)
            phantom_moves_vals_list += move._generate_all_phantom_moves(lines)
            # delete the move with original product which is not relevant anymore
            moves_ids_to_unlink.add(move.id)

        if phantom_moves_vals_list:
            phantom_moves = self.env['stock.move'].create(phantom_moves_vals_list)
            phantom_moves._adjust_procure_method()
            moves_ids_to_return |= phantom_moves.action_explode().ids
        move_to_unlink = self.env['stock.move'].browse(moves_ids_to_unlink).sudo()
        move_to_unlink.quantity = 0
        move_to_unlink._action_cancel()
        move_to_unlink.unlink()
        return self.env['stock.move'].browse(moves_ids_to_return)

    def action_show_details(self):
        self.ensure_one()
        action = super().action_show_details()
        if self.raw_material_production_id:
            action['name'] = _("Components")
            action['context']['show_destination_location'] = False
            action['context']['force_move_picked'] = True
            action['context']['active_mo_id'] = self.raw_material_production_id.id
        elif self.production_id:
            action['name'] = _("Move Byproduct")
            action['context']['show_source_location'] = False
            action['context']['show_reserved_quantity'] = False
        return action

    def action_add_from_catalog_raw(self):
        mo = self.env['mrp.production'].browse(self.env.context.get('order_id'))
        return mo.with_context(child_field='move_raw_ids').action_add_from_catalog()

    def action_add_from_catalog_byproduct(self):
        mo = self.env['mrp.production'].browse(self.env.context.get('order_id'))
        return mo.with_context(child_field='move_byproduct_ids').action_add_from_catalog()

    def action_add_from_catalog_wo(self):
        workorder = self.env['mrp.workorder'].browse(self.env.context.get('order_id'))
        return workorder.with_context(child_field='move_raw_ids').action_add_from_catalog()

    def _action_cancel(self):
        scrap_moves = self.scrap_move_ids
        scrap_qties = self.scrap_component_move_id._get_scrap_qties()
        res = super(StockMove, self.with_context(skip_scrap_demand_update=True))._action_cancel()
        self._update_demand_from_scrap(scrap_qties)
        scrap_moves._action_cancel_expected_scrap()
        if not 'skip_mo_check' in self.env.context:
            mo_to_cancel = self.mapped('raw_material_production_id').filtered(lambda p: all(m.state == 'cancel' for m in p.move_raw_ids))
            if mo_to_cancel:
                mo_to_cancel.action_cancel()
        return res

    def _action_reset_to_progress(self):
        super()._action_reset_to_progress()
        self.filtered(lambda m: m.raw_material_production_id).picked = True

    def _log_cancel_activity(self):
        super()._log_cancel_activity()
        if not self:
            return

        def _render_note_exception_cancel_dest(moves):
            values = {
                'origin_moves': moves,
                'origin_picking': moves.picking_id[0],
                'moves_information': ((move, (0.0, move.product_qty)) for move in moves),
            }
            return self.env['ir.qweb']._render('stock.exception_on_picking', values)

        cancelled_ids = set(self.ids)
        impacted_origins = self.move_orig_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
        documents = {}
        for move in impacted_origins:
            production = move.production_id
            if not production:
                continue
            cancelled_dests = move.move_dest_ids.filtered(lambda m: m.id in cancelled_ids)
            if not cancelled_dests.picking_id:
                continue
            documents[move.production_id, move.production_id.user_id or self.env.user] = cancelled_dests
        return self.env['stock.picking']._log_activity(_render_note_exception_cancel_dest, documents)

    def _prepare_move_split_vals(self, qty):
        defaults = super()._prepare_move_split_vals(qty)
        defaults['workorder_id'] = False
        return defaults

    def _prepare_procurement_origin(self):
        self.ensure_one()
        if self.raw_material_production_id and self._should_use_production_origin():
            return self.origin
        return super()._prepare_procurement_origin()

    def _should_use_production_origin(self):
        return True

    def _prepare_phantom_move_values(self, bom_line, product_qty, quantity_done):
        return {
            'picking_id': self.picking_id.id if self.picking_id else False,
            'product_id': bom_line.product_id.id,
            'uom_id': bom_line.uom_id.id,
            'product_uom_qty': product_qty,
            'quantity': quantity_done,
            'picked': self.picked,
            'bom_line_id': bom_line.id,
            'description_picking': self.product_id.display_name,
        }

    def _generate_all_phantom_moves(self, exploded_lines_data):
        self.ensure_one()
        phantom_moves_vals_list = []
        for bom_line, line_data in exploded_lines_data:
            if self.uom_id.is_zero(self.product_uom_qty) or self.env.context.get('is_scrap'):
                vals = self._generate_move_phantom(bom_line, 0, line_data['qty'])
            else:
                vals = self._generate_move_phantom(bom_line, line_data['qty'], 0)
            for val in vals:
                val['cost_share'] = line_data.get('line_cost_share', 0.0)
            phantom_moves_vals_list += vals
        return phantom_moves_vals_list

    def _generate_move_phantom(self, bom_line, product_qty, quantity_done):
        vals = []
        if bom_line.product_id.type == 'consu':
            vals = self.copy_data(default=self._prepare_phantom_move_values(bom_line, product_qty, quantity_done))
            if self.state == 'assigned':
                for v in vals:
                    v['state'] = 'assigned'
        return vals

    def _is_consuming(self):
        return super()._is_consuming() or self.picking_type_id.code == 'mrp_operation'

    def _get_quantity_to_assign(self):
        res = super()._get_quantity_to_assign()
        if self.raw_material_production_id and self.raw_material_production_id.qty_producing:
            return self.uom_id._compute_quantity(self.should_consume_qty, self.product_id.uom_id)
        return res

    def _get_backorder_move_vals(self):
        self.ensure_one()
        return {
            'state': 'draft' if self.state == 'draft' else 'confirmed',
            'reservation_date': self.reservation_date,
            'date_deadline': self.date_deadline,
            'move_orig_ids': [Command.link(m.id) for m in self.mapped('move_orig_ids')],
            'move_dest_ids': [Command.link(m.id) for m in self.mapped('move_dest_ids')],
            'procure_method': self.procure_method,
        }

    def _get_source_document(self):
        res = super()._get_source_document()
        return res or self.production_id or self.raw_material_production_id

    def _get_upstream_documents_and_responsibles(self, visited):
        if self.production_id and self.production_id.state not in ('done', 'cancel'):
            return [(self.production_id, self.production_id.user_id or self.env.user, visited)]
        else:
            return super(StockMove, self)._get_upstream_documents_and_responsibles(visited)

    def _delay_alert_get_documents(self):
        res = super(StockMove, self)._delay_alert_get_documents()
        productions = self.raw_material_production_id | self.production_id
        return res + list(productions)

    def _should_be_assigned(self):
        res = super(StockMove, self)._should_be_assigned()
        return bool(res and not (self.production_id or self.raw_material_production_id))

    def _should_bypass_set_qty_producing(self):
        if self.state in ('done', 'cancel'):
            return True
        # Do not update extra product quantities
        return self.uom_id.is_zero(self.product_uom_qty)

    def _prepare_move_line_vals(self, quantity=None, reserved_quant=None):
        vals = super()._prepare_move_line_vals(quantity, reserved_quant)
        if self.production_id.product_tracking == 'lot' and self.product_id == self.production_id.product_id and self.production_id.lot_producing_ids:
            vals['lot_id'] = self.production_id.lot_producing_ids.ids[0]
        return vals

    def _key_assign_picking(self):
        keys = super(StockMove, self)._key_assign_picking()
        return keys + (self.created_production_id, self.production_group_id)

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        res = super()._prepare_merge_moves_distinct_fields()
        res += ['created_production_id', 'cost_share', 'production_group_id']
        if self.bom_line_id and ("phantom" in self.bom_line_id.bom_id.mapped('type')):
            res.append('bom_line_id')
        return res

    @api.model
    def _prepare_merge_negative_moves_excluded_distinct_fields(self):
        return super()._prepare_merge_negative_moves_excluded_distinct_fields() + ['created_production_id']

    def _compute_kit_quantities(self, product_id, kit_qty, kit_bom, filters):
        """ Computes the quantity delivered or received when a kit is sold or purchased.
        A ratio 'qty_processed/qty_needed' is computed for each component, and the lowest one is kept
        to define the kit's quantity delivered or received.
        :param product_id: The kit itself a.k.a. the finished product
        :param kit_qty: The quantity from the order line
        :param kit_bom: The kit's BoM
        :param filters: Dict of lambda expression to define the moves to consider and the ones to ignore
        :return: The quantity delivered or received
        """
        qty_ratios = []
        kit_qty = kit_qty / kit_bom.product_qty
        _boms, bom_sub_lines = kit_bom.explode(product_id, kit_qty, never_attribute_values=self.never_product_template_attribute_value_ids)

        def get_qty(move):
            if move.picked:
                return move.uom_id._compute_quantity(move.quantity, move.product_id.uom_id, rounding_method='HALF-UP')
            else:
                return move.product_qty

        for bom_line, bom_line_data in bom_sub_lines:
            # skip service since we never deliver them
            if bom_line.product_id.type == 'service':
                continue
            if bom_line.uom_id.is_zero(bom_line_data['qty']):
                # As BoMs allow components with 0 qty, a.k.a. optionnal components, we simply skip those
                # to avoid a division by zero.
                continue
            bom_line_moves = self.filtered(lambda m: m.bom_line_id == bom_line)
            if bom_line_moves:
                # We compute the quantities needed of each components to make one kit.
                # Then, we collect every relevant moves related to a specific component
                # to know how many are considered delivered.
                uom_qty_per_kit = bom_line_data['qty'] / (bom_line_data['original_qty'])
                qty_per_kit = bom_line.uom_id._compute_quantity(uom_qty_per_kit / kit_bom.product_qty, bom_line.product_id.uom_id, round=False)
                if not qty_per_kit:
                    continue
                # Due to multi-step only the last move of each chain should be considered
                incoming_moves = bom_line_moves.filtered(filters['incoming_moves'])
                final_incoming_moves = incoming_moves - incoming_moves.move_orig_ids
                incoming_qty = sum(final_incoming_moves.mapped(get_qty))
                outgoing_moves = bom_line_moves.filtered(filters['outgoing_moves'])
                final_outgoing_moves = outgoing_moves - outgoing_moves.move_orig_ids
                outgoing_qty = sum(final_outgoing_moves.mapped(get_qty))
                qty_processed = incoming_qty - outgoing_qty
                # We compute a ratio to know how many kits we can produce with this quantity of that specific component
                qty_ratios.append(bom_line.product_id.uom_id.round(qty_processed / qty_per_kit))
            else:
                return 0.0
        if qty_ratios:
            # Now that we have every ratio by components, we keep the lowest one to know how many kits we can produce
            # with the quantities delivered of each component. We use the floor division here because a 'partial kit'
            # doesn't make sense.
            return min(qty_ratios) // 1
        else:
            return 0.0

    def _update_candidate_moves_list(self, candidate_moves_set):
        super()._update_candidate_moves_list(candidate_moves_set)
        for production in self.mapped('raw_material_production_id'):
            candidate_moves_set.add(production.move_raw_ids.filtered(lambda m: m.product_id in self.product_id))
        for production in self.mapped('production_id'):
            candidate_moves_set.add(production.move_finished_ids.filtered(lambda m: m.product_id in self.product_id))
        # this will include sibling pickings as a result of merging MOs
        for picking in self.move_dest_ids.raw_material_production_id.picking_ids:
            candidate_moves_set.add(picking.move_ids)

    def _prepare_procurement_values(self):
        res = super()._prepare_procurement_values()
        res['production_group_id'] = self.production_group_id.id
        res['bom_line_id'] = self.bom_line_id.id
        return res

    def _search_picking_for_assignation_domain(self):
        domain = super()._search_picking_for_assignation_domain()
        domain += self._get_production_assignation_domain()
        return domain

    def _get_production_assignation_domain(self):
        return [('production_group_id', '=', self.production_group_id.id)]

    def action_open_reference(self):
        res = super().action_open_reference()
        source = self.production_id or self.raw_material_production_id
        if source and source.browse().has_access('read'):
            return {
                'res_model': source._name,
                'type': 'ir.actions.act_window',
                'views': [[False, "form"]],
                'res_id': source.id,
            }
        return res

    def _get_relevant_state_among_moves(self):
        res = super()._get_relevant_state_among_moves()
        if res == 'partially_available'\
                and self.raw_material_production_id\
                and all(move.should_consume_qty and move.uom_id.compare(move.quantity, move.should_consume_qty) >= 0
                        or (move.uom_id.compare(move.quantity, move.product_uom_qty) >= 0 or move.picked)
                        for move in self):
            res = 'assigned'
        return res

    def check_available_qty(self):
        production = self.production_id
        if production and production.state not in ('done', 'cancel') and self.product_id in production.move_finished_ids.product_id:
            return True
        return super().check_available_qty()

    def _action_replenish(self, values=False):
        self.ensure_one()
        values = values or {}
        group = self.production_id.production_group_id or self.raw_material_production_id.production_group_id
        if group:
            values.update({
                'production_group_id': group.id,
            })
        super()._action_replenish(values)

    def _prepare_scrap_move_vals(self):
        self.ensure_one()
        res = super()._prepare_scrap_move_vals()

        # skip resetting if the move was auto scrapped
        if self.raw_material_production_id:
            return res

        res.update({
            'production_id': False,
            'raw_material_production_id': False,
        })
        if self.product_id in self.production_id.move_finished_ids.product_id:
            res['production_id'] = self.production_id.id
        else:
            res['raw_material_production_id'] = self.production_id.id
        return res

    def _update_scrap_moves(self, factor):
        """ Multiply by `factor` the expected scrap of this component that isn't scrapped yet: its planned scrap
        while it's draft, its open expected scrap moves otherwise. The other scraps don't follow the quantity
        to produce. It doesn't change the quantity to consume. """
        self.ensure_one()
        if self.state == 'draft':
            if self.scrap_qty:
                self.scrap_qty = self.uom_id.round(self.scrap_qty * factor, rounding_method='UP')
            return
        for scrap_move in self.scrap_move_ids.filtered(lambda m: m.is_expected_scrap and m.state not in ('done', 'cancel')):
            quantity = scrap_move.uom_id.round(scrap_move.quantity * factor, rounding_method='UP')
            # keep the demand in line, otherwise the rest would be split in a new scrap move when it's done
            scrap_move.with_context(**SCRAP_MOVE_WRITE_CONTEXT).write({
                'product_uom_qty': quantity,
                'quantity': quantity,
            })
