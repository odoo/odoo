# Part of Odoo. See LICENSE file for full copyright and licensing details.

from ast import literal_eval

from odoo import _, api, fields, models, Command
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    code = fields.Selection(selection_add=[
        ('mrp_operation', 'Manufacturing')
    ], ondelete={'mrp_operation': lambda recs: recs.write({'code': 'incoming', 'active': False})})
    count_mo_todo = fields.Integer(string="Number of Manufacturing Orders to Process",
        compute='_get_mo_count')
    count_mo_waiting = fields.Integer(string="Number of Manufacturing Orders Waiting",
        compute='_get_mo_count')
    count_mo_late = fields.Integer(string="Number of Manufacturing Orders Late",
        compute='_get_mo_count')
    count_mo_in_progress = fields.Integer(string="Number of Manufacturing Orders In Progress",
        compute='_get_mo_count')
    count_mo_to_close = fields.Integer(string="Number of Manufacturing Orders To Close",
        compute='_get_mo_count')
    use_create_components_lots = fields.Boolean(
        string="Create New Lots/Serial Numbers for Components",
        help="Allow to create new lot/serial numbers for the components",
        default=False,
    )
    auto_confirm_production = fields.Boolean(
        "Auto Confirm Production", default=True,
        help="Uncheck this option if you want to create a draft production order on replenishment, instead of a confirmed one.")

    auto_print_done_production_order = fields.Boolean(
        "Auto Print Done Production Order",
        help="If this checkbox is ticked, Odoo will automatically print the production order of a MO when it is done.")
    auto_print_done_mrp_product_labels = fields.Boolean(
        "Auto Print Produced Product Labels",
        help="If this checkbox is ticked, Odoo will automatically print the product labels of a MO when it is done.")
    mrp_product_label_to_print = fields.Selection(
        selection='_get_mrp_product_label_to_print_selection',
        string="Product Label to Print",
        default='pdf',
    )
    auto_print_done_mrp_lot = fields.Boolean(
        "Auto Print Produced Lot Label",
        help="If this checkbox is ticked, Odoo will automatically print the lot/SN label of a MO when it is done.")
    done_mrp_lot_label_to_print = fields.Selection(
        selection='_get_lot_label_format_selection',
        string="Lot/SN Label to Print", default='4x12_lots')
    auto_print_mrp_reception_report = fields.Boolean(
        "Auto Print Allocation Report",
        help="If this checkbox is ticked, Odoo will automatically print the allocation report of a MO when it is done and has assigned moves.")
    auto_print_mrp_reception_report_labels = fields.Boolean(
        "Auto Print Allocation Report Labels",
        help="If this checkbox is ticked, Odoo will automatically print the allocation report labels of a MO when it is done.")
    auto_print_generated_mrp_lot = fields.Boolean(
        "Auto Print Generated Lot/SN Label",
        help='Automatically print the lot/SN label when the "Create a new serial/lot number" button is used.')
    generated_mrp_lot_label_to_print = fields.Selection(
        selection='_get_lot_label_format_selection',
        string="Generated Lot/SN Label to Print", default='4x12_lots')
    wo_properties_definition = fields.PropertiesDefinition('Workorder Properties')

    @api.model
    def _get_mrp_product_label_to_print_selection(self):
        return [
            ('pdf', 'Finished Product PDF'),
            ('zpl', 'Finished Product ZPL'),
            *self._get_product_label_format_selection(),
        ]

    @api.depends('code')
    def _compute_use_create_lots(self):
        super()._compute_use_create_lots()
        for picking_type in self:
            if picking_type.code == 'mrp_operation':
                picking_type.use_create_lots = True

    @api.depends('code')
    def _compute_use_existing_lots(self):
        super()._compute_use_existing_lots()
        for picking_type in self:
            if picking_type.code == 'mrp_operation':
                picking_type.use_existing_lots = True

    @api.constrains('default_location_dest_id')
    def _check_default_location(self):
        for record in self:
            if record.code == 'mrp_operation' and record.default_location_dest_id.usage == 'inventory':
                raise ValidationError(_("You cannot set a scrap location as the destination location for a manufacturing type operation."))

    def _get_mo_count(self):
        mrp_picking_types, remaining = self.partitioned(lambda picking: picking.code == 'mrp_operation')
        remaining.count_mo_waiting = remaining.count_mo_todo = remaining.count_mo_late = False
        remaining.count_mo_in_progress = remaining.count_mo_to_close = False
        domains = {
            'count_mo_waiting': [('reservation_state', '=', 'waiting')],
            'count_mo_todo': [('state', '=', 'confirmed')],
            'count_mo_late': [('date_start', '<', 'today'), ('state', '=', 'confirmed')],
            'count_mo_in_progress': [('state', '=', 'progress')],
            'count_mo_to_close': [('state', '=', 'to_close')],
        }
        for key, domain in domains.items():
            data = self.env['mrp.production']._read_group(domain +
                [('state', 'not in', ('done', 'cancel')), ('picking_type_id', 'in', mrp_picking_types.ids)],
                ['picking_type_id'], ['__count'])
            count = {picking_type.id: count for picking_type, count in data}
            for record in mrp_picking_types:
                record[key] = count.get(record.id, 0)

    def get_mrp_stock_picking_action_picking_type(self):
        action = self.env["ir.actions.actions"]._for_xml_id('mrp.mrp_production_action_picking_deshboard')
        if self:
            action['display_name'] = self.display_name
        return action

    def _get_aggregated_records_by_date(self):
        production_picking_types, other_picking_types = self.partitioned(lambda picking: picking.code == 'mrp_operation')

        records = super(StockPickingType, other_picking_types)._get_aggregated_records_by_date()
        mrp_records = self.env['mrp.production']._read_group(
            [
                ('picking_type_id', 'in', production_picking_types.ids),
                ('state', '=', 'confirmed')
            ],
            ['picking_type_id'],
            ['date_start' + ':array_agg'],
        )
        # Make sure that all picking type IDs are represented, even if empty
        picking_type_id_to_dates = {i: [] for i in production_picking_types.ids}
        picking_type_id_to_dates.update({r[0].id: r[1] for r in mrp_records})
        mrp_records = [(i, d, self.env._('Confirmed')) for i, d in picking_type_id_to_dates.items()]
        return records + mrp_records


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    has_kits = fields.Boolean(compute='_compute_has_kits')
    production_count = fields.Integer(
        "Count of MO generated",
        compute='_compute_mrp_production_ids',
        groups='mrp.group_mrp_user')

    production_ids = fields.One2many(
        'mrp.production',
        compute='_compute_production_ids',
        string="Manufacturing Orders",
        groups='mrp.group_mrp_user')
    production_group_id = fields.Many2one(
        'mrp.production.group',
        string="Production Group",
        related='move_ids.production_group_id',
    )

    @api.depends('move_ids')
    def _compute_has_kits(self):
        for picking in self:
            picking.has_kits = any(picking.move_ids.mapped('bom_line_id'))

    @api.depends('reference_ids.production_ids')
    def _compute_production_ids(self):
        for picking in self:
            picking.production_ids = picking.move_ids.production_group_id.production_ids

    @api.depends('production_ids')
    def _compute_mrp_production_ids(self):
        for picking in self:
            # hide subcontracting MO from resupply picking
            mo = picking.production_ids.filtered(lambda mo: mo.picking_type_id.active)
            picking.production_count = len(mo)

    def action_detailed_operations(self):
        action = super().action_detailed_operations()
        action['context']['has_kits'] = self.has_kits
        return action

    def action_view_mrp_production(self):
        self.ensure_one()
        action = {
            'name': _("Manufacturing Orders"),
            'res_model': 'mrp.production',
            'type': 'ir.actions.act_window',
            'domain': [('id', 'in', self.production_ids.ids)],
            'view_mode': 'list,form',
        }
        if self.production_count == 1:
            action.update({
                'view_mode': 'form',
                'res_id': self.production_ids.id,
            })
        return action

    def _less_quantities_than_expected_add_documents(self, moves, documents):
        documents = super(StockPicking, self)._less_quantities_than_expected_add_documents(moves, documents)

        def _keys_in_groupby(move):
            """ group by picking and the responsible for the product the
            move.
            """
            return (move.raw_material_production_id, move.product_id.responsible_id)

        production_documents = self._log_activity_get_documents(moves, 'move_dest_ids', 'DOWN', _keys_in_groupby)
        return {**documents, **production_documents}

    @api.model
    def get_action_click_graph(self):
        picking_type_id = self.env.context["picking_type_id"]
        picking_type_code = self.env["stock.picking.type"].browse(picking_type_id).code

        if picking_type_code == "mrp_operation":
            action = self._get_action("mrp.action_picking_tree_mrp_operation_graph")
            action["domain"] = Domain.AND([
                literal_eval(action["domain"] or '[]'), [('picking_type_id', '=', picking_type_id)]
            ])
            allowed_company_ids = self.env.context.get("allowed_company_ids", [])
            if allowed_company_ids:
                action["context"].update({
                    "default_company_id": allowed_company_ids[0],
                })
            return action

        return super().get_action_click_graph()


