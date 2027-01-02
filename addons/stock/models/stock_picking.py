# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from ast import literal_eval
from datetime import date, timedelta, UTC
from collections import defaultdict
from markupsafe import Markup

from odoo import _, api, fields, models, modules
from odoo.addons.stock.models.stock_move import PROCUREMENT_PRIORITIES
from odoo.addons.web.controllers.utils import clean_action
from odoo.exceptions import UserError
from odoo.fields import Domain, Command
from odoo.tools import format_datetime, format_date, groupby, OrderedSet
from odoo.tools.float_utils import float_compare, float_is_zero


class StockPicking(models.Model):
    _name = 'stock.picking'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'product.catalog.mixin']
    _description = "Transfer"
    _explanation = "Represents a physical movement of goods, such as receiving a shipment, sending out a delivery, or moving stock internally within a warehouse. Contains multiple stock.move lines."
    _order = "priority desc, scheduled_date asc, id desc"
    _priority_field = 'priority'

    def _default_picking_type_id(self):
        picking_type_code = self.env.context.get('restricted_picking_type_code')
        if picking_type_code:
            picking_types = self.env['stock.picking.type'].search([
                ('code', '=', picking_type_code),
                ('company_id', '=', self.env.company.id),
            ])
            return picking_types[:1].id

    name = fields.Char(
        'Reference', default='/',
        copy=False, index='trigram', readonly=True)
    origin = fields.Char('Source Document', index='trigram')
    note = fields.Html('Notes')
    backorder_id = fields.Many2one(
        'stock.picking', 'Back Order of',
        copy=False, index='btree_not_null', readonly=True,
        check_company=True,
        help="If this shipment was split, then this field links to the shipment which contains the already processed part.")
    backorder_ids = fields.One2many('stock.picking', 'backorder_id', 'Back Orders')
    return_id = fields.Many2one('stock.picking', 'Return of', copy=False, index='btree_not_null', readonly=True, check_company=True,
        help="If this picking was created as a return of another picking, this field links to the original picking.")
    return_ids = fields.One2many('stock.picking', 'return_id', 'Returns')
    return_count = fields.Integer('# Returns', compute='_compute_return_count', compute_sudo=False)

    move_type = fields.Selection([
        ('direct', 'As soon as possible, with back orders'), ('one', 'When all products are ready')], 'Shipping Policy',
        compute='_compute_move_type', store=True, required=True, readonly=False, precompute=True,
        help="It specifies goods to be deliver partially or all at once")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('waiting', 'Waiting Another Operation'),
        ('confirmed', 'Waiting'),
        ('assigned', 'Ready'),
        ('done', 'Done'),
        ('cancel', 'Cancelled'),
    ], string='Status', compute='_compute_state',
        copy=False, index=True, readonly=True, store=True, tracking=True,
        help=" * Draft: The transfer is not confirmed yet. Reservation doesn't apply.\n"
             " * Waiting another operation: This transfer is waiting for another operation before being ready.\n"
             " * Waiting: The transfer is waiting for the availability of some products.\n(a) The shipping policy is \"As soon as possible\": no product could be reserved.\n(b) The shipping policy is \"When all products are ready\": not all the products could be reserved.\n"
             " * Ready: The transfer is ready to be processed.\n(a) The shipping policy is \"As soon as possible\": at least one product has been reserved.\n(b) The shipping policy is \"When all products are ready\": all product have been reserved.\n"
             " * Done: The transfer has been processed.\n"
             " * Cancelled: The transfer has been cancelled.")
    reference_ids = fields.Many2many(
        'stock.reference', related="move_ids.reference_ids", string="References", readonly=True)
    priority = fields.Selection(
        PROCUREMENT_PRIORITIES, string='Priority', default='0',
        help="Products will be reserved first for the transfers with the highest priorities.")
    scheduled_date = fields.Datetime(
        'Scheduled Date', compute='_compute_scheduled_date', inverse='_set_scheduled_date', store=True,
        index=True, default=fields.Datetime.now, tracking=True,
        help="Scheduled time for the first part of the shipment to be processed. Setting manually a value here would set it as expected date for all the stock moves.")
    date_deadline = fields.Datetime(
        "Deadline", compute='_compute_date_deadline', store=True,
        help="In case of outgoing flow, validate the transfer before this date to allow to deliver at promised date to the customer.\n\
        In case of incoming flow, validate the transfer before this date in order to have these products in stock at the date promised by the supplier")
    has_deadline_issue = fields.Boolean(
        "Is late", compute='_compute_has_deadline_issue', store=True, default=False,
        help="Is late or will be late depending on the deadline and scheduled date")
    date_done = fields.Datetime('Date of Transfer', copy=False, tracking=True, help="Date at which the transfer has been processed or cancelled.")
    delay_alert_date = fields.Datetime('Delay Alert Date', compute='_compute_delay_alert_date', search='_search_delay_alert_date')
    json_popover = fields.Char('JSON data for the popover widget', compute='_compute_json_popover')
    location_id = fields.Many2one(
        'stock.location', "Source Location",
        compute="_compute_location_id", store=True, precompute=True, readonly=False,
        check_company=True, required=True)
    location_dest_id = fields.Many2one(
        'stock.location', "Destination Location",
        compute="_compute_location_dest_id", store=True, precompute=True, readonly=False, ui_domain="[('usage','!=','view')]",
        check_company=True, required=True)
    move_ids = fields.One2many('stock.move', 'picking_id', string="Stock Moves", domain=[('is_scrap', '=', False)], copy=True)
    has_scrap_move = fields.Boolean(
        'Has Scrap Moves', compute='_has_scrap_move')
    picking_type_id = fields.Many2one(
        'stock.picking.type', 'Operation Type',
        required=True, index=True,
        default=_default_picking_type_id, tracking=True)
    warehouse_address_id = fields.Many2one('res.partner', related='picking_type_id.warehouse_id.partner_id')
    picking_type_code = fields.Selection(
        related='picking_type_id.code',
        readonly=True)
    picking_type_entire_packs = fields.Boolean(related='picking_type_id.show_entire_packs')
    use_create_lots = fields.Boolean(related='picking_type_id.use_create_lots')
    use_existing_lots = fields.Boolean(related='picking_type_id.use_existing_lots')
    partner_id = fields.Many2one(
        'res.partner', 'Contact', check_company=True, index='btree_not_null', tracking=True
    )
    company_id = fields.Many2one(
        'res.company', string='Company', related='picking_type_id.company_id',
        readonly=True, store=True, index=True)
    user_id = fields.Many2one(
        'res.users', 'Responsible', tracking=True,
        ui_domain=lambda self: [('all_group_ids', 'in', self.env.ref('stock.group_stock_user').id)],
        default=lambda self: self.env.user, copy=False
    )
    move_line_ids = fields.One2many('stock.move.line', 'picking_id', 'Operations')
    packages_count = fields.Integer('Packages Count', compute='_compute_packages_count')
    package_history_ids = fields.Many2many('stock.package.history', string='Transfered Packages', copy=False)
    show_check_availability = fields.Boolean(
        compute='_compute_show_check_availability',
        help='Technical field used to compute whether the button "Reserve" should be displayed.')
    show_allocation = fields.Boolean(
        compute='_compute_show_allocation',
        help='Technical Field used to decide whether the button "Allocation" should be displayed.')
    owner_id = fields.Many2one(
        'res.partner', 'Assign Owner',
        check_company=True, index='btree_not_null',
        help="When validating the transfer, the products will be assigned to this owner.")
    printed = fields.Boolean('Printed', copy=False)
    signature = fields.Image('Signature', help='Signature', copy=False, attachment=True)
    is_signed = fields.Boolean('Is Signed', compute="_compute_is_signed")
    is_locked = fields.Boolean(default=True, copy=False, help='When the picking is not done this allows changing the '
                               'initial demand. When the picking is done this allows '
                               'changing the done quantities.')
    is_date_editable = fields.Boolean(
        'Is Scheduled Date Editable', compute='_compute_is_date_editable')

    weight = fields.Float(compute='_compute_weight', digits='Stock Weight', store=True, help="Total weight of the products in the picking.")
    weight_bulk = fields.Float(
        'Bulk Weight', compute='_compute_bulk_weight', help="Total weight of products which are not in a package.")
    bulk_volume = fields.Float(
        'Bulk Volume', compute='_compute_bulk_volume', help="Total volume of products which are not in a package.")
    shipping_weight = fields.Float(
        "Weight for Shipping", digits="Stock Weight", compute='_compute_shipping_weight', readonly=False, store=True,
        help="Total weight of packages and products not in a package. "
        "Packages with no shipping weight specified will default to their products' total weight. "
        "This is the weight used to compute the cost of the shipping.")
    shipping_volume = fields.Float(
        "Volume for Shipping", digits="Stock Volume", compute="_compute_shipping_volume", readonly=False, store=True,
        help="Total Volume of packages."
            "Packages with no shipping volume specified will default to their inner pacakages' or products' total volume. ")
    weight_uom_name = fields.Char(string='Weight unit of measure label', compute='_compute_weight_uom_name')
    volume_uom_name = fields.Char(string='Volume unit of measure label', compute='_compute_volume_uom_name')

    batch_id = fields.Many2one(
        'stock.picking.batch', string='Batch Transfer',
        help='Batch associated to this transfer',
        check_company=True, index=True, copy=False)
    batch_sequence = fields.Integer(string='Sequence')

    # Used to search on pickings
    product_id = fields.Many2one('product.product', 'Product', related='move_ids.product_id', readonly=True)
    lot_id = fields.Many2one('stock.lot', 'Lot/Serial Number', related='move_line_ids.lot_id', readonly=True)
    show_lots_text = fields.Boolean(compute='_compute_show_lots_text')
    has_tracking = fields.Boolean(compute='_compute_has_tracking')
    products_availability = fields.Char(
        string="Product Availability", compute='_compute_products_availability',
        help="Latest product availability status of the picking")
    products_availability_state = fields.Selection([
        ('available', 'Available'),
        ('expected', 'Expected'),
        ('late', 'Late')], compute='_compute_products_availability', search='_search_products_availability_state')

    picking_properties = fields.Properties(
        'Properties',
        definition='picking_type_id.picking_properties_definition',
        copy=True)
    show_next_pickings = fields.Boolean(compute='_compute_show_next_pickings')
    search_date_category = fields.Selection([
        ('before', 'Before'),
        ('yesterday', 'Yesterday'),
        ('today', 'Today'),
        ('day_1', 'Tomorrow'),
        ('day_2', 'The day after tomorrow'),
        ('after', 'After')],
        string='Date Category', store=False,
        search='_search_date_category', readonly=True
    )
    partner_country_id = fields.Many2one('res.country', related='partner_id.country_id')
    picking_warning_text = fields.Text(
        "Picking Instructions",
        help="Internal instructions for the partner or its parent company as set by the user.",
        compute='_compute_picking_warning_text')
    show_return = fields.Boolean('Show return button', default=True)

    _name_uniq = models.Constraint(
        'unique(name, company_id)',
        'Reference must be unique per company!',
    )
    validate_button_style = fields.Selection([
        ('primary', 'Primary'),
        ('secondary', 'Secondary'),
        ('invisible', 'Invisible'),
    ], compute='_compute_validate_button_style')

    @api.depends('partner_id')
    @api.depends_context('display_name_partner', 'formatted_display_name')
    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get('formatted_display_name'):
            for picking in self:
                extra_display_info = []
                if picking.origin:
                    extra_display_info.append(picking.origin)
                if picking.partner_id:
                    extra_display_info.append(picking.partner_id.display_name)
                if extra_display_info:
                    picking.display_name += f'\t--{" ".join(extra_display_info)}--'
        elif self.env.context.get('display_name_partner'):
            for picking in self:
                if not picking.partner_id:
                    continue
                picking.display_name = f"{picking.display_name} - {picking.partner_id.display_name}"

    def _compute_has_tracking(self):
        for picking in self:
            picking.has_tracking = any(m.product_id.tracking in ['lot', 'serial'] for m in picking.move_ids)

    @api.depends('picking_type_id')
    def _compute_move_type(self):
        for record in self:
            record.move_type = record.picking_type_id.move_type

    @api.depends('date_deadline', 'scheduled_date')
    def _compute_has_deadline_issue(self):
        for picking in self:
            picking.has_deadline_issue = picking.date_deadline and picking.date_deadline < picking.scheduled_date or False

    def _search_date_category(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return Domain.OR(
            self.date_category_to_domain('scheduled_date', item)
            for item in value
        )

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        domain |= Domain('origin', operator, value) | Domain('partner_id', operator, value)
        return domain

    @api.depends('move_ids.delay_alert_date')
    def _compute_delay_alert_date(self):
        delay_alert_date_data = self.env['stock.move']._read_group([('id', 'in', self.move_ids.ids), ('delay_alert_date', '!=', False)], ['picking_id'], ['delay_alert_date:max'])
        delay_alert_date_data = {picking.id: delay_alert_date for picking, delay_alert_date in delay_alert_date_data}
        for picking in self:
            picking.delay_alert_date = delay_alert_date_data.get(picking.id, False)

    @api.depends('signature')
    def _compute_is_signed(self):
        for picking in self:
            picking.is_signed = picking.signature

    def _compute_is_date_editable(self):
        for picking in self:
            if picking.state in ['done', 'cancel']:
                picking.is_date_editable = not picking.is_locked
            else:
                picking.is_date_editable = True

    @api.depends('state', 'picking_type_code', 'scheduled_date', 'move_ids', 'move_ids.forecast_availability', 'move_ids.forecast_expected_date')
    def _compute_products_availability(self):
        pickings = self.filtered(lambda picking:
            picking.state in ('waiting', 'confirmed', 'assigned') and
            picking.picking_type_code in ('outgoing', 'internal')
        )
        pickings.products_availability_state = 'available'
        pickings.products_availability = _('Available')
        other_pickings = self - pickings
        other_pickings.products_availability = False
        other_pickings.products_availability_state = False

        all_moves = pickings.move_ids
        # Force to prefetch more than 1000 by 1000
        all_moves._fields['forecast_availability'].compute_value(all_moves)
        for picking in pickings:
            # In case of draft the behavior of forecast_availability is different : if forecast_availability < 0 then there is a issue else not.
            if any(
                move.product_id
                and move.product_id.uom_id.compare(
                    move.forecast_availability, 0 if move.state == 'draft' else move.product_qty
                ) == -1
                for move in picking.move_ids
            ):
                picking.products_availability = _('Not Available')
                picking.products_availability_state = 'late'
            else:
                forecast_date = max(picking.move_ids.filtered('forecast_expected_date').mapped('forecast_expected_date'), default=False)
                if forecast_date:
                    picking.products_availability = _('Exp %s', format_date(self.env, forecast_date))
                    picking.products_availability_state = 'late' if picking.scheduled_date and picking.scheduled_date < forecast_date else 'expected'

    @api.depends('move_line_ids', 'picking_type_id.use_create_lots', 'picking_type_id.use_existing_lots', 'state')
    def _compute_show_lots_text(self):
        group_production_lot_enabled = self.env.user.has_group('stock.group_production_lot')
        for picking in self:
            if not picking.move_line_ids and not picking.picking_type_id.use_create_lots:
                picking.show_lots_text = False
            elif group_production_lot_enabled and picking.picking_type_id.use_create_lots \
                    and not picking.picking_type_id.use_existing_lots and picking.state != 'done':
                picking.show_lots_text = True
            else:
                picking.show_lots_text = False

    def _compute_json_popover(self):
        picking_no_alert = self.filtered(lambda p: p.state in ('done', 'cancel') or not p.delay_alert_date)
        picking_no_alert.json_popover = False
        for picking in (self - picking_no_alert):
            picking.json_popover = json.dumps({
                'popoverTemplate': 'stock.PopoverStockRescheduling',
                'delay_alert_date': format_datetime(self.env, picking.delay_alert_date, dt_format=False),
                'late_elements': [{
                    'id': late_move.id,
                    'name': late_move.sudo().display_name,  # sudo need for cross company transfers
                    'model': late_move._name,
                } for late_move in picking.move_ids.filtered(lambda m: m.delay_alert_date).move_orig_ids._delay_alert_get_documents()
                ]
            })

    @api.depends('move_type', 'move_ids.state', 'move_ids.picking_id')
    def _compute_state(self):
        ''' State of a picking depends on the state of its related stock.move
        - Draft: only used for "planned pickings"
        - Waiting: if the picking is not ready to be sent so if
          - (a) no quantity could be reserved at all or if
          - (b) some quantities could be reserved and the shipping policy is "deliver all at once"
        - Waiting another move: if the picking is waiting for another move
        - Ready: if the picking is ready to be sent so if:
          - (a) all quantities are reserved or if
          - (b) some quantities could be reserved and the shipping policy is "as soon as possible"
          - (c) it's an incoming picking
        - Done: if the picking is done.
        - Cancelled: if the picking is cancelled
        '''
        picking_moves_state_map = defaultdict(dict)
        picking_move_lines = defaultdict(set)
        for move in self.env['stock.move'].search([('picking_id', 'in', self.ids)]):
            picking_id = move.picking_id
            move_state = move.state
            picking_moves_state_map[picking_id.id].update({
                'any_draft': picking_moves_state_map[picking_id.id].get('any_draft', False) or move_state == 'draft',
                'all_cancel': picking_moves_state_map[picking_id.id].get('all_cancel', True) and move_state == 'cancel',
                'all_cancel_done': picking_moves_state_map[picking_id.id].get('all_cancel_done', True) and move_state in ('cancel', 'done'),
                'all_done_are_scrapped': picking_moves_state_map[picking_id.id].get('all_done_are_scrapped', True) and (move.is_scrap if move_state == 'done' else True),
                'any_cancel_and_not_scrapped': picking_moves_state_map[picking_id.id].get('any_cancel_and_not_scrapped', False) or (move_state == 'cancel' and not move.is_scrap),
            })
            picking_move_lines[picking_id.id].add(move.id)
        for picking in self:
            picking_id = (picking.ids and picking.ids[0]) or picking.id
            if not picking_moves_state_map[picking_id] or picking_moves_state_map[picking_id]['any_draft']:
                picking.state = 'draft'
            elif picking_moves_state_map[picking_id]['all_cancel']:
                picking.state = 'cancel'
            elif picking_moves_state_map[picking_id]['all_cancel_done']:
                if picking_moves_state_map[picking_id]['all_done_are_scrapped'] and picking_moves_state_map[picking_id]['any_cancel_and_not_scrapped']:
                    picking.state = 'cancel'
                else:
                    picking.state = 'done'
            else:
                if picking.location_id.should_bypass_reservation() and all(m.procure_method == 'make_to_stock' for m in picking.move_ids):
                    picking.state = 'assigned'
                else:
                    relevant_move_state = self.env['stock.move'].browse(picking_move_lines[picking_id])._get_relevant_state_among_moves()
                    if relevant_move_state == 'partially_available':
                        picking.state = 'assigned'
                    else:
                        picking.state = relevant_move_state

    @api.depends('move_ids.state', 'move_ids.date', 'move_type')
    def _compute_scheduled_date(self):
        for picking in self:
            if not picking.id:
                continue
            moves_dates = picking.move_ids.filtered(lambda move: move.state not in ('done', 'cancel')).mapped('date')
            if picking.move_type == 'direct':
                picking.scheduled_date = min(moves_dates, default=picking.scheduled_date or fields.Datetime.now())
            else:
                picking.scheduled_date = max(moves_dates, default=picking.scheduled_date or fields.Datetime.now())

    @api.depends('move_ids.weight')
    def _compute_weight(self):
        for picking in self:
            if picking.state == 'cancel':
                continue
            picking.weight = sum(move.weight for move in picking.move_ids)

    @api.depends('move_line_ids', 'move_line_ids.result_package_id', 'move_line_ids.uom_id', 'move_line_ids.quantity', 'move_line_ids.product_id.weight')
    def _compute_bulk_weight(self):
        picking_weights = defaultdict(float)
        res_groups = self.env['stock.move.line']._read_group(
            [('picking_id', 'in', self.ids), ('product_id', '!=', False), ('result_package_id', '=', False)],
            ['picking_id', 'product_id', 'uom_id', 'quantity'],
            ['__count'],
        )
        for picking, product, uom_id, quantity, count in res_groups:
            picking_weights[picking.id] += (
                count
                * uom_id._compute_quantity(quantity, product.uom_id)
                * product.weight
            )
        for picking in self:
            picking.weight_bulk = picking_weights[picking.id]

    @api.depends('move_line_ids', 'move_line_ids.result_package_id', 'move_line_ids.uom_id', 'move_line_ids.quantity', 'move_line_ids.product_id.volume')
    def _compute_bulk_volume(self):
        picking_volumes = defaultdict(float)
        res_groups = self.env['stock.move.line']._read_group(
            [('picking_id', 'in', self.ids), ('product_id', '!=', False), ('result_package_id', '=', False)],
            ['picking_id', 'product_id', 'quantity_product_uom'],
            ['__count'],
        )
        for picking, product, quantity, count in res_groups:
            picking_volumes[picking.id] += (
                count * quantity * product.volume
            )
        for picking in self:
            picking.bulk_volume = picking_volumes[picking.id]

    @api.depends(
        'move_line_ids.result_package_id', 'move_line_ids.result_package_id.package_type_id', 'move_line_ids.result_package_id.shipping_weight',
        'move_line_ids.result_package_id.outermost_package_id', 'move_line_ids.result_package_id.outermost_package_id.package_type_id', 'move_line_ids.result_package_id.outermost_package_id.shipping_weight',
        'weight_bulk')
    def _compute_shipping_weight(self):
        relevant_packages = self.move_line_ids.result_package_id.outermost_package_id
        __, all_pack_ids = relevant_packages._get_all_children_package_dest_ids()
        in_scope_pack_ids = set(self.env['stock.package'].search_fetch([('id', 'in', all_pack_ids), ('picking_ids', 'in', self.ids)]).ids)
        defined_weights_per_pack = self.env['stock.package']._get_defined_weights_per_package(in_scope_pack_ids)
        content_weight_per_picking = self._get_content_weight_per_pickings(in_scope_pack_ids)

        for picking in self:
            if picking.state == 'done':
                continue
            weight = picking.weight_bulk
            for package in picking.move_line_ids.result_package_id.outermost_package_id:
                weight += package._get_effective_weight_in_pickings(picking, defined_weights_per_pack, content_weight_per_picking, in_scope_pack_ids)
            picking.shipping_weight = weight

    @api.depends(
        'move_line_ids.result_package_id', 'move_line_ids.result_package_id.volume', 'move_line_ids.result_package_id.shipping_volume',
        'move_line_ids.result_package_id.outermost_package_id', 'move_line_ids.result_package_id.outermost_package_id.volume',
        'move_line_ids.result_package_id.outermost_package_id.shipping_volume', 'bulk_volume')
    def _compute_shipping_volume(self):
        relevant_packages = self.move_line_ids.result_package_id.outermost_package_id
        __, all_pack_ids = relevant_packages._get_all_children_package_dest_ids()
        in_scope_pack_ids = set(self.env['stock.package'].search_fetch([('id', 'in', all_pack_ids), ('picking_ids', 'in', self.ids)]).ids)
        defined_volumes_per_pack = self.env['stock.package']._get_defined_volume_per_package(in_scope_pack_ids)
        content_volume_per_picking = self._get_content_volume_per_pickings(in_scope_pack_ids)

        for picking in self:
            if picking.state == 'done':
                continue
            volume = picking.bulk_volume
            for package in picking.move_line_ids.result_package_id.outermost_package_id:
                volume += package._get_effective_volume_in_pickings(picking, defined_volumes_per_pack, content_volume_per_picking, in_scope_pack_ids)
            picking.shipping_volume = volume

    def _get_content_volume_per_pickings(self, package_ids):
        res_groups = self.env['stock.move.line']._read_group(
            [('result_package_id', 'in', package_ids), ('picking_id', 'in', self.ids)],
            ['picking_id', 'result_package_id', 'product_id'],
            ['quantity_product_uom:sum'],
        )
        package_volumes = defaultdict(lambda: defaultdict(float))
        for picking, result_package, product, quantity in res_groups:
            package_volumes[picking.id][result_package.id] += quantity * product.volume

        return package_volumes

    def _get_content_weight_per_pickings(self, package_ids):
        res_groups = self.env['stock.move.line']._read_group(
            [('result_package_id', 'in', package_ids), ('picking_id', 'in', self.ids)],
            ['picking_id', 'result_package_id', 'product_id'],
            ['quantity_product_uom:sum'],
        )
        package_weights = defaultdict(lambda: defaultdict(float))
        for picking, result_package, product, quantity in res_groups:
            package_weights[picking.id][result_package.id] += quantity * product.weight

        return package_weights

    def _compute_weight_uom_name(self):
        self.weight_uom_name = self.env['product.template']._get_weight_uom_name_from_ir_config_parameter()

    def _compute_volume_uom_name(self):
        self.volume_uom_name = self.env['product.template']._get_volume_uom_name_from_ir_config_parameter()

    @api.depends('move_ids.date_deadline', 'move_ids.state', 'move_type')
    def _compute_date_deadline(self):
        for picking in self:
            moves = picking.move_ids.filtered(lambda m: m.state != 'cancel' and m.date_deadline)
            if picking.move_type == 'direct':
                picking.date_deadline = min(moves.mapped('date_deadline'), default=False)
            else:
                picking.date_deadline = max(moves.mapped('date_deadline'), default=False)

    def _set_scheduled_date(self):
        for picking in self:
            if picking.state == 'cancel':
                raise UserError(_("You cannot change the Scheduled Date on a cancelled transfer."))
            if picking.state == 'done':
                continue
            picking.move_ids.write({'date': picking.scheduled_date})

    def _has_scrap_move(self):
        result = {
            picking
            for [picking] in self.env['stock.move']._read_group(
                [('picking_id', 'in', self.ids), ('is_scrap', '=', True)],
                ['picking_id'],
            )
        }
        for picking in self:
            picking.has_scrap_move = picking._origin in result

    def _compute_packages_count(self):
        done_pickings, other_pickings = self.partitioned(lambda picking: picking.state == 'done')

        packages_by_pick = defaultdict(int)
        # Cannot _read_group() as picking_ids isn't stored, nor grouped() because multiple pickings per package
        packages = self.env['stock.package'].search([('picking_ids', 'in', other_pickings.ids)])
        for pack in packages:
            for picking in pack.picking_ids:
                packages_by_pick[picking] += 1

        histories_by_pick = self.env['stock.package.history']._read_group([
            ('picking_ids', 'in', done_pickings.ids)], ['picking_ids'], ['__count'])
        histories_by_pick = dict(histories_by_pick)

        for picking in done_pickings:
            picking.packages_count = histories_by_pick.get(picking, 0)
        for picking in other_pickings:
            picking.packages_count = packages_by_pick.get(picking, 0)

    @api.depends('state', 'move_ids.product_uom_qty', 'picking_type_code')
    def _compute_show_check_availability(self):
        """ According to `picking.show_check_availability`, the "Reserve" button will be
        displayed in the form view of a picking.
        """
        for picking in self:
            if picking.state not in ('confirmed', 'waiting', 'assigned'):
                picking.show_check_availability = False
                continue
            if all(m.picked or m.product_uom_qty == m.quantity for m in picking.move_ids):
                picking.show_check_availability = False
                continue
            picking.show_check_availability = any(
                move.state in ('waiting', 'confirmed', 'partially_available') and
                move.uom_id.compare(move.product_uom_qty, 0)
                for move in picking.move_ids
            )

    @api.depends('state', 'move_ids', 'picking_type_id')
    def _compute_show_allocation(self):
        self.show_allocation = False
        for picking in self:
            if picking.picking_type_id.auto_show_allocation_report:
                picking.show_allocation = picking._get_show_allocation(picking.picking_type_id)

    @api.depends('picking_type_id', 'partner_id')
    def _compute_location_id(self):
        default_supplier_location_id = self.env['ir.default'].sudo()._get('res.partner', 'property_stock_supplier')
        for picking in self:
            if picking.state in ('cancel', 'done') or picking.return_id:
                continue
            picking = picking.with_company(picking.company_id)
            if picking.picking_type_id:
                location_src = picking.picking_type_id.default_location_src_id
                if location_src.usage == 'supplier' and picking.partner_id:
                    supplier_location = picking.partner_id.property_stock_supplier
                    if supplier_location and supplier_location.id != default_supplier_location_id:
                        location_src = supplier_location
                picking.location_id = location_src.id

    @api.depends('picking_type_id', 'partner_id')
    def _compute_location_dest_id(self):
        default_customer_location_id = self.env['ir.default'].sudo()._get('res.partner', 'property_stock_customer')
        for picking in self:
            if picking.state in ('cancel', 'done') or picking.return_id:
                continue
            picking = picking.with_company(picking.company_id)
            if picking.picking_type_id:
                location_dest = picking.picking_type_id.default_location_dest_id
                if location_dest.usage == 'customer' and picking.partner_id:
                    customer_location = picking.partner_id.property_stock_customer
                    if customer_location and customer_location.id != default_customer_location_id:
                        location_dest = customer_location
                picking.location_dest_id = location_dest.id

    @api.depends('return_ids')
    def _compute_return_count(self):
        for picking in self:
            picking.return_count = len(picking.return_ids)

    @api.depends('partner_id.name', 'partner_id.parent_id.name')
    def _compute_picking_warning_text(self):
        if not self.env.user.has_group('stock.group_warning_stock'):
            self.picking_warning_text = ''
            return
        for picking in self:
            text = ''
            if partner_msg := picking.partner_id.picking_warn_msg:
                text += partner_msg + '\n'
            if parent_msg := picking.partner_id.parent_id.picking_warn_msg:
                text += parent_msg + '\n'
            picking.picking_warning_text = text

    def _get_next_transfers(self):
        next_pickings = self.move_ids.move_dest_ids.picking_id
        return next_pickings.filtered(lambda p: p not in self.return_ids)

    @api.depends('move_ids.move_dest_ids')
    def _compute_show_next_pickings(self):
        self.show_next_pickings = len(self._get_next_transfers()) != 0

    @api.depends('state')
    def _compute_validate_button_style(self):
        for picking in self:
            if picking.state in ('done', 'cancel'):
                picking.validate_button_style = 'invisible'
            elif picking.state in ('waiting', 'assigned'):
                picking.validate_button_style = 'primary'
            else:
                picking.validate_button_style = 'secondary'

    def _search_products_availability_state(self, operator, value):
        if operator != 'in':
            return NotImplemented

        invalid_states = ('done', 'cancel', 'draft')
        if False in value:
            return ['|', ('state', 'in', invalid_states), *self._search_products_availability_state('in', value - {False})]
        value = set(self._fields['products_availability_state'].get_values(self.env)) & value
        if not value:
            return Domain.FALSE

        def _get_comparison_date(move):
            return move.picking_id.scheduled_date

        def _filter_picking_moves(picking):
            try:
                return picking.move_ids._match_searched_availability(operator, value, _get_comparison_date)
            except UserError:
                # invalid value for search
                return False

        pickings = self.env['stock.picking'].search([('state', 'not in', invalid_states)], order='id').filtered(_filter_picking_moves)
        return Domain('id', 'in', pickings.ids)

    def _get_show_allocation(self, picking_type_id):
        """ Helper method for computing "show_allocation" value.
        Separated out from _compute function so it can be reused in other models (e.g. batch).
        """
        if not picking_type_id or picking_type_id.code == 'outgoing':
            return False
        lines = self.move_ids.filtered(lambda m: m.product_id.is_storable and m.state != 'cancel')
        if lines:
            allowed_states = ['confirmed', 'partially_available', 'waiting']
            if self[0].state == 'done':
                allowed_states += ['assigned']
            wh_location_ids = self.env['stock.location']._search([('id', 'child_of', picking_type_id.warehouse_id.view_location_id.id), ('usage', '!=', 'supplier')])
            if self.env['stock.move'].search_count([
                ('state', 'in', allowed_states),
                ('product_qty', '>', 0),
                ('location_id', 'in', wh_location_ids),
                ('picking_id', 'not in', self.ids),
                ('product_id', 'in', lines.product_id.ids),
                '|', ('move_orig_ids', '=', False),
                     ('move_orig_ids', 'in', lines.ids)], limit=1):
                return True

    @api.model
    def get_help_data(self, domain):
        # used by the help view (see `stock_picking_view_help`)
        context = self.env.context
        picking_type_code = context.get('restricted_picking_type_code')
        if not picking_type_code and isinstance(context.get('default_picking_type_id'), int):
            picking_type_code = self.env['stock.picking.type'].browse(context['default_picking_type_id']).exists().code
        return {'picking_type_code': picking_type_code}

    @api.model
    def _search_delay_alert_date(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        return [('move_ids.delay_alert_date', operator, value)]

    @api.onchange('picking_type_id', 'partner_id')
    def _onchange_picking_type(self):
        if self.picking_type_id and self.state == 'draft':
            self = self.with_company(self.company_id)
            self.move_ids.filtered(
                lambda m: m.picking_type_id != self.picking_type_id
            ).picking_type_id = self.picking_type_id
            self.move_ids.company_id = self.company_id

    @api.onchange('location_id')
    def _onchange_location_id(self):
        self.move_ids.location_id = self.location_id
        for move in self.move_ids.filtered(lambda m: m.move_orig_ids):
            for ml in move.move_line_ids:
                parent_path = [int(loc_id) for loc_id in ml.location_id.parent_path.split('/')[:-1]]
                if self.location_id.id not in parent_path:
                    return {'warning': {
                            'title': _("Warning: change source location"),
                            'message': _("Updating the location of this transfer will result in unreservation of the currently assigned items. "
                                         "An attempt to reserve items at the new location will be made and the link with preceding transfers will be discarded.\n\n"
                                         "To avoid this, please discard the source location change before saving.")
                        }
                    }

    @api.model_create_multi
    def create(self, vals_list):
        scheduled_dates = []
        for vals in vals_list:
            defaults = self.default_get(['name', 'picking_type_id'])
            picking_type = self.env['stock.picking.type'].browse(vals.get('picking_type_id', defaults.get('picking_type_id')))
            if vals.get('name', '/') == '/' and defaults.get('name', '/') == '/' and vals.get('picking_type_id', defaults.get('picking_type_id')):
                if picking_type.sequence_id:
                    vals['name'] = picking_type.sequence_id.next_by_id()

            # make sure to write `schedule_date` *after* the `stock.move` creation in
            # order to get a determinist execution of `_set_scheduled_date`
            scheduled_dates.append(vals.pop('scheduled_date', False))

        pickings = super().create(vals_list)

        for picking, scheduled_date in zip(pickings, scheduled_dates):
            if scheduled_date:
                picking.with_context(mail_notrack=True).write({'scheduled_date': scheduled_date})
        pickings._autoconfirm_picking()

        for picking, vals in zip(pickings, vals_list):
            if vals.get('batch_id'):
                if not picking.batch_id.picking_type_id:
                    picking.batch_id.picking_type_id = picking.picking_type_id[0]
                picking.batch_id._sanity_check()

        return pickings

    def write(self, vals):
        if vals.get('picking_type_id') and any(picking.state in ('done', 'cancel') for picking in self):
            raise UserError(_("Changing the operation type of this record is forbidden at this point."))

        old_batches = self.batch_id
        moves_to_sync_final_location = self.env['stock.move']
        if vals.get('picking_type_id'):
            picking_type = self.env['stock.picking.type'].browse(vals.get('picking_type_id'))
            for picking in self:
                if picking.picking_type_id != picking_type:
                    picking.name = picking_type.sequence_id.next_by_id()
                    vals['location_id'] = picking_type.default_location_src_id.id
                    vals['location_dest_id'] = picking_type.default_location_dest_id.id
                    # The final location of moves in an internal picking must be updated
                    # to the new warehouse to reflect in the forecast.
                    if picking.picking_type_id.code == picking_type.code:
                        moves_to_sync_final_location |= picking.move_ids.filtered(
                            lambda m: m.state not in ('done', 'cancel')
                            and m.location_dest_usage != 'inventory'
                            and m.forecasted_location_id
                            and m.forecasted_location_id.usage == 'internal'
                        )
        res = super().write(vals)

        if vals.get('batch_id'):
            old_batches.filtered(lambda b: not b.picking_ids).state = 'cancel'
            if not self.batch_id.picking_type_id:
                self.batch_id.picking_type_id = self.picking_type_id[0]
            self.batch_id._sanity_check()
            # assign batch users to batch pickings
            self.batch_id.picking_ids.assign_batch_user(self.batch_id.user_id.id)
        if vals.get('date_done'):
            self.filtered(lambda p: p.state == 'done').move_ids.date = vals['date_done']
        if vals.get('signature'):
            for picking in self:
                picking._attach_sign()
        # Change locations of moves if those of the picking change
        after_vals = {}
        if vals.get('location_id'):
            after_vals['location_id'] = vals['location_id']
        if vals.get('location_dest_id'):
            after_vals['location_dest_id'] = vals['location_dest_id']
        if after_vals:
            self.move_ids.filtered(lambda move: move.location_dest_usage != 'inventory').write(after_vals)
        if moves_to_sync_final_location:
            moves_to_sync_final_location.forecasted_location_id = picking_type.warehouse_id.lot_stock_id
        if vals.get('move_ids'):
            self._autoconfirm_picking()

        return res

    def unlink(self):
        self.move_ids._action_cancel()
        self.with_context(prefetch_fields=False).move_ids.unlink()  # Checks if moves are not done
        return super().unlink()

    def _track_log_get_default_subtype(self, init_values):
        if 'state' in init_values and self.state in ('done', 'cancel'):
            return self.env.ref('stock.mt_picking_state')
        return super()._track_log_get_default_subtype(init_values)

    def do_print_picking(self):
        self.write({'printed': True})
        return self.env.ref('stock.action_report_picking').report_action(self)

    def should_print_delivery_address(self):
        self.ensure_one()
        return self.move_ids and (self.move_ids[0].partner_id or self.partner_id) and self._is_to_external_location()

    def _is_to_external_location(self):
        self.ensure_one()
        return self.picking_type_code == 'outgoing'

    def action_add_operations(self):
        view = self.env.ref('stock.view_move_line_tree_detailed')
        # TODO: would be better to have an actual record for the action.
        return {
            'name': _('Add Operations'),
            'type': 'ir.actions.act_window',
            'view_mode': 'list',
            'view': view,
            'views': [(view.id, 'list')],
            'res_model': 'stock.move.line',
            'target': 'new',
            'domain': [
                ('picking_id', 'in', self.ids),
                ('state', '!=', 'done')
            ],
            'context': dict(
                self.env.context,
                picking_to_wave=self.ids,
                active_wave_id=self.env.context.get('active_wave_id').id,
                search_default_by_location=True,
            )}

    def action_confirm(self):
        self._check_company()
        if not self.env.context.get('skip_zero_demand_check') and not modules.module.current_test:
            # Check for zero demand moves before confirming
            zero_demand_moves = self.move_ids.filtered(lambda m: m.product_uom_qty <= 0)
            if zero_demand_moves:
                return self._action_generate_zero_demand_wizard()

        # call `_action_confirm` on every draft move
        self.move_ids.filtered(lambda move: move.state == 'draft')._action_confirm()

        # run scheduler for moves forecasted to not have enough in stock
        self.move_ids.filtered(lambda move: move.state not in ('draft', 'cancel', 'done'))._trigger_scheduler()

        if self._is_batch_feature_enabled():
            for picking in self:
                picking._find_auto_batch()
        return True

    def action_assign(self):
        """ Check availability of picking moves.
        This has the effect of changing the state and reserve quants on available moves, and may
        also impact the state of the picking as it is computed based on move's states.
        @return: True
        """
        self.filtered(lambda picking: picking.state == 'draft').with_context(skip_zero_demand_check=True).action_confirm()
        moves = self.move_ids.filtered(lambda move: move.state not in ('draft', 'cancel', 'done')).sorted(
            key=lambda move: (-int(move.priority), not bool(move.date_deadline), move.date_deadline, move.date, move.id)
        )
        if not moves:
            raise UserError(self.env._('There is nothing to reserve.'))
        moves._action_assign()
        return True

    def action_cancel(self):
        self.move_ids._action_cancel()
        self.write({'is_locked': True})
        self.filtered(lambda x: not x.move_ids).state = 'cancel'
        # Remove the cancelled operation from its batch if the batch has other active picking(s).
        for picking in self:
            if picking.batch_id and any(picking.state != 'cancel' for picking in picking.batch_id.picking_ids):
                picking.batch_id = None
        return True

    def action_return(self):
        new_picking = self._create_return()
        return {
            'name': _('Returned Picking'),
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'res_id': new_picking.id,
            'view_mode': 'form',
            'context': self.env.context,
        }

    def action_return_all(self):
        """ Set all the quantities in the return picking as the original picking's done quantities
        """
        self.ensure_one()
        if self.return_id:
            for return_move in self.move_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                orig_move = return_move.origin_returned_move_id
                quantity = orig_move.quantity
                for dest_move in orig_move.move_dest_ids - return_move:
                    if not dest_move.origin_returned_move_id or dest_move.origin_returned_move_id != orig_move:
                        continue
                    quantity -= dest_move.quantity
                quantity = return_move.uom_id.round(quantity)
                return_move.product_uom_qty = quantity

    def action_clear_return(self):
        self.ensure_one()
        if self.return_id:
            self.move_ids.product_uom_qty = 0

    def action_exchange(self):
        self.ensure_one()
        if self.return_id:
            new_picking = self._create_return()
            new_picking.move_ids.write({
            'origin_returned_move_id': False,
            'move_orig_ids': False,
            })
            new_picking.action_confirm()
            new_picking.action_assign()
            return {
                'name': _('Returned Picking'),
                'type': 'ir.actions.act_window',
                'res_model': 'stock.picking',
                'res_id': new_picking.id,
                'view_mode': 'form',
                'context': self.env.context,
            }

    def action_detailed_operations(self):
        view_id = self.env.ref('stock.view_stock_move_line_detailed_operation_tree').id
        return {
            'name': _('Detailed Operations'),
            'view_mode': 'list',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.move.line',
            'views': [(view_id, 'list')],
            'domain': [('picking_id', '=', self.id)],
            'context': {
                'sml_specific_default': True,
                'default_picking_id': self.id,
                'default_location_id': self.location_id.id,
                'default_location_dest_id': self.location_dest_id.id,
                'default_company_id': self.company_id.id,
                'show_lots_text': self.show_lots_text,
                'picking_code': self.picking_type_code,
                'create': self.state not in ('done', 'cancel'),
                'hide_put_in_pack': all(move.state in ('done', 'cancel') for move in self.move_ids),
            }
        }

    def action_next_transfer(self):
        next_transfers = self._get_next_transfers()

        if len(next_transfers) == 1:
            return {
                "type": "ir.actions.act_window",
                "res_model": "stock.picking",
                "views": [[False, "form"]],
                "res_id": next_transfers.id
            }
        return {
            'name': _('Next Transfers'),
            "type": "ir.actions.act_window",
            "res_model": "stock.picking",
            "views": [[False, "list"], [False, "form"]],
            "domain": [('id', 'in', next_transfers.ids)],
        }

    def action_view_batch(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking.batch',
            'res_id': self.batch_id.id,
            'view_mode': 'form',
        }

    def _prepare_return_move_default_values(self, move_id):
        # +--------------------------------------------------------------------------------------------------------+
        # |       picking_pick     <--Move Orig--    picking_pack     --Move Dest-->   picking_ship
        # |              | returned_move_ids              ↑                                  | returned_move_ids
        # |              ↓                                | return_line.move_id              ↓
        # |       return pick(Add as dest)          return toLink                    return ship(Add as orig)
        # +--------------------------------------------------------------------------------------------------------+
        location_id = self.location_id or move_id.location_dest_id
        origin_move = move_id.origin_returned_move_id or move_id
        # Only keep the returns that deliver back where this return picks from, so that the
        # chain never sources the new move from an unrelated location
        move_orig_to_link = origin_move.move_dest_ids.returned_move_ids.filtered(lambda m: m.location_dest_id._child_of(location_id))
        if not move_id.origin_returned_move_id:
            # link to original move
            move_orig_to_link |= origin_move
            # link to siblings of original move, if any
            move_orig_to_link |= origin_move\
                .move_dest_ids.filtered(lambda m: m.state not in ('cancel'))\
                .move_orig_ids.filtered(lambda m: m.state not in ('cancel'))
        move_dest_to_link = origin_move.move_orig_ids.returned_move_ids
        # link to children of originally returned moves, if any. Note that the use of
        # 'origin_move.move_orig_ids.returned_move_ids.move_orig_ids.move_dest_ids'
        # instead of 'origin_move.move_orig_ids.move_dest_ids' prevents linking a
        # return directly to the destination moves of its parents. However, the return of
        # the return will be linked to the destination moves.
        move_dest_to_link |= origin_move.move_orig_ids.returned_move_ids\
            .move_orig_ids.filtered(lambda m: m.state not in ('cancel'))\
            .move_dest_ids.filtered(lambda m: m.state not in ('cancel'))

        vals = {
            'product_id': move_id.product_id.id,
            'product_uom_qty': move_id.quantity if not self.show_return else 0,  # if exchange take quantity
            'uom_id': move_id.uom_id.id or move_id.product_id.uom_id.id,
            'picking_id': self.id,
            'state': 'draft',
            'date': fields.Datetime.now(),
            'location_id': location_id.id,
            'location_dest_id': self.location_dest_id.id or move_id.location_id.id,
            'forecasted_location_id': False,
            'picking_type_id': self.picking_type_id.id,
            'warehouse_id': self.picking_type_id.warehouse_id.id,
            'origin_returned_move_id': move_id.id,
            'procure_method': 'make_to_stock',
            'reference_ids': origin_move.picking_id.reference_ids.ids,
            'move_orig_ids': [Command.link(m.id) for m in move_orig_to_link],
            'move_dest_ids': [Command.link(m.id) for m in move_dest_to_link],
        }
        if self.picking_type_id.code == 'outgoing':
            vals['partner_id'] = self.partner_id.id
        return vals

    def _prepare_return_picking_default_values(self):
        location = self.location_dest_id
        return_type = self.picking_type_id.return_picking_type_id or self.picking_type_id
        location_dest = return_type.default_location_dest_id if return_type and return_type.code == 'incoming' else self.location_id

        vals = {
            'move_ids': [],
            'picking_type_id': return_type.id,
            'state': 'draft',
            'return_id': self.id,
            'origin': _("Return of %(picking_name)s", picking_name=self.name),
            'user_id': False,
            'location_id': location.id,
            'location_dest_id': location_dest.id,
        }
        return vals

    def _create_return(self):
        self.ensure_one()
        new_picking = self.copy(self._prepare_return_picking_default_values())

        new_picking.message_post_with_source(
                'mail.message_origin_link',
                render_values={'self': new_picking, 'origin': self},
                subtype_xmlid='mail.mt_note',
        )
        moves_vals = []
        for move in self.move_ids.filtered(lambda m: m.state != 'cancel'):
            moves_vals.append(move.copy_data(new_picking._prepare_return_move_default_values(move))[0])

        self.env['stock.move'].create(moves_vals)

        # toggles between showing Return and Exchange buttons
        new_picking.show_return = not new_picking.show_return
        return new_picking

    def _action_done(self):
        """Call `_action_done` on the `stock.move` of the `stock.picking` in `self`.
        This method makes sure every `stock.move.line` is linked to a `stock.move` by either
        linking them to an existing one or a newly created one.

        If the context key `cancel_backorder` is present, backorders won't be created.

        :return: True
        :rtype: bool
        """
        self._check_company()

        todo_moves = self.move_ids.filtered(lambda self: self.state in ['draft', 'waiting', 'partially_available', 'assigned', 'confirmed'])
        for picking in self:
            if picking.owner_id:
                picking.move_ids.write({'restrict_partner_id': picking.owner_id.id})
                picking.move_line_ids.write({'owner_id': picking.owner_id.id})
        todo_moves._action_done(cancel_backorder=self.env.context.get('cancel_backorder'))
        # Reuse the done date of the moves: a later now() would shift them when
        # date_done is propagated to them
        done_dates = self.move_ids.filtered(lambda m: m.state == 'done').mapped('date')
        self.write({'date_done': max(done_dates, default=None) or fields.Datetime.now(), 'priority': '0'})

        # notify followers when no backorder was created but quantities are incomplete
        if self.env.context.get('cancel_backorder'):
            for picking in self:
                prec = self.env['decimal.precision'].precision_get('Product Unit')
                incomplete_moves = picking.move_ids.filtered(
                    lambda m: float_compare(m.quantity, m.product_uom_qty, precision_digits=prec) < 0
                )
                if incomplete_moves:
                    msg = self.env._(
                        'No backorder has been planned for undelivered demanded quantities: %s',
                        Markup('<ul>%s</ul>') % Markup().join(
                            Markup('<li>%s</li>') % self.env._(
                                'Only %(nbr_done)s %(uom)s of %(product)s delivered in contrast to the expected %(nbr_demanded)s %(uom)s',
                                product=move.product_id.display_name,
                                nbr_done=move.quantity,
                                nbr_demanded=move.product_uom_qty,
                                uom=move.uom_id.name,
                            ) for move in incomplete_moves)
                    )
                    picking.message_post(body=msg, subtype_xmlid='stock.mt_picking_state')

        # if incoming/internal moves make other confirmed/partially_available moves available, assign them
        done_incoming_moves = self.filtered(lambda p: p.picking_type_id.code in ('incoming', 'internal')).move_ids.filtered(lambda m: m.state == 'done')
        done_incoming_moves._trigger_assign()

        self._intercompany_unpack()
        self._send_confirmation_email()
        return True

    def _intercompany_unpack(self):
        if not self.env.user.has_group('stock.group_tracking_lot') or\
           not self.env['ir.config_parameter'].sudo().get_bool('stock.intercompany_auto_unpack'):
            return
        for picking in self:
            if not picking.partner_id:
                continue
            destination_company = self.env['res.company'].sudo().search([('partner_id', 'parent_of', picking.partner_id.id)], limit=1)
            if destination_company == picking.company_id:
                continue
            moves = picking.move_ids.filtered(lambda m: m.location_dest_id.usage == 'transit')
            moves.move_line_ids.result_package_id.unpack()

    def _send_confirmation_email(self):
        subtype_id = self.env['ir.model.data']._xmlid_to_res_id('mail.mt_comment')
        for stock_pick in self.filtered(lambda p: p.company_id.stock_move_email_validation and p.picking_type_id.code == 'outgoing'):
            delivery_template = stock_pick.company_id.stock_mail_confirmation_template_id
            stock_pick.with_context(force_send=True).message_post_with_source(
                delivery_template,
                email_layout_xmlid='mail.mail_notification_light',
                subtype_id=subtype_id,
            )

    def _check_move_lines_map_quant_package(self, package):
        return package._check_move_lines_map_quant(self.move_line_ids.filtered(lambda ml:
            ml.product_id.is_storable
            and (ml.package_id == package or ml.package_id in package.all_children_package_ids)))

    def _get_entire_pack_location_dest(self, move_line_ids):
        location_dest_ids = move_line_ids.mapped('location_dest_id')
        if len(location_dest_ids) > 1:
            return False
        return location_dest_ids.id

    def _is_single_transfer(self):
        # Overriden for batches.
        if self._is_batch_feature_enabled():
            return len(self) == 1 or len(self.batch_id) == 1
        return len(self) == 1

    def _check_entire_pack(self):
        """ This function check if entire packs are moved in the picking"""
        for package, package_move_lines in self.move_line_ids.grouped('package_id').items():
            if not package:
                continue
            pickings = package_move_lines.picking_id
            if pickings._is_single_transfer() and pickings._check_move_lines_map_quant_package(package):
                move_lines_to_pack = package_move_lines.filtered(lambda ml: not ml.result_package_id and ml.state not in ('done', 'cancel'))
                if package.package_type_id.package_use != 'reusable':
                    move_lines_to_pack.write({
                        'result_package_id': package.id,
                        'is_entire_pack': True,
                    })
        # If we move all packages within a package, we can consider that they keep their container as well
        self.move_line_ids.result_package_id._apply_package_dest_for_entire_packs()

    def _get_lot_move_lines_for_sanity_check(self, none_done_picking_ids, separate_pickings=True):
        """ Get all move_lines with tracked products that need to be checked over in the sanity check.
            :param none_done_picking_ids: Set of all pickings ids that have no quantity set on any move_line.
            :param separate_pickings: Indicates if pickings should be checked independently for lot/serial numbers or not.
        """
        def get_relevant_move_line_ids(none_done_picking_ids, picking):
            # Get all move_lines if picking has no quantity set, otherwise only get the move_lines with some quantity set.
            if picking.id in none_done_picking_ids:
                return picking.move_line_ids.filtered(lambda ml: ml.product_id and ml.product_id.tracking in ['lot', 'serial']).ids
            else:
                return get_line_with_done_qty_ids(picking.move_line_ids)

        def get_line_with_done_qty_ids(move_lines):
            # Get only move_lines that has some quantity set.
            return move_lines.filtered(lambda ml: ml.product_id.tracking in ['lot', 'serial'] and ml.picked and ml.uom_id.compare(ml.quantity, 0)).ids

        if separate_pickings:
            # If pickings are checked independently, get full/partial move_lines depending if each picking has no quantity set.
            lines_to_check_ids = [line_id for picking in self for line_id in get_relevant_move_line_ids(none_done_picking_ids, picking)]
        else:
            # If pickings are checked as one (like in a batch), then get only the move_lines with quantity across all pickings if there is at least one.
            if any(picking.id not in none_done_picking_ids for picking in self):
                lines_to_check_ids = get_line_with_done_qty_ids(self.move_line_ids)
            else:
                lines_to_check_ids = self.move_line_ids.filtered(lambda ml: ml.product_id and ml.product_id.tracking in ['lot', 'serial']).ids

        return self.env['stock.move.line'].browse(lines_to_check_ids)

    def _sanity_check(self, separate_pickings=True):
        """ Sanity check for `button_validate()`
            :param separate_pickings: Indicates if pickings should be checked independently for lot/serial numbers or not.
        """
        pickings_without_lots = self.browse()
        products_without_lots = self.env['product.product']
        pickings_without_moves = self.filtered(lambda p: not p.move_ids and not p.move_line_ids)
        precision_digits = self.env['decimal.precision'].precision_get('Product Unit')

        no_quantities_done_ids = set()
        pickings_without_quantities = self.env['stock.picking']
        for picking in self:
            has_pick = any(move.picked and move.state not in ('done', 'cancel') for move in picking.move_ids)
            if all(float_is_zero(move.quantity, precision_digits=precision_digits) for move in picking.move_ids.filtered(lambda m: m.state not in ('done', 'cancel') and (not has_pick or m.picked))):
                pickings_without_quantities |= picking

        pickings_using_lots = self.filtered(lambda p: p.picking_type_id.use_create_lots or p.picking_type_id.use_existing_lots)
        if pickings_using_lots:
            lines_to_check = pickings_using_lots._get_lot_move_lines_for_sanity_check(no_quantities_done_ids, separate_pickings)
            for line in lines_to_check:
                if not line.lot_name and not line.lot_id:
                    pickings_without_lots |= line.picking_id
                    products_without_lots |= line.product_id

        if not self._should_show_transfers():
            if pickings_without_moves:
                raise UserError(_("You can’t validate an empty transfer. Please add some products to move before proceeding."))
            if pickings_without_quantities:
                raise UserError(self._get_without_quantities_error_message())
            if pickings_without_lots:
                raise UserError(_('You need to supply a Lot/Serial number for products %s.', ', '.join(products_without_lots.mapped('display_name'))))
        else:
            message = ""
            if pickings_without_moves:
                message += _('Transfers %s: Please add some items to move.', ', '.join(pickings_without_moves.mapped('name')))
            if pickings_without_lots:
                message += _(
                    '\n\nTransfers %(transfer_list)s: You need to supply a Lot/Serial number for products %(product_list)s.',
                    transfer_list=pickings_without_lots.mapped('name'),
                    product_list=products_without_lots.mapped('display_name'),
                )
            if message:
                raise UserError(message.lstrip())

    def do_unreserve(self):
        self.move_ids._do_unreserve()

    def button_validate(self):
        self = self.filtered(lambda p: p.state != 'done')
        draft_picking = self.filtered(lambda p: p.state == 'draft')
        res = draft_picking.with_context(to_validate=True).action_confirm()
        if res is not True:
            return res
        for move in draft_picking.move_ids:
            if move.uom_id.is_zero(move.quantity) and not move.uom_id.is_zero(move.product_uom_qty):
                move.quantity = move.product_uom_qty

        # Sanity checks.
        if not self.env.context.get('skip_sanity_check', False):
            self._sanity_check()

        # Run the pre-validation wizards. Processing a pre-validation wizard should work on the
        # moves and/or the context and never call `_action_done`.
        if not self.env.context.get('button_validate_picking_ids'):
            self = self.with_context(button_validate_picking_ids=self.ids)
        res = self._pre_action_done_hook()
        if res is not True:
            return res

        # Call `_action_done`.
        pickings_not_to_backorder = self.filtered(lambda p: p.picking_type_id.create_backorder == 'never')
        if self.env.context.get('picking_ids_not_to_backorder'):
            pickings_not_to_backorder |= self.browse(self.env.context['picking_ids_not_to_backorder']).filtered(
                lambda p: p.picking_type_id.create_backorder != 'always'
            )
        pickings_to_backorder = self - pickings_not_to_backorder
        if pickings_not_to_backorder:
            pickings_not_to_backorder.with_context(cancel_backorder=True)._action_done()
        if pickings_to_backorder:
            pickings_to_backorder.with_context(cancel_backorder=False)._action_done()

        # Remove done pickings from their batch.
        if any(picking.state == 'done' for picking in self):
            to_assign_ids = set()
            if self and self.env.context.get('pickings_to_detach'):
                pickings_to_detach = self.env['stock.picking'].browse(self.env.context['pickings_to_detach'])
                pickings_to_detach.batch_id = False
                pickings_to_detach.move_ids.filtered(lambda m: not m.quantity).picked = False
                to_assign_ids.update(self.env.context['pickings_to_detach'])

            for picking in self:
                if picking.state != 'done':
                    continue
                # Avoid inconsistencies in states of the same batch when validating a single picking in a batch.
                if picking.batch_id and any(p.state != 'done' for p in picking.batch_id.picking_ids):
                    picking.batch_id = None
                # If backorder were made and auto-batch is enabled, seek a batch for each of them with the selected criterias.
                to_assign_ids.update(picking.backorder_ids.ids)

            # If batch setting is enabled, auto-batch done pickings' backorders.
            if self._is_batch_feature_enabled():
                # To avoid inconsistencies, all incorrect pickings must be removed before assigning backorder pickings
                assignable_pickings = self.env['stock.picking'].browse(to_assign_ids)
                for picking in assignable_pickings:
                    picking._find_auto_batch()
                assignable_pickings.move_line_ids.with_context(skip_auto_waveable=True)._auto_wave()

        report_actions = self._get_autoprint_report_actions()
        if report_actions:
            return {
                'type': 'ir.actions.client',
                'tag': 'do_multi_print',
                'params': {
                    'reports': report_actions,
                }
            }
        return True

    def action_split_transfer(self):
        if self.state == 'done':
            return
        if all(m.uom_id.is_zero(m.quantity) for m in self.move_ids):
            raise UserError(_("%s: Nothing to split. Fill the quantities you want in a new transfer in the done quantities", self.display_name))
        if all(m.uom_id.compare(m.quantity, m.product_uom_qty) == 0 for m in self.move_ids):
            raise UserError(_("%s: Nothing to split, all demand is done. For split you need at least one line not fully fulfilled", self.display_name))
        if any(m.uom_id.compare(m.quantity, m.product_uom_qty) > 0 for m in self.move_ids):
            raise UserError(_("%s: Can't split: quantities done can't be above demand", self.display_name))

        moves = self.move_ids.filtered(lambda m: m.state not in ('done', 'cancel') and m.quantity != 0)
        backorder_moves = moves._create_backorder()
        backorder_moves += self.move_ids.filtered(lambda m: m.quantity == 0)
        backorder = self._create_backorder(backorder_moves=backorder_moves, from_manual_backorder=True)
        backorder.message_post(
            body=self.env._('Split from %(original_picking_link)s.', original_picking_link=self._get_html_link())
        )
        return {
            'name': self.env._('Split Backorder'),
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'form',
            'res_id': backorder.id,
        }

    def _pre_action_done_hook(self):
        for picking in self:
            has_quantity = False
            has_pick = False
            for move in picking.move_ids:
                if move.quantity:
                    has_quantity = True
                if move.location_dest_usage == 'inventory':
                    continue
                if move.picked:
                    has_pick = True
                if has_quantity and has_pick:
                    break
            if has_quantity and not has_pick:
                picking.move_ids.picked = True
        if not self.env.context.get('skip_backorder'):
            pickings_to_backorder = self._check_backorder()
            if pickings_to_backorder:
                return pickings_to_backorder._action_generate_backorder_wizard(show_transfers=self._should_show_transfers())
        return True

    def _action_generate_zero_demand_wizard(self):
        view = self.env.ref('stock.view_zero_demand_confirmation')
        return {
            'name': _('Zero Demand Warning'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'stock.zero.demand.confirmation',
            'views': [(view.id, 'form')],
            'view_id': view.id,
            'target': 'new',
            'context': dict(
                self.env.context,
                default_picking_ids=self.ids,
            ),
        }

    def _should_show_transfers(self):
        """Whether the different transfers should be displayed on the pre action done wizards."""
        if self.batch_id:
            picking_ids_to_detach = self.env.context.get('pickings_to_detach') or []
            batch_pickings_count = len(self.batch_id.picking_ids) - len(picking_ids_to_detach)
            if len(self.batch_id) == 1 and len(self) == batch_pickings_count:
                return False
        return len(self) > 1

    def _should_ignore_backorders(self):
        """ Checks if the `create_backorder` setting from the picking type should be ignored.
        """
        return bool(self.return_id)

    def _get_without_quantities_error_message(self):
        """ Returns the error message raised in validation if no quantities are reserved.
        The purpose of this method is to be overridden in case we want to adapt this message.

        :return: Translated error message
        :rtype: str
        """
        return _(
            "Transfer trouble alert! Validating a zero quantity transfer? You're not moving invisible goods around are you?\n"
            "Set some quantities and let's get moving!"
        )

    def _action_generate_backorder_wizard(self, show_transfers=False):
        view = self.env.ref('stock.view_backorder_confirmation')
        return {
            'name': _('Create Backorder?'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'stock.backorder.confirmation',
            'views': [(view.id, 'form')],
            'view_id': view.id,
            'target': 'new',
            'context': dict(self.env.context, default_show_transfers=show_transfers, default_pick_ids=[(4, p.id) for p in self]),
        }

    def action_toggle_is_locked(self):
        self.ensure_one()
        self.is_locked = not self.is_locked
        return True

    def _check_backorder(self):
        prec = self.env["decimal.precision"].precision_get("Product Unit")
        backorder_pickings = self.browse()
        for picking in self:
            if picking.picking_type_id.create_backorder != 'ask':
                continue
            if any(
                    (move.product_uom_qty and not move.picked) or
                    float_compare(move._get_picked_quantity(), move.product_uom_qty, precision_digits=prec) < 0
                    for move in picking.move_ids
                    if move.state != 'cancel'
            ):
                backorder_pickings |= picking
        return backorder_pickings

    def _autoconfirm_picking(self):
        """ Automatically run `action_confirm` on `self` if one of the
        picking's move was added after the initial
        call to `action_confirm`. Note that `action_confirm` will only work on draft moves.
        """
        for picking in self:
            if picking.state in ('done', 'cancel'):
                continue
            if not picking.move_ids:
                continue
            if any(move.additional for move in picking.move_ids):
                picking.with_context(skip_zero_demand_check=True).action_confirm()
        to_confirm = self.move_ids.filtered(lambda m: m.state == 'draft' and m.quantity)
        to_confirm._action_confirm()

    def _get_moves_to_backorder(self):
        self.ensure_one()
        return self.move_ids.filtered(lambda x: x.state not in ('done', 'cancel'))

    def _get_open_backorders(self):
        # Explicit order without scheduled_date: ordering on it would flush its recompute
        # while the moves are still being moved to the backorder, storing a wrong date.
        return self.env['stock.picking'].search([('state', 'not in', ('done', 'cancel')), ('backorder_id', 'in', self.ids)], order="priority desc, id desc")

    def _create_backorder_picking(self):
        self.ensure_one()
        return self.copy({
            'name': '/',
            'move_ids': [],
            'move_line_ids': [],
            'backorder_id': self.id,
            'return_id': self.return_id.id,
        })

    def _create_backorder(self, backorder_moves=None, from_manual_backorder=False):
        """ This method is called when the user chose to create a backorder. It will create a new
        picking, the backorder, and move the stock.moves that are not `done` or `cancel` into it.
        """
        backorders = self.env['stock.picking']
        bo_to_assign = self.env['stock.picking']
        pickings_to_detach = self.env['stock.picking'].browse(self.env.context.get('pickings_to_detach'))
        existing_backorders = self._get_open_backorders().grouped('backorder_id')
        for picking in self:
            # Avoid inconsistencies in states of the same batch when validating a single picking in a batch.
            if picking.batch_id and picking.state != 'done' and any(p not in self for p in picking.batch_id.picking_ids - pickings_to_detach):
                picking.batch_id = None
            if backorder_moves:
                moves_to_backorder = backorder_moves.filtered(lambda m: m.picking_id == picking)
            else:
                moves_to_backorder = picking._get_moves_to_backorder()
            moves_to_backorder._recompute_state()
            if moves_to_backorder:
                backorder_picking = existing_backorders.get(picking)
                if not backorder_picking:
                    backorder_picking = picking._create_backorder_picking()
                    backorder_picking.user_id = False
                    picking.message_post(
                        body=self.env._('The backorder %(backorder_picking_link)s has been created.',
                        backorder_picking_link=backorder_picking._get_html_link()),
                        subtype_xmlid='stock.mt_picking_state',
                    )
                moves_to_backorder.write({'picking_id': backorder_picking.id, 'picked': False})
                moves_to_backorder.mapped('move_line_ids').write({'picking_id': backorder_picking.id})
                backorders |= backorder_picking
                if backorder_picking.picking_type_id.reservation_method == 'at_confirm':
                    bo_to_assign |= backorder_picking
                elif from_manual_backorder:
                    # For 'manual' reservation method: we always need to unreserve the picking.
                    # For the 'by_date' reservation method: unreserve the picking only if none of
                    # it's moves need to be reserved for today or earlier.
                    if not any(move._should_assign_at_confirm() for move in picking.move_ids):
                        picking.do_unreserve()
        if bo_to_assign:
            bo_to_assign.action_assign()
        return backorders

    def _get_aggregated_backorder_lines(self):
        self.ensure_one()
        if self.picking_type_code != 'outgoing':
            return []
        move_ids = self.move_ids._rollup_move_origs()
        all_moves = self.env['stock.move'].browse(move_ids)
        pickings = self | all_moves.picking_id
        all_backorders = pickings.backorder_ids | pickings.backorder_id
        pending_backorders = all_backorders.filtered(lambda p: p.state not in ('done', 'cancel'))
        aggregated_backorders = {}
        for move in pending_backorders.move_ids.filtered('product_uom_qty'):
            description = move._get_report_description_picking()
            key = (move.product_id, description, move.uom_id)
            if key not in aggregated_backorders:
                aggregated_backorders[key] = {
                    'product_id': move.product_id,
                    'description': description,
                    'qty_ordered': move.product_uom_qty,
                    'uom_id': move.uom_id,
                }
            else:
                aggregated_backorders[key]['qty_ordered'] += move.product_uom_qty
        return list(aggregated_backorders.values())

    def _log_activity_get_documents(self, orig_obj_changes, stream_field, stream, groupby_method=False):
        """ Generic method to log activity. To use with
        _log_activity method. It either log on uppermost
        ongoing documents or following documents. This method
        find all the documents and responsible for which a note
        has to be log. It also generate a rendering_context in
        order to render a specific note by documents containing
        only the information relative to the document it. For example
        we don't want to notify a picking on move that it doesn't
        contain.

        :param dict orig_obj_changes: contain a record as key and the
            change on this record as value.
            eg: {'move_id': (new product_uom_qty, old product_uom_qty)}
        :param str stream_field: It has to be a field of the
            records that are register in the key of 'orig_obj_changes'
            eg: 'move_dest_ids' if we use move as record (previous example)
                - 'UP' if we want to log on the upper most ongoing
                documents.
                - 'DOWN' if we want to log on following documents.
        :param str stream: ``'UP'`` or ``'DOWN'``
        :param groupby_method: Only need when
            stream is 'DOWN', it should group by tuple(object on
            which the activity is log, the responsible for this object)
        """
        if self.env.context.get('skip_activity'):
            return {}
        move_to_orig_object_rel = {co: ooc for ooc in orig_obj_changes for co in ooc[stream_field]}
        origin_objects = self.env[next(iter(orig_obj_changes.keys()))._name].concat(orig_obj_changes.keys())
        # The purpose here is to group each destination object by
        # (document to log, responsible) no matter the stream direction.
        # example:
        # {'(delivery_picking_1, admin)': stock.move(1, 2)
        #  '(delivery_picking_2, admin)': stock.move(3)}
        visited_documents = {}
        if stream == 'DOWN':
            if groupby_method:
                grouped_moves = groupby(origin_objects.mapped(stream_field), key=groupby_method)
            else:
                raise AssertionError('You have to define a groupby method and pass them as arguments.')
        elif stream == 'UP':
            # When using upstream document it is required to define
            # _get_upstream_documents_and_responsibles on
            # destination objects in order to ascend documents.
            grouped_moves = {}
            for visited_move in origin_objects.mapped(stream_field):
                for document, responsible, visited in visited_move._get_upstream_documents_and_responsibles(self.env[visited_move._name]):
                    if grouped_moves.get((document, responsible)):
                        grouped_moves[(document, responsible)] |= visited_move
                        visited_documents[(document, responsible)] |= visited
                    else:
                        grouped_moves[(document, responsible)] = visited_move
                        visited_documents[(document, responsible)] = visited
            grouped_moves = grouped_moves.items()
        else:
            raise AssertionError('Unknown stream.')

        documents = {}
        for (parent, responsible), moves in grouped_moves:
            if not parent:
                continue
            moves = self.env[moves[0]._name].concat(moves)
            # Get the note
            rendering_context = {move: (orig_object, orig_obj_changes[orig_object]) for move in moves for orig_object in move_to_orig_object_rel[move]}
            if visited_documents:
                documents[(parent, responsible)] = rendering_context, visited_documents.values()
            else:
                documents[(parent, responsible)] = rendering_context
        return documents

    def _log_activity(self, render_method, documents):
        """ Log a note for each documents, responsible pair in
        documents passed as argument. The render_method is then
        call in order to use a template and render it with a
        rendering_context.

        :param dict documents: A tuple (document, responsible) as key.
            An activity will be log by key. A rendering_context as value.
            If used with _log_activity_get_documents. In 'DOWN' stream
            cases the rendering_context will be a dict with format:
            {'stream_object': ('orig_object', new_qty, old_qty)}
            'UP' stream will add all the documents browsed in order to
            get the final/upstream document present in the key.
        :param callable render_method: a static function that will generate
            the html note to log on the activity. The render_method should
            use the args:
                - rendering_context dict: value of the documents argument
            the render_method should return a string with an html format
        """
        for (parent, responsible), rendering_context in documents.items():
            note = render_method(rendering_context)
            parent.sudo().activity_schedule(
                'mail.mail_activity_data_warning',
                date.today(),
                note=note,
                user_id=responsible.id,
            )

    def _log_less_quantities_than_expected(self, moves):
        """ Log an activity on picking that follow moves. The note
        contains the moves changes and all the impacted picking.

        :param dict moves: a dict with a move as key and tuple with
        new and old quantity as value. eg: {move_1 : (4, 5)}
        """
        def _keys_in_groupby(move):
            """ group by picking and the responsible for the product the
            move.
            """
            return (move.picking_id, move.product_id.responsible_id)

        def _render_note_exception_quantity(rendering_context):
            """ :param rendering_context:
            {'move_dest': (move_orig, (new_qty, old_qty))}
            """
            origin_moves = self.env['stock.move'].browse([move.id for move_orig in rendering_context.values() for move in move_orig[0]])
            origin_picking = origin_moves.mapped('picking_id')
            move_dest_ids = self.env['stock.move'].concat(rendering_context.keys())
            impacted_pickings = origin_picking._get_impacted_pickings(move_dest_ids) - move_dest_ids.mapped('picking_id')
            values = {
                'origin_picking': origin_picking,
                'moves_information': rendering_context.values(),
                'impacted_pickings': impacted_pickings,
            }
            return self.env['ir.qweb']._render('stock.exception_on_picking', values)

        documents = self._log_activity_get_documents(moves, 'move_dest_ids', 'DOWN', _keys_in_groupby)
        documents = self._less_quantities_than_expected_add_documents(moves, documents)
        self._log_activity(_render_note_exception_quantity, documents)

    def _less_quantities_than_expected_add_documents(self, moves, documents):
        return documents

    def _get_impacted_pickings(self, moves):
        """ This function is used in _log_less_quantities_than_expected
        the purpose is to notify a user with all the pickings that are
        impacted by an action on a chained move.
        param: 'moves' contain moves that belong to a common picking.
        return: all the pickings that contain a destination moves
        (direct and indirect) from the moves given as arguments.
        """

        def _explore(impacted_pickings, explored_moves, moves_to_explore):
            for move in moves_to_explore:
                if move not in explored_moves:
                    impacted_pickings |= move.picking_id
                    explored_moves |= move
                    moves_to_explore |= move.move_dest_ids
            moves_to_explore = moves_to_explore - explored_moves
            if moves_to_explore:
                return _explore(impacted_pickings, explored_moves, moves_to_explore)
            else:
                return impacted_pickings

        return _explore(self.env['stock.picking'], self.env['stock.move'], moves)

    def action_put_in_pack(self, *, package_id=False, package_type_id=False, package_name=False):
        self.ensure_one()
        if self.state not in ('done', 'cancel'):
            return self.move_line_ids.action_put_in_pack(package_id=package_id, package_type_id=package_type_id, package_name=package_name)

    @api.model
    def get_action_click_graph(self):
        return self._get_action("stock.action_picking_tree_graph")

    def _get_action(self, action_xmlid):
        action = self.env["ir.actions.actions"]._for_xml_id(action_xmlid)
        context = dict(self.env.context)
        context.update(literal_eval(action['context']))
        action['context'] = context
        return action

    @api.model
    def get_action_picking_tree_incoming(self):
        return self._get_action('stock.action_picking_tree_incoming')

    @api.model
    def get_action_picking_tree_outgoing(self):
        return self._get_action('stock.action_picking_tree_outgoing')

    @api.model
    def get_action_picking_tree_internal(self):
        return self._get_action('stock.action_picking_tree_internal')

    @api.model
    def calculate_date_category(self, datetime):
        """
        Assigns given datetime to one of the following categories:
        - "before"
        - "yesterday"
        - "today"
        - "day_1" (tomorrow)
        - "day_2" (the day after tomorrow)
        - "after"

        The categories are based on current user's timezone (e.g. "today" will last
        between 00:00 and 23:59 local time). The datetime itself is assumed to be
        in UTC. If the datetime is falsy, this function returns "".
        """
        start_today = fields.Datetime.context_timestamp(
            self.env.user, fields.Datetime.now()
        ).replace(hour=0, minute=0, second=0, microsecond=0)

        start_yesterday = start_today + timedelta(days=-1)
        start_day_1 = start_today + timedelta(days=1)
        start_day_2 = start_today + timedelta(days=2)
        start_day_3 = start_today + timedelta(days=3)

        date_category = ""

        if datetime:
            datetime = datetime.astimezone(UTC)
            if datetime < start_yesterday:
                date_category = "before"
            elif start_yesterday <= datetime < start_today:
                date_category = "yesterday"
            elif start_today <= datetime < start_day_1:
                date_category = "today"
            elif start_day_1 <= datetime < start_day_2:
                date_category = "day_1"
            elif start_day_2 <= datetime < start_day_3:
                date_category = "day_2"
            else:
                date_category = "after"

        return date_category

    @api.model
    def date_category_to_domain(self, field_name, date_category):
        """
        Given a date category, returns a list of tuples of operator and value
        that can be used in a domain to filter records based on their scheduled date.

        Args:
            date_category (str): The date category to use for the computation.
                Allowed values are:
                * "before"
                * "yesterday"
                * "today"
                * "day_1"
                * "day_2"
                * "after"

        Returns:
            a list of tuples:
                each tuple consists of an operator and a value that can be used in
                a domain to filter records based on their scheduled date.
                The operator can be "<" or ">=". The value is a datetime object.
                If an incorrect date category is passed, this method returns None.
        """
        start_today = fields.Datetime.context_timestamp(
            self.env.user, fields.Datetime.now()
        ).replace(hour=0, minute=0, second=0, microsecond=0)

        start_today = start_today.astimezone(UTC).replace(tzinfo=None)

        start_yesterday = start_today + timedelta(days=-1)
        start_day_1 = start_today + timedelta(days=1)
        start_day_2 = start_today + timedelta(days=2)
        start_day_3 = start_today + timedelta(days=3)

        date_category_to_search_domain = {
            "before": [(field_name, "<", start_yesterday)],
            "yesterday": [(field_name, ">=", start_yesterday), (field_name, "<", start_today)],
            "today": [(field_name, ">=", start_today), (field_name, "<", start_day_1)],
            "day_1": [(field_name, ">=", start_day_1), (field_name, "<", start_day_2)],
            "day_2": [(field_name, ">=", start_day_2), (field_name, "<", start_day_3)],
            "after": [(field_name, ">=", start_day_3)],
        }

        return date_category_to_search_domain.get(date_category)

    def action_scrap(self):
        self.ensure_one()
        view = self.env.ref('stock.view_scrap_move_form')
        products = self.env['product.product']
        for move in self.move_ids:
            if move.state not in ('draft', 'cancel') and move.product_id.type == 'consu':
                products |= move.product_id
        default_scrap_location = self.env.company.scrap_location_id
        return {
            'name': _('Scrap Products'),
            'view_mode': 'form',
            'res_model': 'stock.move',
            'view_id': view.id,
            'views': [(view.id, 'form')],
            'type': 'ir.actions.act_window',
            'context': {
                'from_order': True,
                'product_ids': products.ids,
                'lot_ids': self.move_line_ids.lot_id.ids,
                'default_is_scrap': True,
                'default_picking_id': self.id,
                'default_company_id': self.company_id.id,
                'default_location_id': self.location_dest_id.id if self.state == 'done' else self.location_id.id,
                'default_location_dest_id': default_scrap_location.id,
                'default_origin': self.name,
                'default_state': 'draft',
            },
            'target': 'new',
        }

    def action_add_entire_packs(self, package_ids):
        self.ensure_one()
        if self.state not in ('done', 'cancel'):
            all_packages = self.env['stock.package'].search([('id', 'child_of', package_ids)])
            all_package_ids = set(all_packages.ids)
            # Remove existing move lines that already pulled from these packages, as using them fully now.
            self.move_line_ids.filtered(lambda ml: ml.package_id.id in all_package_ids).unlink()
            move_line_vals = self._prepare_entire_pack_move_line_vals(all_packages)
            pack_move_lines = self.env['stock.move.line'].create(move_line_vals)
            pack_move_lines._apply_putaway_strategy()
            # Need to set the right package dest for now fully contained packages
            self.move_line_ids.result_package_id._apply_package_dest_for_entire_packs(allowed_package_ids=all_package_ids)
            return True
        return False

    def action_see_move_scrap(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': 'Scraps',
            'res_model': 'stock.move',
            'views': [(self.env.ref('stock.view_scrap_move_list').id, 'list'), (self.env.ref('stock.view_scrap_move_form').id, 'form')],
            'domain': [('picking_id', '=', self.id), ('is_scrap', '=', True)],
            'context': dict(self.env.context, create=False),
        }
        return action

    def action_see_packages(self):
        self.ensure_one()
        return {
            'name': self.env._("Packages"),
            'res_model': 'stock.package',
            'view_mode': 'list,kanban,form',
            'views': [(self.env.ref('stock.stock_package_view_list_editable').id, 'list'), (False, 'kanban'), (False, 'form')],
            'type': 'ir.actions.act_window',
            'domain': [('picking_ids', 'in', self.ids)],
            'context': {
                'picking_ids': self.ids,
                'location_id': self.location_id.id,
                'can_add_entire_packs': self.picking_type_code != 'incoming',
                'search_default_main_packages': True,
            },
        }

    def action_see_package_histories(self):
        self.ensure_one()
        return {
            'name': self.env._("Packages"),
            'res_model': 'stock.package.history',
            'view_mode': 'list',
            'views': [(False, 'list')],
            'type': 'ir.actions.act_window',
            'domain': [('picking_ids', '=', self.id)],
            'context': {
                'search_default_main_packages': 1,
            },
        }

    def action_picking_move_tree(self):
        action = self.env["ir.actions.actions"]._for_xml_id("stock.stock_move_action")
        action['views'] = [
            (self.env.ref('stock.view_picking_move_tree').id, 'list'),
        ]
        action['context'] = self.env.context
        action['domain'] = [('picking_id', 'in', self.ids)]
        return action

    def action_view_allocation_report(self):
        return self.env["ir.actions.actions"]._for_xml_id("stock.allocation_report_action")

    def action_open_label_layout(self):
        return self.move_ids.action_open_label_layout()

    def action_open_label_type(self):
        if self.env.user.has_group('stock.group_production_lot') and self.move_line_ids.lot_id:
            view = self.env.ref('stock.picking_label_type_form')
            return {
                'name': _('Choose Type of Labels To Print'),
                'type': 'ir.actions.act_window',
                'res_model': 'picking.label.type',
                'views': [(view.id, 'form')],
                'target': 'new',
                'context': {'default_picking_ids': self.ids},
            }
        return self.action_open_label_layout()

    def _attach_sign(self):
        """ Render the delivery report in pdf and attach it to the picking in `self`. """
        self.ensure_one()
        report = self.env['ir.actions.report']._render_qweb_pdf("stock.action_report_delivery", self.id)
        filename = "%s_signed_delivery_slip" % self.name
        if self.partner_id:
            message = _('Order signed by %s', self.partner_id.name)
        else:
            message = _('Order signed')
        self.message_post(
            attachments=[('%s.pdf' % filename, report[0])],
            body=message,
        )
        return True

    def action_see_returns(self):
        self.ensure_one()
        if len(self.return_ids) == 1:
            return {
                "type": "ir.actions.act_window",
                "res_model": "stock.picking",
                "views": [[False, "form"]],
                "res_id": self.return_ids.id
            }
        return {
            'name': _('Returns'),
            "type": "ir.actions.act_window",
            "res_model": "stock.picking",
            "views": [[False, "list"], [False, "form"]],
            "domain": [('id', 'in', self.return_ids.ids)],
        }

    def _get_report_lang(self):
        return self.move_ids and self.move_ids[0].partner_id.lang or self.partner_id.lang or self.env.lang

    def _get_deliveryslip_report_title(self):
        self.ensure_one()
        return self.picking_type_id._get_code_report_name()

    def _get_autoprint_report_actions(self):
        report_actions = []
        pickings_to_print = self.filtered(lambda p: p.picking_type_id.auto_print_delivery_slip)
        if pickings_to_print:
            action = self.env.ref("stock.action_report_delivery").report_action(pickings_to_print.ids, config=False)
            clean_action(action, self.env)
            report_actions.append(action)
        pickings_print_return_slip = self.filtered(lambda p: p.picking_type_id.auto_print_return_slip)
        if pickings_print_return_slip:
            action = self.env.ref("stock.return_label_report").report_action(pickings_print_return_slip.ids, config=False)
            clean_action(action, self.env)
            report_actions.append(action)

        # Filters pickings and their dest. moves to print reception report and labels.
        pickings_to_print_reception_report = self.env['stock.picking']
        moves_to_print_label = self.env['stock.move']
        for picking in self:
            if not picking.picking_type_id.auto_show_allocation_report or not picking.move_ids.move_dest_ids:
                continue
            if picking.picking_type_id.auto_print_reception_report:
                pickings_to_print_reception_report |= picking
            if picking.picking_type_id.auto_print_reception_report_labels:
                moves_to_print_label |= picking.move_ids.move_dest_ids
        if pickings_to_print_reception_report:
            action = self.env.ref('stock.action_report_picking').report_action(pickings_to_print_reception_report, config=False)
            clean_action(action, self.env)
            report_actions.append(action)
        if moves_to_print_label:
            action = moves_to_print_label.action_print_reception_report()
            clean_action(action, self.env)
            report_actions.append(action)

        pickings_print_product_label = self.filtered(lambda p: p.picking_type_id.auto_print_product_labels)
        pickings_by_print_formats = pickings_print_product_label.grouped(lambda p: p.picking_type_id.product_label_format)
        for product_label_format in pickings_print_product_label.picking_type_id.mapped("product_label_format"):
            pickings = pickings_by_print_formats.get(product_label_format)
            label_options = self.env['stock.picking.type']._get_product_label_format_options(product_label_format)
            wizard = self.env['product.label.layout'].create({
                'product_ids': pickings.move_ids.product_id.ids,
                'move_ids': pickings.move_ids.ids,
                'move_quantity': 'move',
                **label_options,
            })
            action = wizard.process()
            if action:
                report_actions.append(clean_action(action, self.env))
        if self.env.user.has_group('stock.group_production_lot'):
            pickings_print_lot_label = self.filtered(lambda p: p.picking_type_id.auto_print_lot_labels and p.move_line_ids.lot_id)
            pickings_by_print_formats = pickings_print_lot_label.grouped(lambda p: p.picking_type_id.lot_label_format)
            for print_format in pickings_print_lot_label.picking_type_id.mapped("lot_label_format"):
                pickings = pickings_by_print_formats.get(print_format)
                wizard = self.env['lot.label.layout'].create({
                    'move_line_ids': pickings.move_line_ids.ids,
                    'label_quantity': 'lots' if '_lots' in print_format else 'units',
                    'print_format': '4x12' if '4x12' in print_format else 'zpl',
                })
                action = wizard.process()
                if action:
                    clean_action(action, self.env)
                    report_actions.append(action)
        if self.env.user.has_group('stock.group_tracking_lot'):
            pickings_print_packages = self.filtered(lambda p: p.picking_type_id.auto_print_packages and p.move_line_ids.result_package_id)
            if pickings_print_packages:
                action = self.env.ref("stock.action_report_picking_packages").report_action(pickings_print_packages.ids, config=False)
                clean_action(action, self.env)
                report_actions.append(action)
        return report_actions

    def _get_packages_for_print(self):
        package_ids = OrderedSet()
        for picking in self:
            if picking.state == 'done':
                package_ids.update(picking.package_history_ids.package_id.ids)
            else:
                package_ids.update(picking.move_line_ids.result_package_id._get_all_package_dest_ids())
        return self.env['stock.package'].browse(package_ids)

    def _add_reference(self, references):
        """ link the given references to the list of references. """
        self.ensure_one()
        self.move_ids.reference_ids = [Command.link(reference.id) for reference in references]

    def _remove_reference(self, references):
        """ remove the given references from the list of references. """
        self.ensure_one()
        self.move_ids.reference_ids = [Command.unlink(reference.id) for reference in references]

    def _prepare_entire_pack_move_line_vals(self, packages):
        """ Prepares the move line values for every packages within packages and their children that contain products.
        """
        self.ensure_one()
        move_line_vals = []
        for package_quant in packages.quant_ids:
            move_line_vals.append({
                'product_id': package_quant.product_id.id,
                'quantity': package_quant.quantity,
                'uom_id': package_quant.uom_id.id,
                'location_id': package_quant.location_id.id,
                'location_dest_id': self.location_dest_id.id,
                'picking_id': self.id,
                'company_id': self.id,
                'package_id': package_quant.package_id.id,
                'result_package_id': package_quant.package_id.id,
                'lot_id': package_quant.lot_id.id,
                'owner_id': package_quant.owner_id.id,
                'is_entire_pack': True,
            })
        return move_line_vals

    # ===== Batch business methods =====

    def _add_to_wave_post_picking_split_hook(self):
        # Hook meant to be overriden
        pass

    def assign_batch_user(self, user_id):
        pickings = self.filtered(lambda p: p.user_id.id != user_id)
        pickings.write({'user_id': user_id})
        for pick in pickings:
            if user_id:
                log_message = _('Assigned to %s Responsible', pick.batch_id._get_html_link())
            else:
                log_message = _('Unassigned responsible from %s', pick.batch_id._get_html_link())
            pick.message_post(body=log_message)

    def _get_possible_pickings_domain(self):
        self.ensure_one()
        domain = [
            ('id', '!=', self.id),
            ('company_id', '=', self.company_id.id if self.company_id else False),
            ('state', '=', 'assigned'),
            ('picking_type_id', '=', self.picking_type_id.id),
            ('batch_id', '=', False),
        ]
        if self.picking_type_id.batch_group_by_partner:
            domain.append(('partner_id', '=', self.partner_id.id))
        if self.picking_type_id.batch_group_by_destination:
            domain.append(('partner_id.country_id', '=', self.partner_id.country_id.id))
        if self.picking_type_id.batch_group_by_src_loc:
            domain.append(('location_id', '=', self.location_id.id))
        if self.picking_type_id.batch_group_by_dest_loc:
            domain.append(('location_dest_id', '=', self.location_dest_id.id))

        return Domain(domain)

    def _get_possible_batches_domain(self):
        self.ensure_one()
        domain = [
            ('state', 'in', ('draft', 'in_progress') if self.picking_type_id.batch_auto_confirm else ('draft',)),
            ('picking_type_id', '=', self.picking_type_id.id),
            ('company_id', '=', self.company_id.id if self.company_id else False),
            ('is_wave', '=', False)
        ]
        if self.picking_type_id.batch_group_by_partner:
            domain.append(('picking_ids.partner_id', '=', self.partner_id.id))
        if self.picking_type_id.batch_group_by_destination:
            domain.append(('picking_ids.partner_id.country_id', '=', self.partner_id.country_id.id))
        if self.picking_type_id.batch_group_by_src_loc:
            domain.append(('picking_ids.location_id', '=', self.location_id.id))
        if self.picking_type_id.batch_group_by_dest_loc:
            domain.append(('picking_ids.location_dest_id', '=', self.location_dest_id.id))
        if self.env.context.get('batches_to_validate'):
            domain.append(('id', 'not in', self.env.context.get('batches_to_validate')))

        return Domain(domain)

    def _get_auto_batch_description(self):
        """ Get the description of the automatically created batch based on the grouped pickings and grouping criteria """
        self.ensure_one()
        description_items = []
        if self.picking_type_id.batch_group_by_partner and self.partner_id:
            description_items.append(self.partner_id.name or '')
        if self.picking_type_id.batch_group_by_destination and self.partner_id.country_id:
            description_items.append(self.partner_id.country_id.name)
        if self.picking_type_id.batch_group_by_src_loc and self.location_id:
            description_items.append(self.location_id.display_name)
        if self.picking_type_id.batch_group_by_dest_loc and self.location_dest_id:
            description_items.append(self.location_dest_id.display_name)
        return ', '.join(description_items)

    @api.model
    def _is_batch_feature_enabled(self):
        """ Whether the batch/wave feature is enabled. Transfers can be created
        or reserved on behalf of users who never get the setting's group (e.g.
        portal or public users confirming an order), so don't only rely on the
        current user. """
        return self.env.user.has_group('stock.group_stock_picking_batch') or\
            self.env['res.groups']._is_feature_enabled('stock.group_stock_picking_batch')

    def _find_auto_batch(self):
        self.ensure_one()
        # Check if batch creation is manual for this picking.
        if self.picking_type_id.batch_creation_type == 'manual' or\
           not self.picking_type_id._is_auto_batch_grouped() or self.picking_type_id._is_auto_wave_grouped() or\
           self.batch_id or not self.move_ids or\
           not self._is_auto_batchable():
            return False

        # Try to find a compatible batch to insert the picking
        possible_batches = self.env['stock.picking.batch'].sudo().search(self._get_possible_batches_domain())
        for batch in possible_batches:
            if batch._is_picking_auto_mergeable(self):
                batch.picking_ids |= self
                return batch

        # Create a batch with the current picking and the compatible ones if any
        new_batch_data = {
            'picking_ids': [Command.link(self.id)],
            'company_id': self.company_id.id if self.company_id else False,
            'picking_type_id': self.picking_type_id.id,
            'description': self._get_auto_batch_description(),
            'user_id': self.user_id.id,
        }
        new_batch = self.env['stock.picking.batch'].sudo().create(new_batch_data)
        possible_pickings = self.env['stock.picking'].search(self._get_possible_pickings_domain())
        for picking in possible_pickings:
            # Add the compatible pickings to the new batch as long as it respects the batch limits
            if self._is_auto_batchable(picking) and new_batch._is_picking_auto_mergeable(picking):
                new_batch.picking_ids |= picking
        if self.picking_type_id.batch_auto_confirm:
            new_batch.action_confirm()
        return new_batch

    def _is_auto_batchable(self, picking=None):
        """ Verifies if a picking can be put in a batch with another picking without violating automatic batch constrains.
        """
        if self.state != 'assigned':
            return False
        if self.picking_type_id.batch_max_lines:
            picking = picking or self.env['stock.picking']
            moves_count = len(set(self.move_ids.ids + picking.move_ids.ids))
            if moves_count > self.picking_type_id.batch_max_lines:
                return False
        return True

    # === Catalog === #

    def _show_prices(self) -> bool:
        return False

    def _is_readonly(self) -> bool:
        self.ensure_one()
        return self.state == 'done'

    def _get_product_catalog_domain(self) -> Domain:
        return super()._get_product_catalog_domain() & Domain('type', '=', 'consu')

    def _get_action_add_from_catalog_extra_context(self) -> dict:
        return {
            **super()._get_action_add_from_catalog_extra_context(),
            'display_stock': True,
            'hide_product_type_filters': True,
        }

    def _catalog_create_new_line(self, child_field, product, quantity, uom, **kwargs):
        existing_moves = self.move_ids
        self.with_context(default_picking_id=self.id).write({
            'move_ids': [
                Command.create(self._catalog_prepare_new_line_vals(child_field, product, quantity, uom, **kwargs)),
            ],
        })
        return self.move_ids - existing_moves
