# Part of Odoo. See LICENSE file for full copyright and licensing details.

import itertools
import logging

from collections import defaultdict
from copy import deepcopy

from odoo import _, api, Command, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import groupby
from odoo.tools.image import is_image_size_above
from odoo.tools.sql import SQL

_logger = logging.getLogger(__name__)
PRICE_CONTEXT_KEYS = ['pricelist', 'quantity', 'uom', 'date']


class ProductTemplate(models.Model):
    _name = 'product.template'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _description = "Product"
    _explanation = "The abstract base representation of a product. It defines the generic properties (name, category, price) that apply to all its variants. If a product has no variations (like size/color), this acts as the main product record."
    _order = "is_favorite desc, name, id"
    _check_company_auto = True
    _check_company_domain = models.check_company_domain_parent_of

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if 'uom_id' in fields and not res.get('uom_id'):
            clean_ctxt = dict(self.env.context)
            clean_ctxt.pop('default_uom_id', None)
            # Since uom is required, always fallback on a default (if any) even when the context
            # gives an empty default value.
            res['uom_id'] = self.with_context(clean_ctxt).default_get(['uom_id']).get('uom_id', False)
        return res

    @api.ormcache()
    def _default_uom_id(self):
        # Deletion forbidden (at least through unlink)
        return self.env.ref('uom.product_uom_unit')

    def _read_group_categ_id(self, categories, domain):
        category_ids = self.env.context.get('default_categ_id')
        if not category_ids and self.env.context.get('group_expand'):
            category_ids = categories.sudo()._search([], order=categories._order)
        return categories.browse(category_ids)

    def _domain_pricelist_rule_ids(self):
        return (
            (Domain('pricelist_id', '=', False) | Domain('pricelist_id.active', '=', True))
            & (
                Domain('product_tmpl_id.active', '=', False)
                | Domain('product_id', '=', False)
                | Domain('product_id.active', '=', True)
            )
        )

    @api.model
    def _domain_fixed_pricelist_rule_ids(self):
        return self._domain_pricelist_rule_ids() & Domain('compute_price', '=', 'fixed')

    name = fields.Char('Name', index='trigram', required=True, translate=True)
    sequence = fields.Integer('Sequence', default=1, help='Gives the sequence order when displaying a product list')
    description = fields.Html(
        'Description', translate=True)
    description_purchase = fields.Text(
        'Purchase Description', translate=True)
    description_sale = fields.Text(
        'Sales Description', translate=True,
        help="A description of the Product that you want to communicate to your customers. "
             "This description will be copied to every Sales Order, Delivery Order and Customer Invoice/Credit Note")
    type = fields.Selection(
        string="Product Type",
        help="Goods are tangible materials and merchandise you provide.\n"
             "A service is a non-material product you provide.",
        selection=[
            ('consu', "Goods"),
            ('service', "Service"),
            ('combo', "Combo"),
        ],
        required=True,
        default='consu',
    )
    combo_ids = fields.Many2many(
        string="Combo Choices",
        comodel_name='product.combo',
        check_company=True,
    )
    service_tracking = fields.Selection(selection=[
            ('no', 'Nothing'),
        ],
        string="Create on Order",
        default="no",
        compute="_compute_service_tracking",
        required=True,
        store=True,
        readonly=False,
    )
    categ_id = fields.Many2one(
        string="Product Category",
        comodel_name='product.category',
        group_expand='_read_group_categ_id',
        index='btree_not_null',
        tracking=True,
        check_company=True,
    )

    currency_id = fields.Many2one(
        'res.currency', 'Currency',
        compute='_compute_currency_id',
        compute_sql='_compute_sql_currency_id',
        compute_sudo=True,
    )
    cost_currency_id = fields.Many2one(
        'res.currency', 'Cost Currency',
        compute='_compute_cost_currency_id',
        compute_sql='_compute_sql_cost_currency_id',
        compute_sudo=True,
    )

    # list_price: catalog price, user defined
    list_price = fields.Float(
        'Sales Price', default=1.0,
        min_display_digits='Product Price',
        tracking=True,
        help="Price at which the product is sold to customers.",
    )
    standard_price = fields.Float(
        'Cost', compute='_compute_standard_price',
        inverse='_set_standard_price', search='_search_standard_price',
        min_display_digits='Product Price', groups="base.group_user",
        help="""Value of the product (automatically computed in AVCO).
        Used to value the product when the purchase cost is not known (e.g. inventory adjustment).
        Used to compute margins on sale orders.""")

    is_storable = fields.Boolean(
        'Track Inventory', store=True, compute='_compute_is_storable', readonly=False,
        default=False, precompute=True, tracking=True,
        help='A storable product is a product for which you manage stock.')
    qty_available = fields.Float(
        'Quantity On Hand', compute='_compute_quantities', search='_search_qty_available',
        inverse='_set_qty_available', compute_sudo=False, digits='Product Unit')
    virtual_available = fields.Float(
        'Forecasted Quantity', compute='_compute_quantities', search='_search_virtual_available',
        compute_sudo=False, digits='Product Unit')
    incoming_qty = fields.Float(
        'Incoming', compute='_compute_quantities', search='_search_incoming_qty',
        compute_sudo=False, digits='Product Unit')
    outgoing_qty = fields.Float(
        'Outgoing', compute='_compute_quantities', search='_search_outgoing_qty',
        compute_sudo=False, digits='Product Unit')
    free_qty = fields.Float(
        'Free To Use', compute='_compute_quantities', compute_sudo=False, digits='Product Unit',
        help="Quantity on hand minus outgoing quantity.")
    volume = fields.Float(
        'Volume', compute='_compute_volume', inverse='_set_volume', digits='Volume', store=True)
    volume_uom_name = fields.Char(string='Volume unit of measure label', compute='_compute_volume_uom_name')
    weight = fields.Float(
        'Weight', compute='_compute_weight', digits='Stock Weight',
        inverse='_set_weight', store=True)
    weight_uom_name = fields.Char(string='Weight unit of measure label', compute='_compute_weight_uom_name')

    sale_ok = fields.Boolean('Sales', default=True)
    purchase_ok = fields.Boolean('Purchase', default=True, compute='_compute_purchase_ok', store=True, readonly=False)
    uom_id = fields.Many2one(
        'uom.uom', 'Unit', tracking=True,
        default=_default_uom_id, required=True, index=True,
        help="Default unit of measure used for all stock operations.")
    uom_ids = fields.Many2many('uom.uom', string='Packagings', help="Additional packagings for this product which can be used for sales", ui_domain="[('id', '!=', uom_id)]")
    uom_name = fields.Char(string='Unit Name', related='uom_id.name', readonly=True)
    company_id = fields.Many2one(
        'res.company', 'Company', index=True)
    seller_ids = fields.One2many('product.supplierinfo', 'product_tmpl_id', 'Vendors')
    variant_seller_ids = fields.One2many('product.supplierinfo', 'product_tmpl_id')

    active = fields.Boolean('Active', default=True, help="If unchecked, it will allow you to hide the product without removing it.")
    color = fields.Integer('Color Index')

    is_product_variant = fields.Boolean(string='Is a product variant', compute='_compute_is_product_variant')
    attribute_line_ids = fields.One2many('product.template.attribute.line', 'product_tmpl_id', 'Product Attributes', copy=True)

    valid_product_template_attribute_line_ids = fields.Many2many('product.template.attribute.line',
        compute="_compute_valid_product_template_attribute_line_ids", string='Valid Product Attribute Lines')

    import_attribute_values = fields.Char(
        string='Product Values',
        compute='_compute_import_attribute_values',
        inverse='_inverse_import_attribute_values',
        store=False, copy=False)

    product_variant_ids = fields.One2many('product.product', 'product_tmpl_id', 'Products', ui_required=True)
    # performance: product_variant_id provides prefetching on the first product variant only
    product_variant_id = fields.Many2one('product.product', 'Product', compute='_compute_product_variant_id')

    product_variant_count = fields.Integer(
        '# Product Variants', compute='_compute_product_variant_count')

    show_qty_update_button = fields.Boolean(compute='_compute_show_qty_update_button')

    # related to display product product information if is_product_variant
    barcode = fields.Char(
        string="Barcode",
        compute="_compute_barcode",
        inverse="_set_barcode",
        store=True,
    )
    default_code = fields.Char(
        'Internal Reference', compute='_compute_default_code',
        inverse='_set_default_code', store=True)

    pricelist_rule_ids = fields.One2many(
        string="Pricelist Rules",
        comodel_name="product.pricelist.item",
        inverse_name="product_tmpl_id",
        domain=_domain_pricelist_rule_ids,
    )
    fixed_pricelist_rule_ids = fields.One2many(
        comodel_name="product.pricelist.item",
        inverse_name="product_tmpl_id",
        domain=_domain_fixed_pricelist_rule_ids,
        copy=False,
    )

    product_document_ids = fields.One2many(
        string="Documents",
        comodel_name='product.document',
        inverse_name='res_id',
        domain=lambda self: [('res_model', '=', self._name)])
    product_document_count = fields.Integer(
        string="Documents Count", compute='_compute_product_document_count')

    can_image_1024_be_zoomed = fields.Boolean("Can Image 1024 be zoomed", compute='_compute_can_image_1024_be_zoomed', store=True)
    has_configurable_attributes = fields.Boolean("Is a configurable product", compute='_compute_has_configurable_attributes', store=True)

    is_dynamically_created = fields.Boolean("Is Dynamically Created", compute='_compute_is_dynamically_created')

    product_tooltip = fields.Char(compute='_compute_product_tooltip')

    is_favorite = fields.Boolean(string="Favorite")
    _is_favorite_index = models.Index("(is_favorite) WHERE is_favorite IS TRUE")

    product_tag_ids = fields.Many2many(
        string="Tags", comodel_name='product.tag', relation='product_tag_product_template_rel'
    )
    # Properties
    product_properties = fields.Properties('Properties', definition='categ_id.product_properties_definition', copy=True)

    # UI
    show_sales_price_page = fields.Boolean(compute='_compute_show_sales_price_page')

    base_unit_count = fields.Float(
        string="Reference Unit",
        help="Display base unit price. Set to 0 to hide it for this product.",
        compute='_compute_base_unit_count',
        inverse='_set_base_unit_count',
        store=True,
        required=True,
        default=0,
        # Force NUMERIC with unlimited precision, as for `uom.uom.relative_factor`,
        # to support very small ratios, e.g. one unit in a box of 10000.
        digits=0,
    )
    base_unit_id = fields.Many2one(
        string="Custom Unit of Measure",
        help="Define a custom unit to display in the price per unit of measure field.",
        comodel_name='product.base.unit',
        compute='_compute_base_unit_id',
        inverse='_set_base_unit_id',
        store=True,
    )
    base_unit_price = fields.Monetary(string="Price Per Unit", compute="_compute_base_unit_price")
    base_unit_name = fields.Char(
        compute='_compute_base_unit_name',
        help="Displays the custom unit for the products if defined or the selected unit of measure"
            " otherwise.",
    )

    @api.depends('type')
    def _compute_service_tracking(self):
        self.filtered(lambda product: product.type != 'service').service_tracking = 'no'

    def _compute_purchase_ok(self):
        pass

    def _compute_product_document_count(self):
        for template in self:
            template.product_document_count = template.env['product.document'].search_count(
                template._get_product_document_domain()
            )

    @api.depends('image_1920', 'image_1024')
    def _compute_can_image_1024_be_zoomed(self):
        for template in self:
            template.can_image_1024_be_zoomed = template.image_1920 and is_image_size_above(template.image_1920, template.image_1024)

    @api.depends(
        'attribute_line_ids',
        'attribute_line_ids.value_ids',
        'attribute_line_ids.attribute_id.create_variant',
        'attribute_line_ids.attribute_id.display_type',
        'attribute_line_ids.value_ids.is_custom',
    )
    def _compute_has_configurable_attributes(self):
        """A product is considered configurable if:
        - It has dynamic attributes
        - It has any attribute line with at least 2 attribute values configured
        - It has multi-checkbox display type
        - It has at least one custom attribute value
        """
        for product in self:
            product.has_configurable_attributes = (
                product.has_dynamic_attributes() or any(
                    ptal._is_configurable()
                    for ptal in product.attribute_line_ids
                )
            )

    @api.depends('attribute_line_ids.attribute_id')
    def _compute_is_dynamically_created(self):
        for template in self:
            template.is_dynamically_created = any(
                line.attribute_id.create_variant == 'dynamic'
                for line in template.attribute_line_ids
            )

    @api.depends('product_variant_ids')
    def _compute_product_variant_id(self):
        for p in self:
            p.product_variant_id = p.product_variant_ids[:1].id

    def _get_barcodes_by_company(self):
        return [
            (company_id, [t.barcode for t in templates if t.barcode])
            for company_id, templates in groupby(self, lambda t: t.company_id.id)
        ]

    def _get_barcode_search_domain(self, barcodes_within_company, company_id):
        domain = [('barcode', 'in', barcodes_within_company)]
        if company_id:
            domain.append(('company_id', 'in', (False, company_id)))
        return domain

    def _check_duplicated_template_barcodes(self, barcodes_within_company, company_id):
        """Check that no two *templates* share the same barcode."""
        domain = self._get_barcode_search_domain(barcodes_within_company, company_id)
        templates_by_barcode = self.sudo()._read_group(
            domain, ['barcode'], ['id:recordset'], having=[('__count', '>', 1)],
        )

        duplicates_as_str = "\n".join(
            self.env['product.product']._build_duplicate_barcode_error_string(
                barcode, ((duplicate_templates - self) or duplicate_templates)._filtered_access('read')
            )
            for barcode, duplicate_templates in templates_by_barcode
        )

        if duplicates_as_str:
            duplicates_as_str += "\n\n" + self.env['product.product']._build_duplicate_barcode_error_note()
            raise ValidationError(_("Barcode(s) already assigned:\n\n%s", duplicates_as_str))

    def _check_duplicated_variant_barcodes(self, barcodes_within_company, company_id):
        """Check that no *variant* shares this template's barcode, unless it is the
        template's own mirrored variant.

        Only the mirrored variant of a *single-variant* template is excluded: that's the
        one case where `barcode` is intentionally identical on both records, kept in sync
        by `_compute_barcode`/`_set_barcode`. As soon as a template has several variants,
        its `barcode` is independent, manually-set data, so one of its own variants sharing
        that barcode is a genuine duplicate and must still be reported.
        """
        domain = Domain(self._get_barcode_search_domain(barcodes_within_company, company_id))
        mirrored_variant_ids = self.filtered(
            lambda template: len(template.product_variant_ids) == 1
        ).product_variant_id.ids
        domain &= Domain('id', 'not in', mirrored_variant_ids)

        variants_by_barcode = self.env['product.product'].sudo()._read_group(
            domain, ['barcode'], ['id:recordset'],
        )

        duplicates_as_str = "\n".join(
            self.env['product.product']._build_duplicate_barcode_error_string(barcode, duplicate_variants._filtered_access('read'))
            for barcode, duplicate_variants in variants_by_barcode
        )

        if duplicates_as_str:
            duplicates_as_str += "\n\n" + self.env['product.product']._build_duplicate_barcode_error_note()
            raise ValidationError(_("Barcode(s) already assigned:\n\n%s", duplicates_as_str))

    def _check_barcode_uniqueness(self):
        """Called explicitly from create()/write() when 'barcode' or 'company_id'
        is touched.
        """
        if self.env.context.get('skip_barcode_uniqueness_check'):
            return
        # Barcodes should only be unique within a company
        self_ctx = self.with_context(skip_preprocess_gs1=True, skip_barcode_uniqueness_check=True)
        self_ctx.flush_model()
        self_ctx.env['product.product'].flush_model()
        for company_id, barcodes_within_company in self_ctx._get_barcodes_by_company():
            self_ctx._check_duplicated_template_barcodes(barcodes_within_company, company_id)
            self_ctx._check_duplicated_variant_barcodes(barcodes_within_company, company_id)

    @api.depends('company_id')
    def _compute_currency_id(self):
        main_company = self.env['res.company']._get_main_company()
        for template in self:
            template.currency_id = template.company_id.sudo().currency_id.id or main_company.currency_id.id

    def _compute_sql_currency_id(self, table):
        main_company = self.env['res.company']._get_main_company()
        return SQL("COALESCE(%s, %s)", table.company_id.currency_id, main_company.currency_id.id)

    @api.depends('company_id')
    @api.depends_context('company')
    def _compute_cost_currency_id(self):
        env_currency_id = self.env.company.currency_id.id
        for template in self:
            template.cost_currency_id = template.company_id.sudo().currency_id.id or env_currency_id

    def _compute_sql_cost_currency_id(self, table):
        return SQL("COALESCE(%s, %s)", table.company_id.currency_id, self.env.company.currency_id.id)

    def _compute_template_field_from_variant_field(self, fname, default=False, multi_variant=False):
        """Set the value of the given field based on the template variant values.

        Equals to product_variant_ids[fname] if it's a single variant product.
        Otherwise, sets the value specified in ``default``.
        It's used to compute fields like barcode, weight, volume..

        :param str fname: name of the field to compute
            (field name must be identical between product.product & product.template models)
        :param default: default value to set when there are multiple or no variants on the template
        :param bool multi_variant: if True, set the value only when all variants share the same
            value, otherwise leave the template field unchanged.
        :return: None
        """
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template[fname] = template.product_variant_ids[fname]
            elif variant_count == 0 and self.env.context.get("active_test", True):
                # If the product has no active variants, retry without the active_test
                template_ctx = template.with_context(active_test=False)
                template_ctx._compute_template_field_from_variant_field(
                    fname, default=default, multi_variant=multi_variant
                )
            elif multi_variant:
                values = template.product_variant_ids.mapped(fname)
                if len(set(values)) == 1:
                    template[fname] = values[0]
            else:
                template[fname] = default

    def _set_product_variant_field(self, fname, update_all_variants=False):
        """Propagate the value of the given field from the templates to their unique variant(s).

        :param str fname: name of the field whose value should be propagated to the variant.
            (field name must be identical between product.product & product.template models)
        :param bool update_all_variants: if True, propagate to all variants, not just single-variant products.
        """
        for template in self:
            count = len(template.product_variant_ids)
            if count == 1 or (update_all_variants and count > 1):
                template.product_variant_ids[fname] = template[fname]
            elif count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                archived_count = len(archived_variants)
                if archived_count == 1 or (update_all_variants and archived_count > 1):
                    archived_variants[fname] = template[fname]

    @api.depends_context('company')
    @api.depends('product_variant_ids.standard_price')
    def _compute_standard_price(self):
        # Depends on force_company context because standard_price is company_dependent
        # on the product_product
        self._compute_template_field_from_variant_field('standard_price')

    def _set_standard_price(self):
        self._set_product_variant_field('standard_price')

    def _search_standard_price(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        return [('product_variant_ids.standard_price', operator, value)]

    @api.depends('type')
    def _compute_is_storable(self):
        self.filtered(lambda t: t.type != 'consu' and t.is_storable).is_storable = False

    @api.depends('product_variant_count', 'is_storable')
    def _compute_show_qty_update_button(self):
        for product in self:
            product.show_qty_update_button = product.product_variant_count > 1

    def _compute_quantities(self):
        res = self._compute_quantities_dict()
        fields = ['qty_available', 'virtual_available', 'incoming_qty', 'outgoing_qty', 'free_qty']
        for template in self:
            for field in fields:
                template[field] = res[template.id][field]

    def _compute_quantities_dict(self):
        quantities_fields = ['qty_available', 'virtual_available', 'incoming_qty', 'outgoing_qty', 'free_qty']
        variants_available = {
            p['id']: p for p in self.product_variant_ids._origin.read(quantities_fields)
        }
        prod_available = {}
        for template in self:
            prod_available[template.id] = {field: 0 for field in quantities_fields}
            for p in template.product_variant_ids._origin:
                for field in quantities_fields:
                    prod_available[template.id][field] += variants_available[p.id][field]
        return prod_available

    def _search_qty_available(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        return [('product_variant_ids.qty_available', operator, value)]

    def _set_qty_available(self):
        for template in self:
            if len(template.product_variant_ids) != 1:
                continue
            template.product_variant_ids.qty_available = template.qty_available

    def _search_incoming_qty(self, operator, value):
        return self._search_product_quantity(operator, value, 'incoming_qty')

    def _search_outgoing_qty(self, operator, value):
        return self._search_product_quantity(operator, value, 'outgoing_qty')

    def _search_virtual_available(self, operator, value):
        domain = [('virtual_available', operator, value)]
        product_variant_query = self.env['product.product']._search(domain)
        return [('product_variant_ids', 'in', product_variant_query)]

    @api.depends('product_variant_ids.volume')
    def _compute_volume(self):
        self._compute_template_field_from_variant_field('volume', multi_variant=True)

    def _set_volume(self):
        self._set_product_variant_field('volume', update_all_variants=True)

    @api.depends('product_variant_ids.weight')
    def _compute_weight(self):
        self._compute_template_field_from_variant_field('weight', multi_variant=True)

    def _set_weight(self):
        self._set_product_variant_field('weight', update_all_variants=True)

    def _compute_is_product_variant(self):
        self.is_product_variant = False

    @api.depends('product_variant_ids.barcode', 'product_variant_ids.active')
    def _compute_barcode(self):
        for template in self.filtered(lambda template: len(template.product_variant_ids) == 1):
            template.barcode = template.product_variant_ids.barcode

    def _set_barcode(self):
        for template in self:
            if len(template.product_variant_ids) == 1:
                template.product_variant_ids.barcode = template.barcode

    @api.depends('sale_ok')
    def _compute_show_sales_price_page(self):
        pricelist_active = self.env.user._has_group('product.group_product_pricelist')
        for template in self:
            template.show_sales_price_page = pricelist_active and template.sale_ok

    @api.model
    def _get_weight_uom_id_from_ir_config_parameter(self):
        """ Get the unit of measure to interpret the `weight` field. By default, we considerer
        that weights are expressed in kilograms. Users can configure to express them in pounds
        by adding an ir.config_parameter record with "product.product_weight_in_lbs" as key
        and "1" as value.
        """
        product_weight_in_lbs_param = self.env['ir.config_parameter'].sudo().get_str('product.weight_in_lbs') or '0'
        if product_weight_in_lbs_param == '1':
            return self.env.ref('uom.product_uom_lb')
        else:
            return self.env.ref('uom.product_uom_kgm')

    @api.model
    def _get_length_uom_id_from_ir_config_parameter(self):
        """ Get the unit of measure to interpret the `length`, 'width', 'height' field.
        By default, we considerer that length are expressed in millimeters. Users can configure
        to express them in feet by adding an ir.config_parameter record with "product.volume_in_cubic_feet"
        as key and "1" as value.
        """
        product_length_in_feet_param = self.env['ir.config_parameter'].sudo().get_str('product.volume_in_cubic_feet') or '0'
        if product_length_in_feet_param == '1':
            return self.env.ref('uom.product_uom_foot')
        else:
            return self.env.ref('uom.product_uom_millimeter')

    @api.model
    def _get_volume_uom_id_from_ir_config_parameter(self):
        """ Get the unit of measure to interpret the `volume` field. By default, we consider
        that volumes are expressed in cubic meters. Users can configure to express them in cubic feet
        by adding an ir.config_parameter record with "product.volume_in_cubic_feet" as key
        and "1" as value.
        """
        product_length_in_feet_param = self.env['ir.config_parameter'].sudo().get_str('product.volume_in_cubic_feet') or '0'
        if product_length_in_feet_param == '1':
            return self.env.ref('uom.product_uom_cubic_foot')
        else:
            return self.env.ref('uom.product_uom_cubic_meter')

    @api.model
    def _get_weight_uom_name_from_ir_config_parameter(self):
        return self._get_weight_uom_id_from_ir_config_parameter().display_name

    @api.model
    def _get_length_uom_name_from_ir_config_parameter(self):
        return self._get_length_uom_id_from_ir_config_parameter().display_name

    @api.model
    def _get_volume_uom_name_from_ir_config_parameter(self):
        return self._get_volume_uom_id_from_ir_config_parameter().display_name

    @api.depends('type')
    def _compute_weight_uom_name(self):
        self.weight_uom_name = self._get_weight_uom_name_from_ir_config_parameter()

    @api.depends('type')
    def _compute_volume_uom_name(self):
        self.volume_uom_name = self._get_volume_uom_name_from_ir_config_parameter()

    @api.depends('product_variant_ids.product_tmpl_id')
    def _compute_product_variant_count(self):
        for template in self:
            template.product_variant_count = len(template.product_variant_ids)

    @api.onchange('standard_price')
    def _onchange_standard_price(self):
        if self.standard_price < 0:
            raise ValidationError(_("The cost of a product can't be negative."))

    @api.onchange('default_code')
    def _onchange_default_code(self):
        if not self.default_code:
            return

        domain = [('default_code', '=', self.default_code)]
        if self.id.origin:
            domain.append(('id', '!=', self.id.origin))

        if self.env['product.template'].search_count(domain, limit=1):
            return {'warning': {
                'title': _("Note:"),
                'message': _("The Internal Reference '%s' already exists.", self.default_code),
            }}

    @api.depends('product_variant_ids.default_code')
    def _compute_default_code(self):
        for template in self.filtered(lambda template: len(template.product_variant_ids) == 1):
            template.default_code = template.product_variant_ids.default_code

    def _set_default_code(self):
        for template in self:
            if len(template.product_variant_ids) == 1:
                template.product_variant_ids.default_code = template.default_code

    @api.depends('type')
    def _compute_product_tooltip(self):
        self.product_tooltip = False
        for template in self:
            template.product_tooltip = template._prepare_tooltip()

    def _prepare_tooltip(self):
        self.ensure_one()
        tooltip = ""
        if self.type == 'combo':
            tooltip = _(
                "Combos allow to choose one product amongst a selection of choices per category."
            )
        return tooltip

    @api.onchange('type')
    def _onchange_type(self):
        if self.type == 'combo':
            if self.attribute_line_ids:
                raise UserError(_("Combo products can't have attributes."))
            combo_items = self.env['product.combo.item'].sudo().search([
                ('product_id', 'in', self.product_variant_ids.ids)
            ])
            if combo_items:
                raise UserError(_(
                    "This product is part of a combo, so its type can't be changed to \"combo\"."
                ))
            self.purchase_ok = False
        return {}

    @api.onchange('uom_id')
    def _onchange_uom_id(self):
        if self._origin.uom_id == self.uom_id or not self.with_context(active_test=False).product_variant_ids._trigger_uom_warning():
            return
        message = _(
            'Changing the unit of measure for your product will apply a conversion 1 %(old_uom_name)s = 1 %(new_uom_name)s.\n'
            'All existing records (Sales orders, Purchase orders, etc.) using this product will be updated by replacing the unit name.',
            old_uom_name=self._origin.uom_id.display_name, new_uom_name=self.uom_id.display_name)
        return {
            'warning': {
                'title': _('What to expect ?'),
                'message': message,
            }
        }

    @api.constrains('type', 'combo_ids')
    def _check_combo_ids_not_empty(self):
        for template in self:
            if template.type == 'combo' and not template.combo_ids:
                raise ValidationError(_("A combo product must contain at least 1 combo choice."))

    @api.constrains('type', 'combo_ids', 'sale_ok')
    def _check_sale_combo_ids(self):
        for template in self:
            if (
                template.type == 'combo'
                and template.sale_ok
                and any(
                    not product.sale_ok for product in template.combo_ids.combo_item_ids.product_id
                )
            ):
                raise ValidationError(
                    _("A sellable combo product can only contain sellable products.")
                )

    def _get_related_fields_variant_template(self):
        """ Return a list of fields present on template and variants models and that are related"""
        return ['barcode', 'default_code', 'standard_price', 'volume', 'weight', 'product_properties']

    def _compute_import_attribute_values(self):
        self.import_attribute_values = ''

    def _inverse_import_attribute_values(self):
        raise ValueError('This field can only be used to import products.')

    @api.depends('product_variant_ids', 'product_variant_ids.base_unit_count')
    def _compute_base_unit_count(self):
        self.base_unit_count = 0
        for template in self.filtered(lambda template: len(template.product_variant_ids) == 1):
            template.base_unit_count = template.product_variant_ids.base_unit_count

    def _set_base_unit_count(self):
        for template in self:
            if len(template.product_variant_ids) == 1:
                template.product_variant_ids.base_unit_count = template.base_unit_count

    @api.depends('product_variant_ids', 'product_variant_ids.base_unit_count')
    def _compute_base_unit_id(self):
        self.base_unit_id = self.env['product.base.unit']
        for template in self.filtered(lambda template: len(template.product_variant_ids) == 1):
            template.base_unit_id = template.product_variant_ids.base_unit_id

    def _set_base_unit_id(self):
        for template in self:
            if len(template.product_variant_ids) == 1:
                template.product_variant_ids.base_unit_id = template.base_unit_id

    def _get_base_unit_price(self, price):
        self.ensure_one()
        return self.base_unit_count and price / self.base_unit_count

    @api.depends('list_price', 'base_unit_count')
    def _compute_base_unit_price(self):
        for template in self:
            template.base_unit_price = template._get_base_unit_price(template.list_price)

    @api.depends('uom_name', 'base_unit_id.name')
    def _compute_base_unit_name(self):
        for template in self:
            template.base_unit_name = template.base_unit_id.name or template.uom_name

    @api.model
    def load(self, fields, data, *, limit=None):
        """
        Data import for products depends on the presence of variants.
        If 'import_attribute_values' is present, then the product.template files
        will be created, followed by the product.product files. Everything is
        done from the same file.

        The required fields are always imported; however, other fields are
        imported when the product.product files are created.
        """
        if 'import_attribute_values' not in fields:
            return super().load(fields, data)

        column_no = fields.index('import_attribute_values')

        data_list_products = []
        data_list_templates = []
        for values in data:
            if values[column_no].strip():
                data_list_products.append(values)
            else:
                values = list(values)
                values.pop(column_no)
                data_list_templates.append(values)

        if data_list_templates:
            template_fields = list(fields)
            template_fields.pop(column_no)
            result = super().load(template_fields, data_list_templates, limit=limit)
            if any(message['type'] == 'error' for message in result['messages']):
                return result
        else:
            result = {'ids': [], 'messages': [], 'nextrow': 0}

        if data_list_products:
            ProductProduct = self.env['product.product'].with_context(from_template_import=True)
            result_product = ProductProduct.load(fields, data_list_products, limit=limit)
            if any(message['type'] == 'error' for message in result_product['messages']):
                return result_product

            product_templates = ProductProduct.browse(result_product['ids']).product_tmpl_id
            result['ids'].extend(product_templates.ids)
            result['messages'].extend(result_product['messages'])
            result['nextrow'] = result.get('nextrow', 0) + result_product.get('nextrow', 0)

        return result

    @api.model
    def _load_split_variant_commands(self, vals):
        if 'product_variant_ids' not in vals:
            return vals, []

        vals = dict(vals)
        commands = vals.pop('product_variant_ids') or []
        variant_commands = [
            command for command in commands
            if command[0] in (Command.CREATE, Command.UPDATE)
            and (command[2].get('import_attribute_values') or '').strip()
        ]
        updated_ids = {command[1] for command in variant_commands if command[0] == Command.UPDATE}
        remaining = [
            command for command in commands
            if command not in variant_commands
            and not (command[0] == Command.LINK and command[1] in updated_ids)
        ]
        if remaining:
            vals['product_variant_ids'] = remaining
        return vals, variant_commands

    def _load_variants(self, variant_commands):
        self.ensure_one()
        ProductProduct = self.env['product.product']
        current_module = self.env.context.get('_import_current_module', '__import__')
        noupdate = self.env.context.get('noupdate', False)

        to_create = []
        for command in variant_commands:
            vals = dict(command[2])
            vals.pop('name', None)
            if command[0] == Command.UPDATE:
                variant = ProductProduct.browse(command[1])
                if variant.product_tmpl_id != self:
                    raise ValidationError(_(
                        'The product variant "%(variant)s" does not belong to the product "%(product)s".',
                        variant=variant.display_name,
                        product=self.display_name,
                    ))
                variant._load_records_write(vals)
            else:
                xml_id = vals.pop('id', None)
                if xml_id and '.' not in xml_id:
                    xml_id = f'{current_module}.{xml_id}'
                vals['product_tmpl_id'] = self.id
                to_create.append({'xml_id': xml_id, 'values': vals, 'noupdate': noupdate})

        if to_create:
            ProductProduct._load_records(to_create)

    def _load_records_create(self, vals_list):
        splits = [self._load_split_variant_commands(vals) for vals in vals_list]
        templates = super()._load_records_create([vals for vals, __ in splits])
        for template, (__, variant_commands) in zip(templates, splits):
            template._load_variants(variant_commands)
        return templates

    def _load_records_write(self, values):
        values, variant_commands = self._load_split_variant_commands(values)
        super()._load_records_write(values)
        self._load_variants(variant_commands)

    @api.model_create_multi
    def create(self, vals_list):
        ''' Store the initial standard price in order to be able to retrieve the cost of a product template for a given date'''
        templates = super().create(vals_list)
        if self.env.context.get("create_product_product", True):
            templates.with_context(with_warning_too_many_combination=True)._create_variant_ids()

        # This is needed to set given values to first variant after creation
        for template, vals in zip(templates, vals_list):
            related_vals = {}
            for field_name in self._get_related_fields_variant_template():
                if vals.get(field_name) and not template[field_name]:
                    related_vals[field_name] = vals[field_name]
            if related_vals:
                template.write(related_vals)

        if any('barcode' in vals or 'company_id' in vals for vals in vals_list):
            templates._check_barcode_uniqueness()

        return templates

    def write(self, vals):
        if 'uom_id' in vals:
            products = self.filtered(lambda template: template.uom_id.id != vals['uom_id']).product_variant_ids
            products.sudo().with_context(skip_uom_conversion=True)._update_uom(vals['uom_id'])
        res = super().write(vals)
        if (self.env.context.get("create_product_product", True) and 'attribute_line_ids' in vals) or (vals.get('active') and len(self.product_variant_ids) == 0):
            self.with_context(with_warning_too_many_combination=True)._create_variant_ids()
        if 'active' in vals and not vals.get('active'):
            self.with_context(active_test=False).mapped('product_variant_ids').write({'active': vals.get('active')})
        if 'image_1920' in vals:
            self.env['product.product'].invalidate_model([
                'image_1920',
                'image_1024',
                'image_512',
                'image_256',
                'image_128',
                'can_image_1024_be_zoomed',
            ])
        for product_template in self:
            if "type" in vals and vals.get("type") != "combo":
                product_template.combo_ids = False
        if 'barcode' in vals or 'company_id' in vals:
            self._check_barcode_uniqueness()
        return res

    def action_archive(self):
        combo_items = self.env['product.combo.item'].search([('product_id', 'in', self.product_variant_ids.ids)])
        if combo_items:
            combo_names = ', '.join(combo_items.combo_id.mapped('name'))
            raise UserError(_(
                "You cannot archive a product that is part of a combo. "
                "Please remove it from the following combos first: %s",
                combo_names,
            ))
        return super().action_archive()

    def copy(self, default=None):
        copied_tmpls = super().copy(default)
        for template, template_copy in zip(self, copied_tmpls, strict=True):
            # Since we don't copy the product template attribute values, we need to match the extra
            # prices.
            for ptav, copied_ptav in zip(
                template.attribute_line_ids.product_template_value_ids,
                template_copy.attribute_line_ids.product_template_value_ids,
            ):
                if not ptav.price_extra:
                    continue
                # security check
                if (
                    ptav.attribute_id == copied_ptav.attribute_id
                    and ptav.product_attribute_value_id == copied_ptav.product_attribute_value_id
                ):
                    copied_ptav.price_extra = ptav.price_extra

            if template.company_id != template_copy.company_id:
                # Don't duplicate pricings when the copy belongs to another company to
                # avoid multi-company issues.
                continue

            # Force the order to be on id, since the others keys will have the same value/order
            # This guarantees the order of the copied pricings is the same as the original ones
            # regardless of the 'id desc' in the _order of product.pricelist.item model.
            # Do not rely on the x2m field to pricelist rules as it only holds fixed rules.
            template_pricings = self.env['product.pricelist.item'].search(
                [('product_tmpl_id', '=', template.id)], order="id"
            )

            # Duplicate template rules
            variant_specific_pricings = template_pricings.filtered('product_id')
            (template_pricings - variant_specific_pricings).copy({
                'product_tmpl_id': template_copy.id
            })

            # Duplicate variant-specific rules
            if variant_specific_pricings:
                def get_combination_key(variant, attribute_line_ids):
                    return frozenset(
                        (
                            attribute_line_ids.index(ptav.attribute_line_id.id),
                            ptav.product_attribute_value_id.id,
                        )
                        for ptav in variant.product_template_variant_value_ids
                    )

                template_copy_line_ids = template_copy.attribute_line_ids.ids
                copy_variant_by_attribute_combo = {
                    get_combination_key(v, template_copy_line_ids): v.id
                    for v in template_copy.product_variant_ids
                }

                template_line_ids = template.attribute_line_ids.ids
                variant_mapping = {}
                for variant in template.product_variant_ids:
                    key = get_combination_key(variant, template_line_ids)
                    if key in copy_variant_by_attribute_combo:
                        variant_mapping[variant.id] = copy_variant_by_attribute_combo[key]

                for product_id, pricings in variant_specific_pricings.grouped(
                    lambda pricing: pricing.product_id.id
                ).items():
                    if product_id not in variant_mapping:
                        # Pricings of inactive variants should not be copied
                        # (removed combinations, archived products ...)
                        continue
                    pricings.sudo().copy({
                        'product_tmpl_id': template_copy.id,
                        'product_id': variant_mapping.get(product_id),
                    })
        return copied_tmpls

    @api.depends('name', 'default_code')
    @api.depends_context('formatted_display_name', 'display_default_code')
    def _compute_display_name(self):
        display_default_code = self.env.context.get('display_default_code', True)
        for template in self:
            if not template.name:
                template.display_name = False
            elif not (display_default_code and template.default_code):
                template.display_name = template.name
            elif self.env.context.get('formatted_display_name'):
                code_prefix = f'\t--{template.default_code}--'
                template.display_name = f'{template.name}{code_prefix}'
            else:
                code_prefix = f'[{template.default_code}] '
                template.display_name = f'{code_prefix}{template.name}'

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        if self.env.context.get('search_product_product', bool(value)):
            if operator in Domain.NEGATIVE_OPERATORS:
                domain = Domain.AND([domain, [('product_variant_ids', operator, value)]])
            else:
                query = SQL(
                    """((%s) UNION ALL (%s))""",
                    self._search(domain).select(),
                    self._search([("product_variant_ids", operator, value)]).select(),
                )
                domain = [('id', 'in', query)]
        return domain

    @api.model
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        # Only use the product.product heuristics if there is a search term and the domain
        # does not specify a match on `product.template` IDs.
        self_obj = self
        if 'search_product_product' not in self.env.context and any(term[0] == 'id' for term in (domain or [])):
            self_obj = self_obj.with_context(search_product_product=False)
        return super(ProductTemplate, self_obj).name_search(name, domain, operator, limit)

    #=== ACTION METHODS ===#

    def action_open_label_layout(self):
        if any(product_tmpl.type == 'service' for product_tmpl in self):
            raise ValidationError(_('Labels cannot be printed for products of service type'))
        action = self.env['ir.actions.act_window']._for_xml_id('product.action_open_label_layout')
        action['context'] = {'default_product_tmpl_ids': self.ids}
        return action

    @api.readonly
    def action_open_documents(self):
        self.ensure_one()
        return {
            'name': _('Documents'),
            'type': 'ir.actions.act_window',
            'res_model': 'product.document',
            'view_mode': 'kanban,list,form',
            'context': {
                'default_res_model': self._name,
                'default_res_id': self.id,
                'default_company_id': self.company_id.id,
            },
            'domain': self._get_product_document_domain(),
            'target': 'current',
            'help': """
                <p class="o_view_nocontent_smiling_face">
                    %s
                </p>
                <p>
                    %s
                    <br/>
                    %s
                </p>
            """ % (
                _("Upload files to your product"),
                _("Use this feature to store any files you would like to share with your customers"),
                _("(e.g: product description, ebook, legal notice, ...)."),
            )
        }

    def action_open_packaging_barcodes(self):
        self.ensure_one()
        variants = self.product_variant_ids
        action = self.env['ir.actions.act_window']._for_xml_id('product.product_uom_action_view_list')
        action['domain'] = [('product_id', 'in', variants.ids)]
        action['context'] = {
            'default_product_id': variants[0].id,
            'product_ids': variants.ids,
        }
        return action

    #=== BUSINESS METHODS ===#

    def _get_product_price_context(self, combination):
        self.ensure_one()
        res = {}

        current_attributes_price_extra = [
            ptav.price_extra for ptav in combination.filtered(
                lambda ptav:
                    ptav.price_extra
                    and ptav.product_tmpl_id == self
            )
        ]
        if current_attributes_price_extra:
            res['current_attributes_price_extra'] = tuple(current_attributes_price_extra)

        return res

    def _get_attributes_extra_price(self):
        self.ensure_one()

        return sum(self.env.context.get('current_attributes_price_extra', []))

    def _price_compute(self, price_type, uom=None, currency=None, company=None, date=False):
        company = company or self.env.company

        self = self.with_company(company)
        if price_type == 'standard_price':
            # standard_price field can only be seen by users in base.group_user
            # Thus, in order to compute the sale price from the cost for users not in this group
            # We fetch the standard price as the superuser
            self = self.sudo()

        prices = dict.fromkeys(self.ids, 0.0)
        for template in self:
            price = template[price_type] or 0.0
            price_currency = template.currency_id
            if price_type == 'standard_price':
                if not price and template.product_variant_ids:
                    price = template.product_variant_ids[0].standard_price
                price_currency = template.cost_currency_id
            elif price_type == 'list_price':
                price += template._get_attributes_extra_price()

            if uom:
                price = template.uom_id._compute_price(price, uom)

            # Convert from current user company currency to asked one
            # This is right cause a field cannot be in more than one currency
            if currency:
                price = price_currency._convert(price, currency, company, date=date)

            prices[template.id] = price
        return prices

    def _create_variant_ids(self):
        if not self:
            return
        self.env.flush_all()
        Product = self.env["product.product"]

        variants_to_create = []
        variants_to_activate = Product
        variants_to_unlink = Product
        # {tmpl_id: [(ptav_ids_frozenset, extra_uom_ids), ...]} to propagate to new variants
        templates_extra_uom_ids = {}

        for tmpl_id in self:
            lines_without_no_variants = tmpl_id.valid_product_template_attribute_line_ids._without_no_variant_attributes()

            all_variants = tmpl_id.with_context(active_test=False).product_variant_ids.sorted(lambda p: (p.active, -p.id))

            current_variants_to_create = []
            current_variants_to_activate = Product

            # adding an attribute with only one value should not recreate product
            # write this attribute on every product to make sure we don't lose them
            single_value_lines = lines_without_no_variants.filtered(lambda ptal: len(ptal.product_template_value_ids._only_active()) == 1)
            if single_value_lines:
                # Writing product_template_attribute_value_ids below invalidates
                # price_extra, which triggers recompute of the stored lst_price
                # and wipes user-set overrides. Protect lst_price on variants
                # whose value diverges from the computed one (= manual override);
                # non-overridden variants are left to the recompute so they
                # correctly pick up the new ptav's price_extra.
                overridden = all_variants.filtered(
                    lambda v: v.lst_price != v.list_price + v.price_extra,
                )
                lst_price_field = self.env['product.product']._fields['lst_price']
                with self.env.protecting([lst_price_field], overridden):
                    for variant in all_variants:
                        combination = variant.product_template_attribute_value_ids | single_value_lines.product_template_value_ids._only_active()
                        # Do not add single value if the resulting combination would
                        # be invalid anyway.
                        if (
                            len(combination) == len(lines_without_no_variants)
                            and combination.attribute_line_id == lines_without_no_variants
                            # Update only if necessary to prevent a cache invalidation
                            and variant.product_template_attribute_value_ids != combination
                        ):
                            variant.product_template_attribute_value_ids = combination

            # Set containing existing `product.template.attribute.value` combination
            existing_variants = {
                variant.product_template_attribute_value_ids: variant for variant in all_variants
            }

            # Determine which product variants need to be created based on the attribute
            # configuration. If any attribute is set to generate variants dynamically, skip the
            # process.
            # Technical note: if there is no attribute, a variant is still created because
            # 'not any([])' and 'set([]) not in set([])' are True.
            if not tmpl_id.has_dynamic_attributes():
                # Iterator containing all possible `product.template.attribute.value` combination
                # The iterator is used to avoid MemoryError in case of a huge number of combination.
                all_combinations = itertools.product(*[
                    ptal.product_template_value_ids._only_active() for ptal in lines_without_no_variants
                ])
                # For each possible variant, create if it doesn't exist yet.
                for combination in tmpl_id._filter_combinations_impossible_by_config(
                    all_combinations, ignore_no_variant=True,
                ):
                    if combination in existing_variants:
                        current_variants_to_activate += existing_variants[combination]
                    else:
                        current_variants_to_create.append(tmpl_id._prepare_variant_values(combination))
                        variant_limit = self.env['ir.config_parameter'].sudo().get_int('product.dynamic_variant_limit') or 1000
                        if len(current_variants_to_create) > variant_limit:
                            raise UserError(_(
                                'The number of variants to generate is above allowed limit. '
                                'You should either not generate variants for each combination or generate them on demand from the sales order. '
                                'To do so, open the form view of attributes and change the mode of *Create Variants*.'))
                variants_to_create += current_variants_to_create
                variants_to_activate += current_variants_to_activate

            elif existing_variants:
                variants_combinations = [variant.product_template_attribute_value_ids for variant in existing_variants.values()]
                current_variants_to_activate += Product.concat(
                    existing_variants[possible_combination]
                    for possible_combination in tmpl_id._filter_combinations_impossible_by_config(variants_combinations, ignore_no_variant=True)
                )
                variants_to_activate += current_variants_to_activate

            variants_being_replaced = all_variants - current_variants_to_activate
            if current_variants_to_create and variants_being_replaced:
                extra_uom_mapping = []
                for variant in variants_being_replaced:
                    if variant.extra_uom_ids:
                        ptav_ids = frozenset(variant.product_template_attribute_value_ids.ids)
                        extra_uom_mapping.append((ptav_ids, variant.extra_uom_ids))
                if extra_uom_mapping:
                    templates_extra_uom_ids[tmpl_id.id] = extra_uom_mapping
            variants_to_unlink += variants_being_replaced

        if variants_to_activate:
            # Only activate variants whose template is active
            variants_to_activate.filtered(lambda v: v.product_tmpl_id.active).write({'active': True})
        if variants_to_create:
            new_variants = Product.create(variants_to_create)
            extra_uom_mapping = templates_extra_uom_ids.get(new_variants[0].product_tmpl_id.id, [])
            for new_variant in new_variants:
                new_ptav_ids = frozenset(new_variant.product_template_attribute_value_ids.ids)
                inherited_uom_ids = self.env['uom.uom']
                for old_ptav_ids, old_extra_uom_ids in extra_uom_mapping:
                    if old_ptav_ids <= new_ptav_ids:  # old is a subset of new
                        inherited_uom_ids |= old_extra_uom_ids
                if inherited_uom_ids:
                    new_variant.extra_uom_ids = inherited_uom_ids
        if variants_to_unlink:
            variants_to_unlink._unlink_or_archive()
            # prevent change if exclusion deleted template by deleting last variant
            if self.exists() != self:
                raise UserError(_("This configuration of product attributes, values, and exclusions would lead to no possible variant. Please archive or delete your product directly if intended."))
        for variant in variants_to_unlink:
            combo_items_to_unlink = self.env['product.combo.item'].search([
                ('product_id', '=', variant.id)
            ])
            # Unlink all combo items which reference unlinked variants.
            combo_items_to_unlink.unlink()

        # prefetched o2m have to be reloaded (because of active_test)
        # (eg. product.template: product_variant_ids)
        # We can't rely on existing invalidate because of the savepoint
        # in _unlink_or_archive.
        self.env.flush_all()
        self.env.invalidate_all()
        return True

    def _prepare_variant_values(self, combination):
        self.ensure_one()
        return {
            'product_tmpl_id': self.id,
            'product_template_attribute_value_ids': [(6, 0, combination.ids)],
            'active': self.active,
            'base_unit_count': self.base_unit_count,
        }

    def has_dynamic_attributes(self):
        """Return whether this `product.template` has at least one dynamic
        attribute.

        :return: True if at least one dynamic attribute, False otherwise
        :rtype: bool
        """
        self.ensure_one()
        return any(a.create_variant == 'dynamic' for a in self.valid_product_template_attribute_line_ids.attribute_id)

    @api.depends('attribute_line_ids.value_ids')
    def _compute_valid_product_template_attribute_line_ids(self):
        """A product template attribute line is considered valid if it has at
        least one possible value.

        Those with only one value are considered valid, even though they should
        not appear on the configurator itself (unless they have an is_custom
        value to input), indeed single value attributes can be used to filter
        products among others based on that attribute/value.
        """
        for record in self:
            record.valid_product_template_attribute_line_ids = record.attribute_line_ids.filtered(lambda ptal: ptal.value_ids)

    def _get_possible_variants(self):
        """Return the existing variants that are possible.

        For dynamic attributes, it will only return the variants that have been
        created already.

        If there are a lot of variants, this method might be slow. Even if there
        aren't too many variants, for performance reasons, do not call this
        method in a loop over the product templates.

        Therefore this method has a very restricted reasonable use case and you
        should strongly consider doing things differently if you consider using
        this method.

        :return: the existing variants that are possible.
        :rtype: recordset of `product.product`
        """
        self.ensure_one()
        return self.product_variant_ids.filtered(lambda p: p._is_variant_possible())

    def _get_attribute_exclusions(self, combination_ids=None):
        """Return the list of attribute exclusions of a product.

        :param list combination_ids: The combination of the product, as a
            list of `product.template.attribute.value` ids.

        :return: dict of exclusions
            - exclusions: from this product itself
            - archived_combinations: list of archived combinations
           - mapped_attribute_names: the name of every attribute values based on their id,
               used to explain in the interface why that combination is not available
               (e.g: Not available with Color: Black)
        """
        self.ensure_one()
        archived_products = self.with_context(active_test=False).product_variant_ids.filtered(lambda l: not l.active)
        active_combinations = set(tuple(product.product_template_attribute_value_ids.ids) for product in self.product_variant_ids)
        return {
            'exclusions': self._complete_inverse_exclusions(
                self._get_own_attribute_exclusions(combination_ids=combination_ids)
            ),
            'archived_combinations': list(set(
                tuple(product.product_template_attribute_value_ids.ids)
                for product in archived_products
                if product.product_template_attribute_value_ids and all(
                    ptav.ptav_active or combination_ids and ptav.id in combination_ids
                    for ptav in product.product_template_attribute_value_ids
                )
            ) - active_combinations),
            'mapped_attribute_names': self._get_mapped_attribute_names(),
        }

    @api.model
    def _complete_inverse_exclusions(self, exclusions):
        """Will complete the dictionnary of exclusions with their respective inverse
        e.g: Black excludes XL and L
        -> XL excludes Black
        -> L excludes Black"""
        result = deepcopy(exclusions)
        for key, value in exclusions.items():
            for exclusion in value:
                if exclusion not in result:
                    result[exclusion] = [key]
                elif key not in result[exclusion]:
                    result[exclusion].append(key)

        return result

    def _get_own_attribute_exclusions(self, combination_ids=None):
        """Get exclusions coming from the current template.

        :param list combination_ids: The combination of the product, as
            a list of `product.template.attribute.value` ids.
        Dictionnary, each product template attribute value is a key, and for each of them
        the value is an array with the other ptav that they exclude (empty if no exclusion).
        """
        self.ensure_one()
        product_template_attribute_values = self.valid_product_template_attribute_line_ids.product_template_value_ids
        result = {}

        for ptav in product_template_attribute_values:
            if ptav.ptav_active or combination_ids and ptav.id in combination_ids:
                if exclusions := ptav.excluded_value_ids:
                    result[ptav.id] = exclusions.filtered(lambda x: x.ptav_active).ids
                else:
                    result[ptav.id] = []

        return result

    def _get_mapped_attribute_names(self):
        """ The name of every attribute values based on their id,
        used to explain in the interface why that combination is not available
        (e.g: Not available with Color: Black).

        It contains both attribute value names from this product and from
        the parent combination if provided.
        """
        self.ensure_one()
        all_product_attribute_values = self.valid_product_template_attribute_line_ids.product_template_value_ids

        return {
            attribute_value.id: attribute_value.display_name
            for attribute_value in all_product_attribute_values
        }

    def _filter_combinations_impossible_by_config(self, combination_tuples, ignore_no_variant=False):
        """ Filter combination_tuples according to the config of attributes on the template

        :return: iterator over possible combinations
        :rtype: generator
        """
        self.ensure_one()
        attribute_lines = self.valid_product_template_attribute_line_ids
        attribute_lines_active_values = attribute_lines.product_template_value_ids._only_active()
        if ignore_no_variant:
            attribute_lines = attribute_lines._without_no_variant_attributes()
        attribute_lines_without_multi = attribute_lines.filtered(
            lambda l: l.attribute_id.display_type != 'multi')
        exclusions = self._get_own_attribute_exclusions()
        for combination_tuple in combination_tuples:
            combination = self.env['product.template.attribute.value'].concat(combination_tuple)
            combination_without_multi = combination.filtered(
                lambda l: l.attribute_line_id.attribute_id.display_type != 'multi')
            if len(combination_without_multi) != len(attribute_lines_without_multi):
                # number of attribute values passed is different than the
                # configuration of attributes on the template
                continue
            if attribute_lines_without_multi != combination_without_multi.attribute_line_id:
                # combination has different attributes than the ones configured on the template
                continue
            if not (attribute_lines_active_values >= combination):
                # combination has different values than the ones configured on the template
                continue
            if exclusions:
                # exclude if the current value is in an exclusion,
                # and the value excluding it is also in the combination
                combination_ids = set(combination.ids)
                combination_excluded_ids = set(itertools.chain(*[exclusions.get(ptav_id) for ptav_id in combination.ids]))
                if combination_ids & combination_excluded_ids:
                    continue
            yield combination

    def _is_combination_possible_by_config(self, combination, ignore_no_variant=False):
        """Return whether the given combination is possible according to the config of attributes on the template

        :param combination: the combination to check for possibility
        :type combination: recordset `product.template.attribute.value`

        :param ignore_no_variant: whether no_variant attributes should be ignored
        :type ignore_no_variant: bool

        :return: wether the given combination is possible according to the config of attributes on the template
        :rtype: bool
        """
        self.ensure_one()
        # Returns False on StopIteration. Empty combination should return True.
        return isinstance(next(self._filter_combinations_impossible_by_config([combination], ignore_no_variant), False), models.BaseModel)

    def _is_combination_possible(self, combination, ignore_no_variant=False):
        """
        The combination is possible if it is not excluded by any rule
        coming from the current template, and there should not be any archived
        variant with the exact same combination.

        If the template does not have any dynamic attribute, the combination
        is also not possible if the matching variant has been deleted.

        Moreover the attributes of the combination must excatly match the
        attributes allowed on the template.

        :param combination: the combination to check for possibility
        :type combination: recordset `product.template.attribute.value`

        :param ignore_no_variant: whether no_variant attributes should be ignored
        :type ignore_no_variant: bool

        :return: whether the combination is possible
        :rtype: bool
        """
        self.ensure_one()

        if not self._is_combination_possible_by_config(combination, ignore_no_variant):
            return False

        variant = self._get_variant_for_combination(combination)

        if self.has_dynamic_attributes():
            if variant and not variant.active:
                # dynamic and the variant has been archived
                return False
        else:
            if not variant or not variant.active:
                # not dynamic, the variant has been archived or deleted
                return False

        return True

    def _get_variant_for_combination(self, combination):
        """Get the variant matching the combination.

        All of the values in combination must be present in the variant, and the
        variant should not have more attributes. Ignore the attributes that are
        not supposed to create variants.

        :param combination: recordset of `product.template.attribute.value`

        :return: the variant if found, else empty
        :rtype: recordset `product.product`
        """
        self.ensure_one()
        filtered_combination = combination._without_no_variant_attributes()
        return self.env['product.product'].browse(self._get_variant_id_for_combination(filtered_combination))

    def _create_product_variant(self, combination, log_warning=False):
        """ Create if necessary and possible and return the product variant
        matching the given combination for this template.

        It is possible to create only if the template has dynamic attributes
        and the combination itself is possible.
        If we are in this case and the variant already exists but it is
        archived, it is activated instead of being created again.

        :param combination: the combination for which to get or create variant.
            The combination must contain all necessary attributes, including
            those of type no_variant. Indeed even though those attributes won't
            be included in the variant if newly created, they are needed when
            checking if the combination is possible.
        :type combination: recordset of `product.template.attribute.value`

        :param log_warning: whether a warning should be logged on fail
        :type log_warning: bool

        :return: the product variant matching the combination or none
        :rtype: recordset of `product.product`
        """
        self.ensure_one()

        Product = self.env['product.product']

        product_variant = self._get_variant_for_combination(combination)
        if product_variant:
            if not product_variant.active and self.has_dynamic_attributes() and self._is_combination_possible(combination):
                product_variant.active = True
            return product_variant

        if not self.has_dynamic_attributes():
            if log_warning:
                _logger.warning('The user #%s tried to create a variant for the non-dynamic product %s.' % (self.env.user.id, self.id))
            return Product

        if not self._is_combination_possible(combination):
            if log_warning:
                _logger.warning('The user #%s tried to create an invalid variant for the product %s.' % (self.env.user.id, self.id))
            return Product

        return Product.sudo().create({
            'product_tmpl_id': self.id,
            'product_template_attribute_value_ids': [(6, 0, combination._without_no_variant_attributes().ids)]
        })

    def _create_first_product_variant(self, log_warning=False):
        """Create if necessary and possible and return the first product
        variant for this template.

        :param log_warning: whether a warning should be logged on fail
        :type log_warning: bool

        :return: the first product variant or none
        :rtype: recordset of `product.product`
        """
        return self._create_product_variant(self._get_first_possible_combination(), log_warning)

    @api.ormcache('self.id', 'frozenset(filtered_combination.ids)')
    def _get_variant_id_for_combination(self, filtered_combination):
        """See `_get_variant_for_combination`. This method returns an ID
        so it can be cached.

        Use sudo because the same result should be cached for all users.
        """
        self.ensure_one()
        domain = Domain('product_tmpl_id', '=', self.id)
        combination_indices_ids = filtered_combination._ids2str()

        if combination_indices_ids:
            domain &= Domain('combination_indices', '=', combination_indices_ids)
        else:
            domain &= Domain('combination_indices', 'in', ['', False])

        return self.env['product.product'].sudo().with_context(active_test=False).search(domain, order='active DESC', limit=1).id

    @api.ormcache('self.id')
    def _get_first_possible_variant_id(self):
        """See `_create_first_product_variant`. This method returns an ID
        so it can be cached."""
        self.ensure_one()
        return self._create_first_product_variant().id

    def _get_first_possible_combination(self, necessary_values=None):
        """See `_get_possible_combinations` (one iteration).

        This method return the same result (empty recordset) if no
        combination is possible at all which would be considered a negative
        result, or if there are no attribute lines on the template in which
        case the "empty combination" is actually a possible combination.
        Therefore the result of this method when empty should be tested
        with `_is_combination_possible` if it's important to know if the
        resulting empty combination is actually possible or not.
        """
        return next(self._get_possible_combinations(necessary_values), self.env['product.template.attribute.value'])

    def _get_first_available_combination(self, necessary_values=None):
        """Return the first combination that is actually available to the customer.

        Unlike `_get_first_possible_combination`, this is the override point for modules that
        want to filter out combinations that are technically possible but not available (e.g.
        out of stock), falling back to the first possible one if none qualify.

        :param product.template.attribute.value necessary_values: attribute values that must be part
        of the returned combination.
        :return: the first available combination, or an empty recordset if there is none.
        :rtype: `product.template.attribute.value` recordset
        """
        return self._get_first_possible_combination(necessary_values)

    def _cartesian_product(self, product_template_attribute_values_per_line):
        """
        Generate all possible combination for attributes values (aka cartesian product).
        It is equivalent to itertools.product except it skips invalid partial combinations before they are complete.

        Imagine the cartesian product of 'A', 'CD' and range(1_000_000) and let's say that 'A' and 'C' are incompatible.
        If you use itertools.product or any normal cartesian product, you'll need to filter out of the final result
        the 1_000_000 combinations that start with 'A' and 'C' . Instead, This implementation will test if 'A' and 'C' are
        compatible before even considering range(1_000_000), skip it and and continue with combinations that start
        with 'A' and 'D'.

        It's necessary for performance reason because filtering out invalid combinations from standard Cartesian product
        can be extremely slow

        :param product_template_attribute_values_per_line: the values we want all the possibles combinations of.
        One list of values by attribute line
        :return: a generator of product template attribute value
        """
        if not product_template_attribute_values_per_line:
            return

        product_template_attribute_values_per_line = [ptav for ptav in product_template_attribute_values_per_line if len(ptav)]
        if not product_template_attribute_values_per_line:
            yield self.env['product.template.attribute.value']
            return

        all_exclusions = {self.env['product.template.attribute.value'].browse(k):
                          self.env['product.template.attribute.value'].browse(v) for k, v in
                          self._get_own_attribute_exclusions().items()}
        # The following dict uses product template attribute values as keys
        # 0 means the value is acceptable, greater than 0 means it's rejected, it cannot be negative
        # Bear in mind that several values can reject the same value and the latter can only be included in the
        #  considered combination if no value rejects it.
        # This dictionary counts how many times each value is rejected.
        # Each time a value is included in the considered combination, the values it rejects are incremented
        # When a value is discarded from the considered combination, the values it rejects are decremented
        current_exclusions = defaultdict(int)
        partial_combination = self.env['product.template.attribute.value']

        # The following list reflects product_template_attribute_values_per_line
        # For each line, instead of a list of values, it contains the index of the selected value
        # -1 means no value has been picked for the line in the current (partial) combination
        value_index_per_line = [-1] * len(product_template_attribute_values_per_line)
        # determines which line line we're working on
        line_index = 0
        # determines which ptav we're working on
        current_ptav = None

        while True:
            current_line_values = product_template_attribute_values_per_line[line_index]
            current_ptav_index = value_index_per_line[line_index]

            # For multi-checkbox attribute, the list is empty as we want to start without any selected value
            if not current_line_values:
                if line_index == len(product_template_attribute_values_per_line) - 1:
                    # submit combination if we're on the last line
                    yield partial_combination
                    # will break or continue further down as current_ptav_index is always -1 here
                else:
                    line_index += 1
                    continue
            else:
                current_ptav = current_line_values[current_ptav_index]

            # removing exclusions from current_ptav as we're removing it from partial_combination
            if current_ptav_index >= 0:
                for ptav_to_include_back in all_exclusions[current_ptav]:
                    current_exclusions[ptav_to_include_back] -= 1
                partial_combination -= current_ptav

            if current_ptav_index < len(current_line_values) - 1:
                # go to next value of current line
                value_index_per_line[line_index] += 1
                current_line_values = product_template_attribute_values_per_line[line_index]
                current_ptav_index = value_index_per_line[line_index]
                current_ptav = current_line_values[current_ptav_index]
            elif line_index != 0:
                # reset current line, and then go to previous line
                value_index_per_line[line_index] = - 1
                line_index -= 1
                continue
            else:
                # we're done if we must reset first line
                break

            # adding exclusions from current_ptav as we're incorporating it in partial_combination
            for ptav_to_exclude in all_exclusions[current_ptav]:
                current_exclusions[ptav_to_exclude] += 1
            partial_combination += current_ptav

            # test if included values excludes current value or if current value exclude included values
            if current_exclusions[current_ptav] or \
                    any(intersection in partial_combination for intersection in all_exclusions[current_ptav]):
                continue

            if line_index == len(product_template_attribute_values_per_line) - 1:
                # submit combination if we're on the last line
                yield partial_combination
            else:
                # else we go to the next line
                line_index += 1

    def _get_possible_combinations(self, necessary_values=None):
        """Generator returning combinations that are possible, following the
        sequence of attributes and values.

        See `_is_combination_possible` for what is a possible combination.

        When encountering an impossible combination, try to change the value
        of attributes by starting with the further regarding their sequences.

        Ignore attributes that have no values.

        :param necessary_values: values that must be in the returned combination
        :type necessary_values: recordset of `product.template.attribute.value`

        :return: the possible combinations
        :rtype: generator of recordset of `product.template.attribute.value`
        """
        self.ensure_one()

        if not self.active:
            return _("The product template is archived so no combination is possible.")

        necessary_values = necessary_values or self.env['product.template.attribute.value']
        necessary_attribute_lines = necessary_values.mapped('attribute_line_id')
        attribute_lines = self.valid_product_template_attribute_line_ids.filtered(
            lambda ptal: ptal not in necessary_attribute_lines)

        if not attribute_lines and self._is_combination_possible(necessary_values):
            yield necessary_values

        product_template_attribute_values_per_line = []
        for ptal in attribute_lines:
            if ptal.attribute_id.display_type != 'multi':
                values_to_add = ptal.product_template_value_ids._only_active()
            else:
                values_to_add = self.env['product.template.attribute.value']
            product_template_attribute_values_per_line.append(values_to_add)

        for partial_combination in self._cartesian_product(product_template_attribute_values_per_line):
            combination = partial_combination + necessary_values
            if self._is_combination_possible(combination):
                yield combination

        return _("There are no remaining possible combination.")

    def _get_closest_possible_combination(self, combination):
        """See `_get_closest_possible_combinations` (one iteration).

        This method return the same result (empty recordset) if no
        combination is possible at all which would be considered a negative
        result, or if there are no attribute lines on the template in which
        case the "empty combination" is actually a possible combination.
        Therefore the result of this method when empty should be tested
        with `_is_combination_possible` if it's important to know if the
        resulting empty combination is actually possible or not.
        """
        return next(self._get_closest_possible_combinations(combination), self.env['product.template.attribute.value'])

    def _get_closest_possible_combinations(self, combination):
        """Generator returning the possible combinations that are the closest to
        the given combination.

        If the given combination is incomplete, try to complete it.

        If the given combination is invalid, try to remove values from it before
        completing it.

        :param combination: the values to include if they are possible
        :type combination: recordset `product.template.attribute.value`

        :return: the possible combinations that are including as much
            elements as possible from the given combination.
        :rtype: generator of recordset of product.template.attribute.value
        """
        while True:
            res = self._get_possible_combinations(necessary_values=combination)
            try:
                # If there is at least one result for the given combination
                # we consider that combination set, and we yield all the
                # possible combinations for it.
                yield(next(res))
                for cur in res:
                    yield(cur)
                return _("There are no remaining closest combination.")
            except StopIteration:
                # There are no results for the given combination, we try to
                # progressively remove values from it.
                if not combination:
                    return _("There are no possible combination.")
                combination = combination[:-1]

    def _get_placeholder_filename(self, field):
        image_fields = ['image_%s' % size for size in [1920, 1024, 512, 256, 128]]
        if field in image_fields:
            return self._get_product_placeholder_filename()
        return super()._get_placeholder_filename(field)

    def _get_product_placeholder_filename(self):
        return 'product/static/img/placeholder_thumbnail.png'

    def get_single_product_variant(self):
        """ Method used by the product configurator to check if the product is configurable or not.

        We need to open the product configurator if the product:
        - is configurable (see has_configurable_attributes)
        - has optional products (method is extended in sale to return optional products info)

        Note: self.ensure_one()
        """
        self.ensure_one()
        if self.product_variant_count == 1 and not self.has_configurable_attributes:
            return {
                'product_id': self.product_variant_id.id,
                'product_name': self.product_variant_id.display_name,
            }
        return {}

    @api.model
    def get_import_templates(self):
        return [{
            'label': _('Template for Products'),
            'template': '/product/static/xls/products_import_template.xlsx'
        }]

    def get_contextual_price(self, product=None):
        return self._get_contextual_price(product=product)

    def _get_contextual_price(self, product=None):
        self.ensure_one()
        pricelist = self._get_contextual_pricelist()
        quantity = self.env.context.get('quantity', 1.0)
        uom = self.env['uom.uom'].browse(self.env.context.get('uom'))
        date = self.env.context.get('date')
        return pricelist._get_product_price(product or self, quantity, uom=uom, date=date)

    def _get_contextual_pricelist(self):
        """ Get the contextual pricelist

        This method is meant to be overriden in other standard modules.
        """
        return self.env['product.pricelist'].browse(self.env.context.get('pricelist'))

    def _get_product_document_domain(self):
        self.ensure_one()
        return (Domain('res_model', '=', 'product.template') & Domain('res_id', 'in', self.ids)) \
            | (Domain('res_model', '=', 'product.product') & Domain('res_id', 'in', self.product_variant_ids.ids))

    def _get_list_price(self, price):
        """ Get the product sales price from a public price based on taxes defined on the product.
        To be overridden in accounting module."""
        self.ensure_one()
        return price

    @api.model
    def _service_tracking_blacklist(self) -> list:
        """ Service tracking field is used to distinguish some specific categories of products.
        Those products shouldn't be displayed or used in unrelated applications.
        This method returns a domain targeting all those specific products (events, courses, ...).
        """
        return []

    def _has_multiple_uoms(self) -> bool:
        if self.type == 'combo':
            return False
        return len(self._get_available_uoms()) > 1

    def _get_available_uoms(self):
        if not self:
            return self.env['uom.uom']
        self.ensure_one()
        if not self.env['res.groups']._is_feature_enabled('uom.group_uom'):
            # Multi-uom disabled, only main product uom matters.
            return self.uom_id
        return self.uom_id | self.uom_ids

    def _get_main_uom(self):
        """Return the default uom configured on the product.

        :returns: the main uom of the product
        :rtype: `uom.uom` recordset
        """
        return self.uom_id

    ###################
    # DEMO DATA SETUP #
    ###################

    @api.model
    def _demo_configure_variants(self):
        acoustic_bloc_screens = self.env.ref(
            'product.product_template_acoustic_bloc_screens', raise_if_not_found=False
        )
        if acoustic_bloc_screens:
            acoustic_bloc_screens.product_variant_ids[0].default_code = 'FURN_6666'
            acoustic_bloc_screens.product_variant_ids[1].default_code = 'FURN_6667'
            self.env['ir.model.data']._update_xmlids([{
                'xml_id': 'product.product_product_25',
                'record': acoustic_bloc_screens.product_variant_ids[1],
                'noupdate': True,
            }])
