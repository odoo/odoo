# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.sale.models.res_company import SALE_INVOICE_POLICY


class ProductTemplate(models.Model):
    _inherit = "product.template"
    _check_company_auto = True

    service_type = fields.Selection(
        selection=[("manual", "Manually set quantities on order")],
        string="Track Service",
        compute="_compute_service_type",
        store=True,
        readonly=False,
        precompute=True,
        help="Manually set quantities on order: Invoice based on the manually entered quantity,"
        " without creating an analytic account.\n"
        "Timesheets on contract: Invoice based on the tracked hours on the related timesheet.\n"
        "Create a task and track hours: Create a task on the sales order validation and track the"
        " work hours.",
    )
    sale_line_warn_msg = fields.Text(string="Sales Order Line Warning")
    reinvoice_policy = fields.Selection(
        selection=[("no", "No"), ("cost", "At cost"), ("sales_price", "At Sales price")],
        string="Re-Invoice Costs",
        default="no",
        compute="_compute_reinvoice_policy",
        store=True,
        readonly=False,
        help="Validated expenses, vendor bills, or stock pickings (set up to track costs) can be"
        " invoiced to the customer at either cost or sales price.",
    )
    visible_reinvoice_policy = fields.Boolean(
        string="Re-Invoice Policy visible", compute="_compute_visible_reinvoice_policy"
    )
    sales_count = fields.Float(string="Sold", compute="_compute_sales_count", digits="Product Unit")
    invoice_policy = fields.Selection(
        selection=SALE_INVOICE_POLICY,
        string="Invoicing Policy",
        compute="_compute_invoice_policy",
        precompute=True,
        store=True,
        readonly=False,
        required=True,
        tracking=True,
        help="Ordered Quantity: Invoice quantities ordered by the customer.\n"
        "Delivered Quantity: Invoice quantities delivered to the customer.",
    )
    optional_product_ids = fields.Many2many(
        comodel_name="product.template",
        relation="product_optional_rel",
        column1="src_id",
        column2="dest_id",
        string="Options",
        help="Options are suggested whenever the customer hits *Add to Cart* "
        "(cross-sell strategy, e.g. for computers: warranty, software, etc.).",
        check_company=True,
    )
    sale_delay = fields.Integer(
        "Delivery Time",
        default=0,
        company_dependent=True,
        help="Delivery lead time, in days. It's the number of days, promised to the customer,"
        " between the confirmation of the sales order and the delivery.",
    )

    @api.depends("invoice_policy", "sale_ok", "service_tracking")
    def _compute_product_tooltip(self):
        super()._compute_product_tooltip()

    def _prepare_tooltip(self):
        tooltip = super()._prepare_tooltip()
        if not self.sale_ok:
            return tooltip

        invoicing_tooltip = self._prepare_invoicing_tooltip()

        tooltip = f"{tooltip} {invoicing_tooltip}" if tooltip else invoicing_tooltip

        if self.type == "service":
            additional_tooltip = self._prepare_service_tracking_tooltip()
            tooltip = f"{tooltip} {additional_tooltip}" if additional_tooltip else tooltip

        return tooltip

    def _prepare_invoicing_tooltip(self):
        if self.invoice_policy == "delivery" and self.type != "consu":
            return self.env._("Invoice after delivery, based on quantities delivered, not ordered.")
        if self.invoice_policy == "order" and self.type == "service":
            return self.env._("Invoice ordered quantities as soon as this service is sold.")
        return ""

    def _prepare_service_tracking_tooltip(self):
        return ""

    @api.depends("sale_ok")
    def _compute_service_tracking(self):
        super()._compute_service_tracking()
        self.filtered(lambda pt: not pt.sale_ok).service_tracking = "no"

    @api.depends("purchase_ok", "sale_ok")
    def _compute_visible_reinvoice_policy(self):
        self.visible_reinvoice_policy = False
        if self.env.user.has_group("analytic.group_analytic_accounting") or self.env.user.has_group(
            "sale.group_services_and_material"
        ):
            self.filtered(lambda pt: pt.purchase_ok or pt.sale_ok).visible_reinvoice_policy = True

    @api.depends("sale_ok")
    def _compute_reinvoice_policy(self):
        self.filtered(lambda t: not t.sale_ok).reinvoice_policy = "no"

    @api.depends("product_variant_ids.sales_count")
    def _compute_sales_count(self):
        for product in self:
            product.sales_count = product.uom_id.round(
                sum(
                    p.sales_count
                    for p in product.with_context(active_test=False).product_variant_ids
                )
            )

    @api.constrains("company_id")
    def _check_sale_product_company(self):
        """Ensure the product is not being restricted to a single company while
        having been sold in another one in the past, as this could cause issues."""
        products_by_compagny = defaultdict(lambda: self.env["product.template"])
        for product in self:
            if not product.product_variant_ids or not product.company_id:
                # No need to check if the product has just being created (`product_variant_ids` is
                # still empty) or if we're writing `False` on its company (should always work.)
                continue
            products_by_compagny[product.company_id] |= product

        for target_company, products in products_by_compagny.items():
            subquery_products = (
                self
                .env["product.product"]
                .sudo()
                .with_context(active_test=False)
                ._search([("product_tmpl_id", "in", products.ids)])
            )
            so_lines = (
                self
                .env["sale.order.line"]
                .sudo()
                .search_read(
                    [
                        ("product_id", "in", subquery_products),
                        "!",
                        ("company_id", "child_of", target_company.id),
                    ],
                    fields=["id", "product_id"],
                )
            )
            if so_lines:
                used_products = [sol["product_id"][1] for sol in so_lines]
                raise ValidationError(
                    self.env._(
                        "The following products cannot be restricted to the company"
                        " %(company)s because they have already been used in quotations or "
                        "sales orders in another company:\n%(used_products)s\n"
                        "You can archive these products and recreate them "
                        "with your company restriction instead, or leave them as "
                        "shared product.",
                        company=target_company.name,
                        used_products=", ".join(used_products),
                    )
                )

    @api.readonly
    def action_view_sales(self):
        action = self.env["ir.actions.actions"]._for_xml_id("sale.report_all_channels_sales_action")
        action["domain"] = [("product_tmpl_id", "in", self.ids)]
        action["context"] = {
            "pivot_measures": ["product_uom_qty"],
            "active_id": self.env.context.get("active_id"),
            "active_model": "sale.report",
            "search_default_Sales": 1,
            "search_default_filter_order_date": 1,
            "search_default_group_by_date": 1,
        }
        return action

    @api.onchange("type")
    def _onchange_type(self):
        res = super()._onchange_type()
        if self._origin and self.sales_count > 0:
            res["warning"] = {
                "title": self.env._("Warning"),
                "message": self.env._(
                    "You should not change the product type because this product is already"
                    " used in sales orders. Changing it may affect how the related order lines"
                    " are delivered."
                ),
            }
        return res

    @api.depends("type")
    def _compute_service_type(self):
        self.filtered(lambda t: t.type == "consu" or not t.service_type).service_type = "manual"

    @api.depends("type")
    def _compute_invoice_policy(self):
        for template in self:
            if not template.invoice_policy:
                template.invoice_policy = self.env.company.sale_invoice_policy
            elif template.type == "consu":
                template.invoice_policy = "order"

    def _get_backend_root_menu_ids(self):
        return super()._get_backend_root_menu_ids() + [self.env.ref("sale.sale_menu_root").id]

    def _get_product_accounts(self):
        accounts = super()._get_product_accounts()
        accounts["invoices_to_issue"] = self._get_category_account(
            "property_account_invoices_to_issue_id", "account_invoices_to_issue_id"
        )
        accounts["invoiced_not_delivered"] = self._get_category_account(
            "property_account_invoiced_not_delivered_id", "account_invoiced_not_delivered_id"
        )
        return accounts

    @api.model
    def get_import_templates(self):
        res = super().get_import_templates()
        if self.env.context.get("sale_multi_pricelist_product_template"):
            if self.env.user.has_group("product.group_product_pricelist"):
                return [
                    {
                        "label": self.env._("Import Template for Products"),
                        "template": "/product/static/xls/products_import_template.xlsx",
                    }
                ]
        return res

    @api.model
    def _get_incompatible_types(self):
        return []

    @api.constrains(lambda self: self._get_incompatible_types())
    def _check_incompatible_types(self):
        incompatible_types = self._get_incompatible_types()
        if len(incompatible_types) < 2:
            return
        fields = (
            self
            .env["ir.model.fields"]
            .sudo()
            .search_fetch(
                [("model", "=", "product.template"), ("name", "in", incompatible_types)],
                ["name", "field_description"],
            )
        )
        field_descriptions = {v.name: v.field_description for v in fields}
        for record in self:
            incompatible_fields = [f for f in incompatible_types if record[f]]
            if len(incompatible_fields) > 1:
                raise ValidationError(
                    self.env._(
                        "The product (%(product)s) has incompatible values: %(value_list)s",
                        product=record.name,
                        value_list=[field_descriptions[v] for v in incompatible_fields],
                    )
                )

    def get_single_product_variant(self):
        """Override of `product` to provide additional data.

        The product configurator also has to be opened when the template has optional products,
        regardless of whether the template is configurable or not.
        Also, depending on the product type, the combo configurator might be needed instead of
        the standard product configurator.
        """
        res = super().get_single_product_variant()
        if res.get("product_id", False):
            has_optional_products = any(
                op.has_dynamic_attributes() or op._get_possible_variants()
                for op in self.product_variant_id.optional_product_ids
            )
            res.update({
                "has_optional_products": has_optional_products,
                "is_combo": self.type == "combo",
            })
        return res

    @api.model
    def _get_saleable_tracking_types(self):
        """Return list of salealbe service_tracking types.

        :rtype: list
        """
        return ["no"]

    ####################################
    # Product/combo configurator hooks #
    ####################################

    @api.model
    def _get_configurator_display_price(
        self, product_or_template, quantity, date, currency, pricelist, **kwargs
    ):
        """Return the specified product's display price, to be used by the product and combo
        configurators.

        This is a hook meant to customize the display price computation in overriding modules.

        :param product.product|product.template product_or_template: The product for which to get
            the price.
        :param int quantity: The quantity of the product.
        :param datetime date: The date to use to compute the price.
        :param res.currency currency: The currency to use to compute the price.
        :param product.pricelist pricelist: The pricelist to use to compute the price.
        :param dict kwargs: Locally unused data passed to `_get_configurator_price`.
        :rtype: tuple(float, int or False)
        :return: The specified product's display price (and the applied pricelist rule)
        """
        return self._get_configurator_price(
            product_or_template, quantity, date, currency, pricelist, **kwargs
        )

    @api.model
    def _get_configurator_price(
        self, product_or_template, quantity, date, currency, pricelist, **kwargs
    ):
        """Return the specified product's price, to be used by the product and combo configurators.

        This is a hook meant to customize the price computation in overriding modules.

        This hook has been extracted from `_get_configurator_display_price` because the price
        computation can be overridden in 2 ways:

        - Either by transforming super's price (e.g. in `website_sale`, we apply taxes to the
          price),
        - Or by computing a different price (e.g. in `sale_subscription`, we ignore super when
          computing subscription prices).
        In some cases, the order of the overrides matters, which is why we need 2 separate methods
        (e.g. in `website_sale_subscription`, we must compute the subscription price before applying
        taxes).

        :param product.product|product.template product_or_template: The product for which to get
            the price.
        :param int quantity: The quantity of the product.
        :param datetime date: The date to use to compute the price.
        :param res.currency currency: The currency to use to compute the price.
        :param product.pricelist pricelist: The pricelist to use to compute the price.
        :param dict kwargs: Locally unused data passed to `_get_product_price`.
        :rtype: tuple(float, int or False)
        :return: The specified product's price (and the applied pricelist rule)
        """
        return pricelist._get_product_price_rule(
            product_or_template, quantity=quantity, currency=currency, date=date, **kwargs
        )

    @api.model
    def _get_additional_configurator_data(
        self,
        product_or_template,  # noqa: ARG002
        date,  # noqa: ARG002
        currency,  # noqa: ARG002
        pricelist,  # noqa: ARG002
        *,
        uom=None,  # noqa: ARG002
        **kwargs,  # noqa: ARG002
    ):
        """Return additional data about the specified product.

        This is a hook meant to append module-specific data in overriding modules.

        :param product.product|product.template product_or_template: The product for which to get
            additional data.
        :param datetime date: The date to use to compute prices.
        :param res.currency currency: The currency to use to compute prices.
        :param product.pricelist pricelist: The pricelist to use to compute prices.
        :param uom.uom uom: The uom to use to compute prices.
        :param dict kwargs: Locally unused data passed to overrides.
        :rtype: dict
        :return: A dict containing additional data about the specified product.
        """
        return {}

    @api.model
    def _get_combo_choice_prices(
        self, product_or_template, combo_product_price, currency, company, date
    ):
        """Compute the combo choice prices.

        Invariant: the sum of the *mandatory* combo choice prices (i.e. those with
        `included_qty > 0`, which are always fulfilled) equals the combo product's price.
        Heuristic: prorate the combo product's price among the mandatory combo choices by using
        each one's `base_price` (i.e. the lowest list price among the products in the combo
        choice).

        Optional combo choices (`included_qty == 0`, e.g. PoS upsells) draw no share of the combo
        product's price: nothing is guaranteed to be selected from them, so folding them into the
        proration would either overcharge the customer (if skipped, their share would have to be
        charged elsewhere) or undercharge them (if an item is picked, it would only cost that
        item's own `extra_price`, which can be 0). Instead, their price is their own `base_price`,
        charged in full whenever an item is selected, on top of the combo product's price.

        :param product.product|product.template product_or_template: The combo product for which to
            get the combo choice prices.
        :param float combo_product_price: The price of the combo product.
        :param res.currency currency: The currency to use to compute prices.
        :param res.company company: The company to use to compute prices.
        :param datetime date: The date to use to compute prices.
        :rtype: dict
        :return: A dict containing the prices of the combo choices, keyed by combo choice.
        """

        def converted_base_price(combo):
            return combo.currency_id._convert(
                from_amount=combo.base_price, to_currency=currency, company=company, date=date
            )

        combos = product_or_template.sudo().combo_ids
        mandatory_combos = combos.filtered("included_qty")
        optional_combos = combos - mandatory_combos

        # Compute the mandatory combos' base prices.
        combo_base_prices = {
            combo: converted_base_price(combo) * combo.included_qty for combo in mandatory_combos
        }
        total_combo_base_price = sum(combo_base_prices.values())
        # Compute the prorated combo choice prices.
        # When all combos have a zero base price, prorating by base price would assign the whole
        # combo product's price to a single combo choice. Distribute the price evenly instead.
        if total_combo_base_price:
            combo_prices = {
                combo: currency.round(base_price * combo_product_price / total_combo_base_price)
                for (combo, base_price) in combo_base_prices.items()
            }
        elif mandatory_combos:
            even_share = currency.round(combo_product_price / len(mandatory_combos))
            combo_prices = dict.fromkeys(mandatory_combos, even_share)
        else:
            combo_prices = {}
        # Compute the delta between the combo product's price and the sum of its combo prices.
        # Ideally, this should be 0, but division in python isn't perfect, so we may need to adjust
        # the combo prices to make the delta 0.
        combo_price_delta = combo_product_price - sum(combo_prices.values())
        if combo_price_delta and mandatory_combos:
            combo_prices[mandatory_combos[-1]] += combo_price_delta

        for combo in optional_combos:
            combo_prices[combo] = converted_base_price(combo)

        return combo_prices
