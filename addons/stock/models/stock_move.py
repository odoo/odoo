# Part of Odoo. See LICENSE file for full copyright and licensing details.
import itertools
from collections import defaultdict
from datetime import timedelta
from operator import itemgetter
from re import findall as regex_findall

from markupsafe import Markup

from odoo import _, api, Command, fields, models, SUPERUSER_ID
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools.float_utils import float_compare, float_repr, float_round
from odoo.tools.misc import clean_context, OrderedSet, groupby

PROCUREMENT_PRIORITIES = [('0', 'Normal'), ('1', 'Urgent')]


class StockMove(models.Model):
    _name = 'stock.move'
    _description = "Stock Move"
    _explanation = "Represents a request or a completed action to move a specific quantity of a product from a source location to a destination location. These are the lines that make up a stock.picking."
    _inherit = ['product.catalog.line.mixin']
    _order = 'sequence, id'
    _rec_name = 'reference'

    sequence = fields.Integer('Sequence', default=10)
    priority = fields.Selection(
        PROCUREMENT_PRIORITIES, 'Priority', default='0',
        compute="_compute_priority", store=True)
    date = fields.Datetime(
        'Date Scheduled', default=fields.Datetime.now, index=True, required=True,
        help="Scheduled date until move is done, then date of actual move processing")
    date_deadline = fields.Datetime(
        "Deadline", readonly=True, copy=False,
        help="In case of outgoing flow, validate the transfer before this date to allow to deliver at promised date to the customer.\n\
        In case of incoming flow, validate the transfer before this date in order to have these products in stock at the date promised by the supplier")
    company_id = fields.Many2one(
        'res.company', 'Company',
        default=lambda self: self.env.company,
        index=True, required=True)
    product_id = fields.Many2one(
        'product.product', 'Product',
        check_company=True,
        ui_domain="[('type', '=', 'consu')]", index=True, required=True, ondelete='cascade')
    product_category_id = fields.Many2one(
        'product.category', 'Product Category',
        related='product_id.categ_id')
    never_product_template_attribute_value_ids = fields.Many2many(
        'product.template.attribute.value',
        'template_attribute_value_stock_move_rel',
        'move_id', 'template_attribute_value_id',
        string="Never attribute Values"
    )
    description_picking = fields.Text(string="Description Of Picking", compute='_compute_description_picking', inverse='_inverse_description_picking', compute_sudo=True)
    description_picking_manual = fields.Text(readonly=True)
    product_qty = fields.Float(
        'Demand in Product UoM', compute='_compute_product_qty', inverse='_set_product_qty',
        digits=0, store=True, compute_sudo=True,
        help='Quantity in the default UoM of the product')
    product_uom_qty = fields.Float(
        'Demand',
        digits='Product Unit',
        default=0, required=True,
        help="This is the quantity of product that is planned to be moved."
             "Lowering this quantity does not generate a backorder."
             "Changing this quantity on assigned moves affects "
             "the product reservation, and should be done with care.")
    allowed_uom_ids = fields.Many2many('uom.uom', compute='_compute_allowed_uom_ids')
    uom_id = fields.Many2one(
        'uom.uom', "Unit", required=True, ui_domain="[('id', 'in', allowed_uom_ids)]",
        compute="_compute_uom_id", store=True, readonly=False, precompute=True,
    )
    # TDE FIXME: make it stored, otherwise group will not work
    product_tmpl_id = fields.Many2one(
        'product.template', 'Product Template',
        related='product_id.product_tmpl_id')
    location_id = fields.Many2one(
        'stock.location', 'Source Location',
        help='The operation takes and suggests products from this location.',
        bypass_search_access=True, index=True, required=True,
        compute='_compute_location_id', store=True, precompute=True, readonly=False,
        check_company=True)
    location_dest_id = fields.Many2one(
        'stock.location', 'Intermediate Location', required=True,
        help='The operations brings product to this location', readonly=False,
        index=True, store=True, compute='_compute_location_dest_id', precompute=True, inverse='_set_location_dest_id')
    forecasted_location_id = fields.Many2one(
        'stock.location', 'Forecasted Location',
        readonly=False, store=True,
        help="Location used in the computation of the forecast.",
        bypass_search_access=True, index=True, check_company=True)
    location_usage = fields.Selection(string="Source Location Type", related='location_id.usage')
    location_dest_usage = fields.Selection(string="Destination Location Type", related='location_dest_id.usage')
    partner_id = fields.Many2one(
        'res.partner', 'Destination Address ',
        help="Optional address where goods are to be delivered, specifically used for allotment",
        compute='_compute_partner_id', store=True, readonly=False,
        index='btree_not_null')
    move_dest_ids = fields.Many2many(
        'stock.move', 'stock_move_move_rel', 'move_orig_id', 'move_dest_id', 'Destination Moves',
        copy=False,
        help="Optional: next stock move when chaining them")
    move_orig_ids = fields.Many2many(
        'stock.move', 'stock_move_move_rel', 'move_dest_id', 'move_orig_id', 'Original Move',
        copy=False,
        help="Optional: previous stock move when chaining them")
    picking_id = fields.Many2one('stock.picking', 'Transfer', index=True, check_company=True)
    state = fields.Selection([
        ('draft', 'New'),
        ('waiting', 'Waiting Another Move'),
        ('confirmed', 'Waiting'),
        ('partially_available', 'Partially Available'),
        ('assigned', 'Available'),
        ('done', 'Done'),
        ('cancel', 'Cancelled')], string='Status',
        copy=False, default='draft', index=True, readonly=True,
        help="* New: The stock move is created but not confirmed.\n"
             "* Waiting Another Move: A linked stock move should be done before this one.\n"
             "* Waiting: The stock move is confirmed but the product can't be reserved.\n"
             "* Available: The product of the stock move is reserved.\n"
             "* Done: The product has been transferred and the transfer has been confirmed.")
    picked = fields.Boolean(
        'Picked', compute='_compute_picked', inverse='_inverse_picked',
        store=True, readonly=False, copy=False, default=False,
        help="This checkbox is just indicative, it doesn't validate or generate any product moves.")

    # used to record the product cost set by the user during a picking confirmation (when costing
    # method used is 'average price' or 'real'). Value given in company currency and in product uom.
    # as it's a technical field, we intentionally don't provide the digits attribute
    price_unit = fields.Float('Unit Price', copy=False)
    origin = fields.Char("Source Document")
    procure_method = fields.Selection([
        ('make_to_stock', 'Default: Take From Stock'),
        ('make_to_order', 'Advanced: Apply Procurement Rules')], string='Supply Method',
        default='make_to_stock', required=True, copy=False,
        help="By default, the system will take from the stock in the source location and passively wait for availability. "
             "The other possibility allows you to directly create a procurement on the source location (and thus ignore "
             "its current stock) to gather products. If we want to chain moves and have this one to wait for the previous, "
             "this second option should be chosen.")
    is_scrap = fields.Boolean(readonly=True)
    procurement_values = fields.Json(store=False, help="Dummy field to store procurement values to propagate them to later steps")
    reference_ids = fields.Many2many(
        'stock.reference', 'stock_reference_move_rel', 'move_id', 'reference_id', string='References')
    rule_id = fields.Many2one(
        'stock.rule', 'Stock Rule', ondelete='restrict', help='The stock rule that created this stock move',
        check_company=True)
    propagate_cancel = fields.Boolean(
        'Propagate cancel and split', default=True,
        help='If checked, when this move is cancelled, cancel the linked move too')
    is_allocated = fields.Boolean(
        'Allocated', copy=False,
        help="Technical field: its origin moves were given by the allocation report, not by a route.")
    delay_alert_date = fields.Datetime('Delay Alert Date', help='Process at this date to be on time', compute="_compute_delay_alert_date", store=True)
    picking_type_id = fields.Many2one('stock.picking.type', 'Operation Type', compute='_compute_picking_type_id', store=True, readonly=False, check_company=True, index='btree_not_null')
    is_inventory = fields.Boolean('Inventory')
    inventory_name = fields.Char(readonly=True)
    move_line_ids = fields.One2many('stock.move.line', 'move_id')
    package_ids = fields.One2many('stock.package', string='Packages', compute="_compute_package_ids")
    origin_returned_move_id = fields.Many2one(
        'stock.move', 'Origin return move', copy=False, index=True,
        help='Move that created the return move', check_company=True)
    returned_move_ids = fields.One2many('stock.move', 'origin_returned_move_id', 'All returned moves', help='Optional: all returned moves created from this move')
    availability = fields.Float(
        'Forecasted Quantity', compute='_compute_product_availability',
        readonly=True, help='Quantity in stock that can still be reserved for this move')
    # used to depict a restriction on the ownership of quants to consider when marking this move as 'done'
    restrict_partner_id = fields.Many2one(
        'res.partner', 'Owner ', check_company=True,
        index='btree_not_null')
    route_ids = fields.Many2many(
        'stock.route', 'stock_route_move', 'move_id', 'route_id', 'Destination route', help="Preferred route")
    warehouse_id = fields.Many2one('stock.warehouse', 'Warehouse', help="the warehouse to consider for the route selection on the next procurement (if any).")
    has_tracking = fields.Selection(related='product_id.tracking', string='Product with Tracking')
    has_lines_without_result_package = fields.Boolean(compute="_compute_has_lines_without_result_package")
    quantity = fields.Float(
        'Quantity', compute='_compute_quantity', digits='Product Unit', inverse='_set_quantity', store=True,
        write_sequence=25,  # ensure that the lot_ids changed is processed before processing the quantity change,
                            # to avoid unexpected lot_ids that will be re-added later in the process.
    )
    quantity_product_uom = fields.Float(
        'Quantity in Product UoM', digits='Product Unit',
        copy=False, compute='_compute_quantity_product_uom', store=True)
    picking_code = fields.Selection(related='picking_type_id.code', readonly=True)
    show_details_visible = fields.Boolean('Details Visible', compute='_compute_show_details_visible')
    is_storable = fields.Boolean(related='product_id.is_storable')
    additional = fields.Boolean("Whether the move was added after the picking's confirmation", default=False)
    is_locked = fields.Boolean(compute='_compute_is_locked', readonly=True)
    is_initial_demand_editable = fields.Boolean('Is initial demand editable', compute='_compute_is_initial_demand_editable')
    is_date_editable = fields.Boolean("Is Date Editable", compute="_compute_is_date_editable")
    is_quantity_done_editable = fields.Boolean('Is quantity done editable', compute='_compute_is_quantity_done_editable')
    reference = fields.Char(compute='_compute_reference', string="Reference", store=True, readonly=False, copy=False)
    move_lines_count = fields.Integer(compute='_compute_move_lines_count')
    display_assign_serial = fields.Boolean(compute='_compute_display_assign_serial')
    display_import_lot = fields.Boolean(compute='_compute_display_assign_serial')
    next_serial = fields.Char('First SN/Lot')
    next_serial_count = fields.Integer('Number of SN/Lots')
    orderpoint_id = fields.Many2one('stock.warehouse.orderpoint', 'Original Reordering Rule', index=True)
    forecast_availability = fields.Float('Forecast Availability', compute='_compute_forecast_information', digits='Product Unit', compute_sudo=True)
    forecast_expected_date = fields.Datetime('Forecasted Expected date', compute='_compute_forecast_information', compute_sudo=True)
    lot_ids = fields.Many2many('stock.lot', compute='_compute_lot_ids', inverse='_set_lot_ids', ui_domain="[('product_id', '=', product_id)]", string='Serial Numbers', readonly=False)
    reservation_date = fields.Date('Date to Reserve', compute='_compute_reservation_date', store=True, help="Computes when a move should be reserved")
    packaging_uom_id = fields.Many2one('uom.uom', 'Packaging', help="Packaging unit from sale or purchase orders", compute='_compute_packaging_uom_id', precompute=True, store=True)
    packaging_uom_qty = fields.Float('Packaging Quantity', help="Quantity in the packaging unit", compute='_compute_packaging_uom_qty', store=True)
    show_quant = fields.Boolean("Show Quant", compute="_compute_show_info")
    show_lots_m2o = fields.Boolean("Show lot_id", compute="_compute_show_info")
    show_lots_text = fields.Boolean("Show lot_name", compute="_compute_show_info")
    scrap_reason_tag_ids = fields.Many2many('stock.scrap.reason.tag', string='Scrap Reason', copy=False)
    should_replenish_scrapped = fields.Boolean('Should Replenish')
    weight = fields.Float(compute='_compute_weight', digits='Stock Weight', store=True)

    _product_location_index = models.Index("(product_id, location_id, location_dest_id, company_id, state)")

    @api.depends('product_id', 'product_id.uom_id', 'product_id.uom_ids', 'product_id.extra_uom_ids', 'product_id.seller_ids', 'product_id.seller_ids.uom_id')
    def _compute_allowed_uom_ids(self):
        for move in self:
            move.allowed_uom_ids = move.product_id._get_available_uoms() | move.sudo().product_id.seller_ids.uom_id

    @api.depends('product_id')
    def _compute_uom_id(self):
        for move in self:
            move.uom_id = move.product_id.uom_id.id

    @api.depends('picking_id.location_id', 'is_scrap')
    def _compute_location_id(self):
        for move in self:
            if move.picked:
                continue
            if not (location := move.location_id) or move.picking_id != move._origin.picking_id or move.picking_type_id != move._origin.picking_type_id:
                if move.picking_id:
                    location = move.picking_id.location_id
                elif move.picking_type_id:
                    location = move.picking_type_id.default_location_src_id
                elif move.is_scrap:
                    location = move.company_id.default_stock_location_id
            move.location_id = location

    @api.depends('picking_id.location_dest_id', 'is_scrap')
    def _compute_location_dest_id(self):
        customer_loc, __ = self.env['stock.warehouse']._get_partner_locations()
        for move in self:
            location_dest = False
            if move.is_scrap:
                curr_location_dest = move.location_dest_id
                if (
                    curr_location_dest
                    and curr_location_dest.usage == 'inventory'
                    and (
                        not curr_location_dest.company_id
                        or curr_location_dest.company_id == move.company_id
                    )
                ):
                    location_dest = curr_location_dest
                location_dest = location_dest or move.company_id.scrap_location_id
            elif move.picking_id:
                location_dest = move.picking_id.location_dest_id
            elif move.rule_id.location_dest_from_rule:
                location_dest = move.rule_id.location_dest_id
            elif move.picking_type_id:
                location_dest = move.picking_type_id.default_location_dest_id
            is_move_to_transit = False
            if location_dest:
                is_move_to_transit = location_dest._child_of(customer_loc) and move.forecasted_location_id.usage == 'transit'
            if location_dest and move.forecasted_location_id and (move.forecasted_location_id._child_of(location_dest) or is_move_to_transit):
                # Force the location_final as dest in the following cases:
                # - The location_final is a sublocation of destination -> Means we reached the end
                # - The location dest is an out location (i.e. Customers) but the final dest is different (e.g. Inter-Company/Warehouse transfers)
                location_dest = move.forecasted_location_id
            move.location_dest_id = location_dest

    @api.depends('quantity', 'uom_id')
    def _compute_quantity_product_uom(self):
        for move in self:
            move.quantity_product_uom = move.uom_id._compute_quantity(move.quantity, move.product_id.uom_id, rounding_method='HALF-UP')

    def _set_location_dest_id(self):
        for ml in self.move_line_ids:
            parent_path = [int(loc_id) for loc_id in ml.location_dest_id.parent_path.split('/')[:-1]]
            if ml.move_id.location_dest_id.id in parent_path:
                continue
            loc_dest = ml.move_id.location_dest_id._get_putaway_strategy(ml.product_id, ml.quantity_product_uom)
            ml.location_dest_id = loc_dest

    @api.depends('has_tracking', 'picking_type_id.use_create_lots', 'picking_type_id.use_existing_lots', 'product_id')
    def _compute_display_assign_serial(self):
        for move in self:
            move.display_import_lot = (
                move.product_id.tracking in ['lot', 'serial'] and
                move.product_id and
                move.picking_type_id.use_create_lots and
                not move.origin_returned_move_id.id and
                move.state not in ('done', 'cancel')
            )
            move.display_assign_serial = move.display_import_lot

    @api.depends('move_line_ids.result_package_id')
    def _compute_has_lines_without_result_package(self):
        for move in self:
            move.has_lines_without_result_package = move.move_line_ids.result_package_id and any(not line.result_package_id for line in move.move_line_ids)

    @api.depends('move_line_ids', 'move_line_ids.result_package_id', 'move_line_ids.result_package_id.outermost_package_id')
    def _compute_package_ids(self):
        for move in self:
            package_history = move.move_line_ids.package_history_id
            if move.state in ['done', 'cancel'] and package_history:
                move.package_ids = package_history.outermost_dest_id
            else:
                # Only display the top-level packages until the move is done.
                move.package_ids = move.move_line_ids.result_package_id.outermost_package_id

    @api.depends('move_line_ids.picked', 'state')
    def _compute_picked(self):
        for move in self:
            if move.state == 'done' or any(ml.picked for ml in move.move_line_ids):
                move.picked = True
            elif move.move_line_ids:
                move.picked = False

    def _inverse_picked(self):
        picked_moves, not_picked_moves = self.partitioned('picked')
        picked_moves.move_line_ids.picked = True
        not_picked_moves.move_line_ids.picked = False

    @api.depends('picking_id.priority')
    def _compute_priority(self):
        for move in self:
            move.priority = move.picking_id.priority or move.priority or '0'

    @api.depends('picking_id.picking_type_id')
    def _compute_picking_type_id(self):
        for move in self:
            if move.picking_id:
                move.picking_type_id = move.picking_id.picking_type_id

    @api.depends('picking_id.is_locked')
    def _compute_is_locked(self):
        for move in self:
            if move.picking_id:
                move.is_locked = move.picking_id.is_locked
            else:
                move.is_locked = False

    def _compute_is_date_editable(self):
        for move in self:
            if move.picking_id:
                move.is_date_editable = move.picking_id.is_date_editable
            else:
                move.is_date_editable = True

    @api.depends('product_id', 'has_tracking', 'move_line_ids')
    def _compute_show_details_visible(self):
        """ According to this field, the button that calls `action_show_details` will be displayed
        to work on a move from its picking form view, or not.
        """
        has_package = self.env.user.has_group('stock.group_tracking_lot')
        multi_locations_enabled = self.env.user.has_group('stock.group_stock_multi_locations')
        consignment_enabled = self.env.user.has_group('stock.group_tracking_owner')

        show_details_visible = multi_locations_enabled or has_package or consignment_enabled

        for move in self:
            if (
                not move.product_id
                or move.state == "draft"
                or (
                    not move.picking_type_id.use_create_lots
                    and not move.picking_type_id.use_existing_lots
                    and not self.env.user.has_group("stock.group_stock_tracking_lot")
                    and not self.env.user.has_group("stock.group_stock_multi_locations")
                )
            ):
                move.show_details_visible = False
            elif len(move.move_line_ids) > 1:
                move.show_details_visible = True
            else:
                move.show_details_visible = show_details_visible or (move.product_id.tracking in ['lot', 'serial'])

    @api.depends('state', 'picking_id.is_locked')
    def _compute_is_initial_demand_editable(self):
        for move in self:
            move.is_initial_demand_editable = not move.picking_id.is_locked or move.state == 'draft'

    @api.depends('product_id')
    def _compute_is_quantity_done_editable(self):
        for move in self:
            move.is_quantity_done_editable = move.product_id

    @api.depends('picking_id.name', 'is_inventory', 'inventory_name')
    def _compute_reference(self):
        for move in self:
            if move.is_inventory:
                if move.inventory_name:
                    move.reference = move.inventory_name
                else:
                    move.reference = _('Product Quantity Confirmed') if move.uom_id.is_zero(move.quantity) else _('Product Quantity Updated')
                    if move.create_uid and move.create_uid.id != SUPERUSER_ID:
                        move.reference += f' ({move.create_uid.display_name})'
            else:
                move.reference = move.picking_id.name

    def _should_count_for_quantity_received(self):
        return self.location_usage in ('supplier', 'transit')

    @api.depends('move_line_ids')
    def _compute_move_lines_count(self):
        for move in self:
            move.move_lines_count = len(move.move_line_ids)

    @api.depends('product_id', 'uom_id', 'product_uom_qty', 'state')
    def _compute_product_qty(self):
        for move in self:
            move.product_qty = move.uom_id._compute_quantity(
                move.product_uom_qty, move.product_id.uom_id, rounding_method='HALF-UP')

    @api.depends('picking_id.partner_id')
    def _compute_partner_id(self):
        for move in self.filtered(lambda m: m.picking_id):
            move.partner_id = move.picking_id.partner_id

    @api.depends('move_orig_ids.date', 'move_orig_ids.state', 'state', 'date')
    def _compute_delay_alert_date(self):
        for move in self:
            if move.state in ('done', 'cancel'):
                move.delay_alert_date = False
                continue
            prev_moves = move.move_orig_ids.filtered(lambda m: m.state not in ('done', 'cancel') and m.date)
            prev_max_date = max(prev_moves.mapped("date"), default=False)
            if prev_max_date and prev_max_date > move.date:
                move.delay_alert_date = prev_max_date
            else:
                move.delay_alert_date = False

    def _quantity_sml(self):
        self.ensure_one()
        quantity = 0
        for move_line in self.move_line_ids:
            quantity += move_line.uom_id._compute_quantity(move_line.quantity, self.uom_id, round=False)
        return quantity

    @api.depends('move_line_ids.quantity', 'move_line_ids.uom_id')
    def _compute_quantity(self):
        """ This field represents the sum of the move lines `quantity`. It allows the user to know
        if there is still work to do.

        We take care of rounding this value at the general decimal precision and not the rounding
        of the move's UOM to make sure this value is really close to the real sum, because this
        field will be used in `_action_done` in order to know if the move will need a backorder or
        an extra move.
        """
        if not any(self._ids):
            # onchange
            for move in self:
                move.quantity = move._quantity_sml()
        else:
            # compute
            move_lines_ids = set()
            for move in self:
                move_lines_ids |= set(move.move_line_ids.ids)

            data = self.env['stock.move.line']._read_group(
                [('id', 'in', list(move_lines_ids))],
                ['move_id', 'uom_id'], ['quantity:sum']
            )
            sum_qty = defaultdict(float)
            for move, uom_id, qty_sum in data:
                uom = move.uom_id
                sum_qty[move.id] += uom_id._compute_quantity(qty_sum, uom, round=False)

            for move in self:
                move.quantity = sum_qty[move.id]

    def _set_quantity(self):
        def _process_decrease(move, quantity):
            mls_to_unlink = set()
            # Since the move lines might have been created in a certain order to respect
            # a removal strategy, they need to be unreserved in the opposite order
            for ml in reversed(move.move_line_ids.sorted('id')):
                if self.env.context.get('unreserve_unpicked_only') and ml.picked:
                    continue
                if move.uom_id.is_zero(quantity):
                    break
                qty_ml_dec = min(ml.quantity, move.uom_id._compute_quantity(quantity, ml.uom_id, round=False))
                if ml.uom_id.is_zero(qty_ml_dec):
                    continue
                if ml.uom_id.compare(ml.quantity, qty_ml_dec) == 0 and ml.state not in ['done', 'cancel']:
                    mls_to_unlink.add(ml.id)
                else:
                    ml.quantity -= qty_ml_dec
                quantity -= ml.uom_id._compute_quantity(qty_ml_dec, move.uom_id, round=False)
            self.env['stock.move.line'].browse(mls_to_unlink).unlink()

        def _process_increase(move, quantity):
            # move._action_assign(quantity)
            move._set_quantity_done(move.quantity)

        err = []
        precision_digits = self.env['decimal.precision'].precision_get('Product Unit')
        for move in self:
            rounded_qty = float_round(move.quantity, precision_digits=precision_digits, rounding_method='HALF-UP')
            if float_compare(rounded_qty, move.quantity, precision_digits=precision_digits) != 0:
                err.append(_("""
The quantity done for the product %(product)s doesn't respect the rounding precision defined on the system.
Please change the quantity done or the rounding precision in your settings.""",
                             product=move.product_id.display_name))
                continue
            delta_qty = move.quantity - move._quantity_sml()
            if move.uom_id.compare(delta_qty, 0) > 0:
                _process_increase(move, delta_qty)
            elif move.uom_id.compare(delta_qty, 0) < 0:
                _process_decrease(move, abs(delta_qty))
        if err:
            raise UserError('\n'.join(err))

    def _set_product_qty(self):
        """ The meaning of product_qty field changed lately and is now a functional field computing the quantity
        in the default product UoM. This code has been added to raise an error if a write is made given a value
        for `product_qty`, where the same write should set the `product_uom_qty` field instead, in order to
        detect errors. """
        raise UserError(_('The requested operation cannot be processed because of a programming error setting the `product_qty` field instead of the `product_uom_qty`.'))

    @api.depends('state', 'product_id', 'product_qty', 'location_id')
    def _compute_product_availability(self):
        """ Fill the `availability` field on a stock move, which is the quantity to potentially
        reserve. When the move is done, `availability` is set to the quantity the move did actually
        move.
        """
        for move in self:
            if move.state == 'done':
                move.availability = move.product_qty
            else:
                total_availability = self.env['stock.quant']._get_available_quantity(move.product_id, move.location_id) if move.product_id else 0.0
                move.availability = min(move.product_qty, total_availability)

    @api.depends('product_id', 'product_qty', 'picking_type_id', 'quantity', 'priority', 'state', 'product_uom_qty', 'location_id')
    def _compute_forecast_information(self):
        """ Compute forecasted information of the related product by warehouse."""
        self.forecast_availability = False
        self.forecast_expected_date = False

        # Prefetch product info to avoid fetching all product fields
        self.product_id.fetch(['type', 'uom_id'])

        not_product_moves, product_moves = self.partitioned(lambda move: not move.product_id.is_storable)
        for move in not_product_moves:
            move.forecast_availability = move.product_qty

        outgoing_unreserved_moves_per_warehouse = defaultdict(set)
        now = fields.Datetime.now()

        def key_virtual_available(move, incoming=False):
            warehouse_id = move.location_dest_id.warehouse_id.id if incoming else move.location_id.warehouse_id.id
            return warehouse_id, max(move.date or now, now)

        # Prefetch efficiently virtual_available for _is_consuming draft move.
        prefetch_virtual_available = defaultdict(set)
        virtual_available_dict = {}
        for move in product_moves:
            if move._is_consuming() and move.state == 'draft' or move.picking_code == 'internal':
                prefetch_virtual_available[key_virtual_available(move)].add(move.product_id.id)
            elif move.picking_type_id.code == 'incoming':
                prefetch_virtual_available[key_virtual_available(move, incoming=True)].add(move.product_id.id)
        for key_context, product_ids in prefetch_virtual_available.items():
            products = self.env['product.product'].browse(product_ids).with_context(warehouse_id=key_context[0], to_date=key_context[1])
            virtual_available_dict[key_context] = {res.id: (res.virtual_available, res.free_qty) for res in products}

        for move in product_moves:
            if key_virtual_available(move) in virtual_available_dict and move.product_id.id in virtual_available_dict[key_virtual_available(move)]:
                free_qty = virtual_available_dict[key_virtual_available(move)][move.product_id.id][1]
            else:
                free_qty = 0.0
            if move.state == 'assigned':
                move.forecast_availability = move.uom_id._compute_quantity(
                    move.quantity, move.product_id.uom_id, rounding_method='HALF-UP')
                continue
            elif move.state == 'draft' and move.product_id.uom_id.compare(free_qty, move.product_qty) >= 0:
                move.forecast_availability = free_qty
                continue
            if move._is_consuming():
                if move.state == 'draft':
                    free_qty = virtual_available_dict[key_virtual_available(move)][move.product_id.id][0]
                    precision = self.env['decimal.precision'].precision_get('Product Unit')
                    if float_compare(free_qty, move.product_qty, precision_digits=precision) >= 0:

                        move.forecast_availability = free_qty
                        continue
                    # for move _is_consuming and in draft -> the forecast_availability > 0 if in stock
                    move.forecast_availability = free_qty - move.product_qty
                elif move.state in ('waiting', 'confirmed', 'partially_available'):
                    outgoing_unreserved_moves_per_warehouse[move.location_id.warehouse_id].add(move.id)
            elif move.picking_type_id.code == 'internal':
                if move.product_id.uom_id.compare(free_qty, move.product_qty) >= 0:
                    move.forecast_availability = free_qty
                    continue
            elif move.picking_type_id.code == 'incoming':
                forecast_availability = virtual_available_dict[key_virtual_available(move, incoming=True)][move.product_id.id][0]
                if move.state == 'draft':
                    forecast_availability += move.product_qty
                move.forecast_availability = forecast_availability

        for warehouse, moves_ids in outgoing_unreserved_moves_per_warehouse.items():
            if not warehouse:  # No prediction possible if no warehouse.
                continue
            moves_per_location = self.browse(moves_ids).grouped('location_id')
            for location, mvs in moves_per_location.items():
                forecast_info = mvs._get_forecast_availability_outgoing(warehouse, location)
                for move in mvs:
                    move.forecast_availability, move.forecast_expected_date = forecast_info[move]

    def _set_date_deadline(self, new_deadline):
        # Handle the propagation of `date_deadline` fields (up and down stream - only update by up/downstream documents)
        already_propagate_ids = self.env.context.get('date_deadline_propagate_ids', set())
        already_propagate_ids.update(self.ids)
        self = self.with_context(date_deadline_propagate_ids=already_propagate_ids)
        for move in self:
            moves_to_update = (move.move_dest_ids | move.move_orig_ids)
            if move.date_deadline and new_deadline:
                delta = move.date_deadline - fields.Datetime.to_datetime(new_deadline)
            else:
                delta = 0
            for move_update in moves_to_update:
                if move_update.state in ('done', 'cancel'):
                    continue
                if move_update.id in already_propagate_ids:
                    continue
                if move_update.date_deadline and delta:
                    move_update.date_deadline -= delta
                elif not move_update.date_deadline or move_update.date_deadline != new_deadline:
                    move_update.date_deadline = new_deadline

    @api.depends('move_line_ids.lot_id', 'move_line_ids.quantity')
    def _compute_lot_ids(self):
        domain = [('move_id', 'in', self.ids), ('lot_id', '!=', False), ('quantity', '!=', 0.0)]
        lots_by_move_id = self.env['stock.move.line']._read_group(
            domain,
            ['move_id'], ['lot_id:array_agg'],
        )
        lots_by_move_id = {move.id: lot_ids for move, lot_ids in lots_by_move_id}
        for move in self:
            move.lot_ids = lots_by_move_id.get(move._origin.id, [])

    def _set_lot_ids(self):
        """
        Setting the lot_ids of a stock move should adapt the reservation following these rules:

        1. Removing a lot should remove its reference from sml but not the reserved quantity.
        2. Additional lots should be handled sequentially assigning the maximum between the
           remaining demand and the available quantity of the lot if none is available.
        """
        # Read the lots to set beforehand: writing the move lines of a move
        # recomputes `lot_ids` of the other moves from their move lines
        lots_by_move = {move: move.lot_ids for move in self}
        for move in self:
            if not move.product_id.tracking:
                continue
            move_lots = lots_by_move[move]
            if move.state == 'assigned' and all(ml.lot_id in move_lots for ml in move.move_line_ids) and move.move_line_ids.lot_id == move_lots:
                continue
            product = move.product_id
            uom = move.product_id.uom_id if move.product_id.tracking == 'serial' else move.uom_id
            move_lines_commands = []
            lot_id_by_name = {lot.name: lot.id for lot in move_lots}
            available_move_line_ids = []
            free_uom_qty = move.uom_id._compute_quantity(max(move.quantity, move.product_uom_qty), product.uom_id)
            assigned_lot_ids = set()
            for ml in move.move_line_ids:
                lot_name = ml.lot_id.name or ml.lot_name
                if ml.uom_id.is_zero(ml.quantity):
                    continue
                elif not ml.lot_id and not ml.lot_name:
                    available_move_line_ids.append(ml.id)
                elif lot_name in lot_id_by_name:
                    lot_id = lot_id_by_name[lot_name]
                    assigned_lot_ids.add(lot_id)
                    free_uom_qty -= ml.uom_id._compute_quantity(ml.quantity, product.uom_id)
                    move_lines_commands.append(Command.update(ml.id, {'lot_id': lot_id}))
                else:
                    move_lines_commands.append(Command.delete(ml.id))
            should_bypass_reservation = move._should_bypass_reservation()
            available_move_lines = self.env['stock.move.line'].browse(available_move_line_ids)
            # Since each lot needs to be represented by a move line we will by default
            # reserve at least 1 unit (in the product.uom_id) for each lot the
            # exceeding free_uom_qty can then be assigned from available quantity
            extra_uom_qty = free_uom_qty - len(set(move_lots.ids) - assigned_lot_ids)
            if not should_bypass_reservation:
                quants_by_lot = self.env['stock.quant']._gather(move.product_id, move.location_id).grouped('lot_id')
            for lot in move_lots:
                if lot.id in assigned_lot_ids:
                    continue
                if should_bypass_reservation:
                    if available_move_lines:
                        # Updates an existing line without lot.
                        move_line = available_move_lines[0]
                        new_vals = {
                            'lot_id': lot.id,
                            'lot_name': lot.name,
                            'uom_id': uom.id,
                            'quantity': 1.0 if move.product_id.tracking == 'serial' else move_line.quantity
                        }
                        move_lines_commands.append(Command.update(move_line.id, new_vals))
                        available_move_lines -= move_line
                        extra_uom_qty -= uom._compute_quantity(new_vals['quantity'], product.uom_id) - 1
                    else:
                        # No line to update creates a new one.
                        quantity_to_reserve = 1.0
                        # For lot tracked product reserve the maximal available quantity
                        if move.product_id.tracking == 'lot' and product.uom_id.compare(extra_uom_qty, 0.0) > 0:
                            quantity_to_reserve += extra_uom_qty
                            extra_uom_qty = 0
                        move_line_vals = move._prepare_move_line_vals(quantity=quantity_to_reserve)
                        move_line_vals.update({'lot_id': lot.id, 'lot_name': lot.name})
                        if move.product_id.tracking == 'serial':
                            move_line_vals.update({'quantity': 1.0, 'uom_id': product.uom_id.id})
                        move_lines_commands.append(Command.create(move_line_vals))
                else:
                    reserved = False
                    quants_to_reserve = quants_by_lot.get(lot, self.env['stock.quant'])
                    for quant in quants_to_reserve:
                        if reserved and product.uom_id.compare(extra_uom_qty, 0.0) <= 0:
                            break
                        quant_qty = quant.quantity if move.is_scrap else quant.available_quantity
                        if not quant.lot_id or product.uom_id.compare(quant_qty, 0.0) <= 0:
                            continue
                        quantity_to_reserve = min(quant_qty, max(extra_uom_qty if reserved else extra_uom_qty + 1, 1))
                        if product.uom_id.compare(quantity_to_reserve, 0.0) > 0:
                            move_line_vals = move._prepare_move_line_vals(quantity=quantity_to_reserve, reserved_quant=quant)
                            move_line_vals.update({'lot_id': lot.id, 'lot_name': lot.name})
                            if move.product_id.tracking == 'serial':
                                quantity_to_reserve = 1
                                move_line_vals.update({'quantity': 1.0, 'uom_id': product.uom_id.id})
                            move_lines_commands.append(Command.create(move_line_vals))
                            extra_uom_qty -= quantity_to_reserve if reserved else quantity_to_reserve - 1
                            reserved = True
                    # If no reservation has been made from existing quant reserve a qty of 1 product.uom_id
                    if not reserved:
                        move_line_vals = move._prepare_move_line_vals(quantity=1.0)
                        move_line_vals.update({'lot_id': lot.id, 'lot_name': lot.name})
                        if move.product_id.tracking == 'serial':
                            move_line_vals.update({'quantity': 1.0, 'uom_id': product.uom_id.id})
                        move_lines_commands.append(Command.create(move_line_vals))
            if not should_bypass_reservation and available_move_line_ids:
                # Unlink and re-create empty move lines to alter the reservation order and prioritise
                # lot set move lines in un-reservation process relying on the process decrease
                move_lines_commands.extend(Command.delete(id) for id in available_move_line_ids)
                for move_line in available_move_lines:
                    if product.uom_id.compare(extra_uom_qty, 0.0) <= 0:
                        break
                    ml_quantity = move_line.uom_id._compute_quantity(move_line.quantity, product.uom_id)
                    quantity_to_reserve = min(ml_quantity, extra_uom_qty)
                    new_ml_quantity = product.uom_id._compute_quantity(quantity_to_reserve, move_line.uom_id)
                    move_lines_commands.append(Command.create(move_line.copy_data({'quantity': new_ml_quantity, 'picked': move_line.picked})[0]))
                    extra_uom_qty -= quantity_to_reserve
            existing_move_lines = move.move_line_ids
            move.write({'move_line_ids': move_lines_commands})
            (move.move_line_ids - existing_move_lines)._apply_putaway_strategy()
            # When `quantity` is written in the same call as `lot_ids`, the
            # user-set value is kept and the recompute triggered by this
            # inverse rewriting `move_line_ids` does not override it. Force
            # the recompute to keep `quantity` in sync with the move lines.
            # Not mark_to_compute(): `quantity` is protected while being written,
            # and mark_to_compute() would skip it.
            if any(command[0] == Command.DELETE for command in move_lines_commands):
                self.env.add_to_compute(move._fields['quantity'], move)

    @api.depends('picking_type_id', 'date', 'priority', 'state')
    def _compute_reservation_date(self):
        for move in self:
            if move.picking_type_id.reservation_method == 'by_date' and move.state in ['draft', 'confirmed', 'waiting', 'partially_available']:
                days = move.picking_type_id.reservation_days_before
                if move.priority == '1':
                    days = move.picking_type_id.reservation_days_before_priority
                move.reservation_date = fields.Date.to_date(move.date) - timedelta(days=days)
            elif move.picking_type_id.reservation_method == 'manual':
                move.reservation_date = False

    @api.depends('uom_id')
    def _compute_packaging_uom_id(self):
        for move in self:
            move.packaging_uom_id = move.uom_id

    @api.depends('product_uom_qty', 'packaging_uom_id')
    def _compute_packaging_uom_qty(self):
        for move in self:
            if move.packaging_uom_id:
                move.packaging_uom_qty = move.uom_id._compute_quantity(move.product_uom_qty, move.packaging_uom_id)

    @api.depends(
        'has_tracking',
        'picking_type_id.use_create_lots',
        'picking_type_id.use_existing_lots',
        'state',
        'origin_returned_move_id',
        'product_id.type',
        'picking_code',
    )
    def _compute_show_info(self):
        for move in self:
            move.show_quant = move.picking_code != 'incoming'\
                           and move.product_id.is_storable\
                           and not (move.product_id.tracking in ['lot', 'serial'] and move.picking_type_id.use_create_lots and not move.picking_type_id.use_existing_lots)
            move.show_lots_text = move.product_id.tracking in ['lot', 'serial']\
                and move.picking_type_id.use_create_lots\
                and not move.picking_type_id.use_existing_lots\
                and move.state != 'done' \
                and not move.origin_returned_move_id.id
            move.show_lots_m2o = not move.show_quant\
                and not move.show_lots_text\
                and move.product_id.tracking in ['lot', 'serial']\
                and (move.picking_type_id.use_existing_lots or move.state == 'done' or move.origin_returned_move_id.id)

    @api.model
    def default_get(self, fields):
        # We override the default_get to make stock moves created after the picking was confirmed
        # directly as available in immediate transfer mode. This allows to create extra move lines
        # in the fp view. In planned transfer, the stock move are marked as `additional` and will be
        # auto-confirmed.
        defaults = super().default_get(fields)
        if self.env.context.get('default_picking_id'):
            picking_id = self.env['stock.picking'].browse(self.env.context['default_picking_id'])
            if picking_id.state == 'done':
                if 'state' not in defaults:
                    defaults['state'] = 'done'
                defaults['additional'] = True
            elif picking_id.state not in ['cancel', 'draft', 'done']:
                defaults['additional'] = True  # to trigger `_autoconfirm_picking`
        return defaults

    @api.depends('picking_id', 'product_id', 'location_id', 'location_dest_id')
    def _compute_display_name(self):
        for move in self:
            move.display_name = '%s%s%s>%s' % (
                move.picking_id.origin and '%s/' % move.picking_id.origin or '',
                move.product_id.code and '%s: ' % move.product_id.code or '',
                move.location_id.name, move.location_dest_id.name)

    def _set_references(self):
        moves = self.filtered(lambda m: not m.reference_ids and m.picking_id)
        for picking, group_moves in moves.grouped('picking_id').items():
            if not picking.reference_ids:
                continue
            group_moves.reference_ids = picking.reference_ids

    @api.depends('product_id', 'picking_type_id', 'description_picking_manual')
    def _compute_description_picking(self):
        for move in self:
            if move.description_picking_manual:
                move.description_picking = move.description_picking_manual
            elif move.product_id:
                product = move.product_id.with_context(lang=move._get_lang())
                move.description_picking = product._get_picking_description(move.picking_type_id) or move._get_description()
            else:
                move.description_picking = ""

    @api.depends('product_id', 'quantity_product_uom')
    def _compute_weight(self):
        for move in self:
            move.weight = move.quantity_product_uom * move.product_id.weight

    def _get_description(self):
        product = self.product_id.with_context(lang=self._get_lang())
        return product._get_description(self.picking_type_id)

    def _inverse_description_picking(self):
        for move in self:
            move.description_picking_manual = move.description_picking

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('move_line_ids') and 'lot_ids' in vals:
                vals.pop('lot_ids')
            picking_id = self.env['stock.picking'].browse(vals.get('picking_id'))
            if picking_id.state == 'done' and vals.get('state') != 'done':
                vals['state'] = 'done'
            if vals.get('state') == 'done':
                vals['picked'] = True
            if vals.get('description_picking') and vals.get('product_id') and picking_id.state != 'done':
                # we don't want the picking description to be stored unless it was manually added or the picking is already done
                product = self.env['product.product'].browse(vals.get('product_id'))
                if vals.get('description_picking') == product._get_picking_description(picking_id.picking_type_id):
                    vals.pop('description_picking')
        res = super().create(vals_list)
        res._update_orderpoints()
        res._set_references()
        return res

    def write(self, vals):
        # Handle the write on the initial demand by updating the reserved quantity and logging
        # messages according to the state of the stock.move records.
        receipt_moves_to_reassign = self.env['stock.move']
        move_to_recompute_state = self.env['stock.move']
        move_to_check_location = self.env['stock.move']
        if 'quantity' in vals:
            if any(move.state == 'cancel' for move in self):
                raise UserError(_('You cannot change a cancelled stock move, create a new line instead.'))
        if 'uom_id' in vals and any(move.state == 'done' for move in self) and not self.env.context.get('skip_uom_conversion'):
            raise UserError(_('You cannot change the UoM for a stock move that has been set to \'Done\'.'))
        if 'product_uom_qty' in vals:
            for move in self.filtered(lambda m: m.state not in ('done', 'draft') and m.picking_id):
                if move.uom_id.compare(vals['product_uom_qty'], move.product_uom_qty):
                    self.env['stock.move.line']._log_message(move.picking_id, move, 'stock.track_move_template', vals)
            if self.env.context.get('do_not_unreserve') is None:
                move_to_unreserve = self.filtered(
                    lambda m: m.state not in ['draft', 'done', 'cancel'] and m.uom_id.compare(m.quantity, vals.get('product_uom_qty')) == 1
                )
                move_to_unreserve._do_unreserve()
                (self - move_to_unreserve).filtered(lambda m: m.state == 'assigned').write({'state': 'partially_available'})
                # When editing the initial demand, directly run again action assign on receipt moves.
                receipt_moves_to_reassign |= move_to_unreserve.filtered(lambda m: m.location_id.usage == 'supplier')
                receipt_moves_to_reassign |= (self - move_to_unreserve).filtered(
                    lambda m:
                        m.location_id.usage == 'supplier' and
                        m.state in ('partially_available', 'assigned')
                )
                move_to_recompute_state |= self - move_to_unreserve - receipt_moves_to_reassign
        if 'date_deadline' in vals:
            self._set_date_deadline(vals.get('date_deadline'))
        if 'move_orig_ids' in vals or ('move_line_ids' in vals and 'quantity' in vals):
            move_to_recompute_state |= self.filtered(lambda m: m.state not in ['draft', 'cancel', 'done'])
        if 'location_id' in vals:
            move_to_check_location = self.filtered(lambda m: m.location_id.id != vals.get('location_id'))
        if 'product_id' in vals or 'location_id' in vals or 'location_dest_id' in vals:
            self._update_orderpoints()
        res = super().write(vals)
        if move_to_recompute_state:
            move_to_recompute_state._recompute_state()
        if move_to_check_location:
            for ml in move_to_check_location.move_line_ids:
                parent_path = [int(loc_id) for loc_id in ml.location_id.parent_path.split('/')[:-1]]
                if move_to_check_location.location_id.id not in parent_path:
                    receipt_moves_to_reassign |= move_to_check_location
                    move_to_check_location.procure_method = 'make_to_stock'
                    move_to_check_location.move_orig_ids = [Command.clear()]
                    ml.unlink()
        if 'location_id' in vals or 'location_dest_id' in vals:
            wh_by_moves = defaultdict(self.env['stock.move'].browse)
            for move in self:
                move_warehouse = move.location_id.warehouse_id or move.location_dest_id.warehouse_id
                if move_warehouse == move.warehouse_id:
                    continue
                wh_by_moves[move_warehouse] |= move
            for warehouse, moves in wh_by_moves.items():
                moves.warehouse_id = warehouse.id
        if receipt_moves_to_reassign:
            receipt_moves_to_reassign._action_assign()
        if ('product_id' in vals or 'state' in vals or 'date' in vals or 'product_uom_qty' in vals or
                'location_id' in vals or 'location_dest_id' in vals):
            self._update_orderpoints()
        if 'picking_id' in vals:
            self._set_references()
        if self.env['stock.picking']._is_batch_feature_enabled() and\
           'state' in vals and vals['state'] in ('partially_available', 'assigned'):
            for picking in self.picking_id:
                if picking.state != 'assigned':
                    continue
                picking._find_auto_batch()
        return res

    def _update_orderpoints(self):
        """ Manually mark the relevant orderpoints for re-computation.
        This allows us to only recompute the qty_to_order for the orderpoints in the relevant warehouse(s),
        instead of all the orderpoints linked to the product."""
        if not self:
            return
        orderpoints = self._get_orderpoints_to_update()
        orderpoints.mark_to_compute(['qty_to_order', 'qty_forecast', 'qty_to_order_computed', 'deadline_date'])

    def _get_orderpoints_to_update(self):
        domains = []
        for move in self:
            domain_for_move = Domain('product_id', '=', move.product_id.id)
            wh_ids = move.location_id.warehouse_id.ids + move.location_dest_id.warehouse_id.ids
            if wh_ids:
                domain_for_move &= Domain('warehouse_id', 'in', wh_ids)
            domains.append(domain_for_move)
        orderpoints = self.env['stock.warehouse.orderpoint'].sudo().search(Domain.OR(domains), order='id')
        return orderpoints

    def _delay_alert_get_documents(self):
        """Returns a list of recordset of the documents linked to the stock.move in `self` in order
        to post the delay alert next activity. These documents are deduplicated. This method is meant
        to be overridden by other modules, each of them adding an element by type of recordset on
        this list.

        :return: a list of recordset of the documents linked to `self`
        :rtype: list
        """
        return list(self.mapped('picking_id'))

    def _propagate_date_log_note(self, move_orig):
        """Post a deadline change alert log note on the documents linked to `self`."""
        # TODO : get the end document (PO/SO/MO)
        doc_orig = move_orig._delay_alert_get_documents()
        documents = self._delay_alert_get_documents()
        if not documents or not doc_orig:
            return

        msg = _("The deadline has been automatically updated due to a delay on %s.", doc_orig[0]._get_html_link())
        msg_subject = _("Deadline updated due to delay on %s", doc_orig[0].name)
        # write the message on each document
        for doc in documents:
            last_message = doc.message_ids[:1]
            # Avoids to write the exact same message multiple times.
            if last_message and last_message.subject == msg_subject:
                continue
            odoobot_id = self.env['ir.model.data']._xmlid_to_res_id("base.partner_root")
            doc.message_post(body=msg, author_id=odoobot_id, subject=msg_subject)

    def action_add_packages(self):
        """ Opens a list of suitable packages to add to a picking.
        """
        picking = self.env['stock.picking'].browse(self.env.context.get('picking_id'))
        if not picking:
            raise UserError(self.env._("You need a transfer to add these packages to."))
        return {
            'name': self.env._("Select Packages to Move"),
            'type': 'ir.actions.act_window',
            'res_model': 'stock.package',
            'view_mode': 'list',
            'views': [(self.env.ref('stock.stock_package_view_add_list').id, 'list')],
            'target': 'new',
            'domain': [('location_id', 'child_of', picking.location_id.id)],
            'context': {
                'picking_id': picking.id,
            },
        }

    def action_print_reception_report(self):
        # Quantities needs to be expressed as string to support python + js calls to report.
        quantities = ','.join(float_repr(qty, 0) for qty in self.mapped('product_uom_qty'))
        data = {
            'docids': self.ids,
            'quantity': quantities,
        }
        return self.env.ref('stock.label_picking').report_action(self, data=data, config=False)

    def action_open_label_layout(self):
        view = self.env.ref('stock.product_label_layout_form_picking')
        return {
            'name': _('Choose Labels Layout'),
            'type': 'ir.actions.act_window',
            'res_model': 'product.label.layout',
            'views': [(view.id, 'form')],
            'target': 'new',
            'context': {
                'default_product_ids': self.product_id.ids,
                'default_move_ids': self.ids,
                'default_move_quantity': 'move',
            },
        }

    def action_show_details(self):
        """ Returns an action that will open a form view (in a popup) allowing to work on all the
        move lines of a particular move. This form view is used when "show operations" is not
        checked on the picking type.
        """
        self.ensure_one()
        view = self.env.ref('stock.view_stock_move_operations')
        action = {
            'name': _('Detailed Operations'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'stock.move',
            'views': [(view.id, 'form')],
            'view_id': view.id,
            'target': 'new',
            'res_id': self.id,
            'context': dict(
                self.env.context,
                auto_pick_move_lines=self.picked,
            ),
        }
        if self.env.context.get('show_picking') and self.picking_id.batch_id:
            action['name'] = self.env._('Open: Stock Move')
            action['context']['default_picking_id'] = self.picking_id.id
            action['context']['display_name_partner'] = True
        return action

    def action_product_forecast_report(self):
        self.ensure_one()
        action = self.product_id.action_product_forecast_report()
        action['context'] = {
            'active_id': self.product_id.id,
            'active_model': 'product.product',
            'move_to_match_ids': self.ids,
        }
        if self._is_consuming():
            warehouse = self.location_id.warehouse_id
        else:
            warehouse = self.location_dest_id.warehouse_id

        if warehouse:
            action['context']['warehouse_id'] = warehouse.id
        return action

    def _do_unreserve(self):
        moves_to_unreserve = OrderedSet()
        for move in self:
            if move.state == 'cancel' or (move.state == 'done' and move.location_dest_usage == 'inventory') or move.picked:
                # We may have cancelled move in an open picking in a "propagate_cancel" scenario.
                # We may have done move in an open picking in a scrap scenario.
                continue
            elif move.state == 'done':
                raise UserError(_("You cannot unreserve a stock move that has been set to 'Done'."))
            moves_to_unreserve.add(move.id)
        moves_to_unreserve = self.env['stock.move'].browse(moves_to_unreserve)

        ml_to_unlink = OrderedSet()
        moves_not_to_recompute = OrderedSet()
        for ml in moves_to_unreserve.move_line_ids:
            if ml.picked:
                moves_not_to_recompute.add(ml.move_id.id)
                continue
            ml_to_unlink.add(ml.id)
        ml_to_unlink = self.env['stock.move.line'].browse(ml_to_unlink)
        moves_not_to_recompute = self.env['stock.move'].browse(moves_not_to_recompute)

        ml_to_unlink.unlink()
        # `write` on `stock.move.line` doesn't call `_recompute_state` (unlike to `unlink`),
        # so it must be called for each move where no move line has been deleted.
        if ml_to_unlink:
            self.env.invalidate_all()  # test_propagate_quantity_on_backorders: workorder states are not recomputed
        (moves_to_unreserve - moves_not_to_recompute)._recompute_state()
        return True

    def _can_create_lot(self):
        return self.picking_type_id.use_existing_lots

    def _generate_serial_numbers(self, next_serial, next_serial_count=False, location_id=False):
        """ This method will generate `lot_name` from a string (field
        `next_serial`) and create a move line for each generated `lot_name`.
        """
        self.ensure_one()
        if not location_id:
            location_id = self.location_dest_id
        count = next_serial_count or self.next_serial_count
        if not count:
            raise ValidationError(_("The number of Serial Numbers to generate must be greater than zero."))
        lot_names = self.env['stock.lot'].generate_lot_names(next_serial, count, self.product_id.lot_sequence_id)
        field_data = [{'lot_name': lot_name['lot_name'], 'quantity': 1} for lot_name in lot_names]
        if self._can_create_lot():
            self._create_lot_ids_from_move_line_vals(field_data, self.product_id.id, self.company_id.id)
        move_lines_commands = self._generate_serial_move_line_commands(field_data)
        self.move_line_ids = move_lines_commands
        return True

    def _create_lot_ids_from_move_line_vals(self, vals_list, product_id, company_id=False):
        """ This method will search or create the lot_id from the lot_name and set it in the vals_list
        """
        lot_names = [vals['lot_name'] for vals in vals_list if vals.get('lot_name')]
        lot_ids = self.env['stock.lot'].search([
            ('product_id', '=', product_id),
            '|', ('company_id', '=', company_id), ('company_id', '=', False),
            ('name', 'in', lot_names),
        ])
        lot_id_names = set(lot_ids.mapped('name'))
        lot_names = [lot_name for lot_name in lot_names if lot_name not in lot_id_names]  # lot_names not found to create
        lots_to_create_vals = [
            {'product_id': product_id, 'name': lot_name}
            for lot_name in lot_names
        ]
        lot_ids |= self.env['stock.lot'].create(lots_to_create_vals)

        lot_id_by_name = {lot.name: lot.id for lot in lot_ids}
        for vals in vals_list:
            lot_name = vals.get('lot_name', None)
            if not lot_name:
                continue
            vals['lot_id'] = lot_id_by_name[lot_name]
            vals['lot_name'] = False

    @api.model
    def split_lots(self, lots):
        breaking_char = '\n'
        separation_char = '\t'
        options = False

        if not lots:
            return []  # Skip if the `lot_name` doesn't contain multiple values.

        # Checks the lines and prepares the move lines' values.
        split_lines = lots.split(breaking_char)
        split_lines = list(filter(None, split_lines))
        move_lines_vals = []
        for lot_text in split_lines:
            move_line_vals = {
                'lot_name': lot_text,
                'quantity': 1,
            }
            # Semicolons are also used for separation but for convenience we
            # replace them to work only with tabs.
            lot_text_parts = lot_text.replace(';', separation_char).split(separation_char)
            options = options or self._get_formating_options(lot_text_parts[1:])
            for extra_string in lot_text_parts[1:]:
                field_data = self._convert_string_into_field_data(extra_string, options)
                if field_data:
                    lot_text = lot_text_parts[0]
                    if field_data == "ignore":
                        # Got an unusable data for this move, updates only the lot_name part.
                        move_line_vals.update(lot_name=lot_text)
                    else:
                        move_line_vals.update(**field_data, lot_name=lot_text)
                else:
                    # At least this part of the string is erronous and can't be converted,
                    # don't try to guess and simply use the full string as the lot name.
                    move_line_vals['lot_name'] = lot_text
                    break
            move_lines_vals.append(move_line_vals)
        return move_lines_vals

    @api.model
    def action_generate_lot_line_vals(self, context_data, mode, first_lot, count, lot_text):
        if not context_data.get('default_product_id'):
            raise UserError(_("No product found to generate Serials/Lots for."))
        assert mode in ('generate', 'import')
        default_vals = {}

        def generate_lot_qty(quantity, qty_per_lot, uom):
            if qty_per_lot <= 0:
                raise UserError(_("The quantity per lot should always be a positive value."))
            line_count = int(quantity // qty_per_lot)
            leftover = quantity % qty_per_lot
            qty_array = [qty_per_lot] * line_count
            if not uom.is_zero(leftover):
                qty_array.append(leftover)
            return qty_array

        # Get default values
        def remove_prefix(text, prefix):
            if text.startswith(prefix):
                return text[len(prefix):]
            return text
        for key in context_data:
            if key.startswith('default_'):
                default_vals[remove_prefix(key, 'default_')] = context_data[key]

        if default_vals['tracking'] == 'lot' and mode == 'generate':
            product = self.env['product.product'].browse(default_vals['product_id'])
            lot_qties = generate_lot_qty(default_vals['quantity'], count, product.uom_id)
        else:
            lot_qties = [1] * count

        product = self.env['product.product'].browse(default_vals['product_id'])
        if mode == 'generate':
            lot_names = self.env['stock.lot'].generate_lot_names(first_lot, len(lot_qties), product.lot_sequence_id)
        elif mode == 'import':
            lot_names = self.split_lots(lot_text)
            lot_qties = [1] * len(lot_names)

        vals_list = []
        loc_dest = self.env['stock.location'].browse(default_vals['location_dest_id'])
        for lot, qty in zip(lot_names, lot_qties):
            if not lot.get('quantity'):
                lot['quantity'] = qty
            putaway_loc_dest = loc_dest._get_putaway_strategy(product, lot['quantity'])
            vals_list.append({**default_vals,
                             **lot,
                             'location_dest_id': putaway_loc_dest.id,
                             'uom_id': default_vals.get('uom_id', product.uom_id.id),
                            })
        if default_vals.get('picking_type_id'):
            picking_type = self.env['stock.picking.type'].browse(default_vals['picking_type_id'])
            if picking_type.use_existing_lots or context_data.get('force_lot_m2o'):
                self._create_lot_ids_from_move_line_vals(
                    vals_list, default_vals['product_id'], default_vals['company_id']
                )
        # format many2one values for webclient, id + display_name
        for values in vals_list:
            for key, value in values.items():
                if key in self.env['stock.move.line'] and isinstance(self.env['stock.move.line'][key], models.Model):
                    values[key] = {
                        'id': value,
                        'display_name': (
                            self.env['stock.move.line'][key]
                            .browse(value)
                            .with_context(show_lot_removal_date=context_data.get('show_lot_removal_date')).display_name
                        ),
                    }
        if product.lot_sequence_id and first_lot:
            current_sequence = product.lot_sequence_id._get_current_sequence()
            increment = product.lot_sequence_id.number_increment
            first_number = current_sequence.number_next_actual - increment
            final_number = first_number
            # Since the value might have been incremented by the "New" button of the "Generate Serial Numbers" wizard
            # we need to consider both the decremented and the current value of the sequence
            if first_lot == product.lot_sequence_id.get_next_char(first_number):
                final_number = first_number + len(lot_qties)
            elif first_lot == product.lot_sequence_id.get_next_char(first_number + increment):
                final_number = first_number + increment + len(lot_qties)
            if first_number != final_number:
                current_sequence.sudo().write({'number_next_actual': final_number})
        return vals_list

    def _push_apply(self):
        move_vals_list = []
        move_auto = set()

        StockRule = self.env['stock.rule']
        StockMove = self.env['stock.move']

        for move in self:
            warehouse_id = move.warehouse_id or move.picking_id.picking_type_id.warehouse_id
            if not move.location_dest_id.warehouse_id:
                warehouse_id = False

            # Multi companies check
            if move.location_dest_id.company_id not in self.env.companies:
                StockRule = StockRule.sudo()
                StockMove = StockMove.sudo()
                move = move.with_context(allowed_companies=move.env.user.company_ids.ids)

            route_ids = move.route_ids

            # Group by exclusion keys and evaluate rules
            mls_by_rule = defaultdict(lambda: self.env['stock.move.line'])
            for (location_dest, package), mls in move.move_line_ids.grouped(lambda m: (m.location_dest_id, m.result_package_id)).items():
                if package:
                    related_packages = self.env['stock.package'].search_fetch(
                        [('id', 'parent_of', move.move_line_ids.result_package_id.ids)], ['package_type_id'])
                    route_ids |= related_packages.package_type_id.route_ids
                rule = StockRule._get_push_rule(move, location_dest, route_ids, warehouse_id)
                if rule:
                    mls_by_rule[rule] |= mls

            # in case of neg_move push, We apply push rules on moves with -ve quantity without move_lines
            if not move.move_line_ids:
                rule = StockRule._get_push_rule(move, move.location_dest_id, route_ids, warehouse_id)
                if rule:
                    mls_by_rule[rule] |= self.env['stock.move.line']

            for rule, mls in mls_by_rule.items():
                if rule.auto == 'transparent':
                    mls.location_dest_id = rule.location_dest_id._get_putaway_strategy(mls.product_id) or rule.location_dest_id
                    move_auto.add(move.id)
                else:
                    move_vals = move.copy_data(rule._push_prepare_move_copy_values(move))[0]
                    move_vals['product_uom_qty'] = sum(mls.mapped('quantity')) if mls else move.product_uom_qty
                    move_vals_list.append(move_vals)

        moves_auto = StockMove.browse(move_auto)
        new_moves = StockMove.create(move_vals_list)
        new_moves.filtered(lambda m: m._should_bypass_reservation()).write({'procure_method': 'make_to_stock'})

        # Recursively apply push rules on auto moves
        if moves_auto:
            new_moves |= moves_auto._push_apply()

        # Locations dest has been updated on stock.move.line but the move still have its original dest loc.
        for move in moves_auto:
            move.write({'location_dest_id': move.move_line_ids[0].location_dest_id})

        new_moves = new_moves.sudo()._action_confirm()
        return new_moves

    def _merge_moves_fields(self):
        """ This method will return a dict of stock move’s values that represent the values of all moves in `self` merged. """
        state = self._get_relevant_state_among_moves()
        origin = '/'.join(set(self.filtered(lambda m: m.origin).mapped('origin')))
        return {
            'product_uom_qty': sum(self.mapped('product_uom_qty')),
            'date': min(self.mapped('date')) if all(p.move_type == 'direct' for p in self.picking_id) else max(self.mapped('date')),
            'move_dest_ids': [(4, m.id) for m in self.mapped('move_dest_ids')],
            'move_orig_ids': [(4, m.id) for m in self.mapped('move_orig_ids')],
            'state': state,
            'origin': origin,
        }

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        fields = [
            'product_id', 'price_unit', 'procure_method', 'location_id', 'location_dest_id', 'forecasted_location_id',
            'uom_id', 'restrict_partner_id', 'origin_returned_move_id',
            'propagate_cancel', 'description_picking', 'never_product_template_attribute_value_ids', 'is_allocated',
        ]
        if self.env['ir.config_parameter'].sudo().get_bool('stock.merge_only_same_date'):
            fields.append('date')
        if not self.env['ir.config_parameter'].sudo().get_bool('stock.merge_ignore_date_deadline'):
            fields.append('date_deadline')
        return fields

    @api.model
    def _prepare_merge_negative_moves_excluded_distinct_fields(self):
        return ['description_picking']

    def _clean_merged(self):
        """Cleanup hook used when merging moves"""
        self.write({'propagate_cancel': False})

    def _update_candidate_moves_list(self, candidate_moves_set):
        for picking in self.mapped('picking_id'):
            candidate_moves_set.add(picking.move_ids)

    def _merge_move_itemgetter(self, distinct_fields, excluded_fields=None):
        fields = set(distinct_fields or []) - set(excluded_fields or [])
        float_fields = {f_name for f_name in fields if self.env['stock.move']._fields[f_name].type == 'float'}
        base_getter = itemgetter(*fields - float_fields)

        if not float_fields:
            return base_getter

        float_precision = {f_name: (self.env['stock.move']._fields[f_name].get_digits(self.env) or (False, 2))[1] for f_name in float_fields}
        if 'price_unit' in float_fields:
            price_unit_prec = self.env['decimal.precision'].precision_get('Product Price')
            currency_precision = min(self.company_id.mapped('currency_id.decimal_places')) if self.company_id else False
            float_precision['price_unit'] = min(currency_precision, price_unit_prec) if currency_precision else price_unit_prec

        def _get_formatted_float_fields(move, f_name, precision):
            # Round and cast the value of move.f_name into a string so that rounding errors do not prevent the merge
            rounded_value = float_round(move[f_name], precision_digits=precision[f_name])
            return "{:.{precision}f}".format(rounded_value, precision=precision[f_name])

        return lambda move: base_getter(move) + tuple(_get_formatted_float_fields(move, f_name, float_precision) for f_name in float_fields)

    def _merge_moves(self, merge_into=False):
        """ This method will, for each move in `self`, go up in their linked picking and try to
        find in their existing moves a candidate into which we can merge the move.
        :return: Recordset of moves passed to this method. If some of the passed moves were merged
        into another existing one, return this one and not the (now unlinked) original.
        """

        candidate_moves_set = set()
        if not merge_into:
            self._update_candidate_moves_list(candidate_moves_set)
        else:
            candidate_moves_set.add(merge_into | self)

        distinct_fields = (self | self.env['stock.move'].concat(candidate_moves_set))._prepare_merge_moves_distinct_fields()

        # Move removed after merge
        moves_to_unlink = self.env['stock.move']
        # Moves successfully merged
        merged_moves = self.env['stock.move']
        # Emptied moves
        moves_to_cancel = self.env['stock.move']

        moves_by_neg_key = defaultdict(lambda: self.env['stock.move'])
        # Need to check less fields for negative moves as some might not be set.
        neg_qty_moves = self.filtered(lambda m: m.uom_id.compare(m.product_qty, 0.0) < 0)
        # Detach their picking as they will either get absorbed or create a backorder, so no extra logs will be put in the chatter
        neg_qty_moves.picking_id = False
        excluded_fields = self._prepare_merge_negative_moves_excluded_distinct_fields()
        neg_key = self._merge_move_itemgetter(distinct_fields, excluded_fields)
        price_unit_prec = self.env['decimal.precision'].precision_get('Product Price')

        for candidate_moves in candidate_moves_set:
            # First step find move to merge.
            candidate_moves = candidate_moves.filtered(lambda m: m.state not in ('done', 'cancel', 'draft')) - neg_qty_moves
            for __, g in groupby(candidate_moves, key=self._merge_move_itemgetter(distinct_fields)):
                moves = self.env['stock.move'].concat(g)
                # Merge all positive moves together
                if len(moves) > 1:
                    # link all move lines to record 0 (the one we will keep).
                    moves.mapped('move_line_ids').write({'move_id': moves[0].id})
                    # merge move data
                    moves[0].write(moves._merge_moves_fields())
                    # update merged moves dicts
                    moves_to_unlink |= moves[1:]
                    merged_moves |= moves[0]
                # Add the now single positive move to its limited key record
                moves_by_neg_key[neg_key(moves[0])] |= moves[0]

        for neg_move in neg_qty_moves:
            # Check all the candidates that matches the same limited key, and adjust their quantities to absorb negative moves
            for pos_move in moves_by_neg_key.get(neg_key(neg_move), []):
                new_total_value = pos_move.product_qty * pos_move.price_unit + neg_move.product_qty * neg_move.price_unit
                # If quantity can be fully absorbed by a single move, update its quantity and remove the negative move
                if pos_move.uom_id.compare(pos_move.product_uom_qty, abs(neg_move.product_uom_qty)) >= 0:
                    pos_move.product_uom_qty += neg_move.product_uom_qty
                    pos_move.write({
                        'price_unit': float_round(new_total_value / pos_move.product_qty, precision_digits=price_unit_prec) if pos_move.product_qty else 0,
                        'move_dest_ids': [Command.link(m.id) for m in neg_move.mapped('move_dest_ids') if m.location_id == pos_move.location_dest_id],
                        'move_orig_ids': [Command.link(m.id) for m in neg_move.mapped('move_orig_ids') if m.location_dest_id == pos_move.location_id],
                    })
                    merged_moves |= pos_move
                    moves_to_unlink |= neg_move
                    if pos_move.uom_id.is_zero(pos_move.product_uom_qty):
                        moves_to_cancel |= pos_move
                    break
                neg_move.product_uom_qty += pos_move.product_uom_qty
                neg_move.price_unit = float_round(new_total_value / neg_move.product_qty, precision_digits=price_unit_prec)
                pos_move.product_uom_qty = 0
                moves_to_cancel |= pos_move

        # We are using propagate to False in order to not cancel destination moves merged in moves[0]
        (moves_to_unlink | moves_to_cancel)._clean_merged()

        if moves_to_unlink:
            moves_to_unlink._action_cancel()
            moves_to_unlink.sudo().unlink()

        if moves_to_cancel:
            moves_to_cancel.filtered(lambda m: not m.picked)._action_cancel()

        return (self | merged_moves) - moves_to_unlink

    def _get_relevant_state_among_moves(self):
        # We sort our moves by importance of state:
        #     ------------- 0
        #     | Assigned  |
        #     -------------
        #     |  Waiting  |
        #     -------------
        #     |  Partial  |
        #     -------------
        #     |  Confirm  |
        #     ------------- len-1
        sort_map = {
            'assigned': 4,
            'waiting': 3,
            'partially_available': 2,
            'confirmed': 1,
        }
        moves_todo = self\
            .filtered(lambda move: move.state not in ['cancel', 'done'] and not (move.state == 'assigned' and not move.product_uom_qty))\
            .sorted(key=lambda move: (sort_map.get(move.state, 0), move.product_uom_qty))
        if not moves_todo:
            return 'assigned'
        # The picking should be the same for all moves.
        if moves_todo[:1].picking_id and moves_todo[:1].picking_id.move_type == 'one':
            if all(not m.product_uom_qty for m in moves_todo):
                return 'assigned'
            most_important_move = moves_todo[0]
            if most_important_move.state == 'confirmed':
                return 'confirmed'
            elif most_important_move.state == 'partially_available':
                return 'confirmed'
            else:
                return moves_todo[:1].state or 'draft'
        elif moves_todo[:1].state != 'assigned' and any(move.state in ['assigned', 'partially_available'] for move in moves_todo):
            return 'partially_available'
        else:
            least_important_move = moves_todo[-1:]
            if least_important_move.state == 'confirmed' and least_important_move.product_uom_qty == 0:
                return 'assigned'
            else:
                return moves_todo[-1:].state or 'draft'

    @api.onchange('lot_ids')
    def _onchange_lot_ids(self):
        """
        Updates the quantity of the move to match the quantity resulting from the `_set_lot_ids`.
        """
        product = self.product_id
        if not product.tracking:
            return

        assigned_quantity = 0
        assignable_quantity = 0
        nb_of_assignable_sml = 0
        new_lot_names = OrderedSet(lot.name for lot in self.lot_ids if lot.name)
        for sml in self.move_line_ids:
            sml_quantity = sml.uom_id._compute_quantity(sml.quantity, self.uom_id)
            if not sml.lot_id.name and not sml.lot_name:
                assignable_quantity += sml_quantity
                nb_of_assignable_sml += 1
            elif (sml.lot_id.name or sml.lot_name) in new_lot_names:
                assigned_quantity += sml_quantity

        old_lot_names = OrderedSet(lot.name for lot in self._origin.lot_ids if lot.name) if self._origin else OrderedSet()
        extra_lot_names = new_lot_names - old_lot_names
        quantity = assigned_quantity + assignable_quantity
        if not extra_lot_names:
            self.update({'quantity': quantity})
            return
        base_location = self.picking_id.location_id or self.location_id
        extra_lot_ids = {rec.id for rec in self.env['stock.lot'].sudo().search_fetch([('product_id', '=', self.product_id.id), ('name', 'in', extra_lot_names)], ['id'])}
        quant_domain = Domain([
            ('product_id', '=', self.product_id.id),
            ('lot_id', 'in', extra_lot_ids),
            ('quantity', '!=', 0),
            ('location_id.usage', 'in', ('internal', 'transit', 'customer')),
            ('company_id', 'in', (False, self.company_id.id)),
        ])
        uom = self.uom_id
        minimal_quantity = product.uom_id._compute_quantity(1, uom)
        if self._should_bypass_reservation():
            nb_of_exceed = max(len(extra_lot_names) - nb_of_assignable_sml, 0)
            if nb_of_exceed > 0:
                quantity = max(self.product_uom_qty, quantity + nb_of_exceed * minimal_quantity)
        else:
            free_qty = self.product_uom_qty - assigned_quantity
            available_quant_domain = Domain.AND([quant_domain, Domain('location_id', 'child_of', base_location.id)])
            quant_by_lot = self.env['stock.quant'].sudo()._read_group(available_quant_domain, ['lot_id'], ['quantity:sum', 'reserved_quantity:sum'])
            available_quantity_by_lot_name = defaultdict(float)
            for lot, total_quantity, reserved_quantity in quant_by_lot:
                available_quantity_by_lot_name[lot.name] += product.uom_id._compute_quantity(total_quantity - reserved_quantity, uom)
            # Since each lot needs to be represented by a move line we will by default
            # reserve at least 1 unit (in the product.uom_id) for each lot
            free_qty -= len(new_lot_names - old_lot_names) * minimal_quantity
            new_assigned_quantity = len(new_lot_names - old_lot_names) * minimal_quantity
            for lot_name in extra_lot_names:
                if uom.compare(free_qty, 0.0) > 0:
                    extra_qty = min(available_quantity_by_lot_name[lot_name], free_qty + minimal_quantity) - minimal_quantity
                    if uom.compare(extra_qty, 0) > 0:
                        new_assigned_quantity += extra_qty
                        free_qty -= extra_qty
            quantity += max(0, new_assigned_quantity - assignable_quantity)

        self.update({'quantity': quantity})

        if self.product_id.tracking == 'serial':
            problematic_quant_domain = Domain.AND([quant_domain, ~Domain('location_id', 'child_of', base_location.id)])
            problematic_quants = self.env['stock.quant'].sudo().search(problematic_quant_domain)
            if problematic_quants:
                sn_to_location = ""
                for quant in problematic_quants:
                    sn_to_location += _("\n(%(serial_number)s) exists in location %(location)s", serial_number=quant.lot_id.display_name, location=quant.location_id.display_name)
                return {
                    'warning': {'title': _('Warning'), 'message': _('Unavailable Serial numbers. Please correct the serial numbers encoded: %(serial_numbers_to_locations)s', serial_numbers_to_locations=sn_to_location)}
            }

    @api.onchange('quantity', 'uom_id')
    def _onchange_quantity_warning(self):
        if whole_qty := self.product_id._get_whole_serial_quantity(self.quantity, self.uom_id):
            self.quantity = whole_qty
            return {
                'warning': {
                    'title': self.env._("Fractional quantity"),
                    'message': self.env._("Products tracked by serial numbers cannot be transferred in fractional amounts."
                                          " The quantity has been rounded up."),
                }
            }

    def _key_assign_picking(self):
        self.ensure_one()
        keys = (self.reference_ids, self.location_id, self.location_dest_id, self.picking_type_id, self.priority)
        if self.move_orig_ids.picking_id and not self.reference_ids:
            keys += (self.move_orig_ids.picking_id, )
        if self.partner_id and not self.reference_ids:
            keys += (self.partner_id,)
        return keys

    def _search_picking_for_assignation_domain(self):
        domain = Domain([
            ('reference_ids', 'in', self.reference_ids.ids),
            ('location_id', '=', self.location_id.id),
            ('location_dest_id', '=', (self.location_dest_id.id or self.picking_type_id.default_location_dest_id.id)),
            ('picking_type_id', '=', self.picking_type_id.id),
            ('printed', '=', False),
            ('state', 'in', ['draft', 'confirmed', 'waiting', 'partially_available', 'assigned']),
        ])
        if self.partner_id:
            picking_partner_id = self._get_picking_partner().id
            domain = Domain.AND([domain, [('partner_id', '=', picking_partner_id)]])
        if self.env['stock.picking']._is_batch_feature_enabled():
            domain = Domain.AND([
                domain,
                ['|', ('batch_id', '=', False), ('batch_id.is_wave', '=', False)],
            ])
        return domain

    def _search_picking_for_assignation(self):
        self.ensure_one()
        if not self.reference_ids:
            return self.env['stock.picking']
        domain = self._search_picking_for_assignation_domain()
        picking = self.env['stock.picking'].search(domain, limit=1)
        return picking

    def _assign_picking(self):
        """ Try to assign the moves to an existing picking that has not been
        reserved yet and has the same procurement group, locations and picking
        type (moves should already have them identical). Otherwise, create a new
        picking to assign them to. """
        Picking = self.env['stock.picking']
        grouped_moves = groupby(self, key=lambda m: m._key_assign_picking())
        for _group, moves in grouped_moves:
            moves = self.env['stock.move'].concat(moves)
            new_picking = False
            # Could pass the arguments contained in group but they are the same
            # for each move that why moves[0] is acceptable
            picking = moves[0]._search_picking_for_assignation()
            if picking:
                # If a picking is found, we'll append `move` to its move list and thus its
                # `partner_id` and `ref` field will refer to multiple records. In this
                # case, we chose to wipe them.
                vals = moves._assign_picking_values(picking)
                if vals:
                    picking.write(vals)
            else:
                # Don't create picking for negative moves since they will be
                # reverse and assign to another picking
                moves = moves.filtered(lambda m: m.uom_id.compare(m.product_uom_qty, 0.0) >= 0)
                if not moves:
                    continue
                new_picking = True
                picking = Picking.create(moves._get_new_picking_values())

            moves.write({'picking_id': picking.id})
            moves._assign_picking_post_process(new=new_picking)
        return True

    def _assign_picking_values(self, picking):
        vals = {}
        if any(picking.partner_id != m.partner_id for m in self):
            vals['partner_id'] = False
        if any(picking.origin != m.origin for m in self):
            current_origins = picking.origin.split(',') if picking.origin else []
            new_moves_origins = [move.origin for move in self if move.origin]
            new_origin = ','.join(OrderedSet(current_origins + new_moves_origins))
            if picking.origin != new_origin:
                vals['origin'] = new_origin
        return vals

    def _assign_picking_post_process(self, new=False):
        if self.env['stock.picking']._is_batch_feature_enabled():
            for picking in self.picking_id:
                picking._find_auto_batch()
        pass

    def _generate_serial_move_line_commands(self, field_data, location_dest_id=False, origin_move_line=None):
        """Return a list of commands to update the move lines (write on
        existing ones or create new ones).
        Called when user want to create and assign multiple serial numbers in
        one time (using the button/wizard or copy-paste a list in the field).

        :param field_data: A list containing dict with at least `lot_name` and `quantity`
        :type field_data: list
        :param origin_move_line: A move line to duplicate the value from, empty record by default
        :type origin_move_line: record of :class:`stock.move.line`
        :return: A list of commands to create/update :class:`stock.move.line`
        :rtype: list
        """
        self.ensure_one()
        origin_move_line = origin_move_line or self.env['stock.move.line']
        loc_dest = origin_move_line.location_dest_id or location_dest_id
        move_line_vals = {
            'picking_id': self.picking_id.id,
            'location_id': self.location_id.id,
            'product_id': self.product_id.id,
            'uom_id': self.product_id.uom_id.id,
        }
        # Select the right move lines depending of the picking type's configuration.
        move_lines = self.move_line_ids.filtered(lambda ml: not ml.lot_id and not ml.lot_name)

        if origin_move_line:
            # Copies `owner_id` and `package_id` if new move lines are created from an existing one.
            move_line_vals.update({
                'owner_id': origin_move_line.owner_id.id,
                'package_id': origin_move_line.package_id.id,
            })

        move_lines_commands = []
        qty_by_location = defaultdict(float)
        for command_vals in field_data:
            quantity = command_vals['quantity']
            # We write the lot name on an existing move line (if we have still one)...
            if move_lines:
                move_lines_commands.append(Command.update(move_lines[0].id, command_vals))
                qty_by_location[move_lines[0].location_dest_id.id] += quantity
                move_lines = move_lines[1:]
            # ... or create a new move line with the serial name.
            else:
                loc = loc_dest or self.location_dest_id._get_putaway_strategy(self.product_id, quantity=quantity, additional_qty=qty_by_location)
                new_move_line_vals = {
                    **move_line_vals,
                    **command_vals,
                    'location_dest_id': loc.id
                }
                move_lines_commands.append(Command.create(new_move_line_vals))
                qty_by_location[loc.id] += quantity
        return move_lines_commands

    def _get_formating_options(self, strings):
        return {}

    def _get_picking_partner(self):
        self.ensure_one()
        return self.picking_id.partner_id or self.env.context.get('move_picking_partner_id') or self.partner_id

    def _get_new_picking_values(self):
        """ return create values for new picking that will be linked with group
        of moves in self.
        """
        origins = self.filtered(lambda m: m.origin).mapped('origin')
        origins = list(dict.fromkeys(origins)) # create a list of unique items
        # Will display source document if any, when multiple different origins
        # are found display a maximum of 5
        if len(origins) == 0:
            origin = False
        else:
            origin = ','.join(origins[:5])
            if len(origins) > 5:
                origin += "..."
        partner = self.partner_id if len(self.partner_id) == 1 else self.env['res.partner']
        vals = {
            'origin': origin,
            'company_id': self.mapped('company_id').id,
            'user_id': False,
            'partner_id': self.env.context.get('move_picking_partner_id', partner).id,
            'picking_type_id': self.mapped('picking_type_id').id,
            'priority': '1' if any(move.priority == '1' for move in self) else '0',
            'location_id': self.mapped('location_id').id,
        }
        if self.location_dest_id.ids:
            vals['location_dest_id'] = self.location_dest_id.id

        return vals

    def _should_be_assigned(self):
        self.ensure_one()
        return bool(not self.picking_id and self.picking_type_id)

    def _action_confirm(self, merge=True, merge_into=False, create_proc=True):
        """ Confirms stock move or put it in waiting if it's linked to another move.
        :param: merge: According to this boolean, a newly confirmed move will be merged
        in another move of the same picking sharing its characteristics.
        """
        # Use OrderedSet of id (instead of recordset + |= ) for performance
        consumed_from_stock_dict = self.env.context.get('consumed_from_stock_dict', defaultdict(float))
        move_create_proc, move_to_confirm, move_waiting = OrderedSet(), OrderedSet(), OrderedSet()
        to_assign = defaultdict(OrderedSet)
        for move in self:
            if move.state != 'draft':
                continue
            # if the move is preceded, then it's waiting (if preceding move is done, then action_assign has been called already and its state is already available)
            if move.move_orig_ids:
                move_waiting.add(move.id)
            elif move.procure_method == 'make_to_order':
                move_waiting.add(move.id)
                if create_proc:
                    move_create_proc.add(move.id)
            elif move.rule_id and move.rule_id.procure_method == 'mts_else_mto':
                move_to_confirm.add(move.id)
                if create_proc:
                    move_create_proc.add(move.id)
            else:
                move_to_confirm.add(move.id)
            if move._should_be_assigned():
                key = (frozenset(move.reference_ids.ids), move.location_id.id, move.location_dest_id.id)
                to_assign[key].add(move.id)

        # create procurements for make to order moves
        procurement_requests = []
        move_create_proc = self.browse(move_create_proc)
        quantities = move_create_proc.with_context(consumed_from_stock_dict=consumed_from_stock_dict)._prepare_procurement_qty()
        for move, quantity in zip(move_create_proc, quantities):
            values = move._prepare_procurement_values()
            origin = move._prepare_procurement_origin()
            procurement_requests.append(self.env['stock.rule'].Procurement(
                move.product_id, quantity, move.uom_id,
                move.location_id, move.rule_id and move.rule_id.name or "/",
                origin, move.company_id, values))
        self.env['stock.rule'].with_context(consumed_from_stock_dict=consumed_from_stock_dict).run(procurement_requests, raise_user_error=not self.env.context.get('from_orderpoint'))

        move_to_confirm, move_waiting = self.browse(move_to_confirm).filtered(lambda m: m.state != 'cancel'), self.browse(move_waiting).filtered(lambda m: m.state != 'cancel')
        move_to_confirm.write({'state': 'confirmed'})
        move_waiting.write({'state': 'waiting'})
        # procure_method sometimes changes with certain workflows so just in case, apply to all moves
        (move_to_confirm | move_waiting).filtered(lambda m: m.picking_type_id.reservation_method == 'at_confirm')\
            .write({'reservation_date': fields.Date.context_today(self)})

        # assign picking in batch for all confirmed move that share the same details
        for moves_ids in to_assign.values():
            self.browse(moves_ids).with_context(clean_context(self.env.context))._assign_picking()

        self._check_company()
        moves = self
        if merge:
            moves = self._merge_moves(merge_into=merge_into)

        neg_r_moves = moves.filtered(lambda move: move.uom_id.compare(move.product_uom_qty, 0) < 0)

        # Push remaining quantities to next step
        neg_to_push = neg_r_moves.filtered(lambda move: move.forecasted_location_id and move.location_dest_id != move.forecasted_location_id)
        new_push_moves = self.env['stock.move']
        if neg_to_push:
            new_push_moves = neg_to_push._push_apply()

        # Transform remaining move in returns in case of negative initial demand
        for move in neg_r_moves:
            move.location_id, move.location_dest_id, move.forecasted_location_id = move.location_dest_id, move.location_id, move.location_id
            orig_move_ids, dest_move_ids = [], []
            for m in move.move_orig_ids | move.move_dest_ids:
                from_loc, to_loc = m.location_id, m.location_dest_id
                if m.uom_id.compare(m.product_uom_qty, 0) < 0:
                    from_loc, to_loc = to_loc, from_loc
                if to_loc == move.location_id:
                    orig_move_ids += m.ids
                elif move.location_dest_id == from_loc:
                    dest_move_ids += m.ids
            move.move_orig_ids, move.move_dest_ids = [Command.set(orig_move_ids)], [Command.set(dest_move_ids)]
            move.product_uom_qty *= -1
            if move.picking_type_id.return_picking_type_id:
                move.picking_type_id = move.picking_type_id.return_picking_type_id
            # We are returning some products, we must take them in the source location
            move.procure_method = 'make_to_stock'
        neg_r_moves._assign_picking()

        # Call `_action_assign` on confirmed moves eligible for auto-assignment at confirmation.
        moves._filtered_for_assign()._action_assign()
        # Allocate incoming quantities to waiting needs if the operation type is set to do it automatically.
        if not self.env.context.get('skip_auto_allocation'):
            moves._auto_allocate()
        if new_push_moves:
            neg_push_moves = new_push_moves.filtered(lambda sm: sm.uom_id.compare(sm.product_uom_qty, 0) < 0)
            (new_push_moves - neg_push_moves).sudo()._action_confirm()
            # Negative moves do not have any picking, so we should try to merge it with their siblings
            neg_push_moves._action_confirm(merge_into=neg_push_moves.move_orig_ids.move_dest_ids)
        return moves

    def _prepare_procurement_origin(self):
        self.ensure_one()
        return (self.reference_ids and self.reference_ids[0].name) or self.origin or self.picking_id.display_name

    def _prepare_procurement_qty(self):
        consumed_from_stock_dict = self.env.context.get('consumed_from_stock_dict', defaultdict(float))
        quantities = []
        mtso_products_by_locations = defaultdict(list)
        mtso_moves = set()
        for move in self:
            if move.rule_id and move.rule_id.procure_method == 'mts_else_mto':
                mtso_moves.add(move.id)
                mtso_products_by_locations[move.location_id].append(move.product_id.id)

        # Get the forecasted quantity for the `mts_else_mto` procurement.
        forecasted_qties_by_loc = {}
        for location, product_ids in mtso_products_by_locations.items():
            if location.should_bypass_reservation():
                continue
            products = self.env['product.product'].browse(product_ids).with_context(location=location.id)
            forecasted_qties_by_loc[location] = {product.id: product.free_qty for product in products}
        for move in self:
            if move.id not in mtso_moves or move.product_id.uom_id.compare(move.product_qty, 0) <= 0:
                quantities.append(move.product_uom_qty)
                continue

            if move._should_bypass_reservation():
                quantities.append(move.product_uom_qty)
                continue

            free_qty = max(forecasted_qties_by_loc[move.location_id][move.product_id.id] - consumed_from_stock_dict[move.location_id, move.product_id.id], 0)
            quantity = max(move.product_qty - free_qty, 0)
            product_uom_qty = move.product_id.uom_id._compute_quantity(quantity, move.uom_id, rounding_method='HALF-UP')
            quantities.append(product_uom_qty)
            consumed_from_stock_dict[move.location_id, move.product_id.id] += min(move.product_qty, free_qty)

        return quantities

    def _get_partner_id(self):
        self.ensure_one()
        if self.location_id == self.env.company.internal_transit_location_id:
            return self.location_dest_id.warehouse_id.partner_id.id
        return self.partner_id.id

    def _prepare_procurement_values(self):
        """ Prepare specific key for moves or other componenets that will be created from a stock rule
        comming from a stock move. This method could be override in order to add other custom key that could
        be used in move/po creation.
        """
        self.ensure_one()

        product_id = self.product_id.with_context(lang=self._get_lang())
        dates_info = {'date_planned': self._get_mto_procurement_date()}
        route = self.route_ids
        if not route:
            related_packages = self.env['stock.package'].search_fetch([('id', 'parent_of', self.move_line_ids.result_package_id.ids)], ['package_type_id'])
            route = related_packages.package_type_id.route_ids
        if self.location_id.warehouse_id and self.location_id.warehouse_id.lot_stock_id.parent_path in self.location_id.parent_path:
            dates_info = self.product_id._get_dates_info(self.date, self.location_id, route_ids=route)
        warehouse = self.warehouse_id or self.picking_type_id.warehouse_id
        if not self.location_id.warehouse_id:
            warehouse = self.rule_id.route_id.supplier_wh_id

        move_dest_ids = False
        if self.procure_method == "make_to_order":
            move_dest_ids = self
        return {
            # TODO CLPI: maybe make this a little cleaner
            'product_description_variants': self.description_picking and self.description_picking.replace(product_id._get_description(self.picking_type_id), '').replace(product_id._get_picking_description(self.picking_type_id) or '', ''),
            'never_product_template_attribute_value_ids': self.never_product_template_attribute_value_ids,
            'date_planned': dates_info.get('date_planned'),
            'date_order': dates_info.get('date_order'),
            'date_deadline': self.date_deadline,
            'move_dest_ids': move_dest_ids,
            'partner_id': self._get_partner_id() if self.rule_id.procure_method in ('make_to_order', 'mts_else_mto') else False,
            'route_ids': route,
            'warehouse_id': warehouse,
            'priority': self.priority,
            'reference_ids': self.reference_ids,
            'orderpoint_id': self.orderpoint_id,
            'packaging_uom_id': self.packaging_uom_id,
            'procurement_values': self.procurement_values,
        }

    def _get_mto_procurement_date(self):
        return self.date

    def _prepare_move_line_vals(self, quantity=None, reserved_quant=None):
        self.ensure_one()
        vals = {
            'move_id': self.id,
            'product_id': self.product_id.id,
            'uom_id': self.uom_id.id,
            'location_id': self.location_id.id,
            'location_dest_id': self.location_dest_id.id,
            'picking_id': self.picking_id.id,
            'company_id': self.company_id.id,
        }
        if quantity:
            # TODO could be also move in create/write
            rounding = self.env['decimal.precision'].precision_get('Product Unit')
            uom_quantity = self.product_id.uom_id._compute_quantity(quantity, self.uom_id, rounding_method='HALF-UP')
            uom_quantity = float_round(uom_quantity, precision_digits=rounding)
            uom_quantity_back_to_product_uom = self.uom_id._compute_quantity(uom_quantity, self.product_id.uom_id, rounding_method='HALF-UP')
            if float_compare(quantity, uom_quantity_back_to_product_uom, precision_digits=rounding) == 0:
                vals = dict(vals, quantity=uom_quantity)
            else:
                vals = dict(vals, quantity=quantity, uom_id=self.product_id.uom_id.id)
        package = None
        if reserved_quant:
            package = reserved_quant.package_id
            vals = dict(
                vals,
                location_id=reserved_quant.location_id.id,
                lot_id=reserved_quant.lot_id.id or False,
                package_id=package.id or False,
                owner_id =reserved_quant.owner_id.id or False,
            )
        return vals

    def _update_reserved_quantity(self, need, location_id, lot_id=None, package_id=None, owner_id=None, strict=True):
        """ Create or update move lines and reserves quantity from quants
            Expects the need (qty to reserve) and location_id to reserve from.
            `quant_ids` can be passed as an optimization since no search on the database
            is performed and reservation is done on the passed quants set
        """
        self.ensure_one()
        move_line_vals, taken_quantity = self._update_reserved_quantity_vals(need, location_id, lot_id, package_id, owner_id, strict)
        if move_line_vals:
            self.env['stock.move.line'].create(move_line_vals)
        return taken_quantity

    def _update_reserved_quantity_vals(self, need, location_id, lot_id=None, package_id=None, owner_id=None, strict=True):
        self.ensure_one()
        if not lot_id:
            lot_id = self.env['stock.lot']
        if not package_id:
            package_id = self.env['stock.package']
        if not owner_id:
            owner_id = self.env['res.partner']

        quants = self.env['stock.quant'].with_context(packaging_uom_id=self.packaging_uom_id)._get_reserve_quantity(
            self.product_id, location_id, need, uom_id=self.uom_id,
            lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict)

        taken_quantity = 0
        rounding = self.env['decimal.precision'].precision_get('Product Unit')
        # Find a candidate move line to update or create a new one.
        candidate_lines = {}
        for line in self.move_line_ids:
            if line.result_package_id or line.product_id.tracking == 'serial':
                continue
            candidate_lines[line.location_id, line.lot_id, line.package_id, line.owner_id] = line
        move_line_vals = []
        grouped_quants = {}
        # Handle quants duplication
        for quant, quantity in quants:
            if (quant.location_id, quant.lot_id, quant.package_id, quant.owner_id) not in grouped_quants:
                grouped_quants[quant.location_id, quant.lot_id, quant.package_id, quant.owner_id] = [quant, quantity]
            else:
                grouped_quants[quant.location_id, quant.lot_id, quant.package_id, quant.owner_id][1] += quantity
        for reserved_quant, quantity in grouped_quants.values():
            taken_quantity += quantity
            to_update = candidate_lines.get((reserved_quant.location_id, reserved_quant.lot_id, reserved_quant.package_id, reserved_quant.owner_id))
            if to_update:
                uom_quantity = self.product_id.uom_id._compute_quantity(quantity, to_update.uom_id, rounding_method='HALF-UP')
                uom_quantity = float_round(uom_quantity, precision_digits=rounding)
                uom_quantity_back_to_product_uom = to_update.uom_id._compute_quantity(uom_quantity, self.product_id.uom_id, rounding_method='HALF-UP')
            if to_update and float_compare(quantity, uom_quantity_back_to_product_uom, precision_digits=rounding) == 0:
                to_update.with_context(reserved_quant=reserved_quant).quantity += uom_quantity
            else:
                if self.product_id.tracking == 'serial' and (self.picking_type_id.use_create_lots or self.picking_type_id.use_existing_lots):
                    vals_list = self._add_serial_move_line_to_vals_list(reserved_quant, quantity)
                    if vals_list:
                        move_line_vals += vals_list
                else:
                    move_line_vals.append(self._prepare_move_line_vals(quantity=quantity, reserved_quant=reserved_quant))
        return move_line_vals, taken_quantity

    def _add_serial_move_line_to_vals_list(self, reserved_quant, quantity):
        return [self._prepare_move_line_vals(quantity=1, reserved_quant=reserved_quant) for i in range(int(quantity))]

    def _should_bypass_reservation(self, forced_location=False):
        self.ensure_one()
        location = forced_location or self.location_id
        return location.should_bypass_reservation() or not self.product_id.is_storable

    def _should_assign_at_confirm(self):
        # Return moves should be auto-assigned when confirmed
        if self.origin_returned_move_id:
            return True
        return self._should_bypass_reservation() or self.picking_type_id.reservation_method == 'at_confirm' or (self.reservation_date and self.reservation_date <= fields.Date.context_today(self))

    def _filtered_for_assign(self):
        return self.filtered(lambda move: (move.state in ('confirmed', 'partially_available') or move.origin_returned_move_id) and move._should_assign_at_confirm())

    def _get_picked_quantity(self):
        self.ensure_one()
        if self.picked and any(not ml.picked for ml in self.move_line_ids):
            picked_qty = 0
            for ml in self.move_line_ids:
                if not ml.picked:
                    continue
                picked_qty += ml.uom_id._compute_quantity(ml.quantity, self.uom_id, round=False)
            return picked_qty
        else:
            return self.quantity

    # necessary hook to be able to override move reservation to a restrict lot, owner, pack, location...
    def _get_available_quantity(self, location_id, lot_id=None, package_id=None, owner_id=None, strict=False, allow_negative=False):
        self.ensure_one()
        if location_id.should_bypass_reservation():
            return self.product_qty
        return self.env['stock.quant']._get_available_quantity(self.product_id, location_id, lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict, allow_negative=allow_negative)

    def _get_available_move_lines_in(self):
        move_lines_in = self.move_orig_ids.move_dest_ids.move_orig_ids.filtered(lambda m: m.state == 'done').mapped('move_line_ids')

        def _keys_in_groupby(ml):
            return (ml.location_dest_id, ml.lot_id, ml.result_package_id, ml.owner_id)

        grouped_move_lines_in = {}
        for k, g in groupby(move_lines_in, key=_keys_in_groupby):
            quantity = 0
            for ml in g:
                quantity += ml.uom_id._compute_quantity(ml.quantity, ml.product_id.uom_id)
            grouped_move_lines_in[k] = quantity

        return grouped_move_lines_in

    def _get_available_move_lines_out(self, assigned_moves_ids, partially_available_moves_ids):
        move_lines_out_done = (self.move_orig_ids.mapped('move_dest_ids') - self)\
            .filtered(lambda m: m.state in ['done'])\
            .mapped('move_line_ids')
        # As we defer the write on the stock.move's state at the end of the loop, there
        # could be moves to consider in what our siblings already took.
        StockMove = self.env['stock.move']
        moves_out_siblings = self.move_orig_ids.mapped('move_dest_ids') - self
        moves_out_siblings_to_consider = moves_out_siblings & (StockMove.browse(assigned_moves_ids) + StockMove.browse(partially_available_moves_ids))
        reserved_moves_out_siblings = moves_out_siblings.filtered(lambda m: m.state in ['partially_available', 'assigned'])
        move_lines_out_reserved = (reserved_moves_out_siblings | moves_out_siblings_to_consider).mapped('move_line_ids')

        def _keys_out_groupby(ml):
            return (ml.location_id, ml.lot_id, ml.package_id, ml.owner_id)

        grouped_move_lines_out = {}
        for k, g in groupby(move_lines_out_done, key=_keys_out_groupby):
            quantity = 0
            for ml in g:
                quantity += ml.uom_id._compute_quantity(ml.quantity, ml.product_id.uom_id)
            grouped_move_lines_out[k] = quantity
        for k, g in groupby(move_lines_out_reserved, key=_keys_out_groupby):
            grouped_move_lines_out[k] = sum(self.env['stock.move.line'].concat(g).mapped('quantity_product_uom'))

        return grouped_move_lines_out

    def _get_available_move_lines(self, assigned_moves_ids, partially_available_moves_ids):
        grouped_move_lines_in = self._get_available_move_lines_in()
        grouped_move_lines_out = self._get_available_move_lines_out(assigned_moves_ids, partially_available_moves_ids)
        available_move_lines = {key: grouped_move_lines_in[key] - grouped_move_lines_out.get(key, 0) for key in grouped_move_lines_in}
        # remove what this move already reserved
        for move_line in self.move_line_ids:
            if self.product_id.uom_id.is_zero(move_line.quantity_product_uom):
                continue
            key = (move_line.location_id, move_line.lot_id, move_line.package_id, move_line.owner_id)
            if key in available_move_lines:
                available_move_lines[key] -= move_line.quantity_product_uom
        # pop key if the quantity available amount to 0
        return {k: v for k, v in available_move_lines.items() if self.product_id.uom_id.compare(v, 0) > 0}

    def _action_assign(self, force_qty=False):
        """ Reserve stock moves by creating their stock move lines. A stock move is
        considered reserved once the sum of `reserved_qty` for all its move lines is
        equal to its `product_qty`. If it is less, the stock move is considered
        partially available.
        """
        StockMove = self.env['stock.move']
        assigned_moves_ids = OrderedSet()
        partially_available_moves_ids = OrderedSet()
        # Read the `reserved_availability` field of the moves out of the loop to prevent unwanted
        # cache invalidation when actually reserving the move.
        reserved_availability = {move: move.quantity for move in self}
        move_line_vals_list = []
        # Once the quantities are assigned, we want to find a better destination location thanks
        # to the putaway rules. This redirection will be applied on moves of `moves_to_redirect`.
        moves_to_redirect = OrderedSet()
        moves_to_assign = self
        if not force_qty:
            moves_to_assign = moves_to_assign.filtered(
                lambda m: not m.picked and m.state in ['confirmed', 'waiting', 'partially_available']
            )

        for move in moves_to_assign:
            move = move.with_company(move.company_id)
            if not force_qty:
                missing_reserved_uom_quantity = move.product_uom_qty - reserved_availability[move]
            else:
                missing_reserved_uom_quantity = force_qty
            if move.product_id.uom_id.compare(missing_reserved_uom_quantity, 0) <= 0:
                assigned_moves_ids.add(move.id)
                continue
            missing_reserved_quantity = move.uom_id._compute_quantity(missing_reserved_uom_quantity, move.product_id.uom_id, rounding_method='HALF-UP')
            if move._should_bypass_reservation():
                # create the move line(s) but do not impact quants
                if move.move_orig_ids:
                    available_move_lines = move._get_available_move_lines(assigned_moves_ids, partially_available_moves_ids)
                    for (location_id, lot_id, package_id, owner_id), quantity in available_move_lines.items():
                        qty_added = min(missing_reserved_quantity, quantity)
                        move_line_vals = move._prepare_move_line_vals(qty_added)
                        move_line_vals.update({
                            'location_id': location_id.id,
                            'lot_id': lot_id.id,
                            'lot_name': lot_id.name,
                            'owner_id': owner_id.id,
                            'package_id': package_id.id,
                        })
                        move_line_vals_list.append(move_line_vals)
                        missing_reserved_quantity -= qty_added
                        if move.product_id.uom_id.is_zero(missing_reserved_quantity):
                            break

                if missing_reserved_quantity and move.product_id.tracking == 'serial' and (move.picking_type_id.use_create_lots or move.picking_type_id.use_existing_lots):
                    for _i in range(int(missing_reserved_quantity)):
                        move_line_vals_list.append(move._prepare_move_line_vals(quantity=1))
                elif missing_reserved_quantity:
                    to_update = move.move_line_ids.filtered(lambda ml: ml.uom_id == move.uom_id and
                                                            ml.location_id == move.location_id and
                                                            ml.location_dest_id == move.location_dest_id and
                                                            ml.picking_id == move.picking_id and
                                                            not ml.picked and
                                                            not ml.lot_id and
                                                            not ml.result_package_id and
                                                            not ml.package_id and
                                                            not ml.owner_id)
                    if to_update:
                        to_update[0].quantity += move.product_id.uom_id._compute_quantity(
                            missing_reserved_quantity, move.uom_id, rounding_method='HALF-UP')
                    else:
                        move_line_vals_list.append(move._prepare_move_line_vals(quantity=missing_reserved_quantity))
                assigned_moves_ids.add(move.id)
                moves_to_redirect.add(move.id)
            else:
                if move.uom_id.is_zero(move.product_uom_qty) and not force_qty:
                    assigned_moves_ids.add(move.id)
                elif not move.move_orig_ids:
                    if move.procure_method == 'make_to_order':
                        continue
                    # If we don't need any quantity, consider the move assigned.
                    need = missing_reserved_quantity
                    if move.product_id.uom_id.is_zero(need):
                        assigned_moves_ids.add(move.id)
                        continue
                    # Reserve new quants and create move lines accordingly.
                    taken_quantity = move._update_reserved_quantity(need, move.location_id, strict=False)
                    if move.product_id.uom_id.is_zero(taken_quantity):
                        continue
                    moves_to_redirect.add(move.id)
                    if move.product_id.uom_id.compare(need, taken_quantity) == 0:
                        assigned_moves_ids.add(move.id)
                    else:
                        partially_available_moves_ids.add(move.id)
                else:
                    # Check what our parents brought and what our siblings took in order to
                    # determine what we can distribute.
                    # `quantity` is in `ml.uom_id` and, as we will later increase
                    # the reserved quantity on the quants, convert it here in
                    # `product_id.uom_id` (the UOM of the quants is the UOM of the product).
                    available_move_lines = move._get_available_move_lines(assigned_moves_ids, partially_available_moves_ids)
                    if not available_move_lines:
                        continue
                    taken_quantities = {}
                    all_move_line_vals = []
                    for (location_id, lot_id, package_id, owner_id), quantity in available_move_lines.items():
                        need = move.product_qty - sum(move.move_line_ids.mapped('quantity_product_uom')) - sum(taken_quantities.values())
                        effective_need = move._get_quantity_to_assign() - sum(move.move_line_ids.mapped('quantity_product_uom')) - sum(taken_quantities.values())
                        move_line_vals, taken_quantity = move._update_reserved_quantity_vals(min(quantity, effective_need), location_id, lot_id, package_id, owner_id, strict=True)
                        all_move_line_vals += move_line_vals
                        if move_line_vals:  # Only subtract for new lines (updates are already reflected in sum(move_line_ids))
                            taken_quantities[need, location_id, lot_id, package_id, owner_id] = taken_quantity
                    if all_move_line_vals:
                        self.env['stock.move.line'].create(all_move_line_vals)

                    for (need, location_id, lot_id, package_id, owner_id), taken_quantity in taken_quantities.items():
                        # `quantity` is what is brought by chained done move lines. We double check
                        # here this quantity is available on the quants themselves. If not, this
                        # could be the result of an inventory adjustment that removed totally of
                        # partially `quantity`. When this happens, we chose to reserve the maximum
                        # still available. This situation could not happen on MTS move, because in
                        # this case `quantity` is directly the quantity on the quants themselves.
                        if move.product_id.uom_id.is_zero(taken_quantity):
                            continue
                        moves_to_redirect.add(move.id)
                        if move.product_id.uom_id.is_zero(need - taken_quantity):
                            assigned_moves_ids.add(move.id)
                            break
                        partially_available_moves_ids.add(move.id)
            if move.product_id.tracking == 'serial':
                move.next_serial_count = move.product_uom_qty

        self.env['stock.move.line'].create(move_line_vals_list)
        StockMove.browse(partially_available_moves_ids).write({'state': 'partially_available'})
        StockMove.browse(assigned_moves_ids).write({'state': 'assigned'})
        if not self.env.context.get('bypass_entire_pack'):
            self.picking_id._check_entire_pack()
        StockMove.browse(moves_to_redirect).move_line_ids._apply_putaway_strategy()

        if self.env['stock.picking']._is_batch_feature_enabled():
            self.move_line_ids._auto_wave()

    def _action_cancel(self):
        if any(move.state == 'done' and move.location_dest_usage != 'inventory' for move in self):
            raise UserError(_('You cannot cancel a stock move that has been set to \'Done\'. Create a return in order to reverse the moves which took place.'))
        moves_to_cancel = self.filtered(lambda m: m.state != 'cancel' and not (m.state == 'done' and m.location_dest_usage == 'inventory'))
        moves_to_cancel.picked = False
        # self cannot contain moves that are either cancelled or done, therefore we can safely
        # unlink all associated move_line_ids
        moves_to_cancel._do_unreserve()
        cancel_moves_origin = self.env['ir.config_parameter'].sudo().get_bool('stock.cancel_moves_origin')

        moves_to_cancel.state = 'cancel'

        # Unlink moves linked to cancelled moves without cancelling them to allow them to
        # get allocated again.
        allocated_moves = moves_to_cancel.move_dest_ids.filtered(
            lambda m: m.is_allocated and m.state not in ('done', 'cancel')
        )
        allocated_moves._break_allocation_link(moves_to_cancel)

        for move in moves_to_cancel:
            siblings_states = (move.move_dest_ids.mapped('move_orig_ids') - move).mapped('state')
            if move.propagate_cancel:
                # only cancel the next move if all my siblings are also cancelled
                if all(state == 'cancel' for state in siblings_states):
                    move_dest_to_cancel = move.move_dest_ids.filtered(lambda m: m.state != 'done' and move.location_dest_id == m.location_id)
                    move_dest_to_cancel._action_cancel()
                    # Unlink from dest if dest is not in the chain
                    (move.move_dest_ids - move_dest_to_cancel).write({
                        'procure_method': 'make_to_stock',
                        'move_orig_ids': [Command.unlink(move.id)]
                    })
                    if cancel_moves_origin:
                        move.move_orig_ids.sudo().filtered(lambda m: m.state != 'done')._action_cancel()
            else:
                if all(state in ('done', 'cancel') for state in siblings_states):
                    # Need sudo() as removing the `move_orig_ids` link will revoke the extra access, but would still trigger a recompute_state on the move.
                    move_dest_ids = move.move_dest_ids
                    move_dest_ids.sudo().write({
                        'procure_method': 'make_to_stock',
                        'move_orig_ids': [Command.unlink(move.id)]
                    })
        if not self.env.context.get('skip_cancel_activity'):
            # log an activity on the non-cancelled origin to warn the user that some actions might be required
            moves_to_cancel._log_cancel_activity()
        moves_to_cancel.write({
            'move_orig_ids': [(5, 0, 0)],
            'procure_method': 'make_to_stock',
        })

        for picking in self.picking_id:
            # Remove the picking from the batch if the whole batch isn't cancelled.
            if picking.state == 'cancel' and picking.batch_id and any(p.state != 'cancel' for p in picking.batch_id.picking_ids):
                picking.batch_id = None
        return True

    def _action_reset_to_progress(self):
        self.move_dest_ids._do_unreserve()
        self.write({'state': 'draft', 'picked': False})
        # we reset quantities, re-reserve the move_lines to use same lot_ids and set back to assgined
        self.move_line_ids._action_reset_to_progress()
        self.filtered(lambda m: m.move_line_ids).write({'state': 'assigned'})
        self.move_dest_ids._action_assign()

    def _action_reset_to_draft(self):
        self.write({'state': 'draft'})

    def _log_cancel_activity(self):
        return

    def _skip_push(self):
        return self.is_inventory or (
            self.move_dest_ids and any(
                m.location_id._child_of(self.location_dest_id) or self.location_dest_id._child_of(m.location_id)
                for m in self.move_dest_ids
            )
        )

    def _check_quantity(self):
        return self.env['stock.quant'].sudo().search([
            ('product_id', 'in', self.product_id.ids),
            ('location_id', 'child_of', self.location_dest_id.ids),
            ('lot_id', 'in', self.sudo().lot_ids.ids)
        ]).check_quantity()

    def _action_done(self, cancel_backorder=False):
        moves = self.filtered(
            lambda move: move.state == 'draft')._action_confirm(merge=False)
        moves = (self | moves).exists().filtered(lambda x: x.state not in ('done', 'cancel'))

        # Cancel moves where necessary ; we should do it before creating the extra moves because
        # this operation could trigger a merge of moves.
        ml_ids_to_unlink = OrderedSet()
        for move in moves:
            if move.picked:
                # in theory, we should only have a mix of picked and non-picked mls in the barcode use case
                # where non-scanned mls = not picked => we definitely don't want to validate them
                ml_ids_to_unlink |= move.move_line_ids.filtered(lambda ml: not ml.picked).ids
            if (move.quantity <= 0 or not move.picked) and not move.is_inventory:
                if move.uom_id.compare(move.product_uom_qty, 0.0) == 0 or cancel_backorder:
                    move._action_cancel()
        self.env['stock.move.line'].browse(ml_ids_to_unlink).unlink()

        moves_todo = moves.filtered(lambda m:
            not (m.state == 'cancel' or (m.quantity <= 0 and not m.is_inventory) or not m.picked)
        )

        moves_todo._check_company()
        if not cancel_backorder:
            moves_todo._create_backorder()
        moves_todo.mapped('move_line_ids').sorted()._action_done()
        # Check the consistency of the result packages; there should be a unique location across the contained quants.
        result_packages = moves_todo.move_line_ids.filtered(lambda ml: ml.picked).result_package_id
        inconsistent_packages = self.env["stock.quant"]._read_group(
            [("package_id", "in", result_packages.ids), ("quantity", ">", 0)],
            ["package_id"],
            [],
            having=[("location_id:count_distinct", ">", 1)],
        )
        if inconsistent_packages:
            package_names = '\n'.join('\t' + package[0].name for package in inconsistent_packages)
            raise UserError(_(
                'A package cannot be moved multiple times within a single transfer'
                ' or split across multiple locations.'
                '\n\nConcerned package(s):\n%(package_names)s',
                package_names=package_names
            ))
        if any(ml.package_id and ml.package_id == ml.result_package_id for ml in moves_todo.move_line_ids):
            self.env['stock.quant']._unlink_zero_quants()
        picking = moves_todo.mapped('picking_id')
        moves_todo.write({'state': 'done', 'date': fields.Datetime.now()})

        move_dests_per_company = defaultdict(lambda: self.env['stock.move'])

        # Apply allocated location if relevant.
        moves._apply_allocation()

        # Break move dest link if move dest and move_dest source are not the same,
        # so that when move_dests._action_assign is called, the move lines are not created with
        # the new location, they should not be created at all.
        moves_to_push = moves_todo.filtered(lambda m: not m._skip_push())
        if moves_to_push:
            moves_to_push._push_apply()

        for move in moves_todo:
            for move_dest in move.sudo().move_dest_ids:
                if not move_dest.location_id._child_of(move.location_dest_id) and not move.location_dest_id._child_of(move_dest.location_id):
                    move_dest._break_mto_link(move)
                    continue
                move_dests_per_company[move_dest.company_id.id] |= move_dest

        for company_id, move_dests in move_dests_per_company.items():
            # Reserve the incoming quantities for the most urgent moves first.
            move_dests = move_dests.sorted(lambda m: (-int(m.priority), m.date, m.id))
            move_dests.sudo().with_company(company_id)._action_assign()

        # Moves allocated to these receipts only keep what was received.
        moves_todo._unallocate_not_received()

        # We don't want to create back order for scrap moves
        # Replace by a kwarg in master
        if all(self.mapped('is_scrap')):
            return moves

        if picking and not cancel_backorder:
            backorder = picking._create_backorder()
            if any([m.state == 'assigned' for m in backorder.move_ids]):
                backorder._check_entire_pack()
        if moves_todo:
            moves_todo._check_quantity()
            moves_todo._action_synch_order()
            moves_todo._inverse_description_picking()   # we want to make sure the current description won't change on done pickings if it is changed on the product
        return moves_todo

    def _action_synch_order(self):
        return True

    def action_remove_demand(self):
        backorder_policy = self.picking_id.picking_type_id.create_backorder
        if backorder_policy in ('always', 'never'):
            self._action_remove_demand(backorder_policy == 'always')
            return True
        return self.picking_id.with_context(default_move_ids=self.ids)._action_generate_backorder_wizard()

    def _action_remove_demand(self, create_backorder):
        open_moves = self.filtered(lambda m: m.state not in ("done", "cancel") and m.picking_id)

        if create_backorder:
            remove_message = self.env._(
                "The following demand has been removed from this transfer by %(user_name)s.",
                user_name=self.env.user.display_name,
            )
        else:
            remove_message = self.env._(
                "The following demand has been removed from this transfer by %(user_name)s and no backorder has been created.",
                user_name=self.env.user.display_name,
            )
        items = Markup('').join(Markup("<li>%(product_name)s<ul><li>%(quantity_label)s: %(quantity)s %(uom)s</li></ul></li>") % {
            "product_name": move.product_id.display_name,
            "quantity_label": self.env._("Quantity"),
            "quantity": move.product_uom_qty,
            "uom": move.uom_id.name,
        } for move in open_moves)
        message = Markup("<strong>%(remove_message)s</strong><br/><ul>%(items)s</ul>") % {'remove_message': remove_message, 'items': items}

        pickings = open_moves.picking_id
        if create_backorder:
            open_moves.picking_id._create_backorder(backorder_moves=open_moves)
        else:
            open_moves.unlink()
        pickings.message_post(body=message)

    def _create_backorder(self):
        # Split moves where necessary and move quants
        backorder_moves_vals = []
        for move in self:
            # To know whether we need to create a backorder or not, round to the general product's
            # decimal precision and not the product's UOM.
            rounding = self.env['decimal.precision'].precision_get('Product Unit')
            if float_compare(move.quantity, move.product_uom_qty, precision_digits=rounding) < 0:
                # Need to do some kind of conversion here
                qty_split = move.uom_id._compute_quantity(move.product_uom_qty - move.quantity, move.product_id.uom_id, rounding_method='HALF-UP')
                new_move_vals = move._split(qty_split)
                backorder_moves_vals += new_move_vals
        backorder_moves = self.env['stock.move'].create(backorder_moves_vals)
        # The backorder moves are not yet in their own picking. We do not want to check entire packs for those
        # ones as it could messed up the result_package_id of the moves being currently validated
        backorder_moves.with_context(
            bypass_entire_pack=True, skip_auto_allocation=True,
        )._action_confirm(merge=False, create_proc=False)
        return backorder_moves

    @api.ondelete(at_uninstall=False)
    def _unlink_if_draft_or_cancel(self):
        if any(move.state not in ('draft', 'cancel') and (move.move_orig_ids or move.move_dest_ids) for move in self):
            raise UserError(_('You can not delete moves linked to another operation'))

    def unlink(self):
        # With the non plannified picking, draft moves could have some move lines.
        self.with_context(prefetch_fields=False).mapped('move_line_ids').unlink()
        orderpoints = self._get_orderpoints_to_update()
        res = super().unlink()
        orderpoints.mark_to_compute(['qty_to_order_computed', 'deadline_date'])
        return res

    def _prepare_move_split_vals(self, qty):
        vals = {
            'product_uom_qty': qty,
            'procure_method': self.procure_method,
            'move_dest_ids': [(4, x.id) for x in self.move_dest_ids if x.state not in ('done', 'cancel')],
            'move_orig_ids': [(4, x.id) for x in self.move_orig_ids],
            'is_allocated': self.is_allocated,
            'origin_returned_move_id': self.origin_returned_move_id.id,
            'price_unit': self.price_unit,
            'date_deadline': self.date_deadline,
        }
        if self.env.context.get('force_split_uom_id'):
            vals['uom_id'] = self.env.context['force_split_uom_id']
        return vals

    def _split(self, qty, restrict_partner_id=False):
        """ Splits `self` quantity and return values for a new moves to be created afterwards

        :param qty: float. quantity to split (given in product UoM)
        :param restrict_partner_id: optional partner that can be given in order to force the new move to restrict its choice of quants to the ones belonging to this partner.
        :returns: list of dict. stock move values """
        self.ensure_one()
        if self.state in ('done', 'cancel'):
            raise UserError(_('You cannot split a stock move that has been set to \'Done\' or \'Cancel\'.'))
        elif self.state == 'draft':
            # we restrict the split of a draft move because if not confirmed yet, it may be replaced by several other moves in
            # case of phantom bom (with mrp module). And we don't want to deal with this complexity by copying the product that will explode.
            raise UserError(_('You cannot split a draft move. It needs to be confirmed first.'))

        if self.product_id.uom_id.is_zero(qty):
            return []

        decimal_precision = self.env['decimal.precision'].precision_get('Product Unit')

        # `qty` passed as argument is the quantity to backorder and is always expressed in the
        # quants UOM. If we're able to convert back and forth this quantity in the move's and the
        # quants UOM, the backordered move can keep the UOM of the move. Else, we'll create is in
        # the UOM of the quants.
        uom_qty = self.product_id.uom_id._compute_quantity(qty, self.uom_id, rounding_method='HALF-UP')
        if float_compare(qty, self.uom_id._compute_quantity(uom_qty, self.product_id.uom_id, rounding_method='HALF-UP'), precision_digits=decimal_precision) == 0:
            defaults = self._prepare_move_split_vals(uom_qty)
        else:
            defaults = self.with_context(force_split_uom_id=self.product_id.uom_id.id)._prepare_move_split_vals(qty)

        if restrict_partner_id:
            defaults['restrict_partner_id'] = restrict_partner_id

        new_move_vals = self.copy_data(defaults)

        # Update the original `product_qty` of the move. Use the general product's decimal
        # precision and not the move's UOM to handle case where the `quantity_done` is not
        # compatible with the move's UOM.
        new_product_qty = self.product_id.uom_id._compute_quantity(max(0, self.product_qty - qty), self.uom_id, round=False)
        new_product_qty = float_round(new_product_qty, precision_digits=self.env['decimal.precision'].precision_get('Product Unit'))
        self.with_context(do_not_unreserve=True).write({'product_uom_qty': new_product_qty})
        self._recompute_state()
        return new_move_vals

    def _post_process_created_moves(self):
        # This method is meant to be overriden in order to execute post
        # creation actions that would be bypassed since the move was
        # and will probably never be confirmed
        pass

    def _recompute_state(self):
        if self.env.context.get('preserve_state'):
            return
        _skipped_moves, *moves_per_state = self.partitioned(
            lambda move: move.state in ('cancel', 'done') or (move.state == 'draft' and not move.quantity),
            lambda move: move.uom_id.compare(move.quantity, move.product_uom_qty) >= 0,
            lambda move: move.quantity and move.uom_id.compare(move.quantity, move.product_uom_qty) <= 0,
            # In the process of merging a negative move, we may still have a negative move in the move_orig_ids at that point.
            lambda move: (move.procure_method == 'make_to_order' and not move.move_orig_ids) or (
                move.move_orig_ids and any(orig.uom_id.compare(orig.product_uom_qty, 0) > 0
                                           and orig.state not in ('done', 'cancel') for orig in move.move_orig_ids)),
        )
        for state, moves in zip(('assigned', 'partially_available', 'waiting', 'confirmed'), moves_per_state):
            moves.filtered(lambda m: m.state != state).state = state

    def _is_consuming(self):
        self.ensure_one()
        from_wh = self.location_id.warehouse_id
        to_wh = self.location_dest_id.warehouse_id
        return self.picking_type_id.code in ('internal', 'outgoing') or (from_wh and to_wh and from_wh != to_wh)

    def _get_quantity_to_assign(self):
        self.ensure_one()
        return self.product_qty

    def _get_lang(self):
        """Determine language to use for translated description"""
        return self.picking_id.partner_id.lang or self.partner_id.lang or self.env.user.lang

    def _auto_allocate(self):
        receipts_domain = Domain([
            ('state', 'not in', ('draft', 'done', 'cancel')),
            ('picking_type_id.code', '=', 'incoming'),
            ('picking_type_id.auto_show_allocation_report', '=', True),
            ('picking_type_id.allocation_mode', '=', 'automatic'),
        ])
        pickings = self.picking_id.filtered_domain(receipts_domain)
        needs = self.filtered(lambda m:
            m.state in ('confirmed', 'partially_available')
            and not m.move_orig_ids
            and m._should_assign_at_confirm()
        )
        if needs:
            pickings |= self.env['stock.picking'].search(receipts_domain & Domain([
                ('company_id', 'in', needs.company_id.ids),
                ('move_ids.product_id', 'in', needs.product_id.ids),
            ]), order='scheduled_date, id')
        if pickings:
            self.env['stock.allocation.report'].sudo()._auto_allocate(pickings)

    def _unallocate_not_received(self):
        out_moves = (self | self.picking_id.move_ids).move_dest_ids.filtered(lambda m: m.is_allocated and m.state not in ('done', 'cancel'))
        backorder_moves = out_moves.move_orig_ids.filtered(lambda m: m.state not in ('done', 'cancel') and m.picking_id in self.picking_id)

        # Unallocate backorder moves and reset their destination's location to the picking's
        backorder_moves.write({'move_dest_ids': [Command.unlink(m.id) for m in out_moves]})
        for picking, moves in backorder_moves.grouped('picking_id').items():
            moves.move_line_ids.location_dest_id = picking.location_dest_id

        # Unallocate what the needs didn't receive.
        for out_move in out_moves:
            unreceived_qty = out_move.product_qty - out_move.quantity_product_uom
            if out_move.product_id.uom_id.compare(unreceived_qty, 0) <= 0:
                continue
            if out_move.product_id.uom_id.compare(unreceived_qty, out_move.product_qty) < 0:
                # Partially received: split the part which wasn't received to unallocate it.
                out_move = self.env['stock.move'].create(out_move._split(unreceived_qty))
                out_move.state = 'confirmed'
            out_move._break_allocation_link(out_move.move_orig_ids)

    def _break_allocation_link(self, in_moves):
        self.write({'move_orig_ids': [Command.unlink(m.id) for m in in_moves]})
        # Only set to procure_method make_to_stock if there arent any other links from other pickings
        for move in self.filtered(lambda m: not m.move_orig_ids):
            move.write({
                'procure_method': 'make_to_stock',
                'is_allocated': False,
                # Reset source location to picking's.
                'location_id': (move.picking_id.location_id or move.location_id).id,
            })
        self._recompute_state()

    def _get_source_document(self):
        """ Return the move's document, used by `stock.forecasted_product_productt`
        and must be overrided to add more document type in the report.
        """
        self.ensure_one()
        return self.picking_id or False

    def _get_upstream_documents_and_responsibles(self, visited):
        if self not in visited and self.move_orig_ids and any(m.state not in ('done', 'cancel') for m in self.move_orig_ids):
            visited |= self
            return set(itertools.chain.from_iterable(
                move._get_upstream_documents_and_responsibles(visited)
                for move in self.move_orig_ids
                if move.state not in ('done', 'cancel')
            ))
        else:
            return []

    def _get_report_description_picking(self):
        self.ensure_one()
        description = self.description_picking or ""
        if description.startswith(self.product_id.display_name):
            description = description.removeprefix(self.product_id.display_name).strip()
        return description

    def _set_quantity_done_prepare_vals(self, qty):
        def _move_qty(qty):
            return self.product_id.uom_id._compute_quantity(qty, self.uom_id, round=False)

        self.ensure_one()
        res = []
        qty = self.uom_id._compute_quantity(qty, self.product_id.uom_id, round=False)
        total_qty = qty
        consumed_quant = set()
        for ml in self.move_line_ids:
            ml_qty = ml.quantity
            if ml.uom_id.compare(ml_qty, 0) < 0:
                continue

            if ml.uom_id != self.product_id.uom_id:
                ml_qty = ml.uom_id._compute_quantity(ml_qty, self.product_id.uom_id, round=False)

            if self.uom_id.is_zero(_move_qty(qty)):
                res.append(Command.delete(ml.id))
                continue

            if ml.product_id.uom_id.compare(ml_qty, qty) > 0:
                if ml.uom_id != self.product_id.uom_id:
                    qty = ml.product_id.uom_id._compute_quantity(qty, ml.uom_id, round=False)
                res.append(Command.update(ml.id, {'quantity': qty}))
                qty = 0
                continue

            if ml.result_package_id:
                qty -= ml_qty
                continue
            # remove what already on the line
            taken_qty = min(qty, ml_qty)
            qty -= taken_qty
            if self.uom_id.compare(_move_qty(qty), 0) <= 0:
                continue

            # find a quant similar to the move line on which we can reserve
            ml_quants = self.env['stock.quant']._get_reserve_quantity(self.product_id,
                                                                      ml.location_id,
                                                                      qty,
                                                                      lot_id=ml.lot_id,
                                                                      package_id=ml.package_id,
                                                                      owner_id=ml.owner_id,
                                                                      strict=True)
            avail_qty = sum(q[1] for q in ml_quants)
            # the quant did not add the quantity reserved on this specific move line
            consumed_quant |= {q[0].id for q in ml_quants}
            if self.uom_id.compare(avail_qty, qty) <= 0:
                qty -= avail_qty  # decrease the target quantity for the next move lines
                avail_qty += ml_qty  # add the actual move line quantity as we will update it and not `+=` it
                if ml.uom_id != self.product_id.uom_id:
                    avail_qty = ml.product_id.uom_id._compute_quantity(avail_qty, ml.uom_id, round=False)
                res.append(Command.update(ml.id, {'quantity': avail_qty}))

        # First reserve on quants
        if self.uom_id.compare(_move_qty(qty), 0.0) > 0 and not self._should_bypass_reservation():
            quants = self.env['stock.quant']._get_reserve_quantity(self.product_id, self.location_id, total_qty)
            for quant, avail_qty in quants:
                if quant.id in consumed_quant:
                    continue
                # compare the stock move quantity with the product free quantity
                taken_qty = min(qty, avail_qty)
                qty -= taken_qty
                res.append(Command.create(self._prepare_move_line_vals(quantity=taken_qty, reserved_quant=quant)))
                if self.product_id.uom_id.compare(_move_qty(qty), 0.0) <= 0:
                    break

        # If quant is not enough, create a(some) move lines from the move itself
        if self.uom_id.compare(_move_qty(qty), 0.0) > 0:
            if self.product_id.tracking != 'serial':
                vals = self._prepare_move_line_vals(quantity=qty)
                res.append((0, 0, vals))
            else:
                for _i in range(0, int(qty)):
                    vals = self._prepare_move_line_vals(quantity=0)
                    vals['quantity'] = 1
                    vals['uom_id'] = self.product_id.uom_id.id
                    res.append((0, 0, vals))
        return res

    def _set_quantity_done(self, qty):
        """
        Set the given quantity as quantity done on the move through the move lines. The method is
        able to handle move lines with a different UoM than the move (but honestly, this would be
        looking for trouble...).
        @param qty: quantity in the UoM of move.uom_id
        """
        existing_smls = self.move_line_ids
        self.move_line_ids = self._set_quantity_done_prepare_vals(qty)
        # `_set_quantity_done_prepare_vals` may return some commands to create new SMLs
        # These new SMLs need to be redirected thanks to putaway rules
        new_smls = self.move_line_ids - existing_smls
        new_smls._apply_putaway_strategy()

        # For extra qty: if putaway didn't apply a rule the last existing line's destination is used
        existing_smls = existing_smls._filter_existing_move_lines_for_dest()
        if existing_smls and new_smls:
            existing_line_destination = existing_smls.sorted('id')[-1].location_dest_id
            for sml in new_smls:
                if sml.location_dest_id == sml.move_id.location_dest_id:
                    sml.location_dest_id = existing_line_destination

    def _adjust_procure_method(self, picking_type_code=False):
        """ This method will try to apply the procure method MTO on some moves if
        a compatible MTO route is found. Else the procure method will be set to MTS
        picking_type_code (str, optional): Adjusts the procurement method based on
            the specified picking type code. The code to specify the picking type for
            the procurement group. Defaults to False.
        """
        # Prepare the MTSO variables. They are needed since MTSO moves are handled separately.
        # We need 2 dicts:
        # - needed quantity per location per product
        # - forecasted quantity per location per product

        for move in self:
            product_id = move.product_id
            location = move.location_id
            while location:
                domain = [
                    ('location_src_id', '=', location.id),
                    ('location_dest_id', '=', move.location_dest_id.id),
                    ('action', '!=', 'push')
                ]
                warehouse = move.warehouse_id or move.picking_type_id.warehouse_id
                rule = self.env['stock.rule']
                if picking_type_code:
                    domain.append(('picking_type_id.code', '=', picking_type_code))
                elif move.picking_type_id:
                    # Several rules can match, prefer one of the same operation type as the move.
                    rule = self.env['stock.rule']._search_rule(False, move.packaging_uom_id, product_id, warehouse, domain + [('picking_type_id.code', '=', move.picking_type_id.code)])
                if not rule:
                    rule = self.env['stock.rule']._search_rule(False, move.packaging_uom_id, product_id, warehouse, domain)
                if rule:
                    break
                location = location.location_id
            if not rule:
                move.procure_method = 'make_to_stock'
                continue

            move.rule_id = rule.id
            if rule.procure_method in ['make_to_stock', 'make_to_order']:
                move.procure_method = rule.procure_method
            else:
                move.procure_method = 'make_to_stock'

    def _apply_allocation(self):
        """ If the moves go to the allocated location, update their destination
        moves so they use this location as their source. """
        for move in self:
            allocated_location = move.picking_type_id.allocated_location_id
            if allocated_location and move.location_dest_id._child_of(allocated_location) and move.move_dest_ids:
                move.move_dest_ids.location_id = move.location_dest_id

    def _trigger_scheduler(self):
        """ Check for auto-triggered orderpoints and trigger them. """
        if not self or self.env['ir.config_parameter'].sudo().get_bool('stock.no_auto_scheduler'):
            return

        orderpoints_by_company = defaultdict(lambda: self.env['stock.warehouse.orderpoint'])
        orderpoints_context_by_company = defaultdict(dict)
        for move in self:
            orderpoint = self.env['stock.warehouse.orderpoint'].search([
                ('product_id', '=', move.product_id.id),
                ('trigger', '=', 'auto'),
                ('location_id', 'parent_of', move.location_id.id),
                ('company_id', '=', move.company_id.id),
                '!', ('location_id', 'parent_of', move.location_dest_id.id),
            ], limit=1)
            if orderpoint:
                orderpoints_by_company[orderpoint.company_id] |= orderpoint
            if orderpoint and move.product_qty > orderpoint.product_min_qty and move.reference_ids:
                orderpoints_context_by_company[orderpoint.company_id].setdefault(orderpoint.id, set())
                orderpoints_context_by_company[orderpoint.company_id][orderpoint.id] |= set(move.reference_ids.ids)
        for company, orderpoints in orderpoints_by_company.items():
            orderpoints.with_context(origins=orderpoints_context_by_company[company])._procure_orderpoint_confirm(
                company_id=company, raise_user_error=False)

    def _trigger_assign(self):
        """ Check for and trigger action_assign for confirmed/partially_available moves related to done moves.
            Disable auto reservation if user configured to do so.
        """
        if not self or self.env['ir.config_parameter'].sudo().get_bool('stock.picking_no_auto_reserve'):
            return

        product_domains = Domain.OR(
            [('product_id', 'in', moves.product_id.ids), ('location_id', 'parent_of', location_dest.id)]
            for location_dest, moves in self.grouped('location_dest_id').items()
        )
        static_domain = [('state', 'in', ['confirmed', 'partially_available']),
                         ('procure_method', '=', 'make_to_stock'),
                         '|',
                            ('reservation_date', '<=', 'today'),
                            ('picking_type_id.reservation_method', '=', 'at_confirm')
                        ]
        moves_to_reserve = self.env['stock.move'].search(
            Domain(static_domain) & product_domains,
            order='priority desc, date asc, id asc')
        moves_to_reserve = moves_to_reserve.sorted(key=lambda m: any(r in self.reference_ids.ids for r in m.reference_ids.ids), reverse=True)
        moves_to_reserve._action_assign()

    def _rollup_move_dests_fetch(self):
        seen = set(self.ids)
        self.fetch(['move_dest_ids'])
        move_dest_ids = set(self.move_dest_ids.ids)
        while not move_dest_ids.issubset(seen):
            seen |= move_dest_ids
            to_visit = self.browse(move_dest_ids)
            to_visit.fetch(['move_dest_ids'])
            move_dest_ids = set(to_visit.move_dest_ids.ids)

    def _rollup_move_origs_fetch(self):
        seen = set(self.ids)
        self.fetch(['move_orig_ids'])
        move_orig_ids = set(self.move_orig_ids.ids)
        while not move_orig_ids.issubset(seen):
            seen |= move_orig_ids
            to_visit = self.browse(move_orig_ids)
            to_visit.fetch(['move_orig_ids'])
            move_orig_ids = set(to_visit.move_orig_ids.ids)

    def _rollup_move_dests(self, seen=False) -> OrderedSet[int]:
        return self._rollup_moves(origin=False, seen=seen)

    def _rollup_move_origs(self, seen=False) -> OrderedSet[int]:
        return self._rollup_moves(seen=seen)

    def _rollup_moves(self, origin=True, seen=False) -> OrderedSet[int]:
        """
            Find all moves in chain depending the direction (origin)

            origin: if set (default), returns the origin moves, else return the destinations
        """
        target_field = "move_orig_ids" if origin else "move_dest_ids"
        if not seen:
            seen = OrderedSet()
        unseen = OrderedSet(move_id for move_id in self.ids if move_id not in seen)
        if not unseen:
            return seen
        seen.update(unseen)
        self.filtered(lambda m: m.id in unseen)[target_field]._rollup_moves(origin, seen)
        return seen

    def _get_forecast_availability_outgoing(self, warehouse, location_id=False):
        """ Get forcasted information (sum_qty_expected, max_date_expected) of self for the warehouse's locations.
        :param warehouse: warehouse to search under
        :param  location_id: location source of outgoing moves
        :return: a defaultdict of outgoing moves from warehouse for product_id in self, values are tuple (sum_qty_expected, max_date_expected)
        :rtype: defaultdict
        """
        wh_location_query = self.env['stock.location']._search([('id', 'child_of', warehouse.view_location_id.id)])
        # Only the lines of the moves in `self` are read back below, so let the
        # report skip building the lines of the other outgoing moves.
        report = self.env['stock.forecasted_product_product'].with_context(
            forecast_availability_move_ids=frozenset(self._ids),
        )
        forecast_lines = report._get_report_lines(False, self.product_id.ids, wh_location_query, location_id or warehouse.lot_stock_id, read=False)
        result = defaultdict(lambda: (0.0, False))
        for line in forecast_lines:
            move_out = line.get('move_out')
            if not move_out or not line['quantity']:
                continue
            move_in = line.get('move_in')
            qty_expected = line['quantity'] + result[move_out][0] if line['replenishment_filled'] else -line['quantity']
            date_expected = False
            if move_in:
                date_expected = max(move_in.date, result[move_out][1]) if result[move_out][1] else move_in.date
            result[move_out] = (qty_expected, date_expected)

        return result

    def action_open_reference(self):
        """ Open the form view of the move's reference document, if one exists, otherwise open form view of self
        """
        self.ensure_one()
        source = self.picking_id
        if source and source.browse().has_access('read'):
            return {
                'res_model': source._name,
                'type': 'ir.actions.act_window',
                'views': [[False, "form"]],
                'res_id': source.id,
            }
        return {
            'res_model': self._name,
            'type': 'ir.actions.act_window',
            'views': [[False, "form"]],
            'res_id': self.id,
        }

    def _convert_string_into_field_data(self, string, options):
        string = string.replace(',', '.')  # Parsing string as float works only with dot, not comma.
        if regex_findall(r'^([0-9]+\.?[0-9]*|\.[0-9]+)$', string):  # Number => Quantity.
            return {'quantity': float(string)}
        return False

    def _match_searched_availability(self, operator, value, get_comparison_date):
        def get_stock_moves(moves, state):
            if state == 'available':
                return moves.filtered(lambda m: m.forecast_availability == m.product_qty and not m.forecast_expected_date)
            elif state == 'expected':
                return moves.filtered(lambda m: m.forecast_availability == m.product_qty and m.forecast_expected_date and m.forecast_expected_date <= get_comparison_date(m))
            elif state == 'late':
                return moves.filtered(lambda m: m.forecast_availability == m.product_qty and m.forecast_expected_date and m.forecast_expected_date > get_comparison_date(m))
            elif state == 'unavailable':
                return moves if moves.filtered(lambda m: m.forecast_availability < m.product_qty) else self.env['stock.move']
            else:
                raise UserError(_('Selection not supported.'))

        if not value:
            raise UserError(_('Search not supported without a value.'))

        # We consider an operation without any moves as always available since there is no goods to wait.
        if len(self) == 0:
            is_selected_available = any(val == 'available' for val in value) if isinstance(value, list) else value == 'available'
            if is_selected_available == (operator in {'=', 'in'}):
                return True
            return False
        moves = self
        if operator == '=':
            moves = get_stock_moves(moves, value)
        elif operator == '!=':
            moves = moves - get_stock_moves(moves, value)
        elif operator == 'in':
            search_moves = self.env['stock.move']
            for state in value:
                search_moves |= get_stock_moves(moves, state)
            moves = search_moves
        elif operator == 'not in':
            search_moves = self.env['stock.move']
            for state in value:
                search_moves |= get_stock_moves(moves, state)
            moves = self - search_moves
        else:
            raise UserError(_('Operation not supported'))
        return bool(moves)

    def _break_mto_link(self, parent_move):
        self.move_orig_ids = [Command.unlink(parent_move.id)]
        self.procure_method = 'make_to_stock'
        self._recompute_state()

    def _visible_quantity(self):
        self.ensure_one()
        return self.quantity

    def _is_return(self):
        """ A return of a return is a new shipment, so only odd positions in a return chain are returns """
        self.ensure_one()
        seen = set()
        move = self
        while move.origin_returned_move_id and move.id not in seen:
            seen.add(move.id)
            move = move.origin_returned_move_id
        return len(seen) % 2 == 1

    def _is_incoming(self):
        self.ensure_one()
        return self.location_id.usage in ('customer', 'supplier') or (
            self.location_id.usage == 'transit' and not self.location_id.company_id
        )

    def _is_outgoing(self):
        self.ensure_one()
        return self.location_dest_id.usage in ('customer', 'supplier') or (
            self.location_dest_id.usage == 'transit' and not self.location_dest_id.company_id
        )

    def check_available_qty(self):
        if not self.product_id.is_storable:
            return True

        product = self.product_id.with_context(
            location=self.location_id.id,
            package_id=self.package_ids.id,
            strict=True,
        )
        if not self.lot_ids:
            available_qty = product.qty_available
        else:
            available_qty = sum(product.with_context(lot_id=lot.id).qty_available for lot in self.lot_ids)
        scrap_qty = self.uom_id._compute_quantity(self.quantity, self.product_id.uom_id)
        return self.product_id.uom_id.compare(available_qty, scrap_qty) >= 0

    def _action_replenish(self, values=False):
        self.ensure_one()
        values = values or {}
        self.with_context(clean_context(self.env.context)).env['stock.rule'].run([self.env['stock.rule'].Procurement(
            self.product_id,
            self.quantity,
            self.uom_id,
            self.location_id,
            self.origin,
            self.origin,
            self.company_id,
            values
        )])

    def _prepare_scrap_move_vals(self):
        self.ensure_one()
        return {
            'reference': self.env['ir.sequence'].next_by_code('stock.scrap') or self.env._('Scrap of %s', self.product_id.display_name),
        }

    def _action_scrap(self):
        self._check_company()
        self.picked = True
        self.is_scrap = True
        self.write(self._prepare_scrap_move_vals())
        move = self._action_done()
        for move in self:
            if move.should_replenish_scrapped:
                move._action_replenish()
        return move

    def action_scrap(self):
        self.ensure_one()
        if self.uom_id.is_zero(self.quantity):
            raise UserError(_("You can only enter positive quantities."))
        if self.product_id.tracking in ['lot', 'serial'] and not self.lot_ids:
            raise UserError(_("You must select a lot/serial number."))
        if self.check_available_qty():
            return self._action_scrap()
        else:
            ctx = dict(self.env.context)
            ctx.update({
                'default_product_id': self.product_id.id,
                'default_location_id': self.location_id.id,
                'default_scrap_move_id': self.id,
                'default_quantity': self.quantity,
                'default_product_uom_name': self.product_id.uom_name,
            })
            return {
                'name': self.env._('%(product)s: Insufficient Quantity To Scrap', product=self.product_id.display_name),
                'view_mode': 'form',
                'res_model': 'stock.warn.insufficient.qty.scrap',
                'view_id': self.env.ref('stock.stock_warn_insufficient_qty_scrap_form_view').id,
                'type': 'ir.actions.act_window',
                'context': ctx,
                'target': 'new'
            }

    # === CATALOG ===#

    def _get_quantity_field(self) -> str:
        return "product_uom_qty"

    def _get_product_uom_field(self) -> str:
        return "uom_id"
