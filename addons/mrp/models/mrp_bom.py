# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json

from collections import defaultdict

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tools import BinaryBytes, float_compare, file_open
from odoo.tools.misc import clean_context


class MrpBom(models.Model):
    """ Defines bills of material for a product or a product template """
    _name = 'mrp.bom'
    _description = 'Bill of Material'
    _inherit = ['mail.thread', 'product.catalog.mixin']
    _rec_name = 'product_tmpl_id'
    _rec_names_search = ('product_tmpl_id', 'code')
    _order = "sequence, id"
    _check_company_auto = True

    def _default_uom_id(self):
        return self.env['uom.uom'].search([], limit=1, order='id').id

    code = fields.Char('Reference')
    active = fields.Boolean('Active', default=True)
    type = fields.Selection([
        ('normal', 'Manufacture this product'),
        ('phantom', 'Kit')], 'BoM Type',
        default='normal', required=True)
    product_tmpl_id = fields.Many2one(
        'product.template', 'Product',
        check_company=True, index=True,
        ui_domain="[('type', '=', 'consu')]", required=True)
    product_id = fields.Many2one(
        'product.product', 'Product Variant',
        check_company=True, index=True,
        ui_domain="['&', ('product_tmpl_id', '=', product_tmpl_id), ('type', '=', 'consu')]",
        help="If a product variant is defined the BOM is available only for this product.")
    bom_line_ids = fields.One2many('mrp.bom.line', 'bom_id', 'BoM Lines', copy=True)
    byproduct_ids = fields.One2many('mrp.bom.byproduct', 'bom_id', 'By-products', copy=True)
    product_qty = fields.Float(
        'Quantity', default=1.0,
        digits='Product Unit', required=True,
        help="This should be the smallest quantity that this product can be produced in. If the BOM contains operations, make sure the work center capacity is accurate.")
    uom_id = fields.Many2one(
        'uom.uom', 'Unit',
        default=_default_uom_id, required=True,
        help="Unit of Measure (Unit of Measure) is the unit of measurement for the inventory control")
    sequence = fields.Integer('Sequence')
    operation_ids = fields.One2many('mrp.routing.workcenter', 'bom_id', 'Operations', copy=True)
    operation_count = fields.Integer('Operations Count', compute='_compute_operation_count')
    component_count = fields.Integer(compute='_compute_component_count')
    subassembly_count = fields.Integer(compute='_compute_subassembly_count')
    show_copy_operations_button = fields.Boolean(
        compute="_compute_show_copy_operations_button",
        help="Technical field used to control the visibility of the 'Copy Existing Operations' button.")
    ready_to_produce = fields.Selection([
        ('all_available', ' When all components are available'),
        ('asap', 'When components for 1st operation are available')], string='Manufacturing Readiness',
        default='all_available', required=True)
    picking_type_id = fields.Many2one(
        'stock.picking.type', 'Operation Type', ui_domain="[('code', '=', 'mrp_operation')]",
        check_company=True,
        help=u"When a procurement has a ‘produce’ route with a operation type set, it will try to create "
             "a Manufacturing Order for that product using a BoM of the same operation type.If not,"
             "the operation type is not taken into account in the BoM search. That allows "
             "to define stock rules which trigger different manufacturing orders with different BoMs.")
    company_id = fields.Many2one(
        'res.company', 'Company', index=True,
        default=lambda self: self.env.company)
    possible_product_template_attribute_value_ids = fields.Many2many(
        'product.template.attribute.value',
        compute='_compute_possible_product_template_attribute_value_ids')
    allow_operation_dependencies = fields.Boolean('Custom Operation Dependencies',
        help="Select to customize operation dependencies. When checked, operations will be in parallel by default.",
    )
    produce_delay = fields.Integer(
        'Manufacturing Lead Time', default=0,
        help="Average lead time in days to manufacture this product. In the case of multi-level BOM, the manufacturing lead times of the components will be added. In case the product is subcontracted, this can be used to determine the date at which components should be sent to the subcontractor.")
    days_to_prepare_mo = fields.Integer(
        string="Days to prepare", default=0,
        help="Create and confirm Manufacturing Orders this many days in advance, to have enough time to replenish components or manufacture semi-finished products.")
    show_set_bom_button = fields.Boolean(compute="_compute_show_set_bom_button")
    batch_size = fields.Float('Batch Size Value', default=1.0, digits='Product Unit', help="All automatically generated manufacturing orders for this product will be of this size.")
    enable_batch_size = fields.Boolean('Batch Size', default=False)
    json_popover = fields.Char('JSON data for the popover widget', compute='_compute_json_popover')
    note = fields.Html(string="Additional Notes", help="Additional notes for the manufacturing order. Notes added here will also be displayed in the Shop Floor.")
    continuous = fields.Boolean('Continuous Production', default=False,
        help="If active, registering production on a work order will automatically unblock the next work order if it is blocked."
    )

    _qty_positive = models.Constraint(
        'check (product_qty > 0)',
        'The quantity to produce must be positive!',
    )

    @api.depends(
        'product_tmpl_id.attribute_line_ids.value_ids',
        'product_tmpl_id.attribute_line_ids.attribute_id.create_variant',
        'product_tmpl_id.attribute_line_ids.product_template_value_ids.ptav_active',
    )
    def _compute_possible_product_template_attribute_value_ids(self):
        for bom in self:
            bom.possible_product_template_attribute_value_ids = bom.product_tmpl_id.valid_product_template_attribute_line_ids.product_template_value_ids._only_active()

    @api.depends('bom_line_ids')
    def _compute_component_count(self):
        for bom in self:
            if not bom.id:
                bom.component_count = bom._origin.component_count
                continue
            bom.component_count = len(bom.bom_line_ids)

    @api.depends('bom_line_ids')
    def _compute_subassembly_count(self):
        for bom in self:
            if not bom.id:
                bom.subassembly_count = bom._origin.subassembly_count
                continue
            _, subassembly_count = bom._get_exploded_bom_data()
            bom.subassembly_count = subassembly_count

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            warning = (
                self.bom_line_ids.bom_product_template_attribute_value_ids or
                self.operation_ids.bom_product_template_attribute_value_ids or
                self.byproduct_ids.bom_product_template_attribute_value_ids
            ) and {
                'warning': {
                    'title': _("Warning"),
                    'message': _("Changing the product or variant will permanently reset all previously encoded variant-related data."),
                }
            }
            self.bom_line_ids.bom_product_template_attribute_value_ids = False
            self.operation_ids.bom_product_template_attribute_value_ids = False
            self.byproduct_ids.bom_product_template_attribute_value_ids = False
            if warning:
                return warning

    @api.constrains('active', 'product_id', 'product_tmpl_id', 'bom_line_ids')
    def _check_bom_cycle(self):
        subcomponents_dict = dict()

        def _check_cycle(components, finished_products):
            """
            Check whether the components are part of the finished products (-> cycle). Then, if
            these components have a BoM, repeat the operation with the subcomponents (recursion).
            The method will return the list of product variants that creates the cycle
            """
            products_to_find = self.env['product.product']

            for component in components:
                if component in finished_products:
                    names = finished_products.mapped('display_name')
                    raise ValidationError(_(
                        "The current configuration is incorrect because it would create a cycle between these products: %s.",
                        ', '.join(names)))
                if component not in subcomponents_dict:
                    products_to_find |= component

            bom_find_result = self._bom_find(products_to_find)
            for component in components:
                if component not in subcomponents_dict:
                    bom = bom_find_result[component]
                    subcomponents = bom.bom_line_ids.filtered(lambda l: not l._skip_bom_line(component)).product_id
                    subcomponents_dict[component] = subcomponents
                subcomponents = subcomponents_dict[component]
                if subcomponents:
                    _check_cycle(subcomponents, finished_products | component)

        boms_to_check = self
        if self.bom_line_ids.product_id:
            boms_to_check |= self.search(Domain.OR(
                self._bom_find_domain(product)
                for product in self.bom_line_ids.product_id
            ))

        for bom in boms_to_check:
            if not bom.active:
                continue
            finished_products = bom.product_id or bom.product_tmpl_id.product_variant_ids
            if bom.bom_line_ids.bom_product_template_attribute_value_ids:
                grouped_by_components = defaultdict(lambda: self.env['product.product'])
                for finished in finished_products:
                    components = bom.bom_line_ids.filtered(lambda l: not l._skip_bom_line(finished)).product_id
                    grouped_by_components[components] |= finished
                for components, finished in grouped_by_components.items():
                    _check_cycle(components, finished)
            else:
                _check_cycle(bom.bom_line_ids.product_id, finished_products)

    @api.constrains('product_id', 'product_tmpl_id', 'bom_line_ids', 'byproduct_ids', 'operation_ids')
    def _check_bom_lines(self):
        for bom in self:
            apply_variants = bom.bom_line_ids.bom_product_template_attribute_value_ids | bom.operation_ids.bom_product_template_attribute_value_ids | bom.byproduct_ids.bom_product_template_attribute_value_ids
            if bom.product_id and apply_variants:
                raise ValidationError(_("You cannot use the 'Apply on Variant' functionality and simultaneously create a BoM for a specific variant."))
            for ptav in apply_variants:
                if ptav.product_tmpl_id != bom.product_tmpl_id:
                    raise ValidationError(_(
                        "The attribute value %(attribute)s set on product %(product)s does not match the BoM product %(bom_product)s.",
                        attribute=ptav.display_name,
                        product=ptav.product_tmpl_id.display_name,
                        bom_product=bom.product_tmpl_id.display_name
                    ))
            for byproduct in bom.byproduct_ids:
                if bom.product_id:
                    same_product = bom.product_id == byproduct.product_id
                else:
                    same_product = bom.product_tmpl_id == byproduct.product_id.product_tmpl_id
                if same_product:
                    raise ValidationError(_("By-product %s should not be the same as BoM product.", bom.display_name))
                if byproduct.cost_share < 0:
                    raise ValidationError(_("By-products cost shares must be positive."))
            for product in bom.product_tmpl_id.product_variant_ids:
                total_variant_cost_share = sum(bom.byproduct_ids.filtered(lambda bp: not bp._skip_byproduct_line(product) and not bp.uom_id.is_zero(bp.product_qty)).mapped('cost_share'))
                if float_compare(total_variant_cost_share, 100, precision_digits=2) > 0:
                    raise ValidationError(_("The total cost share for a BoM's by-products cannot exceed 100."))

    @api.onchange('bom_line_ids', 'product_qty', 'product_id', 'product_tmpl_id')
    def onchange_bom_structure(self):
        if self.type == 'phantom' and self._origin and self.env['stock.move'].search_count([('bom_line_id', 'in', self._origin.bom_line_ids.ids)], limit=1):
            return {
                'warning': {
                    'title': _('Warning'),
                    'message': _(
                        'The product has already been used at least once, editing its structure may lead to undesirable behaviours. '
                        'You should rather archive the product and create a new one with a new bill of materials.'),
                }
            }

    @api.onchange('product_tmpl_id')
    def onchange_product_tmpl_id(self):
        if self.product_tmpl_id:
            warning = (
                self.bom_line_ids.bom_product_template_attribute_value_ids or
                self.operation_ids.bom_product_template_attribute_value_ids or
                self.byproduct_ids.bom_product_template_attribute_value_ids
            ) and {
                'warning': {
                    'title': _("Warning"),
                    'message': _("Changing the product or variant will permanently reset all previously encoded variant-related data."),
                }
            }
            default_uom_id = self.env.context.get('default_uom_id')
            # Avoids updating the BoM's UoM in case a specific UoM was passed through as a default value.
            if self.uom_id.id != default_uom_id:
                self.uom_id = self.product_tmpl_id.uom_id.id
            if self.product_id.product_tmpl_id != self.product_tmpl_id:
                self.product_id = False
            self.bom_line_ids.bom_product_template_attribute_value_ids = False
            self.operation_ids.bom_product_template_attribute_value_ids = False
            self.byproduct_ids.bom_product_template_attribute_value_ids = False

            domain = [('product_tmpl_id', '=', self.product_tmpl_id.id)]
            if self.id.origin:
                domain.append(('id', '!=', self.id.origin))
            number_of_bom_of_this_product = self.env['mrp.bom'].search_count(domain)
            if number_of_bom_of_this_product:  # add a reference to the bom if there is already a bom for this product
                self.code = _("%(product_name)s (new) %(number_of_boms)s", product_name=self.product_tmpl_id.name, number_of_boms=number_of_bom_of_this_product)
            if warning:
                return warning

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        # Checks if the BoM was created from a Manufacturing Order (through Generate BoM action).
        parent_production_id = self.env.context.get('parent_production_id')
        if parent_production_id:  # In this case, assign the newly created BoM to the MO.
            # Clean context to avoid parasitic default values.
            env = self.env(context=clean_context(self.env.context))
            production = env['mrp.production'].browse(parent_production_id)
            production._link_bom(res[0])
        return res

    def write(self, vals):
        res = super().write(vals)
        relevant_fields = ['bom_line_ids', 'byproduct_ids', 'product_tmpl_id', 'product_id', 'product_qty']
        if any(field_name in vals for field_name in relevant_fields):
            self._set_outdated_bom_in_productions()
        if 'sequence' in vals and self and self[-1].id == list(self._prefetch_ids)[-1]:
            self.browse(self._prefetch_ids)._check_bom_cycle()
        return res

    def copy(self, default=None):
        new_boms = super().copy(default)
        for old_bom, new_bom in zip(self, new_boms):
            if old_bom.operation_ids:
                operations_mapping = {}
                for original, copied in zip(old_bom.operation_ids, new_bom.operation_ids.sorted()):
                    operations_mapping[original] = copied
                for bom_line in new_bom.bom_line_ids:
                    if bom_line.operation_id:
                        bom_line.operation_id = operations_mapping[bom_line.operation_id]
                for byproduct in new_bom.byproduct_ids:
                    if byproduct.operation_id:
                        byproduct.operation_id = operations_mapping[byproduct.operation_id]
                for operation in old_bom.operation_ids:
                    if operation.blocked_by_operation_ids:
                        copied_operation = operations_mapping[operation]
                        dependencies = []
                        for dependency in operation.blocked_by_operation_ids:
                            dependencies.append(Command.link(operations_mapping[dependency].id))
                        copied_operation.blocked_by_operation_ids = dependencies
        return new_boms

    @api.model
    def name_create(self, name):
        # prevent to use string as product_tmpl_id
        if isinstance(name, str):
            key = 'default_' + self._rec_name
            if key in self.env.context:
                result = super().name_create(self.env.context[key])
                self.browse(result[0]).code = name
                return result
            raise UserError(_("You cannot create a new Bill of Material from here."))
        return super(MrpBom, self).name_create(name)

    def action_archive(self):
        self.with_context(active_test=False).operation_ids.action_archive()
        return super().action_archive()

    def action_unarchive(self):
        self.with_context(active_test=False).operation_ids.action_unarchive()
        return super().action_unarchive()

    def action_open_exploded_bom_lines(self):
        self.ensure_one()
        exploded_bom_line_ids, _ = self._get_exploded_bom_data()
        action = self.env['ir.actions.act_window']._for_xml_id('mrp.mrp_bom_line_action_used_in_boms')
        action['views'] = [(self.env.ref('mrp.mrp_bom_line_view_list_exploded_components').id, 'list')]
        action['display_name'] = self.env._("Exploded BoM Lines")
        action['domain'] = [('id', 'in', exploded_bom_line_ids)]
        action['context'] = {'forced_order_ids': exploded_bom_line_ids}
        return action

    @api.depends('code')
    def _compute_display_name(self):
        for bom in self:
            display_name = f"{bom.code + ': ' if bom.code else ''}{bom.product_tmpl_id.display_name}"
            if self.env.context.get('display_bom_uom_qty') and (bom.product_qty > 1 or bom.uom_id != bom.product_tmpl_id.uom_id):
                display_name += f" ({bom.product_qty} {bom.uom_id.name})"
            bom.display_name = _('%(display_name)s', display_name=display_name)

    @api.depends('operation_ids')
    def _compute_operation_count(self):
        for bom in self:
            bom.operation_count = len(bom.operation_ids)

    def _compute_show_copy_operations_button(self):
        exist_operation = bool(self.env['mrp.routing.workcenter'].search_count([], limit=1))
        self.show_copy_operations_button = exist_operation

    @api.depends('type', 'produce_delay', 'days_to_prepare_mo')
    def _compute_json_popover(self):
        warehouse = self.env.user._get_default_warehouse_id()
        self.json_popover = False
        for bom in self.filtered(lambda bom: bom.type != 'phantom' and bom._origin):
            bom_data = bom.env['report.mrp.report_bom_structure'].with_context(minimized=True)._get_bom_data(bom, warehouse, bom.product_id, ignore_stock=True)
            component_info = max([c for c in bom_data.get('components', []) if c.get('is_storable')], key=lambda component: component.get('lead_time', 0) or component.get('availability_delay', 0) or component.get('manufacture_delay', 0), default={'lead_time': 0, 'availability_delay': 0, 'manufacture_delay': 0, 'name': ''})
            max_delay = int(component_info.get('lead_time') or component_info.get('availability_delay') or component_info.get('manufacture_delay') or 0)
            popover_data = {'final_product_name': bom_data.get('name')}
            if not any(c.get('is_storable') and not c.get('route_detail') for c in bom_data.get('components')):
                if not component_info.get('is_storable'):
                    popover_data['delay'] = self.env._("0 Days")
                elif max_delay is not False:
                    popover_data.update({
                        'component': component_info.get('name'),
                        'component_id': component_info.get('product').id,
                        'route_name': component_info.get('route_name'),
                        'route_detail': component_info.get('route_detail'),
                        'route_type': component_info.get('route_type'),
                        'route_id': component_info.get('bom_id'),
                        'delay': self.env._("%s Days", max_delay),
                    })
            else:
                popover_data['bom_id'] = bom._origin.id
            bom.json_popover = json.dumps(popover_data)

    @api.constrains('product_tmpl_id', 'product_id', 'type')
    def check_kit_has_not_orderpoint(self):
        product_ids = [pid for bom in self.filtered(lambda bom: bom.type == "phantom")
                           for pid in (bom.product_id.ids or bom.product_tmpl_id.product_variant_ids.ids)]
        if self.env['stock.warehouse.orderpoint'].search_count([('product_id', 'in', product_ids)], limit=1):
            raise ValidationError(_("You can not create a kit-type bill of materials for products that have at least one reordering rule."))

    @api.constrains('enable_batch_size', 'batch_size')
    def _check_valid_batch_size(self):
        if any(bom.enable_batch_size and bom.uom_id.compare(bom.batch_size, 0.0) <= 0 for bom in self):
            raise ValidationError(self.env._("The batch size must be positive!"))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_running_mo(self):
        if self.env['mrp.production'].search_count([('bom_id', 'in', self.ids), ('state', 'not in', ['done', 'cancel'])], limit=1):
            raise UserError(_('You can not delete a Bill of Material with running manufacturing orders.\nPlease close or cancel it first.'))

    @api.model
    def _bom_find_domain(self, products, picking_type=None, company_id=False, bom_type=False):
        domain = (
            Domain('product_id', 'in', products.ids) | (
                Domain('product_id', '=', False) & Domain('product_tmpl_id', 'in', products.product_tmpl_id.ids)
            )
        ) & Domain('active', '=', True)
        if company_id or self.env.context.get('company_id'):
            domain &= Domain('company_id', 'in', [False, company_id or self.env.context.get('company_id')])
        if picking_type:
            domain &= Domain('picking_type_id', 'in', [picking_type.id, False])
        if bom_type:
            domain &= Domain('type', '=', bom_type)
        return domain

    @api.model
    def _bom_find(self, products, picking_type=None, company_id=False, bom_type=False):
        """ Find the first BoM for each products

        :param products: `product.product` recordset
        :return: One bom (or empty recordset `mrp.bom` if none find) by product (`product.product` record)
        :rtype: defaultdict(`lambda: self.env['mrp.bom']`)
        """
        bom_by_product = defaultdict(lambda: self.env['mrp.bom'])
        products = products.filtered(lambda p: p.type != 'service')
        if not products:
            return bom_by_product
        domain = self._bom_find_domain(products, picking_type=picking_type, company_id=company_id, bom_type=bom_type)

        # Performance optimization, allow usage of limit and avoid the for loop `bom.product_tmpl_id.product_variant_ids`
        try:
            if len(products) == 1:
                bom = self.search(domain, order='sequence, product_id, id', limit=1)
                if bom:
                    bom_by_product[products] = bom
                return bom_by_product
            else:
                boms = self.search(domain, order='sequence, product_id, id')
        except AccessError:
            return bom_by_product

        bom_by_product_tmpl = defaultdict(lambda: self.env['mrp.bom'])
        for bom in boms:
            if bom.product_id and (bom.product_id.product_tmpl_id not in bom_by_product_tmpl) and (bom.product_id not in bom_by_product):
                bom_by_product[bom.product_id] = bom
            elif not bom.product_id and bom.product_tmpl_id not in bom_by_product_tmpl:
                bom_by_product_tmpl[bom.product_tmpl_id] = bom

        for product in products:
            if product.product_tmpl_id in bom_by_product_tmpl and product not in bom_by_product:
                bom_by_product[product] = bom_by_product_tmpl[product.product_tmpl_id]

        return bom_by_product

    def preload_phantom_boms(self, products, picking_type, company_id):
        """
        This is a performance helper for :meth:`explode`, which traverses BoM trees depth-first
        and would otherwise issue one :meth:`_bom_find` call per component. By pre-loading the
        full reachable set of phantom BoMs before explosion, all look-ups become O(1) dict accesses
        against the shared cache. The method performs a BFS over the forest whose roots are ``products``.
        """
        if not products:
            return {}

        product_boms = {}
        current_level = products.ids
        next_level = list()
        while current_level:
            current_products = self.env['product.product'].browse(current_level)
            level_boms = self._bom_find(current_products, picking_type=picking_type, company_id=company_id, bom_type='phantom')
            product_boms.update(level_boms)
            # Set missing keys to default value
            for prod in current_products:
                product_boms.setdefault(prod, self.env['mrp.bom'])
            for bom in level_boms.values():
                for bom_line in bom.bom_line_ids:
                    if bom_line.product_id not in product_boms:  # Skip if already processed
                        next_level.append(bom_line.product_id.id)
            current_level = next_level
            next_level = list()

        return product_boms

    def explode(self, product, quantity, picking_type=False, never_attribute_values=False):
        """
            Explodes the BoM and creates two lists with all the information you need: bom_done and line_done
            Quantity describes the number of times you need the BoM: so the quantity divided by the number created by the BoM
            and converted into its UoM
        """
        if 'bom_cost_share_cache' not in self.env.context:
            self = self.with_context(bom_cost_share_cache={})  # noqa: PLW0642
        product_boms = self.env.cr.cache.get('phantom_boms_cache', {})
        product_boms.update(self.preload_phantom_boms(
            self.bom_line_ids.product_id.filtered(lambda p: p not in product_boms),
            picking_type=picking_type or self.picking_type_id,
            company_id=self.company_id.id,
        ))

        boms_done = [(self, self.env['mrp.bom.line']._prepare_bom_done_values(quantity, product, quantity, []))]
        lines_done = []
        bom_lines = [(line, product, quantity, False) for line in self.bom_line_ids]

        while bom_lines:
            current_line, current_product, current_qty, parent_line = bom_lines[0]
            bom_lines = bom_lines[1:]

            if current_line._skip_bom_line(current_product, never_attribute_values):
                continue

            line_quantity = current_qty * current_line.product_qty
            bom = product_boms.get(current_line.product_id)
            if bom:
                converted_line_quantity = current_line.uom_id._compute_quantity(
                    line_quantity / bom.product_qty, bom.uom_id, round=False
                )
                bom_lines = [(line, current_line.product_id, converted_line_quantity, current_line) for line in bom.bom_line_ids] + bom_lines
                boms_done.append((bom, current_line._prepare_bom_done_values(converted_line_quantity, current_product, quantity, boms_done)))
            else:
                # We round up here because the user expects that if he has to consume a little more, the whole UOM unit
                # should be consumed.
                line_quantity = current_line.uom_id.round(line_quantity, rounding_method='UP')
                lines_done.append((current_line, current_line._prepare_line_done_values(line_quantity, current_product, quantity, parent_line, boms_done)))

        lines_done = self._round_last_line_done(lines_done)
        return boms_done, lines_done

    def _get_exploded_bom_data(self):
        """Return the exploded BoM lines IDs in hierarchy order and SubAssembly(Sub BoMs) count.
        """
        exploded_bom_line_ids = []
        subassembly_count = 0

        def _traverse_bom_line(bom_line):
            nonlocal subassembly_count
            exploded_bom_line_ids.append(bom_line.id)
            if bom_line.child_bom_id:
                subassembly_count += 1
                for child_line in bom_line.child_line_ids:
                    _traverse_bom_line(child_line)

        for bom_line in self.bom_line_ids:
            _traverse_bom_line(bom_line)

        return exploded_bom_line_ids, subassembly_count

    @api.model
    def _round_last_line_done(self, lines_done):
        return lines_done

    @api.model
    def get_import_templates(self):
        return [{
            'label': _('Template for Bills of Materials'),
            'template': '/mrp/static/xls/mrp_bom.xls'
        }]

    def _set_outdated_bom_in_productions(self, skip_bom_outdated_unmark=False):
        if not self:
            return
        # Searches for MOs using these BoMs to notify them that their BoM has been updated.
        list_of_domain_by_bom = []
        list_of_domain_by_bom_to_unmark = []
        for bom in self:
            if bom.product_id:
                domain_by_products = Domain('product_id', '=', bom.product_id.id)
            else:
                domain_by_products = Domain('product_id', 'in', bom.product_tmpl_id.product_variant_ids.ids)
            domain_for_committed_mo = Domain('state', 'in', ['confirmed', 'progress', 'to_close', 'done']) & domain_by_products
            domain_by_states = Domain('state', 'in', ['draft', 'cancel']) | domain_for_committed_mo
            list_of_domain_by_bom.append(Domain('bom_id', '=', bom.id) & domain_by_states)
        productions = self.env['mrp.production'].search(Domain.OR(list_of_domain_by_bom))
        if productions:
            productions.is_outdated_bom = True
        # Manually sets the MO's bom to not outdated if product or its variant is changed.
        if not skip_bom_outdated_unmark:
            for bom in self:
                template_domain = [('state', 'in', ['confirmed', 'progress', 'to_close', 'done']), ('is_outdated_bom', '=', True), ('bom_id', '=', bom.id)]
                if bom.product_id:
                    template_domain.append(('product_id', '!=', bom.product_id.id))
                else:
                    template_domain.append(('product_tmpl_id', '!=', bom.product_tmpl_id.id))
                list_of_domain_by_bom_to_unmark.append(template_domain)
            if list_of_domain_by_bom_to_unmark:
                self.env['mrp.production'].search(Domain.OR(list_of_domain_by_bom_to_unmark)).write({'is_outdated_bom': False})

    def _update_order_line_info(self, *args, **kwargs):
        # for adding/removing products on boms using Catalog
        res = super()._update_order_line_info(*args, **kwargs)
        self._set_outdated_bom_in_productions()
        return res

    @api.model
    def _skip_for_no_variant(self, product, bom_attribule_values, never_attribute_values=False):
        """ Controls if a Component/Operation/Byproduct line should be skipped based on the 'no_variant' attributes
            Cases:
                - no_variant:
                    1. attribute present on the line
                        => Every attribute on the line must have at least one of its values match with a value passed as args.
                    2. attribute not present on the line
                        => valid if the line has no attribute value selected for that attribute
                - always and dynamic: match_all_variant_values()
        """
        no_variant_bom_attribute_values = bom_attribule_values.filtered(lambda av: av.attribute_id.create_variant == 'no_variant')

        # Attributes create_variant 'always' and 'dynamic'
        other_attribute_valid = product._match_all_variant_values(bom_attribule_values - no_variant_bom_attribute_values)

        # If there are no never attribute values on the line => 'always' and 'dynamic'
        if not no_variant_bom_attribute_values:
            return not other_attribute_valid

        # Or if there are never attribute on the line values but no value is passed => impossible to match
        if not never_attribute_values:
            return True

        # Check that every no-variant attribute on the bom line has a matching value.
        never_attribute_valid = len((no_variant_bom_attribute_values & never_attribute_values._origin).attribute_id) == len(no_variant_bom_attribute_values.attribute_id)

        # If all the attributes values on the line are accounted for, it should not be skipped.
        return not (other_attribute_valid and never_attribute_valid)

    # -------------------------------------------------------------------------
    # REPLENISHMENT WIZARD
    # -------------------------------------------------------------------------

    def _compute_show_set_bom_button(self):
        self.show_set_bom_button = True
        orderpoint_id = self.env.context.get('orderpoint_id', self.env.context.get('default_orderpoint_id'))
        if orderpoint_id:
            orderpoint = self.env['stock.warehouse.orderpoint'].browse(orderpoint_id)
            self.filtered(
                lambda s: s.id == orderpoint.bom_id.id
            ).show_set_bom_button = False

    def action_set_bom_on_orderpoint(self):
        self.ensure_one()
        orderpoint_id = self.env.context.get('orderpoint_id')
        if not orderpoint_id:
            return
        orderpoint = self.env['stock.warehouse.orderpoint'].browse(orderpoint_id)
        if 'manufacture' not in orderpoint.route_id.rule_ids.mapped('action'):
            domain = Domain.AND([
                [('action', '=', 'manufacture')],
                Domain.OR([
                    [('company_id', '=', orderpoint.company_id.id)],
                    [('company_id', '=', False)],
                ]),
            ])
            orderpoint.route_id = self.env['stock.rule'].search(domain, limit=1).route_id.id
        orderpoint.bom_id = self
        bom_qty = self.uom_id._compute_quantity(self.product_qty, orderpoint.product_id.uom_id)
        if orderpoint.qty_to_order < bom_qty:
            orderpoint.qty_to_order = bom_qty
        return orderpoint.action_stock_replenishment_info()

    def action_open_operation_form(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'mrp.routing.workcenter',
            'context': {
                'default_bom_id': self.id,
                'search_default_bom_id': self.id,
                'bom_id_invisible': True,
            },
        }

    def action_copy_existing_operations(self):
        self.ensure_one()
        return self.env['mrp.routing.workcenter'].with_context(bom_id=self.id).copy_existing_operations()

    def can_load_samples(self):
        return self.sudo().env['mrp.bom'].search_count([]) == 0

    def action_load_samples(self):
        if not self.can_load_samples():
            raise UserError(_('Unable to load samples when you already have existing bills of materials'))
        self._load_sample_bom()

    def _load_sample_bom(self):
        def file_read(path: str) -> BinaryBytes:
            with file_open(path, 'rb') as f:
                return BinaryBytes(f.read())

        unit = self.env.ref('uom.product_uom_unit')
        products = [{'xml_id': xmlid, 'noupdate': True, 'values': {
            'name': name,
            'is_storable': True,
            'tracking': tracking,
            'uom_id': unit.id,
            'description': desc,
            'default_code': code,
            'barcode': barcode,
            'image_1920': file_read(img),
        }} for (xmlid, name, tracking, desc, code, barcode, img) in (
            (
                'product.product_product_27',
                'Drawer',
                False,
                'Drawer with two routing possiblities',
                'FURN_8855',
                False,
                'product/static/img/product_product_27-image.jpg',
            ),
            (
                'mrp.product_product_drawer_drawer',
                'Drawer Black',
                'lot',
                'Drawer on casters for great usability.',
                'FURN_2100',
                '601647855646',
                'mrp/static/img/product_product_drawer_black.png',
            ),
            (
                'mrp.product_product_drawer_case',
                'Drawer Case Black',
                'lot',
                False,
                'FURN_5623',
                '601647855647',
                'mrp/static/img/product_product_drawer_case_black.png',
            ),
        )]
        drawer, drawer_black, drawer_case = self.env['product.product']._load_records(products, True)

        bom = self.env['mrp.bom']._load_records([{'xml_id': 'mrp.mrp_bom_drawer_rout', 'noupdate': True, 'values': {
            'product_tmpl_id': drawer.product_tmpl_id.id,
            'uom_id': unit.id,
            'sequence': 2,
            'code': 'SEC-ASSEM',
        }}], True)

        operation = False
        if self.env.user.has_group('mrp.group_mrp_routings'):
            assembly, drill = self.env['mrp.workcenter']._load_sample_workcenter()
            operation = self.env['mrp.routing.workcenter']._load_records([{'xml_id': xmlid, 'noupdate': True, 'values': {
                'bom_id': bom.id,
                'workcenter_id': wc.id,
                'name': name,
                'time_cycle_manual': time,
                'sequence': seq,
            }} for (xmlid, wc, name, time, seq) in (
                ('mrp.mrp_routing_workcenter_4', drill, 'Packing', 30, 5),
                ('mrp.mrp_routing_workcenter_3', assembly, 'Testing', 60, 10),
                ('mrp.mrp_routing_workcenter_1', assembly, 'Long time assembly', 180, 15),
            )], True)[0].id

        bom_lines = [{'xml_id': xmlid, 'noupdate': True, 'values': {
            'product_id': prod,
            'product_qty': 1,
            'uom_id': unit.id,
            'sequence': seq,
            'bom_id': bom.id,
            'operation_id': operation,
        }} for (xmlid, prod, seq) in (
            ('mrp.mrp_bom_drawer_rout_line_1', drawer_black.id, 1),
            ('mrp.mrp_bom_drawer_rout_line_2', drawer_case.id, 2),
        )]
        return self.env['mrp.bom.line']._load_records(bom_lines, True)