class StockPickingOrderReference(models.Model):
    _inherit = 'stock.picking'

    @api.model
    def _get_order_reference_models(self):
        return super()._get_order_reference_models() + ['mrp.production']

    @api.model
    def _get_order_reference_domain(self, model, picking_type_code=False, partner_id=False, company_id=False):
        domain = super()._get_order_reference_domain(model, picking_type_code, partner_id, company_id)
        if model == 'mrp.production':
            domain &= Domain('state', '!=', 'cancel')
        return domain

    @api.model
    def _get_order_reference_type_flows(self, warehouse):
        flows = super()._get_order_reference_type_flows(warehouse)
        flows.update({
            warehouse.pbm_type_id: 'production',
            warehouse.sam_type_id: 'production',
        })
        return flows

    @api.model
    def _get_order_reference_date_field(self, model):
        if model == 'mrp.production':
            return 'date_start'
        return super()._get_order_reference_date_field(model)

    def _get_order_reference(self):
        # A transfer has no MO field: the MO is found through the production
        # group set on the moves by `_set_production` (sudo: mrp access rights)
        return super()._get_order_reference() or self.sudo().move_ids.production_group_id.production_ids[:1].sudo(False)

    def _link_order_reference(self, order):
        super()._link_order_reference(order)
        if order and order._name == 'mrp.production':
            self._set_production(order)
        elif self.move_ids.production_group_id:
            self._set_production(False)

    def _get_production_link_mode(self):
        """ How the picking is linked to a manufacturing order, from its operation type:
            - 'components': "Pick Components" type of the warehouse (pre-production),
            - 'products': "Store Finished Product" type of the warehouse (post-production),
            - False: any other type (delivery, receipt, internal...): traceability link only.
        """
        self.ensure_one()
        picking_type = self.picking_type_id
        warehouse = picking_type.warehouse_id
        if picking_type and picking_type == warehouse.pbm_type_id:
            return 'components'
        if picking_type and picking_type == warehouse.sam_type_id:
            return 'products'
        return False

    def _set_production(self, production):
        """ Link the picking to `production`. The production order itself is
        never changed: no component, finished product or by-product is added.

        - Pick Components transfer: empty -> copy the components still to bring
          to the MO; with moves -> chain the moves of the components to the raw
          moves (`move_dest_ids`), even beyond the needed quantity: the MO
          only reserves / consumes its demand, the surplus stays in stock.
        - Store Finished Product transfer: same with the finished product and
          by-products (`move_orig_ids`).
        - Other transfers: traceability link only (references), no move chained.
        Moves whose product is not in the MO are left as they are.
        """
        self.ensure_one()
        production = production or self.env['mrp.production']
        moves = self.move_ids.filtered(lambda m: m.state != 'cancel')
        # Unlink the previous production(s)
        old_raw_moves = moves.move_dest_ids.filtered('raw_material_production_id')
        old_finished_moves = moves.move_orig_ids.filtered('production_id')
        if old_raw_moves:
            moves.move_dest_ids = [Command.unlink(m.id) for m in old_raw_moves]
        if old_finished_moves:
            moves.move_orig_ids = [Command.unlink(m.id) for m in old_finished_moves]
        self._remove_reference(self.reference_ids.filtered('production_ids') - production.reference_ids)
        self.move_ids.production_group_id = production.production_group_id
        if not production:
            return
        self._add_reference(production.reference_ids)

        production_moves, links_field, reverse_field = self._get_production_link_moves(production)
        if not production_moves:
            return
        get_remaining_qty = self._get_production_remaining_qty_getter(links_field, excluded_moves=moves)
        if not moves:
            self._copy_production_moves(production)
            return
        moves = moves.filtered(lambda m: m.product_id in production_moves.product_id)
        matching = moves._match_order_lines(production_moves, lambda m: m.uom_id, get_remaining_qty)
        for move, production_move in matching.items():
            move[reverse_field] = [Command.link(production_move.id)]

    def _get_production_link_moves(self, production):
        """ MO moves the picking moves are chained to, according to the link mode.

        :return: (MO moves, field of the MO moves towards the picking moves,
                  field of the picking moves towards the MO moves)
        """
        mode = self._get_production_link_mode()
        if mode == 'components':
            production_moves, links_field, reverse_field = production.move_raw_ids, 'move_orig_ids', 'move_dest_ids'
        elif mode == 'products':
            production_moves, links_field, reverse_field = production.move_finished_ids, 'move_dest_ids', 'move_orig_ids'
        else:
            return self.env['stock.move'], False, False
        return production_moves.filtered(lambda m: m.state not in ('done', 'cancel')), links_field, reverse_field

    def _get_production_remaining_qty_getter(self, links_field, excluded_moves=None):
        step_key = self._get_order_step_key()

        def get_remaining_qty(production_move):
            # Quantity not brought / stored yet by the transfers of this step
            return production_move.product_qty - production_move[links_field]._get_order_covered_qty(step_key, excluded_moves=excluded_moves)
        return get_remaining_qty

    def _get_order_reference_copy_vals(self, order):
        if order._name != 'mrp.production':
            return super()._get_order_reference_copy_vals(order)
        return self._prepare_production_copy_vals(order)

    def _prepare_production_copy_vals(self, production):
        """ Values of a move per MO component / finished product to bring / to
        store (according to the link mode), chained to it, for the quantity
        still to bring / to store (0 if already fully covered). """
        self.ensure_one()
        production_moves, links_field, reverse_field = self._get_production_link_moves(production)
        get_remaining_qty = self._get_production_remaining_qty_getter(links_field)
        vals_list = []
        for production_move in production_moves:
            # Moves already fully covered are copied too, with a 0 quantity
            remaining_qty = max(get_remaining_qty(production_move), 0)
            vals_list.append({
                'product_id': production_move.product_id.id,
                'product_uom_qty': production_move.product_id.uom_id._compute_quantity(remaining_qty, production_move.uom_id),
                'uom_id': production_move.uom_id.id,
                'picking_type_id': self.picking_type_id.id,
                'location_id': self.location_id.id,
                'location_dest_id': self.location_dest_id.id,
                'company_id': self.company_id.id,
                'production_group_id': production.production_group_id.id,
                'origin': production.name,
                reverse_field: [Command.link(production_move.id)],
            })
        return vals_list

    def _copy_production_moves(self, production):
        """ Create a move per MO component / finished product in the (empty) picking. """
        vals_list = self._prepare_production_copy_vals(production)
        return self.env['stock.move'].create([dict(vals, picking_id=self.id) for vals in vals_list])
