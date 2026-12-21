import uuid
from collections import defaultdict
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tools import (
    float_compare,
    float_is_zero,
    float_round,
    format_date,
    formatLang,
    frozendict,
    groupby,
)

MARGIN_PERCENT_PRECISION = 4


class SaleOrderLine(models.Model):
    _name = "sale.order.line"
    _inherit = [
        "analytic.mixin",
        "res.currency.rate.consolidation.mixin",
        "product.catalog.line.mixin",
    ]
    _description = "Sales Order Line"
    _rec_names_search = ("name", "order_id.name")
    _order = "order_id, sequence, id"
    _check_company_auto = True

    _accountable_required_fields = models.Constraint(
        "CHECK(display_type IS NOT NULL OR is_downpayment OR product_uom_id IS NOT NULL)",
        "Missing required fields on accountable sale order line.",
    )
    _non_accountable_null_fields = models.Constraint(
        "CHECK(display_type IS NULL OR (product_id IS NULL AND price_unit = 0 AND product_uom_qty = 0 AND product_uom_id IS NULL AND customer_lead = 0))",  # noqa: E501
        "Forbidden values on non-accountable sale order line",
    )
    _section_fields_null = models.Constraint(
        "CHECK(display_type IN ('line_section', 'line_subsection') OR (section_qty = 0 AND section_uom_id IS NULL))",  # noqa: E501
        "Forbidden section quantity or section UoM on non section sale order line",
    )

    # Fields are ordered according by tech & business logics
    # and computed fields are defined after their dependencies.
    # This reduces execution stacks depth when precomputing fields
    # on record creation (and is also a good ordering logic imho)

    order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Order Reference",
        required=True,
        ondelete="cascade",
        index=True,
        copy=False,
    )
    sequence = fields.Integer(string="Sequence", default=10)

    # Order-related fields
    company_id = fields.Many2one(
        related="order_id.company_id", store=True, index=True, precompute=True
    )
    currency_id = fields.Many2one(
        related="order_id.currency_id",
        depends=["order_id.currency_id"],
        store=True,
        precompute=True,
    )
    order_partner_id = fields.Many2one(
        related="order_id.partner_id", string="Customer", store=True, index=True, precompute=True
    )
    salesman_id = fields.Many2one(
        related="order_id.user_id", string="Salesperson", store=True, precompute=True
    )
    state = fields.Selection(
        related="order_id.state", string="Order Status", copy=False, store=True, precompute=True
    )
    tax_country_id = fields.Many2one(related="order_id.tax_country_id")

    # Fields specifying custom line logic
    display_type = fields.Selection(
        selection=[
            ("line_section", "Section"),
            ("line_subsection", "Subsection"),
            ("line_note", "Note"),
        ],
        default=False,
    )
    is_configurable_product = fields.Boolean(
        string="Is the product configurable?",
        related="product_template_id.has_configurable_attributes",
        depends=["product_template_id"],
    )
    is_downpayment = fields.Boolean(
        string="Is a down payment",
        help="Down payments are made when creating invoices from a sales order."
        " They are not copied when duplicating a sales order.",
    )
    is_expense = fields.Boolean(
        string="Is expense",
        help="Is true if the sales order line comes from an expense or a vendor bills",
    )

    # Generic configuration fields
    product_id = fields.Many2one(
        comodel_name="product.product",
        string="Product",
        change_default=True,
        ondelete="restrict",
        index="btree_not_null",
        domain=[("sale_ok", "=", True)],
        check_company=True,
    )
    product_template_id = fields.Many2one(
        string="Product Template",
        comodel_name="product.template",
        compute="_compute_product_template_id",
        readonly=False,
        search="_search_product_template_id",
        # previously related='product_id.product_tmpl_id'
        # not anymore since the field must be considered editable for product configurator logic
        # without modifying the related product_id when updated.
        # magic way to make sure the domain integrates the product domain, including the
        # check_company logic despite not being a check_company=True field
        ui_domain=lambda self: self._fields["product_id"]._description_domain(self.env),
    )

    product_template_attribute_value_ids = fields.Many2many(
        related="product_id.product_template_attribute_value_ids", depends=["product_id"]
    )
    product_custom_attribute_value_ids = fields.One2many(
        comodel_name="product.attribute.custom.value",
        inverse_name="sale_order_line_id",
        string="Custom Values",
        compute="_compute_custom_attribute_values",
        store=True,
        readonly=False,
        precompute=True,
        copy=True,
    )
    # M2M holding the values of product.attribute with create_variant field set to 'no_variant'
    # It allows keeping track of the extra_price associated to those attribute values and add them
    # to the SO line description
    product_no_variant_attribute_value_ids = fields.Many2many(
        comodel_name="product.template.attribute.value",
        string="Extra Values",
        compute="_compute_no_variant_attribute_values",
        store=True,
        readonly=False,
        precompute=True,
        ondelete="restrict",
    )
    is_product_archived = fields.Boolean(compute="_compute_is_product_archived")

    name = fields.Text(
        string="Description", compute="_compute_name", store=True, readonly=False, precompute=True
    )
    label = fields.Text(string="Label", compute="_compute_label", inverse="_inverse_label")

    product_uom_qty = fields.Float(
        string="Quantity",
        compute="_compute_product_uom_qty",
        digits="Product Unit",
        default=1.0,
        store=True,
        readonly=False,
        required=True,
        precompute=True,
    )
    product_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Unit",
        ui_domain="[('id', 'in', allowed_uom_ids)] if allowed_uom_ids or mandatory_product else []",
        compute="_compute_product_uom_id",
        store=True,
        readonly=False,
        precompute=True,
        ondelete="restrict",
    )
    allowed_uom_ids = fields.Many2many("uom.uom", compute="_compute_allowed_uom_ids")
    qty_available_today = fields.Float(compute="_compute_qty_at_date")
    virtual_available_at_date = fields.Float(compute="_compute_qty_at_date", digits="Product Unit")
    display_qty_widget = fields.Boolean(compute="_compute_display_qty_widget")
    is_storable = fields.Boolean(related="product_id.is_storable")
    scheduled_date = fields.Datetime(string="Delivery Date", compute="_compute_qty_at_date")
    linked_line_id = fields.Many2one(
        string="Linked Order Line",
        comodel_name="sale.order.line",
        ondelete="cascade",
        ui_domain="[('order_id', '=', order_id)]",
        copy=False,
        index="btree_not_null",
    )
    linked_line_ids = fields.One2many(
        string="Linked Order Lines", comodel_name="sale.order.line", inverse_name="linked_line_id"
    )
    categ_id = fields.Many2one(related="product_id.categ_id")
    # Uniquely identifies this sale order line before the record is saved in the DB, i.e. before the
    # record has an `id`.
    virtual_id = fields.Char()
    # Links this sale order line to another sale order line, via its `virtual_id`.
    linked_virtual_id = fields.Char()
    # Local storage of this sale order line's selected combo items, iff this is a combo product
    # line.
    selected_combo_items = fields.Char(store=False)
    combo_item_id = fields.Many2one(comodel_name="product.combo.item")

    # Pricing fields
    tax_ids = fields.Many2many(
        comodel_name="account.tax",
        string="Taxes",
        compute="_compute_tax_ids",
        store=True,
        readonly=False,
        precompute=True,
        context={"active_test": False, "hide_original_tax_ids": True},
        check_company=True,
        ui_domain="[('type_tax_use', '=', 'sale'), ('country_id', '=', tax_country_id)]",
    )
    document_tax_mode = fields.Selection(related="order_id.document_tax_mode")

    # Tech field caching pricelist rule used for price & discount computation
    pricelist_item_id = fields.Many2one(
        comodel_name="product.pricelist.item", compute="_compute_pricelist_item_id"
    )

    price_unit = fields.Float(
        string="Unit Price",
        compute="_compute_price_unit",
        min_display_digits="Product Price",
        store=True,
        readonly=False,
        required=True,
        precompute=True,
    )
    technical_price_unit = fields.Float()

    discount = fields.Float(
        string="Discount (%)",
        compute="_compute_discount",
        min_display_digits="Discount",
        store=True,
        readonly=False,
        precompute=True,
    )

    price_subtotal = fields.Monetary(
        string="Subtotal", compute="_compute_amount", store=True, precompute=True
    )
    price_tax = fields.Float(
        string="Total Tax", compute="_compute_amount", store=True, precompute=True
    )
    price_total = fields.Monetary(
        string="Total", compute="_compute_amount", store=True, precompute=True
    )
    price_reduce_taxexcl = fields.Monetary(
        string="Price Reduce Tax excl",
        compute="_compute_price_reduce_taxexcl",
        store=True,
        precompute=True,
    )
    price_reduce_taxinc = fields.Monetary(
        string="Price Reduce Tax incl",
        compute="_compute_price_reduce_taxinc",
        store=True,
        precompute=True,
    )

    margin = fields.Float(
        string="Margin",
        min_display_digits="Product Price",
        compute="_compute_margin",
        precompute=True,
        store=True,
        readonly=False,
        copy=False,
        groups="base.group_user",
    )
    margin_percent = fields.Float(
        string="Margin (%)",
        compute="_compute_margin_percent",
        precompute=True,
        store=True,
        readonly=False,
        copy=False,
        groups="base.group_user",
    )
    purchase_price = fields.Float(
        string="Unit Cost",
        min_display_digits="Product Price",
        compute="_compute_purchase_price",
        precompute=True,
        store=True,
        readonly=False,
        copy=False,
        groups="base.group_user",
    )

    customer_lead = fields.Integer(
        string="Lead Time",
        compute="_compute_customer_lead",
        store=True,
        readonly=False,
        required=True,
        precompute=True,
        help="Number of days between the order confirmation and the shipping of the products",
    )

    qty_delivered_method = fields.Selection(
        selection=[("manual", "Manual"), ("analytic", "Analytic From Expenses")],
        string="Method to update delivered qty",
        compute="_compute_qty_delivered_method",
        store=True,
        precompute=True,
        help="According to product configuration, the delivered quantity can be automatically"
        " computed by mechanism:\n"
        "  - Manual: the quantity is set manually on the line\n"
        "  - Analytic From expenses: the quantity is the quantity sum from posted expenses\n"
        "  - Timesheet: the quantity is the sum of hours recorded on tasks linked to this line\n"
        "  - Stock Moves: the quantity comes from confirmed pickings\n",
    )
    qty_delivered = fields.Float(
        string="Delivery Quantity",
        compute="_compute_qty_delivered",
        default=0.0,
        digits="Product Unit",
        store=True,
        readonly=False,
        copy=False,
    )
    qty_delivered_percent = fields.Float(
        string="Delivered (%)", compute="_compute_qty_delivered_percent", readonly=False
    )
    qty_overage = fields.Float(compute="_compute_qty_overage", digits="Product Unit")

    # Analytic & Invoicing fields
    invoice_policy = fields.Selection(
        string="Invoicing Policy",
        selection=[("order", "Ordered quantities"), ("delivery", "Delivered quantities")],
        compute="_compute_invoice_policy",
        search="_search_invoice_policy",
    )
    qty_invoiced = fields.Float(
        string="Invoiced Quantity",
        compute="_compute_qty_invoiced",
        digits="Product Unit",
        store=True,
    )
    qty_invoiced_posted = fields.Float(
        string="Invoiced Quantity (posted)",
        compute="_compute_qty_invoiced_posted",
        digits="Product Unit",
    )
    qty_to_invoice = fields.Float(
        string="Quantity To Invoice",
        compute="_compute_qty_to_invoice",
        digits="Product Unit",
        store=True,
    )

    analytic_line_ids = fields.One2many(
        comodel_name="account.analytic.line", inverse_name="so_line", string="Analytic lines"
    )
    # precomputed as the amounts, which are precomputed, read it to prepare the tax base lines
    analytic_distribution = fields.Json(
        compute="_compute_analytic_distribution", store=True, precompute=True
    )

    invoice_lines = fields.Many2many(
        comodel_name="account.move.line",
        relation="sale_order_line_invoice_rel",
        column1="order_line_id",
        column2="invoice_line_id",
        string="Invoice Lines",
        copy=False,
    )
    invoice_status = fields.Selection(
        selection=[
            ("upselling", "Upselling Opportunity"),
            ("invoiced", "Fully Invoiced"),
            ("to invoice", "To Invoice"),
            ("no", "Nothing to Invoice"),
        ],
        string="Invoice Status",
        compute="_compute_invoice_status",
        store=True,
    )

    untaxed_amount_invoiced = fields.Monetary(
        string="Untaxed Invoiced Amount", compute="_compute_untaxed_amount_invoiced", store=True
    )
    amount_invoiced = fields.Monetary(
        string="Invoiced Amount",
        compute="_compute_amount_invoiced",
        compute_sudo=True,  # ensure same access as `untaxed_amount_invoiced`
    )
    untaxed_amount_to_invoice = fields.Monetary(
        string="Untaxed Amount To Invoice", compute="_compute_untaxed_amount_to_invoice", store=True
    )
    amount_to_invoice = fields.Monetary(
        string="Un-invoiced Balance",
        compute="_compute_amount_to_invoice",
        compute_sudo=True,  # ensure same access as `untaxed_amount_to_invoice`
    )
    amount_to_invoice_at_date = fields.Float(
        string="Amount", compute="_compute_amount_to_invoice_at_date"
    )
    accrual_move_ids = fields.Many2many(
        comodel_name="account.move",
        relation="sale_order_line_accrual_move_rel",
        column1="order_line_id",
        column2="move_id",
        string="Accrual Entries",
        copy=False,
        help="Accrual entries generated for this line, so it isn't accrued again while one is "
        "still standing (posted, not yet reversed or cancelled).",
    )

    # Same than `qty_delivered` and `qty_invoiced` but non-stored and depending of the context.
    qty_delivered_at_date = fields.Float(
        string="Delivered", compute="_compute_qty_delivered_at_date", digits="Product Unit"
    )
    qty_invoiced_at_date = fields.Float(
        string="Invoiced", compute="_compute_qty_invoiced_at_date", digits="Product Unit"
    )
    deferred_revenue = fields.Boolean(
        string="Deferred Revenue", search="_search_deferred_revenue", store=False
    )
    invoice_to_be_issued = fields.Boolean(
        string="Invoice to be Issued", search="_search_invoice_to_be_issued", store=False
    )

    # Technical field holding custom data for the taxes computation engine.
    extra_tax_data = fields.Json()

    # Technical computed fields for UX purposes (hide/make fields readonly, ...)
    product_type = fields.Selection(related="product_id.type", depends=["product_id"])
    service_tracking = fields.Selection(
        related="product_id.service_tracking", depends=["product_id"]
    )
    product_updatable = fields.Boolean(
        string="Can Edit Product", compute="_compute_product_updatable"
    )
    product_uom_readonly = fields.Boolean(compute="_compute_product_uom_readonly")
    tax_calculation_rounding_method = fields.Selection(
        related="company_id.tax_calculation_rounding_method",
        string="Tax calculation rounding method",
        readonly=True,
    )
    company_price_include = fields.Selection(related="company_id.account_price_include")
    sale_line_warn_msg = fields.Text(related="product_id.sale_line_warn_msg")

    # Section-related fields
    parent_id = fields.Many2one(
        string="Parent Section Line", comodel_name="sale.order.line", compute="_compute_parent_id"
    )  # The section or subsection this line belongs to.
    collapse_prices = fields.Boolean(
        string="Collapse Prices", copy=True, default=False
    )  # Whether this section's lines' prices will be hidden in reports and in the portal.
    collapse_composition = fields.Boolean(
        string="Collapse Composition", copy=True, default=False
    )  # Whether this section's lines will be hidden in reports and in the portal.
    line_number_offset = fields.Integer(compute="_compute_line_number_offset")
    selected_combo_item_qty = fields.Integer(
        string="Selected Quantity",
        help="Remembers the initial quantity selected for this combo item.",
        default=1,
    )

    mandatory_product = fields.Boolean(
        string="Is Product Mandatory", compute="_compute_mandatory_product"
    )
    section_qty = fields.Float(
        string="Section Quantity",
        digits="Product Unit",
        compute="_compute_section_qty",
        precompute=True,
        store=True,
        readonly=False,
    )  # The total quantity of the section
    section_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Section Unit of Measure",
        compute="_compute_section_uom_id",
        precompute=True,
        store=True,
        readonly=False,
    )  # The unit of measure of the section

    # === COMPUTE METHODS ===#

    @api.depends("order_partner_id", "order_id", "product_id")
    def _compute_display_name(self):
        name_per_id = self._additional_name_per_id()
        for so_line in self.sudo():
            if so_line.order_partner_id.lang:
                so_line = so_line.with_context(lang=so_line.order_id._get_lang())

            description = (so_line.name or "").split("\n", 1)[0]
            default_name = so_line._get_sale_order_line_multiline_description_sale()
            if so_line.product_id and (
                so_line.name
                in {
                    default_name,
                    f"{so_line.product_id.display_name}\n{default_name}",
                    so_line.product_id.display_name,
                }
            ):
                # if name (or old product display_name + name) matches the multiline description,
                # use product's display name
                description = so_line.product_id.display_name

            name = f"{so_line.order_id.name} - {description}"
            additional_name = name_per_id.get(so_line.id)
            if additional_name:
                name = f"{name} {additional_name}"
            so_line.display_name = name

    @api.depends("product_id")
    def _compute_product_template_id(self):
        for line in self:
            line.product_template_id = line.product_id.product_tmpl_id

    def _search_product_template_id(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        domain = Domain("product_id.product_tmpl_id", operator, value)
        if operator == "in" and False in value:  # relation may be falsy
            domain |= Domain("product_id", "=", False)
        return domain

    @api.depends("product_id")
    def _compute_is_product_archived(self):
        for line in self:
            line.is_product_archived = line.product_id and not line.product_id.active

    @api.depends("product_id")
    def _compute_custom_attribute_values(self):
        for line in self:
            if not line.product_id:
                line.product_custom_attribute_value_ids = False
                continue
            if not line.product_custom_attribute_value_ids:
                continue
            valid_values = line.product_id.product_tmpl_id.valid_product_template_attribute_line_ids.product_template_value_ids  # noqa: E501
            # remove the is_custom values that don't belong to this template
            for pacv in line.product_custom_attribute_value_ids:
                if pacv.custom_product_template_attribute_value_id not in valid_values:
                    line.product_custom_attribute_value_ids -= pacv

    @api.depends("product_id")
    def _compute_no_variant_attribute_values(self):
        for line in self:
            if not line.product_id:
                line.product_no_variant_attribute_value_ids = False
                continue
            if not line.product_no_variant_attribute_value_ids:
                continue
            valid_values = line.product_id.product_tmpl_id.valid_product_template_attribute_line_ids.product_template_value_ids  # noqa: E501
            # remove the no_variant attributes that don't belong to this template
            for ptav in line.product_no_variant_attribute_value_ids:
                if ptav._origin not in valid_values:
                    line.product_no_variant_attribute_value_ids -= ptav

    @api.depends("product_id", "linked_line_id", "linked_line_ids")
    def _compute_name(self):
        for line in self:
            if not line.product_id and not line.is_downpayment:
                continue

            lang = line.order_id._get_lang()
            if lang != self.env.lang:
                line = line.with_context(lang=lang)

            if line.product_id:
                line.name = line._get_sale_order_line_multiline_description_sale()
                continue

            if line.is_downpayment:
                line.name = line._get_downpayment_description()

    def _get_sale_order_line_multiline_description_sale(self):
        """Compute a default multiline description for this sales order line.

        In most cases the product description is enough, but sometimes we need to append
        information that only exists on the sale order line itself (custom and
        no_variant attributes, ...).
        """
        self.ensure_one()

        description_parts = []

        if self.product_id.description_sale:
            description_parts.append(
                self.product_id.get_product_multiline_description_sale(with_display_name=False)
            )

        variants = self._get_sale_order_line_multiline_description_variants()
        if variants:
            description_parts.append(variants)

        if self.linked_line_id and not self.combo_item_id:
            description_parts.append(
                self.env._(
                    "Option for: %s",
                    self.linked_line_id.product_id.with_context(
                        display_default_code=False
                    ).display_name,
                )
            )

        return "\n".join(description_parts)

    def _get_sale_order_line_multiline_description_variants(self):
        """When using no_variant attributes or is_custom values, the product
        itself is not sufficient to create the description: we need to add
        information about those special attributes and values.

        :return: the description related to special variant attributes/values
        :rtype: string
        """
        no_variant_ptavs = self.product_no_variant_attribute_value_ids._origin.filtered(
            # Only describe the attributes where a choice was made by the customer
            lambda ptav: ptav.display_type == "multi" or ptav.attribute_line_id.value_count > 1
        )
        if not self.product_custom_attribute_value_ids and not no_variant_ptavs:
            return ""

        lines = []

        custom_ptavs = (
            self.product_custom_attribute_value_ids.custom_product_template_attribute_value_id
        )
        multi_ptavs = no_variant_ptavs.filtered(lambda ptav: ptav.display_type == "multi").sorted()

        # display the no_variant attributes, except those that are also
        # displayed by a custom (avoid duplicate description)
        lines.extend((no_variant_ptavs - multi_ptavs - custom_ptavs).mapped("display_name"))

        # display the selected values per attribute on a single for a multi checkbox
        for pta, ptavs in groupby(multi_ptavs, lambda ptav: ptav.attribute_id):
            lines.append(
                self.env._(
                    "%(attribute)s: %(values)s",
                    attribute=pta.name,
                    values=", ".join(ptav.name for ptav in ptavs),
                )
            )

        # Sort the values according to _order settings, because it doesn't work for virtual records
        # in onchange
        sorted_custom_ptav = self.product_custom_attribute_value_ids.custom_product_template_attribute_value_id.sorted()  # noqa: E501
        for patv in sorted_custom_ptav:
            pacv = self.product_custom_attribute_value_ids.filtered(
                lambda pcav: pcav.custom_product_template_attribute_value_id == patv
            )
            lines.append(pacv.display_name)

        return "\n".join(lines)

    def _get_downpayment_description(self):
        self.ensure_one()
        if self.display_type:
            return self.env._("Down Payments")

        dp_state = self._get_downpayment_state()
        name = self.env._("Down Payment")
        if dp_state == "draft":
            name = self.env._(
                "Down Payment: %(date)s (Draft)",
                date=format_date(self.env, self.create_date.date()),
            )
        elif dp_state == "cancel":
            name = self.env._("Down Payment (Cancelled)")
        else:
            invoices = (
                self
                ._get_invoice_lines()
                .filtered(lambda aml: aml.quantity >= 0)
                .move_id.filtered(lambda move: move.move_type == "out_invoice")
            )
            # A reversed and re-issued down payment (Reverse and Create Invoice)
            # links both invoices to this line; keep the active (non-reversed) one.
            invoice = invoices.filtered(lambda move: move.payment_state != "reversed") or invoices
            if len(invoice) == 1 and invoice.payment_reference and invoice.invoice_date:
                name = self.env._(
                    "Down Payment (ref: %(reference)s on %(date)s)",
                    reference=invoice.payment_reference,
                    date=format_date(self.env, invoice.invoice_date),
                )

        return name

    @api.depends("product_id", "name", "order_id.partner_id")
    def _compute_label(self):
        for line in self:
            if not line.product_id:
                line.label = line.name
                continue

            product_display_name = line.with_context(
                lang=line.order_id._get_lang()
            )._get_product_display_name()
            if not line.name:
                line.label = product_display_name
            elif line.name.splitlines()[0] == product_display_name:
                # If description already holds the product name, use it as label
                line.label = line.name
            else:
                line.label = product_display_name + "\n" + line.name

    def _inverse_label(self):
        for line in self:
            if line.product_id and line.label:
                product_display_name = line.with_context(
                    lang=line.order_id._get_lang()
                )._get_product_display_name()
                line.name = line.label.removeprefix(product_display_name).removeprefix("\n")
            else:
                line.name = line.label

    def _get_product_display_name(self):
        """Get the product display name for this sale order line."""
        self.ensure_one()
        return self.product_id.display_name

    @api.depends("display_type", "product_id")
    def _compute_product_uom_qty(self):
        for line in self:
            if line.display_type:
                line.product_uom_qty = 0.0

    @api.depends("product_id", "display_type")
    def _compute_product_uom_id(self):
        unit_uom = self.env["product.template"]._default_uom_id()
        for line in self:
            if line.display_type:
                line.product_uom_id = False
            elif not line.product_id and not line.is_downpayment:
                line.product_uom_id = unit_uom
            else:
                line.product_uom_id = line.product_id.uom_id

    @api.depends("product_id")
    def _compute_allowed_uom_ids(self):
        for line in self:
            line.allowed_uom_ids = line.product_id._get_available_uoms()

    @api.depends("product_id", "company_id")
    def _compute_tax_ids(self):
        lines_by_company = defaultdict(lambda: self.env["sale.order.line"])
        cached_taxes = {}
        for line in self:
            if line.product_type == "combo":
                line.tax_ids = False
                continue
            lines_by_company[line.company_id] += line
        for company, lines in lines_by_company.items():
            for line in lines.with_company(company):
                taxes = None
                if line.product_id:
                    taxes = line.product_id.taxes_id._filter_taxes_by_company()
                # if it's a productless line add default company's tax
                if not taxes and not line.product_id and not line.display_type:
                    taxes = company.account_sale_tax_id
                if not taxes:
                    line.tax_ids = False
                    continue
                fiscal_position = line.order_id.fiscal_position_id
                cache_key = (fiscal_position.id, company.id, tuple(taxes.ids))
                cache_key += line._get_custom_compute_tax_cache_key()
                if cache_key in cached_taxes:
                    result = cached_taxes[cache_key]
                else:
                    result = fiscal_position.map_tax(taxes)
                    cached_taxes[cache_key] = result

                if (
                    line.env.context.get("recompute_unit_price_on_tax_change", False)
                    and result != line.tax_ids
                ):
                    line.mark_to_compute(["price_unit"])

                # If company_id is set, always filter taxes by the company
                line.tax_ids = result

    def _get_custom_compute_tax_cache_key(self):
        """Provide a hook method to modify the cache key used during taxes computation."""
        return tuple()

    @api.depends("product_id", "product_uom_id", "product_uom_qty")
    def _compute_pricelist_item_id(self):
        for line in self:
            if not line.product_id or line.display_type or not line.order_id.pricelist_id:
                line.pricelist_item_id = False
            else:
                line.pricelist_item_id = line.order_id.pricelist_id._get_product_rule(
                    # No need for the price context, we're not considering the price here
                    product=line.product_id,
                    **line._get_pricelist_kwargs(),
                )

    @api.depends("product_id", "product_uom_id", "product_uom_qty")
    def _compute_price_unit(self):
        def has_manual_price(line):
            # `line.currency_id` can be False for NewId records
            currency = (
                line.currency_id or line.company_id.currency_id or line.env.company.currency_id
            )
            return currency.compare_amounts(line.technical_price_unit, line.price_unit)

        force_recompute = self.env.context.get("force_price_recomputation")
        for line in self:
            # Don't compute the price for deleted lines or lines for which the
            # price unit doesn't come from the product.
            if not line.order_id or line.is_downpayment or line._is_global_discount():
                continue

            if line.qty_invoiced > 0 or (
                line.product_id.reinvoice_policy == "cost" and line.is_expense
            ):
                continue

            manual_price = has_manual_price(line)

            # If the price was manually set (!= technical_price_unit), price shouldn't be reset
            # unless it was requested (pricelist change).
            if not force_recompute and manual_price:
                continue

            # The price of productless lines shouldn't be reset when the pricelist changes
            if force_recompute and not line.product_id and manual_price:
                continue

            line = line.with_context(sale_write_from_compute=True)
            if not line.product_uom_id or not line.product_id:
                line.price_unit = 0.0
                line.technical_price_unit = 0.0
            else:
                line._reset_price_unit()

    @api.depends("is_storable", "product_uom_qty", "qty_delivered", "state", "product_uom_id")
    def _compute_display_qty_widget(self):
        """Compute the visibility of the inventory widget."""
        for line in self:
            qty_to_deliver = line.product_uom_qty - line.qty_delivered
            if line.state in ("draft", "sent", "sale") and line.is_storable and qty_to_deliver > 0:
                line.display_qty_widget = True
            else:
                line.display_qty_widget = False

    @api.depends("product_id", "order_id.commitment_date", "display_qty_widget")
    def _compute_qty_at_date(self):
        """Compute the quantity forecasted of product at delivery date."""
        self.scheduled_date = fields.Date.context_today(self)
        self.virtual_available_at_date = 0
        self.qty_available_today = 0
        for line in self:
            if not line.display_qty_widget:
                continue
            schedule_date = line.order_id.commitment_date or line._expected_date()
            line.scheduled_date = schedule_date
            line.virtual_available_at_date = line.product_id.with_context(
                to_date=schedule_date
            ).virtual_available
            line.qty_available_today = line.product_id.free_qty

    def _reset_price_unit(self):
        self.ensure_one()

        line = self.with_company(self.company_id)
        price = line._get_display_price()
        product_taxes = line.product_id.taxes_id._filter_taxes_by_company(line.company_id)
        price_unit = line.product_id._get_tax_included_unit_price_from_price(
            price,
            product_taxes=product_taxes,
            fiscal_position=line.order_id.fiscal_position_id,
            document_tax_mode=line.document_tax_mode,
        )
        price_unit = line.product_id._adapt_price_unit_to_document_tax_mode(
            price_unit, product_taxes, line.product_uom_id, line.document_tax_mode
        )
        line.update({"price_unit": price_unit, "technical_price_unit": price_unit})

    def _get_order_date(self):
        self.ensure_one()
        return self.order_id.date_order

    def _get_display_price(self):
        """Compute the displayed unit price for a given line.

        Overridden in custom flows:
        * where the price is not specified by the pricelist
        * where the discount is not specified by the pricelist

        Note: self.ensure_one()
        """
        self.ensure_one()

        if self.product_type == "combo":
            return 0  # The display price of a combo line should always be 0.
        if self.combo_item_id:
            return self._get_combo_item_display_price()
        return self._get_display_price_ignore_combo()

    def _get_display_price_ignore_combo(self):
        """Allow to compute the display price of a SOL, while ignoring combo logic.

        I.e. this method returns the display price of a SOL as if it were neither a combo line nor a
        combo item line.
        """
        self.ensure_one()

        pricelist_price = self._get_pricelist_price()

        if not self.pricelist_item_id.is_plain_discount:
            # No pricelist rule found => no discount from pricelist
            return pricelist_price

        base_price = self._get_pricelist_price_before_discount()

        # negative discounts (= surcharge) are included in the display price
        return max(base_price, pricelist_price)

    def _get_pricelist_price(self):
        """Compute the price given by the pricelist for the given line information.

        :return: the product sales price in the order currency (without taxes)
        :rtype: float
        """
        self.ensure_one()
        self.product_id.ensure_one()

        return self.pricelist_item_id._compute_price(
            product=self.product_id.with_context(**self._get_product_price_context()),
            **self._get_pricelist_kwargs(),
        )

    def _get_pricelist_kwargs(self):
        return {
            "quantity": self.product_uom_qty or 1.0,
            "uom": self.product_uom_id,
            "date": self._get_order_date(),
            "currency": self.currency_id,
        }

    def _get_product_price_context(self):
        """Give the context for product price computation.

        :return: additional context to consider extra prices from attributes in the base product
                 price.
        :rtype: dict
        """
        self.ensure_one()
        return self.product_id._get_product_price_context(
            self.product_no_variant_attribute_value_ids
        )

    def _get_pricelist_price_context(self):
        """Provide the context supposed to be used for the old contextual price logic.

        PLEASE DO NOT USE in new code, this contextual logic is a relicate that should be dropped
        someday.
        """
        self.ensure_one()
        return {
            "pricelist": self.order_id.pricelist_id.id,
            "uom": self.product_uom_id.id,
            "quantity": self.product_uom_qty,
            "date": self._get_order_date(),
        }

    def _get_pricelist_price_before_discount(self):
        """Compute the price used as base for the pricelist price computation.

        :return: the product sales price in the order currency (without taxes)
        :rtype: float
        """
        self.ensure_one()
        self.product_id.ensure_one()

        return self.pricelist_item_id._compute_price_before_discount(
            product=self.product_id.with_context(**self._get_product_price_context()),
            **self._get_pricelist_kwargs(),
        )

    def _get_combo_item_display_price(self):
        """Compute the display price of this SOL's combo item.

        This SOL's quantity is split into an "included" portion (within the combo choice's
        `included_qty`) and an "extra" portion (beyond it, or the entirety of it for an optional
        combo choice whose `included_qty` is 0):
        - The included portion's price is a fraction of its combo product's price (i.e. the
          product of type `combo` which is referenced in this SOL's linked line). It is
          independent of the combo item's product (i.e. the product referenced in this SOL). The
          combo's `base_price` is used to prorate the price of this combo with respect to the
          other combos in the combo product.
        - The extra portion is priced at this product's normal sale price, like a standalone
          product, since nothing beyond `included_qty` is included in the combo product's price.

        When a combo choice allows selecting more than one product (i.e. several SOLs share the
        same combo choice), the included quota is consumed by the sibling SOLs in `sequence`
        order, this one included: whichever SOL comes first gets priority on the included quota.

        Note: this method will throw if this SOL has no combo item or no linked combo product.
        """
        self.ensure_one()

        if not self.product_uom_qty:
            return 0.0

        combo = self.combo_item_id.combo_id
        included_qty, extra_qty = self._split_combo_item_qty(combo)

        # Add the extra price of this combo item, as well as the extra prices of any `no_variant`
        # attributes, to the included portion's price.
        extra_price = self.combo_item_id.currency_id._convert(
            from_amount=self.combo_item_id.extra_price
            + self.product_id._get_no_variant_attributes_price_extra(
                self.product_no_variant_attribute_value_ids
            ),
            to_currency=self.currency_id,
            company=self.company_id,
            date=self.order_id.date_order,
        )
        included_price = 0.0
        if included_qty:
            combo_line = self._get_linked_line()
            combo_product_price = combo_line._get_display_price_ignore_combo()
            combo_prices = self.env["product.template"]._get_combo_choice_prices(
                combo_line.product_template_id,
                combo_product_price,
                self.currency_id,
                self.company_id,
                self.order_id.date_order,
            )
            included_price = (
                combo_prices[combo] / (combo.included_qty or 1) + extra_price
            ) * included_qty

        extra_price_total = 0.0
        if extra_qty:
            # Priced like a standalone product: no combo-specific `extra_price` applies here.
            extra_price_total = self._get_display_price_ignore_combo() * extra_qty

        return (included_price + extra_price_total) / self.product_uom_qty

    def _split_combo_item_qty(self, combo):
        """Split this combo item line's quantity into its "included" (free) and "extra" (priced
        at the product's normal sale price) portions.

        Sibling lines selecting items from the same combo choice are processed in `sequence`
        order: each one consumes as much of the combo choice's `included_qty` allowance as it
        can, in turn, before any later sibling.

        :param product.combo combo: The combo choice this SOL's combo item belongs to.
        :rtype: tuple(float, float)
        :return: The (included, extra) quantities.
        """
        self.ensure_one()
        # `self` is always one of its own siblings, regardless of whether `_get_linked_lines()`
        # manages to find it back (e.g. it may not, while this line is being recomputed as part of
        # an onchange, if `self` isn't yet reachable from `self.order_id.order_line`).
        siblings = (
            (self | self._get_linked_line()._get_linked_lines())
            .filtered(lambda line: line.combo_item_id.combo_id == combo)
            .sorted("sequence")
        )
        for line, included_qty, extra_qty in combo._split_included_extra_qty([
            (line, line.product_uom_qty) for line in siblings
        ]):
            if line == self:
                return included_qty, extra_qty
        # `self` should always be among its own siblings; this is a defensive fallback.
        return 0.0, self.product_uom_qty

    @api.depends("product_id", "product_uom_id", "product_uom_qty")
    def _compute_discount(self):
        discount_precision = self.env["decimal.precision"].precision_get("Discount")
        for line in self:
            if not line.product_id or line.display_type:
                line.discount = 0.0

            if not (line.order_id.pricelist_id and line.product_uom_id):
                continue

            if line.combo_item_id:
                line.discount = line._get_linked_line().discount
                continue

            line.discount = 0.0

            if not line.pricelist_item_id.is_plain_discount:
                # No pricelist rule was found for the product
                # therefore, the pricelist didn't apply any discount/change
                # to the existing sales price.
                continue

            line = line.with_company(line.company_id)
            pricelist_price = line._get_pricelist_price()
            base_price = line._get_pricelist_price_before_discount()

            if base_price != 0:  # Avoid division by zero
                discount = (base_price - pricelist_price) / base_price * 100
                if (discount > 0 and base_price > 0) or (discount < 0 and base_price < 0):
                    # only show negative discounts if price is negative
                    # otherwise it's a surcharge which shouldn't be shown to the customer
                    line.discount = float_round(discount, precision_digits=discount_precision)

    def _prepare_base_line_for_taxes_computation(self, **kwargs):
        """Convert the current record to a dictionary in order to use the generic taxes computation
        method defined on account.tax.

        :return: A python dictionary.
        :rtype: dict
        """
        self.ensure_one()
        company = self.order_id.company_id or self.env.company
        base_values = {
            "tax_ids": self.tax_ids,
            "quantity": self.product_uom_qty,
            "partner_id": self.order_id.partner_id,
            "currency_id": self.order_id.currency_id or company.currency_id,
            "rate": self.order_id.currency_rate,
            "name": self.name,
            "document_tax_mode": self.order_id.document_tax_mode,
        }
        if self._is_global_discount():
            base_values["special_type"] = "global_discount"
        elif self.is_downpayment:
            base_values["special_type"] = "down_payment"
        base_values.update(kwargs)
        return self.env["account.tax"]._prepare_base_line_for_taxes_computation(self, **base_values)

    def _is_global_discount(self):
        self.ensure_one()
        return self.extra_tax_data and self.extra_tax_data.get("computation_key", "").startswith(
            "global_discount,"
        )

    @api.depends("product_uom_qty", "discount", "price_unit", "tax_ids", "document_tax_mode")
    def _compute_amount(self):
        for line in self:
            base_line = line._prepare_base_line_for_taxes_computation()
            line._get_taxed_base_line(base_line)
            line.price_subtotal = base_line["tax_details"]["total_excluded_currency"]
            line.price_total = base_line["tax_details"]["total_included_currency"]
            line.price_tax = line.price_total - line.price_subtotal

    @api.depends("price_subtotal", "product_uom_qty")
    def _compute_price_reduce_taxexcl(self):
        for line in self:
            line.price_reduce_taxexcl = (
                line.price_subtotal / line.product_uom_qty if line.product_uom_qty else 0.0
            )

    @api.depends("price_total", "product_uom_qty")
    def _compute_price_reduce_taxinc(self):
        for line in self:
            line.price_reduce_taxinc = (
                line.price_total / line.product_uom_qty if line.product_uom_qty else 0.0
            )

    @api.depends("product_id", "company_id", "currency_id", "product_uom_id")
    def _compute_purchase_price(self):
        for line in self:
            if not line._is_product_line():
                line.purchase_price = 0.0
                continue
            if line.product_id:
                line = line.with_company(line.company_id)

                # Convert the cost to the line UoM
                product_cost = line.product_id.uom_id._compute_price(
                    line.product_id.standard_price, line.product_uom_id
                )

                line.purchase_price = line._convert_to_sol_currency(
                    product_cost, line.product_id.cost_currency_id
                )

    @api.depends("price_subtotal", "product_uom_qty", "purchase_price")
    def _compute_margin(self):
        for line in self:
            total_cost = line.purchase_price * line._get_product_qty()
            line.margin = line._get_subtotal() - total_cost

    @api.depends("margin")
    def _compute_margin_percent(self):
        for line in self:
            if line_subtotal := line._get_subtotal():
                line.margin_percent = float_round(
                    line.margin / line_subtotal, precision_digits=MARGIN_PERCENT_PRECISION
                )
            else:
                line.margin_percent = None

    @api.depends("product_id", "company_id")
    def _compute_customer_lead(self):
        for line in self:
            line.customer_lead = line.product_id.with_company(line.company_id).sale_delay

    @api.depends("is_expense", "product_id")
    def _compute_qty_delivered_method(self):
        """Compute the method used to compute the quantity delivered for the given lines.

        Available choices in `sale`:

        - analytic (sum of analytic unit_amount)
        - manual (set manually on SOL)
        """
        self.qty_delivered_method = "manual"
        for line in self:
            if line.is_expense:
                line.qty_delivered_method = "analytic"
            elif line.product_id.type == "service":
                line.qty_delivered_method = line.product_id.service_type
            elif line.product_id.type == "consu":
                line.qty_delivered_method = line._get_consu_qty_delivered_method()

            # If product has a reinvoice policy and no specific delivered method, its delivered
            # quantities should still be computed through analytic lines.
            # For other delivery methods, they are expected to add their own quantities to the
            # quantities already provided by the `_prepare_qty_delivered` method, including
            # analytic lines quantities for reinvoiceable products.
            if (
                line.qty_delivered_method == "manual"
                and line.product_id
                and line.product_id.reinvoice_policy != "no"
            ):
                line.qty_delivered_method = "analytic"

    def _get_consu_qty_delivered_method(self):
        return "manual"

    @api.depends(
        "qty_delivered_method",
        "analytic_line_ids",
        "analytic_line_ids.so_line",
        "analytic_line_ids.unit_amount",
        "analytic_line_ids.product_uom_id",
        "analytic_line_ids.product_id",
    )
    def _compute_qty_delivered(self):
        """Compute the delivered quantity of the SO lines."""
        delivered_qties = self._prepare_qty_delivered()
        for so_line in self:
            if not so_line.qty_delivered or so_line in delivered_qties:
                so_line.qty_delivered = delivered_qties[so_line]

    @api.depends("qty_delivered", "product_uom_qty")
    def _compute_qty_delivered_percent(self):
        for line in self:
            if line.product_uom_qty:
                line.qty_delivered_percent = line.qty_delivered / line.product_uom_qty
            else:
                line.qty_delivered_percent = 1

    @api.onchange("qty_delivered_percent")
    def _onchange_qty_delivered_percent(self):
        for line in self:
            line.qty_delivered = line.qty_delivered_percent * line.product_uom_qty

    @api.depends("qty_delivered")
    @api.depends_context("accrual_entry_date")
    def _compute_qty_delivered_at_date(self):
        if not self._date_in_the_past():
            # Avoid useless compute if we don't look in the past.
            for line in self:
                line.qty_delivered_at_date = line.qty_delivered
            return
        delivered_qties = self._prepare_qty_delivered()
        for line in self:
            line.qty_delivered_at_date = delivered_qties[line]

    def _prepare_qty_delivered(self):
        # compute for analytic lines
        delivered_qties = defaultdict(float)
        lines_by_analytic = self.filtered(
            lambda sol: sol.qty_delivered_method == "analytic" or sol._is_analytic_reinvoice_line()
        )
        domain = lines_by_analytic._get_delivered_quantity_by_analytic_domain()
        mapping = lines_by_analytic._get_delivered_quantity_by_analytic(domain)
        for so_line in lines_by_analytic:
            delivered_qties[so_line] = mapping.get(so_line.id or so_line._origin.id, 0.0)
        return delivered_qties

    @api.model
    def _get_delivered_quantity_by_analytic_domain(self):
        # amount = -(unit_amount x price), so a negative unit_amount results in a
        # positive amount, which would be excluded by amount <= 0 alone.
        return Domain.OR([Domain("amount", "<=", 0.0), Domain("unit_amount", "<", 0.0)])

    def _get_downpayment_state(self):
        self.ensure_one()

        if self.display_type:
            return ""

        invoice_lines = self._get_invoice_lines()
        if all(line.parent_state == "draft" for line in invoice_lines):
            return "draft"
        if all(line.parent_state == "cancel" for line in invoice_lines):
            return "cancel"

        return ""

    def _get_delivered_quantity_by_analytic(self, additional_domain):
        """Compute and return the delivered quantity of current SO lines, based on their related
        analytic lines.

        :param additional_domain: domain to restrict AAL to include in computation (required since
        timesheet is an AAL with a project ...)
        """
        result = defaultdict(float)

        # avoid recomputation if no SO lines concerned
        if not self:
            return result

        # group analytic lines by product uom and so line
        domain = Domain.AND([[("so_line", "in", self.ids)], additional_domain])
        data = self.env["account.analytic.line"]._read_group(
            domain,
            ["product_uom_id", "so_line"],
            ["unit_amount:sum", "move_line_id:count_distinct", "__count"],
        )

        # convert uom and sum all unit_amount of analytic lines to get the delivered qty of SO lines
        for uom, so_line, unit_amount_sum, move_line_id_count_distinct, count in data:
            if not uom:
                continue
            # avoid counting unit_amount twice when dealing with multiple analytic lines on the same
            # move line
            if move_line_id_count_distinct == 1 and count > 1:
                qty = unit_amount_sum / count
            else:
                qty = unit_amount_sum
            qty = uom._compute_quantity(qty, so_line.product_uom_id, rounding_method="HALF-UP")
            result[so_line.id] += qty

        return result

    @api.depends("product_id", "product_uom_qty", "qty_delivered")
    def _compute_qty_overage(self):
        for line in self:
            product = line.product_id
            if product.type == "service" and product.invoice_policy == "order":
                line.qty_overage = max(line.qty_delivered - line.product_uom_qty, 0)
            else:
                line.qty_overage = 0

    def _compute_invoice_policy(self):
        for line in self:
            if line.product_id:
                line.invoice_policy = line.product_id.invoice_policy
            else:
                line.invoice_policy = line.company_id.sale_invoice_policy

    def _search_invoice_policy(self, operator, value):  # noqa: PLR6301
        product_sol_domain = Domain("product_id", "!=", False) & Domain(
            "product_id.invoice_policy", operator, value
        )
        non_product_sol_domain = (
            Domain("display_type", "=", False)
            & Domain("product_id", "=", False)
            & Domain("company_id.sale_invoice_policy", operator, value)
        )

        return product_sol_domain | non_product_sol_domain

    @api.depends("invoice_lines.move_id.state", "invoice_lines.quantity")
    def _compute_qty_invoiced(self):
        """Compute the invoiced quantity invoiced.

        If case of a refund, the quantity invoiced is decreased. Note that this is the case only if
        the refund is generated from the SO and that is intentional: if a refund made would
        automatically decrease the invoiced quantity, then there is a risk of reinvoicing
        it automatically, which may not be wanted at all. That's why the refund has to be created
        from the SO.
        """
        invoiced_quantities = self._prepare_qty_invoiced()
        for line in self:
            line.qty_invoiced = invoiced_quantities[line]

    @api.depends("qty_invoiced")
    @api.depends_context("accrual_entry_date")
    def _compute_qty_invoiced_at_date(self):
        if not self._date_in_the_past():
            # Avoid useless compute if we don't look in the past.
            for line in self:
                line.qty_invoiced_at_date = line.qty_invoiced
            return
        invoiced_quantities = self._prepare_qty_invoiced()
        for line in self:
            line.qty_invoiced_at_date = invoiced_quantities[line]

    def _prepare_qty_invoiced(self):
        invoiced_qties = defaultdict(float)
        for line in self:
            invoice_lines = line._get_invoice_lines()
            for invoice_line in invoice_lines:
                if (
                    invoice_line.move_id.state != "cancel"
                    or invoice_line.move_id.payment_state == "invoicing_legacy"
                ) and line._affects_qty_invoiced(invoice_line):
                    if line.is_downpayment:
                        if not line.currency_id.is_zero(
                            sum(
                                invoice_lines.filtered(
                                    lambda l: (
                                        l.move_id.state != "cancel"
                                        or l.move_id.payment_state == "invoicing_legacy"
                                    )
                                ).mapped("balance")
                            )
                        ):
                            invoiced_qties[line] = 1
                            line.qty_invoiced = 1
                        else:
                            invoiced_qties[line] = 0
                            line.qty_invoiced = 0
                        continue
                    invoice_qty = invoice_line.product_uom_id._compute_quantity(
                        invoice_line.quantity, line.product_uom_id, round=False
                    )
                    if invoice_line.move_id.move_type == "out_invoice":
                        invoiced_qties[line] += invoice_qty
                    elif invoice_line.move_id.move_type == "out_refund":
                        invoiced_qties[line] -= invoice_qty
        return invoiced_qties

    @api.depends("invoice_lines.move_id.state", "invoice_lines.quantity")
    def _compute_qty_invoiced_posted(self):
        """Compute the invoiced quantity (only considereing posted invoices).

        The only difference with `_compute_qty_invoiced` lies in the fact that for accounting
        purposes, we only want the quantities of the posted invoices. We need a dedicated
        computation because the triggers are different and could lead to incorrect values for
        'qty_invoiced' when computed together.
        """
        for line in self:
            qty_invoiced_posted = 0.0
            for invoice_line in line._get_invoice_lines():
                if (
                    invoice_line.move_id.state == "posted"
                    or invoice_line.move_id.payment_state == "invoicing_legacy"
                ) and line._affects_qty_invoiced(invoice_line):
                    qty_unsigned = invoice_line.product_uom_id._compute_quantity(
                        invoice_line.quantity, line.product_uom_id
                    )
                    qty_signed = qty_unsigned * -invoice_line.move_id.direction_sign
                    qty_invoiced_posted += qty_signed
            line.qty_invoiced_posted = qty_invoiced_posted

    def _get_invoice_lines(self):
        self.ensure_one()
        if self.env.context.get("accrual_entry_date"):
            accrual_date = fields.Date.from_string(self.env.context["accrual_entry_date"])
            return self.invoice_lines.filtered(
                lambda line: line.move_id.invoice_date and line.move_id.invoice_date <= accrual_date
            )
        return self.invoice_lines

    # no trigger product_id.invoice_policy to avoid retroactively changing SO
    @api.depends(
        "qty_invoiced", "qty_delivered", "product_uom_qty", "state", "order_id.invoice_overages"
    )
    def _compute_qty_to_invoice(self):
        """
        Compute the quantity to invoice. If the invoice policy is order, the quantity to invoice is
        calculated from the ordered quantity. Otherwise, the quantity delivered is used.
        For combo product lines, compute the value if a linked combo item line gets recomputed,
        and set `qty_to_invoice` only if at least one of its combo item lines is invoiceable.
        """
        combo_lines = set()
        for line in self:
            if line.state == "sale" and not line.display_type:
                if line.product_id.type == "combo":
                    combo_lines.add(line)
                elif line.invoice_policy == "order" and not (
                    line.qty_overage and line.order_id.invoice_overages
                ):
                    line.qty_to_invoice = line.product_uom_qty - line.qty_invoiced
                else:
                    line.qty_to_invoice = line.qty_delivered - line.qty_invoiced
                if line.combo_item_id and line.linked_line_id:
                    combo_lines.add(line.linked_line_id)
            else:
                line.qty_to_invoice = 0
        for combo_line in combo_lines:
            if any(
                line.combo_item_id and line.qty_to_invoice for line in combo_line.linked_line_ids
            ):
                combo_line.qty_to_invoice = combo_line.product_uom_qty - combo_line.qty_invoiced
            else:
                combo_line.qty_to_invoice = 0

    @api.depends("state", "product_uom_qty", "qty_delivered", "qty_to_invoice", "qty_invoiced")
    def _compute_invoice_status(self):
        """
        Compute the invoice status of a SO line. Possible statuses:
        - no: if the SO is not in status 'sale', we consider that there is nothing to
          invoice. This is also the default value if the conditions of no other status is met.
        - to invoice: we refer to the quantity to invoice of the line. Refer to method
          `_compute_qty_to_invoice()` for more information on how this quantity is calculated.
        - upselling: this is possible only for a product invoiced on ordered quantities for which
          we delivered more than expected. The could arise if, for example, a project took more
          time than expected but we decided not to invoice the extra cost to the client. This
          occurs only in state 'sale', the upselling opportunity is removed from the list.
        - invoiced: the quantity invoiced is larger or equal to the quantity ordered.
        """
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        for line in self:
            if line.state != "sale":
                line.invoice_status = "no"
            elif line.is_downpayment and line.untaxed_amount_to_invoice == 0:
                line.invoice_status = "invoiced"
            elif not float_is_zero(line.qty_to_invoice, precision_digits=precision):
                line.invoice_status = "to invoice"
            elif (
                line.state == "sale"
                and line.product_id.invoice_policy == "order"
                and line.product_uom_qty >= 0.0
                and float_compare(
                    line.qty_delivered, line.product_uom_qty, precision_digits=precision
                )
                == 1
                and not (line.qty_overage and line.order_id.invoice_overages)
            ):
                line.invoice_status = "upselling"
            elif (
                float_compare(line.qty_invoiced, line.product_uom_qty, precision_digits=precision)
                >= 0
            ):
                line.invoice_status = "invoiced"
            else:
                line.invoice_status = "no"

    def _can_be_invoiced_alone(self):
        """Whether a given line is meaningful to invoice alone.

        It is generally meaningless/confusing or even wrong to invoice some specific SOlines
        (delivery, discounts, rewards, ...) without others, unless they are the only left to invoice
        in the SO.
        """
        self.ensure_one()
        return self.product_id.id != self.company_id.sale_discount_product_id.id

    @api.depends(
        "invoice_lines",
        "invoice_lines.price_total",
        "invoice_lines.move_id.state",
        "invoice_lines.move_id.move_type",
    )
    def _compute_untaxed_amount_invoiced(self):
        """Compute the untaxed amount already invoiced from the sale order line, taking the refund
        attached the so line into account.

        This amount is computed as
            SUM(inv_line.price_subtotal) - SUM(ref_line.price_subtotal)
        where
            `inv_line` is a customer invoice line linked to the SO line
            `ref_line` is a customer credit note (refund) line linked to the SO line
        """
        for line in self:
            amount_invoiced = 0.0
            for invoice_line in line._get_invoice_lines():
                if (
                    invoice_line.move_id.state == "posted"
                    or invoice_line.move_id.payment_state == "invoicing_legacy"
                ):
                    invoice_date = invoice_line.move_id.invoice_date
                    if invoice_line.move_id.move_type == "out_invoice":
                        amount_invoiced += invoice_line.currency_id._convert(
                            invoice_line.price_subtotal,
                            line.currency_id,
                            line.company_id,
                            invoice_date,
                        )
                    elif invoice_line.move_id.move_type == "out_refund":
                        amount_invoiced -= invoice_line.currency_id._convert(
                            invoice_line.price_subtotal,
                            line.currency_id,
                            line.company_id,
                            invoice_date,
                        )
            line.untaxed_amount_invoiced = amount_invoiced

    @api.depends("invoice_lines", "invoice_lines.price_total", "invoice_lines.move_id.state")
    def _compute_amount_invoiced(self):
        for line in self:
            amount_invoiced = 0.0
            for invoice_line in line._get_invoice_lines():
                invoice = invoice_line.move_id
                if (
                    invoice.state == "posted"
                    or invoice_line.move_id.payment_state == "invoicing_legacy"
                ):
                    amount_invoiced_unsigned = invoice_line.currency_id._convert(
                        invoice_line.price_total,
                        line.currency_id,
                        line.company_id,
                        invoice.invoice_date,
                    )
                    amount_invoiced += amount_invoiced_unsigned * -invoice.direction_sign
            line.amount_invoiced = amount_invoiced

    @api.depends(
        "state",
        "product_id",
        "untaxed_amount_invoiced",
        "qty_delivered",
        "product_uom_qty",
        "price_unit",
        "discount",
        "tax_ids",
    )
    def _compute_untaxed_amount_to_invoice(self):
        """Total of remaining amount to invoice on the sale order line (taxes excl.) as
            total_sol - amount already invoiced
        where Total_sol depends on the invoice policy of the product.

        Note: Draft invoice are ignored on purpose, the 'to invoice' amount should
        come only from the SO lines.
        """
        for line in self:
            amount_to_invoice = 0.0
            if line.state == "sale":
                # Note: do not use price_subtotal field as it returns zero when the ordered quantity
                # is zero. It causes problem for expense line (e.i.: ordered qty = 0, deli qty = 4,
                # price_unit = 20 ; subtotal is zero), but when you can invoice the line, you see an
                # amount and not zero. Since we compute untaxed amount, we can use directly the
                # price reduce (to include discount) without using `compute_all()` method on taxes.
                price_subtotal = 0.0
                uom_qty_to_consider = (
                    line.qty_delivered
                    if line.invoice_policy == "delivery"
                    else line.product_uom_qty
                )
                price_reduce = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
                price_subtotal = price_reduce * uom_qty_to_consider
                if len(line.tax_ids.filtered(lambda tax: tax.price_include)) > 0:
                    # As included taxes are not excluded from the computed subtotal, `compute_all()`
                    # method has to be called to retrieve the subtotal without them.
                    # `price_reduce_taxexcl` cannot be used as it is computed from `price_subtotal`.
                    price_subtotal = line.tax_ids.compute_all(
                        price_reduce,
                        currency=line.currency_id,
                        quantity=uom_qty_to_consider,
                        product=line.product_id,
                        partner=line.order_id.partner_shipping_id,
                    )["total_excluded"]
                inv_lines = line._get_invoice_lines()
                if any(inv_lines.mapped(lambda invl: invl.discount != line.discount)):
                    # In case of re-invoicing with different discount we try to calculate manually
                    # the remaining amount to invoice
                    amount = 0
                    for aml in inv_lines:
                        if len(aml.tax_ids.filtered(lambda tax: tax.price_include)) > 0:
                            amount += aml.tax_ids.compute_all(
                                aml.currency_id._convert(
                                    aml.price_unit,
                                    line.currency_id,
                                    line.company_id,
                                    aml.date,
                                    round=False,
                                )
                                * aml.quantity
                            )["total_excluded"]
                        else:
                            amount += (
                                aml.currency_id._convert(
                                    aml.price_unit,
                                    line.currency_id,
                                    line.company_id,
                                    aml.date,
                                    round=False,
                                )
                                * aml.quantity
                            )

                    amount_to_invoice = max(price_subtotal - amount, 0)
                else:
                    amount_to_invoice = price_subtotal - line.untaxed_amount_invoiced

            line.untaxed_amount_to_invoice = amount_to_invoice

    @api.depends(
        "discount",
        "price_total",
        "product_uom_qty",
        "qty_invoiced_posted",
        "qty_delivered",
        "invoice_policy",
        "document_tax_mode",
        "tax_ids",
    )
    @api.depends_context("credit_limit")
    def _compute_amount_to_invoice(self):
        if self.env.context.get("credit_limit"):
            # Computation for credit limit.
            for line in self:
                if line.product_uom_qty:
                    # The ordered quantity is what the customer committed to, delivered or not.
                    qty_to_invoice = line.product_uom_qty - line.qty_invoiced_posted
                    unit_price_total = line.price_total / line.product_uom_qty
                    line.amount_to_invoice = unit_price_total * qty_to_invoice
                else:
                    line.amount_to_invoice = 0.0
            return

        # Computation for displaying the amount to invoice.
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        for line in self:
            uom_qty_to_consider = (
                line.qty_delivered
                if line.product_id.invoice_policy == "delivery"
                else line.product_uom_qty
            )
            qty_to_invoice = uom_qty_to_consider - line.qty_invoiced_posted

            # For standard down payments, both invoice lines (+1 and -1) are linked to
            # the SO line, giving qty_invoiced_posted = 0 and qty_to_invoice = 0.
            # In some flows (e.g. POS), only the deduction line (-1) is linked, giving
            # qty_invoiced_posted = -1 and qty_to_invoice = 1, which would incorrectly
            # add the down payment amount to amount_to_invoice.
            if float_is_zero(qty_to_invoice, precision_digits=precision) or (
                line.is_downpayment and line.qty_invoiced_posted < 0
            ):
                line.amount_to_invoice = 0
                continue

            base_line = line._prepare_base_line_for_taxes_computation()
            base_line["quantity"] = qty_to_invoice
            line._get_taxed_base_line(base_line)
            line.amount_to_invoice = base_line["tax_details"]["total_included_currency"]

    @api.depends(
        "price_unit", "discount", "tax_ids", "qty_invoiced_at_date", "qty_delivered_at_date"
    )
    @api.depends_context("accrual_entry_date")
    def _compute_amount_to_invoice_at_date(self):
        for line in self:
            qty_to_invoice = line.qty_delivered_at_date - line.qty_invoiced_at_date
            price_reduce = line._get_discounted_price()
            amount = price_reduce * qty_to_invoice
            if line.tax_ids.filtered(lambda tax: tax.price_include):
                amount = line.tax_ids.compute_all(
                    price_reduce,
                    currency=line.currency_id,
                    quantity=qty_to_invoice,
                    product=line.product_id,
                    partner=line.order_id.partner_id,
                )["total_excluded"]
            line.amount_to_invoice_at_date = amount

    def _get_accrual_domain(self, date=False):
        """Reused by account.accrued.orders.wizard and stock_account's Stock Valuation report.
        When `date` is given, also restrict to lines that need an accrual entry as of it: the
        ones currently out of sync, or that were out of sync as of `date` but have since been
        settled (nothing left to accrue today). Extended by `sale_stock`, which can also detect
        a delivery-side mismatch via stock moves.
        Lines with an accrual entry still active as of `date` are left out,
        their mismatch was already accounted for.
        """
        domain = Domain([
            ("state", "=", "sale"),
            ("display_type", "=", False),
            ("is_downpayment", "=", False),
            ("product_id.type", "!=", "combo"),
        ])
        accrual_entry_date = (
            date
            or fields.Date.to_date(self.env.context.get("accrual_entry_date"))
            or fields.Date.context_today(self)
        )
        domain &= Domain(
            "accrual_move_ids",
            "any" if self.env.context.get("already_accrued") else "not any",
            self.env["account.move"]._get_active_accrual_domain(accrual_entry_date),
        )
        if date:
            domain &= Domain.OR([
                [("qty_to_invoice", "!=", 0)],
                [
                    ("order_id.invoice_status", "=", "invoiced"),
                    ("order_id.delivery_status", "in", ("pending", "started", "partial")),
                ],
                [("invoice_lines.move_id.date", ">", date)],
            ])
        return domain

    def _search_deferred_revenue(self, operator, value):
        if operator != "in":
            return NotImplemented
        return [("id", "in", self._get_accrual_line_ids("deferred").ids)]

    def _search_invoice_to_be_issued(self, operator, value):
        if operator != "in":
            return NotImplemented
        return [("id", "in", self._get_accrual_line_ids("invoice_issued").ids)]

    @api.model
    def _get_accrual_line_ids(self, mode=False, date=False, extra_domain=None):
        """Order lines whose invoiced and delivered quantities are out of sync, i.e. that need
        an accrual entry as of `date` (today if not given). `mode` splits the result by the
        direction of the mismatch: 'deferred' (invoiced ahead of delivery) or 'invoice_issued'
        (delivered ahead of invoicing). Reused by the `deferred_revenue`/`invoice_to_be_issued`
        filters and by `res.company._get_accrual_candidate_lines`.
        """
        if not date:
            date = fields.Date.to_date(self.env.context.get("accrual_entry_date"))
        accrual_entry_date = date or fields.Date.context_today(self)
        # The date is also put in the context for the stock overrides using no date in _get_accrual_domain
        domain = self.with_context(
            accrual_entry_date=fields.Date.to_string(accrual_entry_date)
        )._get_accrual_domain(accrual_entry_date)
        if extra_domain:
            domain &= extra_domain
        order_lines = self.env["sale.order.line"].search(domain)
        # Applied after the search: flushing pending computations with this
        # context would corrupt the stored quantities with at-date values.
        order_lines = order_lines.with_context(
            accrual_entry_date=fields.Date.to_string(accrual_entry_date)
        )
        if mode == "deferred":
            order_lines = order_lines.filtered(lambda l: l.amount_to_invoice_at_date < 0)
        elif mode == "invoice_issued":
            order_lines = order_lines.filtered(lambda l: l.amount_to_invoice_at_date > 0)
        return order_lines

    @api.depends("order_id.partner_id", "product_id")
    def _compute_analytic_distribution(self):
        cache = {}
        for line in self:
            if not line.display_type:
                arguments = frozendict({
                    "product_id": line.product_id.id,
                    "product_categ_id": line.product_id.categ_id.id,
                    "partner_id": line.order_id.partner_id.id,
                    "partner_category_id": line.order_id.partner_id.category_id.ids,
                    "company_id": line.company_id.id,
                })
                if arguments not in cache:
                    cache[arguments] = line.env[
                        "account.analytic.distribution.model"
                    ]._get_distribution(arguments)
                line.analytic_distribution = cache[arguments] or line.analytic_distribution

    @api.depends("product_id", "state", "qty_invoiced", "qty_delivered")
    def _compute_product_updatable(self):
        self.product_updatable = True
        for line in self:
            if (
                line.is_downpayment
                or line.state == "cancel"
                or (
                    line.state == "sale"
                    and (line.order_id.locked or line.qty_invoiced > 0 or line.qty_delivered > 0)
                )
            ):
                line.product_updatable = False

    @api.depends("state")
    def _compute_product_uom_readonly(self):
        for line in self:
            # line.ids checks whether it's a new record not yet saved
            line.product_uom_readonly = line.ids and line.state in ["sale", "cancel"]

    def _compute_parent_id(self):
        sale_order_lines = set(self)
        for order, lines in self.grouped("order_id").items():
            if not order:
                lines.parent_id = False
                continue
            last_section = False
            last_sub = False
            for line in order.order_line.sorted("sequence"):
                if line.display_type == "line_section":
                    last_section = line
                    if line in sale_order_lines:
                        line.parent_id = False
                    last_sub = False
                elif line.display_type == "line_subsection":
                    if line in sale_order_lines:
                        line.parent_id = last_section
                    last_sub = line
                elif line in sale_order_lines:
                    line.parent_id = last_sub or last_section

    def _compute_line_number_offset(self):
        sale_order_lines = set(self)
        for order, lines in self.grouped("order_id").items():
            lines.line_number_offset = 0
            if not order.show_sol_numbers:
                continue
            line_count = 0
            for line in order.order_line.sorted("sequence"):
                if line in sale_order_lines:
                    line.line_number_offset = line_count
                if line.display_type == "line_section" or not (
                    line.parent_id.collapse_composition
                    or line.parent_id.parent_id.collapse_composition
                ):
                    line_count += 1

    def _compute_mandatory_product(self):
        self.mandatory_product = (
            self.env["ir.config_parameter"].sudo().get_bool("sale.mandatory_product")
        )

    @api.depends("display_type")
    def _compute_section_qty(self):
        for line in self:
            if line.display_type in {"line_section", "line_subsection"}:
                line.section_qty = 1.0
            else:
                line.section_qty = False

    @api.depends("display_type")
    def _compute_section_uom_id(self):
        default_uom_id = self.env.ref("uom.product_uom_unit").id
        for line in self:
            if line.display_type in {"line_section", "line_subsection"}:
                line.section_uom_id = default_uom_id
            else:
                line.section_uom_id = False

    def _get_taxed_base_line(self, base_line):
        company = self.company_id or self.env.company
        AccountTax = self.env["account.tax"]
        AccountTax._add_tax_details_in_base_line(base_line, company)
        AccountTax._round_base_lines_tax_details([base_line], company)

    # === CONSTRAINT METHODS ===#

    @api.constrains("combo_item_id")
    def _check_combo_item_id(self):
        """`combo_item_id` should never be set manually. This constraint mainly serves to avoid
        programming errors.
        """
        for line in self:
            linked_line = line._get_linked_line()
            allowed_combo_items = linked_line.product_template_id.combo_ids.combo_item_ids
            if line.combo_item_id and line.combo_item_id not in allowed_combo_items:
                raise ValidationError(
                    line.env._(
                        "A sale order line's combo item must be among its linked line's available"
                        " combo items."
                    )
                )
            if line.combo_item_id and line.combo_item_id.product_id != line.product_id:
                raise ValidationError(
                    line.env._("A sale order line's product must match its combo item's product.")
                )

    @api.constrains("product_uom_qty", "product_id")
    def _check_combo_product_uom_qty(self):
        """A combo product line's quantity represents a whole number of combos: each combo item
        line's own quantity is that number times its `selected_combo_item_qty` multiplier, so a
        fractional combo count would desynchronize them.
        """
        for line in self:
            if line.product_type == "combo" and line.product_uom_qty != int(line.product_uom_qty):
                raise ValidationError(
                    line.env._("A combo product's quantity must be a whole number.")
                )

    # === ONCHANGE METHODS ===#

    def onchange(self, values, field_names, fields_spec):
        self_with_context = self
        if not field_names:
            # Some onchange methods should not apply to first onchange
            self_with_context = self.with_context(sale_onchange_first_call=True)
        return super(SaleOrderLine, self_with_context).onchange(values, field_names, fields_spec)

    @api.onchange("product_id")
    def _onchange_product_id(self):
        if self._is_product_line() and not self.env.context.get("sale_onchange_first_call"):
            if not self.product_id:
                self.name = ""
                return
            self._reset_price_unit()

    @api.onchange("product_template_id")
    def _onchange_product_template_id(self):
        if self._is_product_line() and not self.env.context.get("sale_onchange_first_call"):
            if not self.product_template_id:
                self.product_id = False
                self.name = ""

    @api.onchange("label")
    def _onchange_label(self):
        """Immediately apply the label inverse to set the line name and prevent subsequent onchanges
        from resetting it.
        """
        self._inverse_label()

    @api.onchange("margin")
    def _onchange_margin(self):
        if not (product_qty := self._get_product_qty()):
            # Nothing to do, write method raises UserError if quantity is below delivered quantity.
            return
        computed_margin = self._get_subtotal() - self.purchase_price * product_qty
        if not self.currency_id.compare_amounts(computed_margin, self.margin):
            # Nothing to do, onchange was triggered because of the compute
            return
        if not (discount := self._get_discount()):
            raise UserError(
                self.env._("You cannot change the margin of a line with a 100% discount.")
            )
        margin_per_qty = self.margin / product_qty
        computed_price = (margin_per_qty + self.purchase_price) / discount
        self._set_price_incl_taxes(computed_price)

    @api.onchange("margin_percent")
    def _onchange_margin_percent(self):
        subtotal = self._get_subtotal()
        if not subtotal or not float_compare(
            self.margin_percent, self.margin / subtotal, precision_digits=MARGIN_PERCENT_PRECISION
        ):
            # Nothing to do, onchange triggered because of the compute
            return
        if self.purchase_price != 0 and self.margin_percent == 1:
            raise UserError(
                self.env._("If the cost is not 0, it is not possible to set the margin to 100%")
            )
        if self.margin_percent != 1:
            discount = self._get_discount()
            computed_price = (self.purchase_price) / ((1 - self.margin_percent) * discount)
            self._set_price_incl_taxes(computed_price)

    # === CRUD METHODS ===#

    @api.model_create_multi
    def create(self, vals_list):
        combo_item_ids = []
        for vals in vals_list:
            if vals.get("display_type") or self.default_get(["display_type"]).get("display_type"):
                vals["product_uom_qty"] = 0.0

            if "technical_price_unit" in vals and "price_unit" not in vals:
                # price_unit field was set as readonly in the view (but technical_price_unit not)
                # the field is not sent by the client and expected to be recomputed, but isn't
                # because technical_price_unit is set.
                vals.pop("technical_price_unit")

            if self.env.context.get("import_file"):
                combo_item_ids.append(vals.pop("combo_item_id", False))

        lines = super().create(vals_list)

        if self.env.context.get("import_file"):
            for line, combo_item_id in zip(lines, combo_item_ids):
                if combo_item_id:
                    line.combo_item_id = combo_item_id

        for line in lines:
            linked_line = line._get_linked_line()
            if linked_line:
                line.linked_line_id = linked_line
        if self.env.context.get("sale_no_log_for_new_lines"):
            return lines

        for line in lines:
            if (
                not line.display_type
                and line.state == "sale"
                and not self.env.context.get("skip_intercompany_sync")
            ):
                msg = self.env._("Extra line with %s", line.product_id.display_name or line.name)
                line.order_id.message_post(body=msg)

        return lines

    def _add_precomputed_values(self, vals_list):
        super()._add_precomputed_values(vals_list)
        for vals in vals_list:
            if "price_unit" in vals and "technical_price_unit" not in vals:
                vals["technical_price_unit"] = vals["price_unit"]

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        # `linked_line_id` isn't copied: relink combo item lines to their
        # copied combo line through virtual ids instead.
        vals_by_line = dict(zip(self, vals_list))
        for line, vals in vals_by_line.items():
            if not line.combo_item_id or line.linked_virtual_id:
                continue
            combo_line_vals = vals_by_line.get(line.linked_line_id)
            if combo_line_vals:
                # Keep an existing virtual id, other item lines may use it.
                if not combo_line_vals.get("virtual_id"):
                    combo_line_vals["virtual_id"] = str(uuid.uuid4())
                vals["linked_virtual_id"] = combo_line_vals["virtual_id"]
        return vals_list

    def write(self, vals):
        values = vals
        if "display_type" in values:
            new_type = values.get("display_type")
            invalid_lines = self.filtered(
                lambda line: (
                    line.display_type != new_type
                    and not (line.display_type == "line_subsection" and new_type == "line_section")
                )
            )
            if invalid_lines:
                raise UserError(
                    self.env._(
                        "You cannot change the type of a sale order line. Instead you should "
                        "delete the current line and create a new line of the proper type."
                    )
                )

        if "product_id" in values and any(
            sol.product_id.id != values["product_id"] and not sol.product_updatable for sol in self
        ):
            raise UserError(self.env._("You cannot modify the product of this order line."))

        if "product_uom_qty" in values and not self.env.context.get("skip_intercompany_sync"):
            precision = self.env["decimal.precision"].precision_get("Product Unit")
            self.filtered(
                lambda r: (
                    r.state == "sale"
                    and float_compare(
                        r.product_uom_qty, values["product_uom_qty"], precision_digits=precision
                    )
                    != 0
                )
            )._update_line_quantity(values)

        if (
            "technical_price_unit" in values
            and "price_unit" not in values
            and not self.env.context.get("sale_write_from_compute")
        ):
            # price_unit field was set as readonly in the view (but technical_price_unit not)
            # the field is not sent by the client and expected to be recomputed, but isn't
            # because technical_price_unit is set.
            values.pop("technical_price_unit")

        # Prevent writing on a locked SO.
        protected_fields = self._get_protected_fields()
        if any(self.order_id.mapped("locked")) and any(f in values for f in protected_fields):
            protected_fields_modified = list(set(protected_fields) & set(values.keys()))

            if "name" in protected_fields_modified and all(self.mapped("is_downpayment")):
                protected_fields_modified.remove("name")

            fields = (
                self
                .env["ir.model.fields"]
                .sudo()
                .search([("name", "in", protected_fields_modified), ("model", "=", self._name)])
            )
            if fields:
                raise UserError(
                    self.env._(
                        "It is forbidden to modify the following fields in a locked order:\n%s",
                        "\n".join(fields.mapped("field_description")),
                    )
                )

        return super().write(values)

    def _get_protected_fields(self):
        """Give the fields that should not be modified on a locked SO.

        :returns: list of field names
        :rtype: list
        """
        return [
            "product_id",
            "name",
            "price_unit",
            "product_uom_id",
            "product_uom_qty",
            "tax_ids",
            "analytic_distribution",
            "discount",
            "order_id",
        ]

    def _update_line_quantity(self, values):
        orders = self.mapped("order_id")
        for order in orders:
            order_lines = self.filtered(lambda x: x.order_id == order)
            msg = Markup("<b>%s</b><ul>") % self.env._("The ordered quantity has been updated.")
            for line in order_lines:
                if "product_id" in values and values["product_id"] != line.product_id.id:
                    # tracking is meaningless if the product is changed as well.
                    continue
                msg += Markup("<li> %s: <br/>") % (line.product_id.display_name or line.name)
                msg += self.env._(
                    "Ordered Quantity: %(old_qty)s -> %(new_qty)s",
                    old_qty=formatLang(self.env, line.product_uom_qty, dp="Product Unit"),
                    new_qty=formatLang(self.env, values["product_uom_qty"], dp="Product Unit"),
                ) + Markup("<br/>")
                if line.product_id.type == "consu":
                    msg += self.env._(
                        "Delivered Quantity: %s",
                        formatLang(self.env, line.qty_delivered, dp="Product Unit"),
                    ) + Markup("<br/>")
                msg += self.env._(
                    "Invoiced Quantity: %s",
                    formatLang(self.env, line.qty_invoiced, dp="Product Unit"),
                ) + Markup("<br/>")
            msg += Markup("</ul>")
            order.message_post(body=msg)

    def _check_line_unlink(self):
        """Check whether given lines can be deleted or not.

        * Lines cannot be deleted if the order is confirmed.
        * Down payment lines who have not yet been invoiced bypass that exception.
        * Sections and Notes can always be deleted.
        * Lines with expense policy `cost` and an ordered quantity 0 bypass this restriction
          when deleted from the services and material view.

        :returns: Sales Order Lines that cannot be deleted
        :rtype: `sale.order.line` recordset
        """
        return self.filtered(
            lambda line: (
                line.state == "sale"
                and (line.invoice_lines or not line.is_downpayment)
                and not line.display_type
                and not (
                    self.env.context.get("from_services_and_material")
                    and not line.product_uom_qty
                    and len(line.analytic_line_ids) == 1
                    and line.analytic_line_ids.unit_amount == line.qty_delivered
                )
            )
        )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_confirmed(self):
        if self._check_line_unlink():
            raise UserError(
                self.env._(
                    "Once a sales order is confirmed, you can't remove one of its lines (we need to"
                    " track if something gets invoiced or delivered).\nSet the quantity to 0"
                    " instead."
                )
            )

    # === CATALOG ===#

    @api.readonly
    def action_add_from_catalog(self):
        order = self.env["sale.order"].browse(self.env.context.get("order_id"))
        return order.with_context(child_field="order_line").action_add_from_catalog()

    def _get_quantity_field(self) -> str:
        return "product_uom_qty"

    def _get_product_uom_field(self) -> str:
        return "product_uom_id"

    def _get_catalog_unit_price(self, parent_record, **kwargs):
        if len(self) == 1:
            return self._get_discounted_price()

        return super()._get_catalog_unit_price(parent_record, **kwargs)

    def _get_product_catalog_lines_data(self, parent_record, **kwargs):
        lines_data = super()._get_product_catalog_lines_data(parent_record, **kwargs)
        lines_data["readOnly"] |= bool(self.combo_item_id)
        return lines_data

    def _can_be_unlinked_from_catalog(self):
        return super()._can_be_unlinked_from_catalog() and self.state in {"draft", "sent"}

    # === BUSINESS METHODS ===#

    def _expected_date(self):
        self.ensure_one()
        if self.state == "sale" and self.order_id.date_order:
            order_date = self.order_id.date_order
        else:
            order_date = fields.Datetime.now()
        return order_date + timedelta(days=self.customer_lead or 0.0)

    def compute_uom_qty(self, new_qty, stock_move, rounding=True):
        return self.product_uom_id._compute_quantity(new_qty, stock_move.uom_id, rounding)

    def _get_invoice_line_sequence(self, new=0, old=0):
        """Provide a hook method intended to be overridden in third-party module if one wants to
        prevent the resequencing of invoice lines.

        :param int new:   the new line sequence
        :param int old:   the old line sequence

        :return: the sequence of the SO line, by default the new one.
        """
        return new or old

    def _prepare_invoice_lines_vals_list(self, **optional_values):
        return [self._prepare_invoice_line(**optional_values)]

    def _prepare_invoice_line(self, **optional_values):
        """Prepare the values to create the new invoice line for a sales order line.

        :param optional_values: any parameter that should be added to the returned invoice line
        :rtype: dict
        """
        self.ensure_one()

        if self.product_id.type == "combo":
            # If the quantity to invoice is a whole number, format it as an integer.
            qty_to_invoice = (
                int(self.qty_to_invoice)
                if self.qty_to_invoice == int(self.qty_to_invoice)
                else self.qty_to_invoice
            )
            return {
                "display_type": "line_section",
                "sequence": self.sequence,
                "name": f"{self.product_id.name} x {qty_to_invoice}",
                "product_uom_id": self.product_uom_id.id,
                "quantity": self.qty_to_invoice,
                "sale_line_ids": [Command.link(self.id)],
                "collapse_prices": self.collapse_prices,
                "collapse_composition": self.collapse_composition,
                **optional_values,
            }
        res = {
            "display_type": self.display_type or "product",
            "sequence": self.sequence,
            "name": self.name,
            "product_id": self.product_id.id,
            "product_uom_id": self.product_uom_id.id,
            "quantity": self.qty_to_invoice,
            "discount": self.discount,
            "price_unit": self.price_unit,
            "tax_ids": [Command.set(self.tax_ids.ids)],
            "sale_line_ids": [Command.link(self.id)],
            "is_downpayment": self.is_downpayment,
            "extra_tax_data": self.extra_tax_data,
            "collapse_prices": self.collapse_prices,
            "collapse_composition": self.collapse_composition,
        }
        downpayment_lines = self.invoice_lines.filtered("is_downpayment")
        if self.is_downpayment and downpayment_lines:
            res["account_id"] = downpayment_lines.account_id[:1].id
        if optional_values:
            res.update(optional_values)
        if self.display_type:
            res["account_id"] = False
        return res

    def _set_analytic_distribution(self, inv_line_vals, **optional_values):  # noqa: ARG002
        if self.analytic_distribution and not self.display_type:
            inv_line_vals["analytic_distribution"] = self.analytic_distribution

    def _prepare_procurement_values(self):
        """Prepare specific key for moves or other components that will be created from a stock rule
        coming from a sale order line.
        """
        return {}

    def _validate_analytic_distribution(self):
        for line in self.filtered(
            lambda sol: not sol.display_type and sol.state in ["draft", "sent"]
        ):
            line._validate_distribution(
                product=line.product_id.id,
                business_domain="sale_order",
                company_id=line.company_id.id,
            )

    def _get_downpayment_line_price_unit(self, invoices):
        return sum(
            line.price_unit if line.move_id.move_type == "out_invoice" else -line.price_unit
            for line in self.invoice_lines
            if line.move_id.state == "posted"
            and line.move_id not in invoices  # don't recompute with the final invoice
        )

    def _get_grouped_section_summary(self, display_taxes=True):
        """Return a tax-wise summary of sales order lines linked to section.

        Group lines by their tax IDs and computes subtotal and total for each group.
        """
        self.ensure_one()

        billable_lines = self.order_id.order_line.filtered(
            lambda line: (
                not line.display_type
                and line.product_type != "combo"
                and self._is_line_in_section(line)
            )
        )

        if display_taxes:
            res = [
                {
                    "tax_names": [tax.name for tax in taxes if tax.name],
                    "tax_labels": [tax.tax_label for tax in taxes if tax.tax_label],
                    "price_subtotal": sum(lines.mapped("price_subtotal")),
                    "price_total": sum(lines.mapped("price_total")),
                }
                for taxes, lines in billable_lines.grouped("tax_ids").items()
            ]
        else:
            res = [
                {
                    "tax_names": [],
                    "tax_labels": [],
                    "price_subtotal": sum(billable_lines.mapped("price_subtotal")),
                    "price_total": sum(billable_lines.mapped("price_total")),
                }
            ]
        return res

    def _get_section_totals(self, totals_field):
        """Return the total/subtotal amount sale order lines linked to section."""
        self.ensure_one()
        section_lines = self._get_section_lines()
        return sum(section_lines.mapped(totals_field))

    def _get_combo_totals(self, totals_field):
        """Return the total/subtotal amount sale order lines linked to combo."""
        self.ensure_one()
        combo_item_lines = self.order_id.order_line.filtered(
            lambda line: line.linked_line_id == self and line.combo_item_id
        )
        return sum(combo_item_lines.mapped(totals_field))

    def _has_taxes(self):
        """Determine whether a line has taxes or not."""
        self.ensure_one()
        return bool(
            self.tax_ids
            # For (sub)sections, check if any child line has taxes.
            or (self.display_type and any(line._has_taxes() for line in self._get_section_lines()))
        )

    def _get_section_lines(self):
        self.ensure_one()
        return self.order_id.order_line.filtered(self._is_line_in_section)

    # === CORE METHODS OVERRIDES ===#

    def _get_partner_display(self):
        self.ensure_one()
        commercial_partner = self.sudo().order_partner_id.commercial_partner_id
        return f"({commercial_partner.ref or commercial_partner.name})"

    def _additional_name_per_id(self):
        return {so_line.id: so_line._get_partner_display() for so_line in self}

    # === TOOLING ===#

    def _convert_to_sol_currency(self, amount, currency):
        """Convert the given amount from the given currency to the SO(L) currency.

        :param float amount: the amount to convert
        :param currency: currency in which the given amount is expressed
        :type currency: `res.currency` record
        :returns: converted amount
        :rtype: float
        """
        self.ensure_one()
        to_currency = self.currency_id or self.order_id.currency_id
        if currency and to_currency and currency != to_currency:
            conversion_date = self.order_id.date_order
            company = self.company_id or self.order_id.company_id or self.env.company
            return currency._convert(
                from_amount=amount,
                to_currency=to_currency,
                company=company,
                date=conversion_date,
                round=False,
            )
        return amount

    def _get_discounted_price(self):
        self.ensure_one()
        return self.price_unit * (1 - (self.discount or 0.0) / 100.0)

    def _get_subtotal(self):
        """Return subtotal of line, used for margin calculations.
        When line is added to order from delivery, consider delivered quantity instead.

        :rtype: float
        :returns: Subtotal of the order line.
        """
        self.ensure_one()
        if self.qty_delivered and not self.product_uom_qty:
            return self.price_unit * self.qty_delivered
        return self.price_subtotal

    def _get_product_qty(self):
        """Return the quantity used for margin calculations.
        When line is added to order from delivery consider `qty_delivered` instead.

        :rtype: int
        :returns: Quantity to be considered on the current line.
        """
        self.ensure_one()
        if self.qty_delivered and not self.product_uom_qty:
            return self.qty_delivered
        return self.product_uom_qty

    def _get_discount(self):
        """Return the discount that will be applied on the order line.

        :rtype: float
        :returns: Discount applied on the order line.
        """
        self.ensure_one()
        return 1 - self.discount / 100

    def _set_price_incl_taxes(self, price):
        """Update the line price considering taxes that should be applied on.
        When margin is changed, make sure that included taxes are taken into account when updating
        the unit price.

        :param float price: The price value to assign.
        """
        self.ensure_one()
        base_line = self._prepare_base_line_for_taxes_computation(
            quantity=1, discount=0, price_unit=price, special_mode="total_excluded"
        )
        company = self.company_id or self.env.company
        self.env["account.tax"]._add_tax_details_in_base_line(base_line, company)
        self.env["account.tax"]._round_base_lines_tax_details([base_line], company)
        tax_details = base_line["tax_details"]
        self.price_unit = tax_details["raw_total_excluded_currency"] + sum(
            tax_data["raw_tax_amount_currency"]
            for tax_data in tax_details["taxes_data"]
            if tax_data["original_price_include"]
        )

    def _is_product_line(self):
        """Return whether it is a product line.

        A product line is not a section/note, not a combo sub-line , and not a delivery.
        """
        self.ensure_one()
        return (
            not self.display_type
            and not self._is_delivery()
            and not self._is_downpayment()
            and not self._is_discount_line()
        )

    def _is_delivery(self):
        """Allow `sale` and modules without dependency to `delivery` to consider delivery lines."""
        self.ensure_one()
        return False

    def _is_downpayment(self):
        self.ensure_one()
        # The "Down Payments" section shouldn't be considered a down payment line
        return self.is_downpayment and not self.display_type

    def _is_discount_line(self):
        """Return whether the given line is a discount (global discount, loyalty reward, ...)."""
        self.ensure_one()
        return self.product_id and self.product_id == self.company_id.sale_discount_product_id

    @api.model
    def _date_in_the_past(self):
        if "accrual_entry_date" not in self.env.context:
            return False
        accrual_date = fields.Date.from_string(self.env.context["accrual_entry_date"])
        return accrual_date and accrual_date < fields.Date.context_today(self)

    def _get_linked_line(self):
        """Return the linked line of this line, if any.

        This method relies on either `linked_line_id` or `linked_virtual_id` to retrieve the linked
        line, depending on whether the linked line is saved in the DB.
        """
        self.ensure_one()
        if self.id and self.linked_line_id:
            return self.linked_line_id
        if origin := self.linked_line_id._origin:
            return self.order_id.order_line.filtered(
                lambda line: line._origin == origin
            ).ensure_one()
        if self.linked_virtual_id:
            return self.order_id.order_line.filtered(
                lambda line: line.virtual_id == self.linked_virtual_id
            ).ensure_one()
        return self.env["sale.order.line"]

    def _get_linked_lines(self):
        """Return the linked lines of this line, if any."""
        self.ensure_one()
        return self.order_id.order_line._get_linked_lines_by_line().get(
            self, self.env["sale.order.line"]
        )

    def _get_linked_lines_by_line(self):
        """Batched version of `_get_linked_lines`.

        Return in a single pass a mapping ``{line: linked_lines}`` for each line in `self`.

        This method relies on either `linked_line_id` or `linked_virtual_id` to retrieve the linked
        lines, depending on whether this line is saved in the DB.

        Note: we can't rely on `linked_line_ids` as it will only be populated when both this line
        and its linked lines are saved in the DB, which we can't ensure.
        """
        lines_by_origin = defaultdict(lambda: self.env["sale.order.line"])
        lines_by_virtual = defaultdict(lambda: self.env["sale.order.line"])
        for line in self:
            if line.linked_line_id._origin:
                lines_by_origin[line.linked_line_id._origin] |= line
            if line.linked_virtual_id:
                lines_by_virtual[line.linked_virtual_id] |= line

        SaleOrderLine = self.env["sale.order.line"]
        linked_lines_by_line = {}
        for line in self:
            linked_lines = SaleOrderLine
            if line._origin:
                linked_lines = lines_by_origin.get(line._origin, SaleOrderLine)
            if not linked_lines and line.virtual_id:
                linked_lines = lines_by_virtual.get(line.virtual_id, SaleOrderLine)
            linked_lines_by_line[line] = linked_lines
        return linked_lines_by_line

    def _sellable_lines_domain(self):
        discount_products_ids = self.env.companies.sale_discount_product_id.ids
        domain = Domain("is_downpayment", "=", False)
        if discount_products_ids:
            domain &= Domain("product_id", "not in", discount_products_ids)
        return domain

    def _get_lines_with_price(self):
        """Determine the lines to account for when computing prices.

        A combo product line always has a zero price (by design). The actual price of the combo
        product can be computed by summing the prices of its combo items (i.e. its linked lines).
        """
        if self.product_type == "combo":
            # Only consider combo item lines (not optional product lines)
            return self.linked_line_ids.filtered("combo_item_id")
        return self

    # For `sale_management`, to control optional products on portal
    def _can_be_edited_on_portal(self):
        self.ensure_one()
        return (
            self.order_id._can_be_edited_on_portal()
            and not self.combo_item_id
            and not self._is_discount_line()
            and not self._is_analytic_reinvoice_line()
        )

    def _is_analytic_reinvoice_line(self):
        self.ensure_one()
        return (
            not self.is_expense
            and self.product_id.reinvoice_policy != "no"
            and self.qty_delivered_method != "manual"
        )

    def _is_line_reinvoicable(self):
        """Determine whether this sale order line should be used to retrieve analytic lines
        to be linked to the generated invoice.

        Only non-expense lines invoiced based on delivered quantities are considered
        valid sources for analytic line reinvoicing.
        """
        self.ensure_one()
        return (
            not self.is_expense
            and self.product_id.invoice_policy == "delivery"
            and self.product_id.reinvoice_policy != "no"
        )

    def _affects_qty_invoiced(self, invoice_line):
        """Provide a hook method to exclude specific invoice lines from the invoiced
        quantity computation. Return False to skip the given line.

        :param invoice_line:    the invoice line being considered

        :return: whether the line contributes to the invoiced quantity, True by default.
        """
        self.ensure_one()
        invoice_line.ensure_one()
        return True