class MrpBomLine(models.Model):
    _name = 'mrp.bom.line'
    _order = "sequence, id"
    _rec_name = "product_id"
    _description = 'Bill of Material Line'
    _check_company_auto = True
    _inherit = ["product.catalog.line.mixin"]

    def _default_uom_id(self):
        return self.env['uom.uom'].search([], limit=1, order='id').id

    product_id = fields.Many2one('product.product', 'Component', required=True, check_company=True, index=True, ui_domain="[('type', 'in', ['consu', 'service'])]")
    product_tmpl_id = fields.Many2one('product.template', 'Product Template', related='product_id.product_tmpl_id', store=True, index=True)
    company_id = fields.Many2one(
        related='bom_id.company_id', store=True, index=True, readonly=True)
    product_qty = fields.Float(
        'Quantity', default=1.0,
        digits='Product Unit', required=True)
    uom_id = fields.Many2one(
        'uom.uom', 'Unit',
        default=_default_uom_id, required=True)
    sequence = fields.Integer(
        'Sequence', default=1,
        help="Gives the sequence order when displaying.")
    bom_id = fields.Many2one(
        'mrp.bom', 'Parent BoM',
        index=True, ondelete='cascade', required=True)
    parent_product_tmpl_id = fields.Many2one('product.template', 'Parent Product Template', related='bom_id.product_tmpl_id')
    possible_bom_product_template_attribute_value_ids = fields.Many2many(related='bom_id.possible_product_template_attribute_value_ids')
    bom_product_template_attribute_value_ids = fields.Many2many(
        'product.template.attribute.value', string="Apply on Variants", ondelete='restrict',
        ui_domain="[('id', 'in', possible_bom_product_template_attribute_value_ids)]",
        help="BOM Product Variants needed to apply this line.")
    allowed_operation_ids = fields.One2many('mrp.routing.workcenter', related='bom_id.operation_ids')
    operation_id = fields.Many2one(
        'mrp.routing.workcenter', 'Consumed in Operation', check_company=True,
        ui_domain="[('id', 'in', allowed_operation_ids)]",
        help="The operation where the components are consumed, or the finished products created.")
    child_bom_id = fields.Many2one(
        'mrp.bom', 'Sub BoM', compute='_compute_child_bom_id')
    child_line_ids = fields.One2many(
        'mrp.bom.line', string="BOM lines of the referred bom",
        compute='_compute_child_line_ids')
    tracking = fields.Selection(related='product_id.tracking')
    bom_code = fields.Char(related='bom_id.code')
    bom_type = fields.Selection(related='bom_id.type')
    bom_product_tmpl_id = fields.Many2one(related='bom_id.product_tmpl_id')
    expected_scrap_percentage = fields.Float(
        string="Expected Scrap (%)", digits=(16, 2), default=0.0,
        help="Percentage of this component expected to be lost as scrap during production."
    )
    gross_product_qty = fields.Float('Gross Quantity', digits='Product Unit', compute="_compute_gross_product_qty", store=True)

    _bom_qty_zero = models.Constraint(
        'CHECK (product_qty>=0)',
        'All product quantities must be greater or equal to 0.\nLines with 0 quantities can be used as optional lines. \nYou should install the mrp_byproduct module if you want to manage extra products on BoMs!',
    )
    _expected_scrap_percentage_range = models.Constraint(
        'CHECK (expected_scrap_percentage >= 0 AND expected_scrap_percentage < 100)',
        'The expected scrap percentage must be between 0 and 100 (excluded).',
    )

    @api.depends('product_id', 'bom_id')
    def _compute_child_bom_id(self):
        products = self.product_id
        bom_by_product = self.env['mrp.bom']._bom_find(products)
        for line in self:
            if not line.product_id:
                line.child_bom_id = False
            else:
                line.child_bom_id = bom_by_product.get(line.product_id, False)

    @api.depends('child_bom_id')
    def _compute_child_line_ids(self):
        """ If the BOM line refers to a BOM, return the ids of the child BOM lines """
        for line in self:
            child_lines = line.child_bom_id.bom_line_ids.filtered(lambda child: not child._skip_bom_line(line.product_id))
            line.child_line_ids = child_lines.ids or False

    @api.depends('product_qty', 'expected_scrap_percentage')
    def _compute_gross_product_qty(self):
        for line in self:
            line.gross_product_qty = line._get_qty_with_expected_scrap(line.product_qty)

    def _get_qty_with_expected_scrap(self, qty):
        """
        Return the gross quantity to consume so that `product_qty` is still
        available once the expected scrap is lost:  `product_qty` / (1 - scrap%).
        e.g. 10 units with 20% of expected scrap -> 12.5 units gross quantity.
        """
        self.ensure_one()
        return self.uom_id.round(qty / (1 - (self.expected_scrap_percentage or 0) / 100))

    def _get_expected_scrap_qty(self, gross_qty, uom=None):
        """
        Return the part of `gross_product_qty` expected to be scrapped,
        e.g. 2.5 for a gross quantity of 12.5 with 20% of scrap.
        """
        self.ensure_one()
        return (uom or self.uom_id).round(gross_qty * (self.expected_scrap_percentage or 0) / 100)

    @api.depends('product_qty', 'expected_scrap_percentage')
    def _compute_gross_product_qty(self):
        for line in self:
            line.gross_product_qty = line._get_qty_with_expected_scrap(line.product_qty)

    def _get_qty_with_expected_scrap(self, qty):
        """
        Return the gross quantity to consume so that `product_qty` is still
        available once the expected scrap is lost:  `product_qty` / (1 - scrap%).
        e.g. 10 units with 20% of expected scrap -> 12.5 units gross quantity.
        """
        self.ensure_one()
        return self.uom_id.round(qty / (1 - (self.expected_scrap_percentage or 0) / 100))

    def _get_expected_scrap_qty(self, gross_qty, uom=None):
        """
        Return the part of `gross_product_qty` expected to be scrapped,
        e.g. 2.5 for a gross quantity of 12.5 with 20% of scrap.
        """
        self.ensure_one()
        return (uom or self.uom_id).round(gross_qty * (self.expected_scrap_percentage or 0) / 100)

    @api.constrains('bom_product_template_attribute_value_ids')
    def _check_bom_product_template_attribute_value_ids(self):
        errors = defaultdict(set)
        for record in self:
            invalid_variants = [v.name for v in record.bom_product_template_attribute_value_ids if v not in record.possible_bom_product_template_attribute_value_ids]
            if invalid_variants:
                errors[record.bom_product_tmpl_id.name].update(invalid_variants)
        if errors:
            error_lines = '\n\t'.join((f'{p}: {', '.join(v)}' for p, v in errors.items()))
            raise ValidationError(_('Some product have invalid variants.\n\t%(error_message)s', error_message=error_lines))

    @api.onchange('product_id')
    def onchange_product_id(self):
        if self.product_id:
            self.uom_id = self.product_id.uom_id.id

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'product_id' in values and 'uom_id' not in values:
                values['uom_id'] = self.env['product.product'].browse(values['product_id']).uom_id.id
        return super(MrpBomLine, self).create(vals_list)

    def write(self, vals):
        res = super().write(vals)
        if 'product_id' in vals:
            self.bom_id._check_bom_cycle()
        self.bom_id._set_outdated_bom_in_productions()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_and_update_outdated_bom(self):
        self.bom_id._set_outdated_bom_in_productions()

    @api.model
    def search_fetch(self, domain, field_names=None, offset=0, limit=None, order=None):
        bom_lines = super().search_fetch(domain, field_names, offset, limit, order)
        if not order and (forced_order_ids := self.env.context.get('forced_order_ids')):
            # preserve the exploded lines in the proper hierarchy order.
            bom_line_ids = set(bom_lines.ids)
            # when user search for a component we need to filter the forced_order_ids otherwise it will return all lines.
            filtered_forced_order_ids = [bom_line_id for bom_line_id in forced_order_ids if bom_line_id in bom_line_ids]
            return self.browse(filtered_forced_order_ids)
        return bom_lines

    def _skip_bom_line(self, product, never_attribute_values=False):
        """ Control if a BoM line should be produced, can be inherited to add custom control.
            cases:
                - no_variant:
                    1. attribute present on the line
                        => need to be at least one attribute value matching between the one passed as args and the ones one the line
                    2. attribute not present on the line
                        => valid if the line has no attribute value selected for that attribute
                - always and dynamic: match_all_variant_values()
        """
        self.ensure_one()
        if not product or product._name == 'product.template':
            return False

        return self.env['mrp.bom']._skip_for_no_variant(product, self.bom_product_template_attribute_value_ids, never_attribute_values)

    def action_open_parent_bom(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mrp.bom',
            'res_id': self.bom_id.id,
            'view_mode': 'form',
        }

    def action_open_product(self):
        self.ensure_one()
        ctx = dict(self.env.context)
        ctx['forced_order_ids'] = False  # to avoid duplicate BoM lines while opening the BoM form view again.
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'product.product',
            'res_id': self.product_id.id,
            'view_mode': 'form',
            'context': ctx,
        }

    # -------------------------------------------------------------------------
    # CATALOG
    # -------------------------------------------------------------------------

    def action_add_from_catalog(self):
        bom = self.env['mrp.bom'].browse(self.env.context.get('order_id'))
        return bom.with_context(child_field='bom_line_ids').action_add_from_catalog()

    def _get_quantity_field(self) -> str:
        return "product_qty"

    def _get_product_uom_field(self) -> str:
        return "uom_id"

    def _prepare_bom_done_values(self, quantity, product, original_quantity, boms_done):
        return {'qty': quantity, 'product': product, 'original_qty': original_quantity, 'parent_line': self, 'operation': self._get_exploded_operation(boms_done)}

    def _prepare_line_done_values(self, quantity, product, original_quantity, parent_line, boms_done):
        return {'qty': quantity, 'product': product, 'original_qty': original_quantity, 'parent_line': parent_line, 'operation': self._get_exploded_operation(boms_done)}

    def _get_exploded_operation(self, boms_done):
        if not self:
            return self.env['mrp.routing.workcenter']
        self.ensure_one()
        # propagate the operation of a kit line to its components, sub-kits included
        return self.operation_id or next((vals['operation'] for bom, vals in reversed(boms_done) if bom == self.bom_id), self.env['mrp.routing.workcenter'])


