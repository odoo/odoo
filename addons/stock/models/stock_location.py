# Part of Odoo. See LICENSE file for full copyright and licensing details.

import calendar
import re

from collections import defaultdict, OrderedDict
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain


class StockLocation(models.Model):
    _name = 'stock.location'
    _description = "Inventory Location"
    _parent_name = "location_id"
    _parent_store = True
    _order = 'complete_name, id'
    _rec_names_search = ('complete_name', 'barcode')
    _check_company_auto = True
    _check_company_domain = models.check_company_domain_parent_of

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if 'barcode' in fields and 'barcode' not in res and res.get('complete_name'):
            res['barcode'] = res['complete_name']
        return res

    name = fields.Char('Location Name', required=True)
    complete_name = fields.Char("Full Location Name", compute='_compute_complete_name', recursive=True, store=True)
    active = fields.Boolean('Active', default=True, help="By unchecking the active field, you may hide a location without deleting it.")
    usage = fields.Selection([
        ('supplier', 'Vendor'),
        ('view', 'Virtual'),
        ('internal', 'Internal'),
        ('customer', 'Customer'),
        ('inventory', 'Inventory Loss'),
        ('production', 'Production'),
        ('transit', 'Transit')], string='Location Type',
        default='internal', index=True, required=True,
        help="* Vendor: Virtual location representing the source location for products coming from your vendors"
             "\n* Virtual: Virtual location used to create a hierarchical structure for your warehouse by aggregating its child locations. Can't directly contain products"
             "\n* Internal: Physical locations inside your warehouses,"
             "\n* Customer: Virtual location representing the destination location for products sent to your customers"
             "\n* Inventory Loss: Virtual location serving as the counterpart for inventory operations done to correct stock levels (Physical inventories)"
             "\n* Production: Virtual counterpart location for production operations. I.e. This location consumes components and produces finished products"
             "\n* Transit: Counterpart location that should be used for inter-company or inter-warehouses operations")
    location_id = fields.Many2one(
        'stock.location', 'Parent Location', index=True, check_company=True,
        help="The parent location that includes this location. Example : The 'Dispatch Zone' is the 'Gate 1' parent location.")
    child_ids = fields.One2many('stock.location', 'location_id', 'Contains')
    child_internal_location_ids = fields.Many2many(
        'stock.location',
        string='Internal locations among descendants',
        compute='_compute_child_internal_location_ids',
        recursive=True,
        help='This location (if it\'s internal) and all its descendants filtered by type=Internal.'
    )
    parent_path = fields.Char(index=True)
    company_id = fields.Many2one(
        'res.company', 'Company',
        default=lambda self: self.env.company, index=True,
        help='Let this field empty if this location is shared between companies')
    replenish_location = fields.Boolean('Replenishments', copy=False, compute="_compute_replenish_location", readonly=False, store=True,
                                        help='Trigger replenishment suggestions for this location when required')
    removal_strategy_id = fields.Many2one(
        'product.removal', 'Removal Strategy',
        help="Defines the default method used for suggesting the exact location (shelf) "
             "where to take the products from, which lot etc. for this location. "
             "This method can be enforced at the product category level, "
             "and a fallback is made on the parent locations if none is set here.\n\n"
             "FIFO: products/lots that were stocked first will be moved out first.\n"
             "LIFO: products/lots that were stocked last will be moved out first.\n"
             "Closest Location: products/lots closest to the target location will be moved out first.\n"
             "Least Packages: products/lots that were stocked in package with least amount of qty will be moved out first.\n"
             "FEFO: products/lots with the closest removal date will be moved out first "
             "(the availability of this method depends on the \"Expiration Dates\" setting).")
    putaway_rule_ids = fields.One2many('stock.putaway.rule', 'location_in_id', 'Putaway Rules')
    barcode = fields.Char('Barcode', copy=False)
    quant_ids = fields.One2many('stock.quant', 'location_id')
    cyclic_inventory_frequency = fields.Integer("Inventory Frequency", default=0, help=" When different than 0, inventory count date for products stored at this location will be automatically set at the defined frequency.")
    last_inventory_date = fields.Date("Last Inventory", readonly=True, help="Date of the last inventory at this location.")
    next_inventory_date = fields.Date("Next Expected", compute="_compute_next_inventory_date", store=True, help="Date for next planned inventory based on cyclic schedule.")
    warehouse_view_ids = fields.One2many('stock.warehouse', 'view_location_id', readonly=True)
    warehouse_id = fields.Many2one('stock.warehouse', compute='_compute_warehouse_id', store=True)
    storage_category_id = fields.Many2one('stock.storage.category', string='Storage Category', check_company=True, index='btree_not_null')
    outgoing_move_line_ids = fields.One2many('stock.move.line', 'location_id') # used to compute weight
    incoming_move_line_ids = fields.One2many('stock.move.line', 'location_dest_id') # used to compute weight
    net_weight = fields.Float('Net Weight', compute="_compute_weight")
    forecast_weight = fields.Float('Forecasted Weight', compute="_compute_weight")
    is_empty = fields.Boolean('Is Empty', compute='_compute_is_empty', search='_search_is_empty')

    _barcode_company_uniq = models.Constraint(
        'unique (barcode,company_id)',
        'The barcode for a location must be unique per company!',
    )
    _inventory_freq_nonneg = models.Constraint(
        'check(cyclic_inventory_frequency >= 0)',
        'The inventory frequency (days) for a location must be non-negative',
    )
    _parent_path_id_idx = models.Index("(parent_path, id)")

    @api.depends('name', 'location_id.complete_name')
    @api.depends_context('formatted_display_name', 'show_empty', 'short_name')
    def _compute_display_name(self):
        super()._compute_display_name()
        formatted_display_name = self.env.context.get('formatted_display_name')
        short_name = self.env.context.get('short_name')
        if short_name and not formatted_display_name:
            return  # Locations' `display_name` doesn't need further computation.
        for location in self:
            has_parent = location.location_id
            if not short_name and has_parent:
                if formatted_display_name:
                    location.display_name = f"--{location.location_id.complete_name} / --{location.name}"
                else:
                    location.display_name = f"{location.location_id.complete_name} / {location.name}"
            if formatted_display_name and self.env.context.get('show_empty') and location.is_empty:
                location.display_name += self.env._("\t--Empty--")

    @api.depends('outgoing_move_line_ids.quantity_product_uom', 'incoming_move_line_ids.quantity_product_uom',
                 'outgoing_move_line_ids.state', 'incoming_move_line_ids.state',
                 'outgoing_move_line_ids.product_id.weight', 'outgoing_move_line_ids.product_id.weight',
                 'quant_ids.quantity', 'quant_ids.product_id.weight')
    def _compute_weight(self):
        weight_by_location = self._get_weight()
        for location in self:
            location.net_weight = weight_by_location[location]['net_weight']
            location.forecast_weight = weight_by_location[location]['forecast_weight']

    @api.depends('name', 'location_id.complete_name')
    def _compute_complete_name(self):
        for location in self:
            if location.location_id:
                location.complete_name = '%s / %s' % (location.location_id.complete_name, location.name)
            else:
                location.complete_name = location.name

    def _compute_is_empty(self):
        groups = self.env['stock.quant']._read_group(
            [('location_id.usage', 'in', ('internal', 'transit')),
             ('location_id', 'in', self.ids)],
            ['location_id'], ['quantity:sum'])
        groups = dict(groups)
        for location in self:
            location.is_empty = groups.get(location, 0) <= 0

    @api.depends('cyclic_inventory_frequency', 'last_inventory_date', 'usage', 'company_id')
    def _compute_next_inventory_date(self):
        today = fields.Date.context_today(self)
        for location in self:
            if location.company_id and location.usage in ['internal', 'transit'] and location.cyclic_inventory_frequency > 0:
                try:
                    if location.last_inventory_date:
                        days_until_next_inventory = location.cyclic_inventory_frequency - (today - location.last_inventory_date).days
                        if days_until_next_inventory <= 0:
                            location.next_inventory_date = today + timedelta(days=1)
                        else:
                            location.next_inventory_date = location.last_inventory_date + timedelta(days=location.cyclic_inventory_frequency)
                    else:
                        location.next_inventory_date = today + timedelta(days=location.cyclic_inventory_frequency)
                except OverflowError:
                    raise UserError(_("The selected Inventory Frequency (Days) creates a date too far into the future."))
            else:
                location.next_inventory_date = False

    @api.depends('warehouse_view_ids', 'location_id')
    def _compute_warehouse_id(self):
        warehouses = self.env['stock.warehouse'].search([('view_location_id', 'parent_of', self.ids)])
        warehouses = warehouses.sorted(lambda w: w.view_location_id.parent_path, reverse=True)
        view_by_wh = OrderedDict((wh.view_location_id.id, wh.id) for wh in warehouses)
        self.warehouse_id = False
        for loc in self:
            if not loc.parent_path:
                continue
            path = set(int(loc_id) for loc_id in loc.parent_path.split('/')[:-1])
            for view_location_id in view_by_wh:
                if view_location_id in path:
                    loc.warehouse_id = view_by_wh[view_location_id]
                    break

    @api.depends('child_ids.usage', 'child_ids.child_internal_location_ids')
    def _compute_child_internal_location_ids(self):
        # batch reading optimization is not possible because the field has recursive=True
        for loc in self:
            loc.child_internal_location_ids = self.search([('id', 'child_of', loc.id), ('usage', '=', 'internal')])

    @api.depends('usage')
    def _compute_replenish_location(self):
        for loc in self:
            if loc.usage != 'internal':
                loc.replenish_location = False

    @api.constrains('replenish_location', 'location_id', 'usage')
    def _check_replenish_location(self):
        for loc in self:
            if loc.replenish_location:
                # cannot have parent/child location set as replenish as well
                replenish_wh_location = self.search([('id', '!=', loc.id), ('replenish_location', '=', True), '|', ('location_id', 'child_of', loc.id), ('location_id', 'parent_of', loc.id)], limit=1)
                if replenish_wh_location:
                    raise ValidationError(_('Another parent/sub replenish location %s exists, if you wish to change it, uncheck it first', replenish_wh_location.name))

    @api.constrains('usage')
    def _check_scrap_location(self):
        for record in self:
            if record.usage == 'inventory' and self.env['stock.picking.type'].search_count([('code', '=', 'mrp_operation'), ('default_location_dest_id', '=', record.id)], limit=1):
                raise ValidationError(_("You cannot set a location as a scrap location when it is assigned as a destination location for a manufacturing type operation."))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_master_data(self):
        inter_company_location = self.env.ref('stock.stock_location_inter_company')
        if inter_company_location in self:
            raise ValidationError(_('The %s location is required by the Inventory app and cannot be deleted, but you can archive it.', inter_company_location.name))

    def _search_is_empty(self, operator, value):
        if operator != 'in':
            return NotImplemented
        location_ids = [
            location.id
            for location, in self.env['stock.quant']._read_group(
                [('location_id.usage', 'in', ['internal', 'transit'])],
                ['location_id'],
                having=[('quantity:sum', '>', 0)]
            )
        ]
        return [('id', 'not in', location_ids)]

    def write(self, vals):
        values = vals
        if 'company_id' in values:
            for location in self:
                if location.company_id.id != values['company_id']:
                    raise UserError(_("Changing the company of this record is forbidden at this point, you should rather archive it and create a new one."))
        if 'usage' in values and values['usage'] == 'view':
            for location in self.filtered('quant_ids'):
                raise UserError(self.env._(
                    "%(name)s still has stocks.\n"
                    "1. Empty/transfer the stock to its sublocations.\n"
                    "2. Set %(name)s as \"Virtual\".",
                    name=location.complete_name))
        if 'usage' in values:
            modified_locations = self.filtered(lambda l: l.usage != values['usage'])
            reserved_quantities = self.env['stock.quant'].search_count([
                ('location_id', 'in', modified_locations.ids),
                ('quantity', '>', 0),
                ],
                limit=1)
            if reserved_quantities:
                raise UserError(_(
                    "Internal locations having stock can't be converted"
                ))
        if 'active' in values:
            if not values['active']:
                for location in self:
                    warehouses = self.env['stock.warehouse'].search([('active', '=', True), '|', ('lot_stock_id', '=', location.id), ('view_location_id', '=', location.id)], limit=1)
                    if warehouses:
                        raise UserError(_(
                            "You cannot archive location %(location)s because it is used by warehouse %(warehouse)s",
                            location=location.display_name, warehouse=warehouses.display_name))

            children_location = self.env['stock.location'].with_context(active_test=False).search([('id', 'child_of', self.ids)])
            internal_children_locations = children_location.filtered(lambda l: l.usage == 'internal')
            children_quants = self.env['stock.quant'].search(['&', '|', ('quantity', '!=', 0), ('reserved_quantity', '!=', 0), ('location_id', 'in', internal_children_locations.ids)])
            if children_quants and not values['active']:
                raise UserError(_(
                    "You can't disable locations %s because they still contain products.",
                    ', '.join(children_quants.mapped('location_id.display_name'))))

            super(StockLocation, children_location - self).write({
                'active': values['active'],
            })

        res = super().write(values)
        self.invalidate_model(['warehouse_id'])
        return res

    def _delete_extra(self):
        yield from super()._delete_extra()
        yield self.search([('id', 'child_of', self.ids)])  # kind of ondelete cascade

    @api.model
    def name_create(self, name):
        if name:
            name_split = re.split(r' ?/ ?', name)
            parent_location = self.env['stock.location'].search([
                ('complete_name', '=', ' / '.join(name_split[:-1])),
            ], limit=1)
            new_location = self.create({
                'name': name_split[-1],
                'location_id': parent_location.id if parent_location else False,
            })
            return new_location.id, new_location.display_name
        return super().name_create(name)

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        self.invalidate_model(['warehouse_id'])
        return res

    def action_open_sublocations(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.action_location_form')
        action['context'] = {
            'search_default_sublocations': 1,
            'default_location_id': self.id,
        }
        return action

    def has_sublocations(self):
        self.ensure_one()
        self.check_access('read')
        # Count children in companies the user can't see too.
        return bool(self.sudo().search_count([('location_id', '=', self.id)], limit=1))

    def _get_putaway_strategy(
        self, product, quantity=0, package=None, packaging=None, additional_qty=None,
        package_products=None, locations=None, excluded_sml_ids=None,
    ):
        """Returns the location where the product has to be put, if any compliant
        putaway strategy is found. Otherwise returns self.
        The quantity should be in the default UOM of the product, it is used when
        no package is specified.

        :param package_products: the products contained in the package to put away,
            for a package with a type, where `product` is not set
        :param locations: candidate locations, defaults to the child internal locations
        :param excluded_sml_ids: ids of the move lines to ignore when computing
            the occupation of the locations
        """
        self = self._check_access_putaway()
        products = (package_products or self.env['product.product']) | product
        # find package type on package or packaging
        package_type = self.env['stock.package.type']
        if package:
            package_type = package.package_type_id
        elif packaging:
            package_type = packaging.package_type_id

        categ = products.categ_id if len(products.categ_id) == 1 else self.env['product.category']
        categs = categ
        while categ.parent_id:
            categ = categ.parent_id
            categs |= categ

        putaway_rules = self.putaway_rule_ids.filtered(lambda rule:
                                                       (not rule.product_id or rule.product_id in products) and
                                                       (not rule.category_id or rule.category_id in categs) and
                                                       (not rule.package_type_ids or package_type in rule.package_type_ids))

        putaway_rules = putaway_rules.sorted(lambda rule: (bool(rule.package_type_ids),
                                                           bool(rule.product_id),
                                                           bool(rule.category_id == categs[:1]),  # same categ, not a parent
                                                           bool(rule.category_id)),
                                             reverse=True)

        putaway_location = None
        if not locations:
            locations = self.child_internal_location_ids
        excluded_sml_ids = excluded_sml_ids or set()
        if putaway_rules:
            # get current product qty (qty in current quants and future qty on assigned ml) of all child locations
            qty_by_location = defaultdict(lambda: 0)
            if locations.storage_category_id:
                if package and package.package_type_id:
                    move_line_data = self.env['stock.move.line']._read_group([
                        ('id', 'not in', list(excluded_sml_ids)),
                        ('result_package_id.package_type_id', '=', package_type.id),
                        ('state', 'not in', ['draft', 'cancel', 'done']),
                    ], ['location_dest_id'], ['result_package_id:count_distinct'])
                    quant_data = self.env['stock.quant']._read_group([
                        ('package_type_id', '=', package_type.id),
                        ('location_id', 'in', locations.ids),
                    ], ['location_id'], ['package_id:count_distinct'])
                    qty_by_location.update({location_dest.id: count for location_dest, count in move_line_data})
                    for location, count in quant_data:
                        qty_by_location[location.id] += count
                else:
                    move_line_data = self.env['stock.move.line']._read_group([
                        ('id', 'not in', list(excluded_sml_ids)),
                        ('product_id', '=', product.id),
                        ('location_dest_id', 'in', locations.ids),
                        ('state', 'not in', ['draft', 'done', 'cancel'])
                    ], ['location_dest_id'], ['quantity_product_uom:sum'])
                    quant_data = self.env['stock.quant']._read_group([
                        ('product_id', '=', product.id),
                        ('location_id', 'in', locations.ids),
                    ], ['location_id'], ['quantity:sum'])

                    qty_by_location.update({location.id: quantity_sum for location, quantity_sum in quant_data})
                    for location_dest, quantity_sum in move_line_data:
                        qty_by_location[location_dest.id] += quantity_sum

            if additional_qty:
                for location_id, qty in additional_qty.items():
                    qty_by_location[location_id] += qty
            putaway_location = putaway_rules._get_putaway_location(
                product, quantity, package, packaging, qty_by_location,
                package_products=package_products, excluded_sml_ids=excluded_sml_ids,
            )

        if not putaway_location:
            putaway_location = locations[0] if locations and self.usage == 'view' else self

        return putaway_location

    def _get_next_inventory_date(self):
        """ Used to get the next inventory date for a quant located in this location. It is
        based on:
        1. Does the location have a cyclic inventory set?
        2. If not 1, then is there an annual inventory date set (for its company)?
        3. If not 1 and 2, then quants have no next inventory date."""
        if self.usage not in ['internal', 'transit']:
            return False
        next_inventory_date = False
        company_inventory_date = False

        if self.company_id.annual_inventory_month:
            today = fields.Date.context_today(self)
            annual_inventory_month = int(self.company_id.annual_inventory_month)
            # Manage 0 and negative annual_inventory_day
            annual_inventory_day = max(self.company_id.annual_inventory_day, 1)
            max_day = calendar.monthrange(today.year, annual_inventory_month)[1]
            # Manage annual_inventory_day bigger than last_day
            annual_inventory_day = min(annual_inventory_day, max_day)
            company_inventory_date = today.replace(
                month=annual_inventory_month, day=annual_inventory_day)
            if company_inventory_date <= today:
                # Manage leap year with the february
                max_day = calendar.monthrange(today.year + 1, annual_inventory_month)[1]
                annual_inventory_day = min(annual_inventory_day, max_day)
                company_inventory_date = company_inventory_date.replace(
                    day=annual_inventory_day, year=today.year + 1)
        if self.next_inventory_date:
            next_inventory_date = min(self.next_inventory_date, company_inventory_date) if company_inventory_date else self.next_inventory_date
        elif self.company_id.annual_inventory_month:
            next_inventory_date = company_inventory_date
        return next_inventory_date

    def should_bypass_reservation(self):
        self.ensure_one()
        return self.usage in ('supplier', 'customer', 'inventory', 'production')

    def _check_access_putaway(self):
        return self

    def _check_can_be_used(
        self, product, quantity=0, package=None, location_qty=0,
        package_products=None, excluded_sml_ids=None,
    ):
        """Check if product/package can be stored in the location. Quantity
        should in the default uom of product, it's only used when no package is
        specified."""
        self.ensure_one()
        if self.storage_category_id:
            positive_quant = self.quant_ids.filtered(lambda q: q.product_id.uom_id.compare(q.quantity, 0) > 0)
            # check if only allow new product when empty
            if self.storage_category_id.allow_new_product == "empty" and positive_quant:
                return False
            # check if only allow same product
            if self.storage_category_id.allow_new_product == "same":
                # In case it's a package, use `package_products` when `product` is not defined
                product = product or package_products
                if (positive_quant and positive_quant.product_id != product) or len(product) > 1:
                    return False
                if self.env['stock.move.line'].search_count([
                    ('product_id', '!=', product.id),
                    ('state', 'not in', ('done', 'cancel')),
                    ('location_dest_id', '=', self.id),
                ], limit=1):
                    return False
            forecast_weight = self._get_weight(excluded_sml_ids)[self]['forecast_weight']
            # check if enough space
            if package and package.package_type_id:
                # check weight
                package_smls = self.env['stock.move.line'].search([('result_package_id', '=', package.id), ('state', 'not in', ['done', 'cancel'])])
                if self.storage_category_id.max_weight < forecast_weight + sum(package_smls.mapped(lambda sml: sml.quantity_product_uom * sml.product_id.weight)):
                    return False
                # check if enough space
                package_capacity = self.storage_category_id.package_capacity_ids.filtered(lambda pc: pc.package_type_id == package.package_type_id)
                if package_capacity and location_qty >= package_capacity.quantity:
                    return False
            else:
                # check weight
                if self.storage_category_id.max_weight < forecast_weight + product.weight * quantity:
                    return False
                product_capacity = self.storage_category_id.product_capacity_ids.filtered(lambda pc: pc.product_id == product)
                # To handle new line without quantity in order to avoid suggesting a location already full
                if product_capacity and location_qty >= product_capacity.quantity:
                    return False
                if product_capacity and quantity + location_qty > product_capacity.quantity:
                    return False
        return True

    def _child_of(self, other_location):
        self.ensure_one()
        return self.parent_path.startswith(other_location.parent_path)

    def _is_outgoing(self):
        self.ensure_one()
        if self.usage == 'customer':
            return True
        # Can also be True if location is inter-company transit
        inter_comp_location = self.env.ref('stock.stock_location_inter_company', raise_if_not_found=False)
        return self._child_of(inter_comp_location)

    def _get_weight(self, excluded_sml_ids=False):
        """Returns a dictionary with the net weight, forecasted weight and forecasted product
        quantities of the location.
        :param excluded_sml_ids: set of stock.move.line ids to exclude from the computation
        """
        if not excluded_sml_ids:
            excluded_sml_ids = set()
        Product = self.env['product.product']
        StockMoveLine = self.env['stock.move.line']

        quants = self.env['stock.quant']._read_group(
            [('location_id', 'in', self.ids)],
            groupby=['location_id', 'product_id'], aggregates=['quantity:sum'],
        )
        base_domain = Domain('state', 'not in', ['draft', 'done', 'cancel']) & Domain('id', 'not in', tuple(excluded_sml_ids))
        outgoing_move_lines = StockMoveLine._read_group(
            Domain('location_id', 'in', self.ids) & base_domain,
            groupby=['location_id', 'product_id'], aggregates=['quantity_product_uom:sum'],
        )
        incoming_move_lines = StockMoveLine._read_group(
            Domain('location_dest_id', 'in', self.ids) & base_domain,
            groupby=['location_dest_id', 'product_id'], aggregates=['quantity_product_uom:sum']
        )

        products = Product.union(product for __, product, __ in quants + outgoing_move_lines + incoming_move_lines)
        products.fetch(['weight'])

        result = defaultdict(lambda: defaultdict(float))
        for loc, product, quantity_sum in quants:
            weight = quantity_sum * product.weight
            result[loc]['net_weight'] += weight
            result[loc]['forecast_weight'] += weight
            result[loc][product] += quantity_sum

        for loc, product, quantity_product_uom_sum in outgoing_move_lines:
            result[loc]['forecast_weight'] -= quantity_product_uom_sum * product.weight
            result[loc][product] -= quantity_product_uom_sum

        for dest_loc, product, quantity_product_uom_sum in incoming_move_lines:
            result[dest_loc]['forecast_weight'] += quantity_product_uom_sum * product.weight
            result[dest_loc][product] += quantity_product_uom_sum

        return result

    @api.model
    def search_panel_select_range(self, field_name, **kwargs):
        recordset = self.with_context(short_name=True) if field_name == 'location_id' else self
        return super(StockLocation, recordset).search_panel_select_range(field_name, **kwargs)


class StockRoute(models.Model):
    _name = 'stock.route'
    _description = "Inventory Route"
    _order = 'sequence'
    _check_company_auto = True

    name = fields.Char('Route', required=True, translate=True)
    active = fields.Boolean('Active', default=True, help="If the active field is set to False, it will allow you to hide the route without removing it.")
    sequence = fields.Integer('Sequence', default=0)
    rule_ids = fields.One2many('stock.rule', 'route_id', 'Rules', copy=True)
    product_selectable = fields.Boolean('Applicable on Product', default=True, help="When checked, the route will be selectable in the Inventory tab of the Product form.")
    product_categ_selectable = fields.Boolean('Applicable on Product Category', help="When checked, the route will be selectable on the Product Category.")
    warehouse_selectable = fields.Boolean('Applicable on Warehouse', help="When a warehouse is selected for this route, this route should be seen as the default route when products pass through this warehouse.")
    package_type_selectable = fields.Boolean('Applicable on Package Type', help="When checked, the route will be selectable on package types")
    supplied_wh_id = fields.Many2one('stock.warehouse', 'Supplied Warehouse', index='btree_not_null')
    supplier_wh_id = fields.Many2one('stock.warehouse', 'Supplying Warehouse', index='btree_not_null')
    company_id = fields.Many2one(
        'res.company', 'Company',
        default=lambda self: self.env.company, index=True,
        help='Leave this field empty if this route is shared between all companies')
    product_ids = fields.Many2many(
        'product.template', 'stock_route_product', 'route_id', 'product_id',
        'Products', copy=False, check_company=True)
    categ_ids = fields.Many2many('product.category', 'stock_route_categ', 'route_id', 'categ_id', 'Product Categories', copy=False)
    warehouse_domain_ids = fields.One2many('stock.warehouse', compute='_compute_warehouses')
    warehouse_ids = fields.Many2many(
        'stock.warehouse', 'stock_route_warehouse', 'route_id', 'warehouse_id',
        'Warehouses', copy=False, ui_domain="[('id', 'in', warehouse_domain_ids)]")

    @api.depends('company_id')
    def _compute_warehouses(self):
        for loc in self:
            domain = [('company_id', '=', loc.company_id.id)] if loc.company_id else []
            loc.warehouse_domain_ids = self.env['stock.warehouse'].search(domain)

    def write(self, vals):
        if 'active' in vals:
            rules = self.with_context(active_test=False).rule_ids.sudo().filtered(lambda rule: rule.location_dest_id.active)
            if vals['active']:
                rules.action_unarchive()
            else:
                rules.action_archive()
        warehouse_vals = []
        if 'warehouse_ids' in vals:
            old_warehouses = {route.id: route.warehouse_ids for route in self}
        if 'warehouse_selectable' in vals and not vals.get('warehouse_selectable'):
            warehouse_vals = [Command.clear()]
        if vals.get('company_id') and not warehouse_vals:
            warehouse_vals = [Command.unlink(wh.id) for wh in self.sudo().warehouse_ids if wh.company_id.id != vals.get('company_id')]
        if warehouse_vals:
            # Need to sudo this as warehouses could be defined in other companies, but wouldn't be cleared.
            self.sudo().with_context(bypass_global_route_sync=True).write({'warehouse_ids': warehouse_vals})
        res = super().write(vals)
        if 'warehouse_ids' in vals and not self.env.context.get('bypass_global_route_sync'):
            changed_warehouses = {
                route: (old_warehouses[route.id] - route.warehouse_ids) | (route.warehouse_ids - old_warehouses[route.id])
                for route in self
            }
            warehouse_ids_to_sync = set()
            for route, warehouses in changed_warehouses.items():
                for warehouse in warehouses:
                    if warehouse.id in warehouse_ids_to_sync:
                        continue
                    if any(warehouse[rule].route_id == route for rule in warehouse._get_global_route_rules_values()):
                        warehouse_ids_to_sync.add(warehouse.id)
            for warehouse in self.env['stock.warehouse'].browse(warehouse_ids_to_sync):
                warehouse._create_or_update_global_routes_rules()
        return res

    @api.constrains('company_id')
    def _check_company_consistency(self):
        for route in self:
            if not route.company_id:
                continue

            for rule in route.rule_ids:
                if route.company_id.id != rule.company_id.id:
                    raise ValidationError(_(
                        "Rule %(rule)s belongs to %(rule_company)s while the route belongs to %(route_company)s.",
                        rule=rule.display_name,
                        rule_company=rule.company_id.display_name,
                        route_company=route.company_id.display_name,
                    ))

    def action_open_reset_to_default_warning(self):
        self.ensure_one()
        self.check_access('write')
        self._check_standard_route()
        return {
            'type': 'ir.actions.act_window',
            'name': _("Reset route to standard default"),
            'res_model': 'stock.route',
            'res_id': self.id,
            'views': [(self.env.ref('stock.stock_route_view_form_reset_to_default').id, 'form')],
            'target': 'new',
        }

    def action_reset_to_default(self):
        """ Restore this standard route as generated from the warehouses configuration: reset its values
        and replace its rules by new ones. It isn't run as sudo, so that only the rules the user can edit
        (i.e. the ones of the companies selected in the switcher) are reset. """
        self.ensure_one()
        self.write(self._get_default_values())
        # Archive the whole route as a copy with the rules, so that if settings deactivate/activate that route
        # later, the archived (broken) rules are not back with it
        archived_route = self.copy({
            'name': _("%s (archived after route reset)", self.name),
            'rule_ids': self.rule_ids.ids,
            'supplied_wh_id': False,
            'supplier_wh_id': False,
        })
        archived_route.action_archive()
        self.env['stock.warehouse'].search([])._recreate_default_route_rules(self)

    @api.model
    def _get_standard_global_routes_values(self):
        """ Return, by xml id, the values of the standard routes shared by all the warehouses, as set
        in their data files. """
        return {
            'stock.route_warehouse0_mto': {'sequence': 5, 'product_categ_selectable': True},
        }

    def _get_owner_warehouse(self):
        """ Return the warehouse owning this route through one of its route fields (e.g. `reception_route_id`).
        Used to deteect if the route is a standard warehouse route.
        """
        Warehouse = self.env['stock.warehouse']
        return Warehouse.search(Domain.OR(
            Domain(fname, '=', self.id) for fname, field in Warehouse._fields.items()
            if field.type == 'many2one' and field.comodel_name == 'stock.route'
        ), limit=1)

    def _check_standard_route(self):
        """ Raise if this route isn't a standard one, i.e. neither a global route of
        `_get_standard_global_routes_values`, an inter-warehouse resupply route nor a route owned by a warehouse. """
        self.ensure_one()
        if not (
            self.get_external_id()[self.id] in self._get_standard_global_routes_values()
            or self.supplier_wh_id in self.supplied_wh_id.sudo().resupply_wh_ids
            or self._get_owner_warehouse()
        ):
            raise UserError(_("Only the standard routes generated from the warehouses configuration can be reset to default."))

    def _get_default_values(self):
        """ Return the values of this standard route as originally generated. """
        self.ensure_one()
        values = {
            fname: field.default(self) if field.default else False
            for fname, field in self._fields.items() if fname.endswith('_selectable')
        }
        # global routes reset values
        if route_values := self._get_standard_global_routes_values().get(self.get_external_id()[self.id]):
            values |= route_values
            if values['warehouse_selectable']:
                values['warehouse_ids'] = [Command.link(warehouse.id) for warehouse in self.env['stock.warehouse'].search([])]
            return values
        # inter_warehouse supply route reset values
        if self.supplied_wh_id:
            return values | self.supplied_wh_id.sudo()._get_inter_warehouse_route_values(self.supplier_wh_id.sudo()) | {'warehouse_ids': [Command.clear()]}
        # warehouse routes reset values
        warehouse = self._get_owner_warehouse()
        route_data = next(data for fname, data in warehouse._get_routes_values().items() if warehouse[fname] == self)
        values |= route_data['route_create_values'] | route_data['route_update_values']
        if values['warehouse_selectable']:
            values['warehouse_ids'] = [Command.link(warehouse.id)]
        return values

    def _is_valid_resupply_route_for_product(self, product):
        return False

    def _get_routes_with_no_warehouse(self):
        rule_actions = self._get_non_push_pull_rule_actions()
        route_domain = [
            ('warehouse_selectable', '=', True),
            ('rule_ids.action', 'in', rule_actions),
            ('company_id', 'in', [False, self.env.company.id]),
            '|',
                ('warehouse_ids', '=', False),
                ('warehouse_ids', 'not in', self.env['stock.warehouse']._search([
                    ('company_id', '=', self.env.company.id)]))
        ]
        return self.env['stock.route'].search(route_domain)

    def _get_non_push_pull_rule_actions(self):
        return []
