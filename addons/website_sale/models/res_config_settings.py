# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    # Groups
    group_product_price_comparison = fields.Boolean(
        string="Comparison Price",
        implied_group="website_sale.group_product_price_comparison",
        group="base.group_user",
        help="Add a strikethrough price to your /shop and product pages for comparison purposes."
        "It will not be displayed if pricelists apply.",
    )
    group_gmc_feed = fields.Boolean(
        string="Google Merchant Center",
        implied_group="website_sale.group_product_feed",
        group="base.group_user",
    )
    group_automate_suggested_products = fields.Boolean(
        string="Automate suggested products",
        implied_group="website_sale.group_automate_suggested_products",
        group="website.group_website_restricted_editor",
    )
    group_unpublish_out_of_stock = fields.Boolean(
        string="Unpublish Out-of-Stock Products",
        implied_group="website_sale.group_unpublish_out_of_stock",
        group="website.group_website_restricted_editor",
    )

    # Modules
    module_website_sale_collect = fields.Boolean("Click & Collect")

    # Website-dependent settings
    cart_recovery_mail_template = fields.Many2one(
        related="website_id.cart_recovery_mail_template_id", readonly=False
    )
    cart_abandoned_delay = fields.Float(related="website_id.cart_abandoned_delay", readonly=False)
    send_abandoned_cart_followup = fields.Boolean(
        related="website_id.send_abandoned_cart_followup", readonly=False
    )
    salesperson_id = fields.Many2one(related="website_id.salesperson_id", readonly=False)
    salesteam_id = fields.Many2one(related="website_id.salesteam_id", readonly=False)
    prevent_sale = fields.Boolean(related="website_id.prevent_sale", readonly=False)
    prevent_sale_for = fields.Selection(related="website_id.prevent_sale_for", readonly=False)
    prevent_sale_for_categories = fields.Many2many(
        related="website_id.prevent_sale_for_categories", readonly=False
    )
    contact_us_link_url = fields.Char(related="website_id.contact_us_link_url", readonly=False)
    show_line_subtotals_tax_selection = fields.Selection(
        related="website_id.show_line_subtotals_tax_selection", readonly=False
    )
    confirmation_email_template_id = fields.Many2one(
        related="website_id.confirmation_email_template_id", readonly=False
    )
    send_order_rating_emails = fields.Boolean(
        related="website_id.send_order_rating_emails", readonly=False
    )
    rating_email_delay = fields.Integer(related="website_id.rating_email_delay", readonly=False)
    rating_email_template_id = fields.Many2one(
        related="website_id.rating_email_template_id", readonly=False
    )
    restricted_uom_ids = fields.Many2many(related="website_id.restricted_uom_ids", readonly=False)
    journal_id = fields.Many2one(related="website_id.journal_id", readonly=False)
    website_show_reference_price = fields.Boolean(
        related="website_id.show_product_reference_price", readonly=False
    )

    # Additional settings
    account_on_checkout = fields.Selection(
        string="Customer Accounts",
        selection=[("optional", "Optional"), ("disabled", "Disabled"), ("mandatory", "Mandatory")],
        compute="_compute_account_on_checkout",
        inverse="_inverse_account_on_checkout",
        readonly=False,
        required=True,
    )
    ecommerce_access = fields.Selection(related="website_id.ecommerce_access", readonly=False)
    default_allow_out_of_stock_order = fields.Boolean(
        string="Continue selling when out-of-stock", default=True, default_model="product.template"
    )
    default_available_threshold = fields.Float(
        string="Show Threshold", default=5.0, default_model="product.template"
    )
    default_show_availability = fields.Boolean(
        string="Show availability Qty", default=False, default_model="product.template"
    )

    # === COMPUTE METHODS === #

    @api.depends("website_id.account_on_checkout")
    def _compute_account_on_checkout(self):
        for record in self:
            record.account_on_checkout = record.website_id.account_on_checkout or "disabled"

    def _inverse_account_on_checkout(self):
        for record in self:
            if not record.website_id:
                continue
            # account_on_checkout implies different values for `auth_signup_uninvited`
            if record.website_id.account_on_checkout != record.account_on_checkout:
                if self.account_on_checkout in ["optional", "mandatory"]:
                    record.website_id.auth_signup_uninvited = "b2c"
                else:
                    record.website_id.auth_signup_uninvited = "b2b"
            record.website_id.account_on_checkout = record.account_on_checkout

    # === ONCHANGE METHODS === #

    @api.onchange("website_show_reference_price")
    def _onchange_website_show_reference_price(self):
        if self.website_show_reference_price:
            # Enabling this website-specific setting requires the (global)
            # product reference price setting
            self.group_show_uom_price = True

    @api.onchange("group_show_uom_price")
    def _onchange_group_show_uom_price(self):
        if not self.group_show_uom_price:
            # Disabling the global product reference price setting disables
            # the website-specific setting.
            self.website_show_reference_price = False

    @api.onchange("show_line_subtotals_tax_selection")
    def _onchange_show_line_subtotals_tax_selection(self):
        # Onchanges also run when the settings are opened, only follow an actual change
        tax_selection = self.show_line_subtotals_tax_selection
        if tax_selection != self.website_id.show_line_subtotals_tax_selection:
            self.account_price_include = tax_selection

    # === CRUD METHODS === #

    def set_values(self):
        had_group_asp = self.default_get(["group_automate_suggested_products"])[
            "group_automate_suggested_products"
        ]
        super().set_values()
        if not self.group_show_uom_price:
            # Disabling the global product reference price setting disables the website-specific
            # setting for every website.
            self.env["website"].sudo().search([]).show_product_reference_price = False
        if self.website_id:
            website = self.with_context(website_id=self.website_id.id).website_id

            # Pre-populate the website product feeds if none already exist (company-independent).
            if self.group_gmc_feed and not self.env["product.feed"].sudo().search([], limit=1):
                website._populate_product_feeds()
        # if Request ratings option is enabled activate Customer Reviews view
        if self.send_order_rating_emails:
            view = self.env.ref("website_sale.product_comment", raise_if_not_found=False)
            if view and not view.active:
                view.active = True

        # Activate / deactivate the automation of suggested products
        suggested_products_cron_sudo = self.sudo().env.ref(
            "website_sale.update_suggested_products_cron"
        )
        if self.group_automate_suggested_products and not had_group_asp:  # Enable the feature
            suggested_products_cron_sudo.active = True
            suggested_products_cron_sudo._trigger()
        elif not self.group_automate_suggested_products and had_group_asp:  # Disable the feature
            suggested_products_cron_sudo.active = False

    # === ACTION METHODS === #

    @api.readonly
    def action_open_sale_mail_templates(self):
        return {
            "name": self.env._("Customize Email Templates"),
            "type": "ir.actions.act_window",
            "domain": [("model", "=", "sale.order")],
            "res_model": "mail.template",
            "view_id": False,
            "view_mode": "list,form",
        }

    @api.readonly
    def action_open_product_feeds(self):
        """Open the list view to manage the feed specific to the current website."""
        self.ensure_one()
        return {
            "name": self.env._("Product Feeds"),
            "type": "ir.actions.act_window",
            "res_model": "product.feed",
            "views": [(False, "list")],
            "context": {"default_website_id": self.website_id.id, "hide_website_column": True},
            "domain": [("website_id", "=", self.website_id.id)],
        }