class MrpBomByproduct(models.Model):
    _name = 'mrp.bom.byproduct'
    _description = 'Byproduct'
    _rec_name = "product_id"
    _check_company_auto = True
    _inherit = ["product.catalog.line.mixin"]
    _order = 'sequence, id'

    product_id = fields.Many2one('product.product', 'By-product', required=True, check_company=True)
    company_id = fields.Many2one(related='bom_id.company_id', store=True, index=True, readonly=True)
    product_qty = fields.Float(
        'Quantity',
        default=1.0, digits='Product Unit', required=True)
    uom_id = fields.Many2one('uom.uom', 'Unit', required=True,
                                     compute="_compute_uom_id", store=True, readonly=False, precompute=True)
    bom_id = fields.Many2one('mrp.bom', 'BoM', ondelete='cascade', index=True)
    allowed_operation_ids = fields.One2many('mrp.routing.workcenter', related='bom_id.operation_ids')
    operation_id = fields.Many2one(
        'mrp.routing.workcenter', 'Produced in Operation', check_company=True,
        ui_domain="[('id', 'in', allowed_operation_ids)]")
    possible_bom_product_template_attribute_value_ids = fields.Many2many(related='bom_id.possible_product_template_attribute_value_ids')
    bom_product_template_attribute_value_ids = fields.Many2many(
        'product.template.attribute.value', string="Apply on Variants", ondelete='restrict',
        ui_domain="[('id', 'in', possible_bom_product_template_attribute_value_ids)]",
        help="BOM Product Variants needed to apply this line.")
    sequence = fields.Integer("Sequence")
    cost_share = fields.Float(
        "Cost Share (%)", digits=(5, 2),  # decimal = 2 is important for rounding calculations!!
        help="The percentage of the final production cost for this by-product line (divided between the quantity produced)."
             "The total of all by-products' cost share must be less than or equal to 100.")

    @api.depends('product_id')
    def _compute_uom_id(self):
        """ Changes UoM if product_id changes. """
        for record in self:
            record.uom_id = record.product_id.uom_id.id

    def _skip_byproduct_line(self, product, never_attribute_values=False):
        """ Control if a byproduct line should be produced, can be inherited to add
        custom control.
        """
        self.ensure_one()
        if not product or product._name == 'product.template':
            return False

        return self.env['mrp.bom']._skip_for_no_variant(product, self.bom_product_template_attribute_value_ids, never_attribute_values)

    # -------------------------------------------------------------------------
    # CATALOG
    # -------------------------------------------------------------------------

    def action_add_from_catalog(self):
        bom = self.env['mrp.bom'].browse(self.env.context.get('order_id'))
        return bom.with_context(child_field='byproduct_ids').action_add_from_catalog()

    def _get_quantity_field(self) -> str:
        return "product_qty"

    def _get_product_uom_field(self) -> str:
        return "uom_id"
