# Part of Odoo. See LICENSE file for full copyright and licensing details.
# ruff: noqa: PLW0642

import json
import math
from contextlib import contextmanager
from datetime import timedelta
from itertools import groupby

from markupsafe import Markup

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.http import request
from odoo.tools import (
    SQL,
    OrderedSet,
    float_compare,
    float_is_zero,
    float_repr,
    float_round,
    format_amount,
    formatLang,
    is_html_empty,
)
from odoo.tools.mail import html_keep_url
from odoo.tools.urls import urljoin

from odoo.addons.payment import utils as payment_utils

INVOICE_STATUS = [
    ("upselling", "Upselling Opportunity"),
    ("invoiced", "Fully Invoiced"),
    ("to invoice", "To Invoice"),
    ("no", "Nothing to Invoice"),
]

SALE_ORDER_STATE = [
    ("draft", "Quotation"),
    ("sent", "Quotation Sent"),
    ("sale", "Sales Order"),
    ("cancel", "Cancelled"),
]

# The line changes beyond are summed up in the chatter, e.g. when adding many products at once
MAX_LOGGED_LINE_CHANGES = 10
# The totals tracked with the line changes of sent and confirmed orders (see `_log_line_changes`)
LINE_CHANGES_TRACKED_FIELDS = ("amount_untaxed", "amount_total")
# The key holding the line changes to log at the end of the transaction
PENDING_LINE_CHANGES_KEY = "sale.order.pending_line_changes"


class SaleOrder(models.Model):
    _name = "sale.order"
    _explanation = "Represents a customer quotation that can be converted into a sales order. Used"
    " to manage pricing, product quantities, and status"
    _inherit = [
        "account.document.import.mixin",
        "mail.activity.mixin",
        "mail.thread.subject.suggested",
        "portal.mixin",
        "product.catalog.mixin",
        "utm.mixin",
    ]
    _description = "Sales Order"
    _order = "date_order desc, id desc"
    _check_company_auto = True
    _mail_post_access = "read"

    _date_order_conditional_required = models.Constraint(
        "CHECK((state = 'sale' AND date_order IS NOT NULL) OR state != 'sale')",
        "A confirmed sales order requires a confirmation date.",
    )

    @property
    def _rec_names_search(self):
        if self.env.context.get("sale_show_partner_name"):
            return ["name", "partner_id.name"]
        return ["name"]

    # === FIELDS ===#

    name = fields.Char(
        string="Order Reference",
        required=True,
        copy=False,
        readonly=False,
        index="trigram",
        default=lambda s: s.env._("New"),
    )

    company_id = fields.Many2one(
        comodel_name="res.company", required=True, index=True, default=lambda self: self.env.company
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Customer",
        required=True,
        change_default=True,
        index=True,
        tracking=1,
        check_company=True,
    )
    state = fields.Selection(
        selection=SALE_ORDER_STATE,
        string="Status",
        readonly=True,
        copy=False,
        index=True,
        tracking=3,
        group_expand=True,
        default="draft",
    )
    locked = fields.Boolean(
        help="Locked orders cannot be modified.", default=False, copy=False, tracking=True
    )
    invoicing_closed = fields.Boolean(
        string="Manually Closed For Invoicing",
        help="If enabled, the order is considered fully invoiced regardless of lines.",
        copy=False,
    )
    has_archived_products = fields.Boolean(compute="_compute_has_archived_products")

    client_order_ref = fields.Char(string="Customer Reference", copy=False, index="trigram")
    create_date = fields.Datetime(  # Override of default create_date field from ORM
        string="Creation Date", index=True, readonly=True
    )
    commitment_date = fields.Datetime(
        string="Promised Delivery",
        copy=False,
        help="This is the delivery date promised to the customer. "
        "If set, the delivery order will be scheduled based on "
        "this date rather than product lead times.",
    )
    delivery_date = fields.Datetime(string="Delivery Date", compute="_compute_delivery_date")
    date_order = fields.Datetime(
        string="Order Date",
        required=True,
        copy=False,
        help="Creation date of draft/sent orders,\nConfirmation date of confirmed orders.",
        default=fields.Datetime.now,
    )
    origin = fields.Char(
        string="Source Document",
        help="Reference of the document that generated this sales order request",
    )
    reference = fields.Char(
        string="Payment Ref.", help="The payment reference of this sale order.", copy=False
    )
    pending_email_template_id = fields.Many2one(
        string="Pending Email Template",
        comodel_name="mail.template",
        ondelete="set null",
        readonly=True,
    )  # The template of the pending email that must be sent asynchronously.

    require_signature = fields.Boolean(
        string="Online signature",
        compute="_compute_require_signature",
        store=True,
        readonly=False,
        precompute=True,
        help="Request a online signature from the customer to confirm the order.",
    )
    prepayment_percent = fields.Float(
        string="Prepayment",
        compute="_compute_prepayment_percent",
        store=True,
        readonly=False,
        precompute=True,
        help="The percentage of the amount that must be paid by the customer to confirm the order.",
    )
    prepayment_amount = fields.Monetary(
        string="Prepayment Amount",
        help="The amount that must be paid by the customer to confirm the order.",
        currency_field="currency_id",
        compute="_compute_prepayment_amount",
        inverse="_inverse_prepayment_amount",
        readonly=False,
    )

    signature = fields.Image(
        string="Signature", copy=False, attachment=True, max_width=1024, max_height=1024
    )
    signed_by = fields.Char(string="Signed By", copy=False)
    signed_on = fields.Datetime(string="Signed On", copy=False)

    validity_date = fields.Date(
        string="Expiration",
        help="Validity of the quotation. After this date, you will no longer be able to sign and"
        " pay it.",
        compute="_compute_validity_date",
        store=True,
        readonly=False,
        copy=False,
        precompute=True,
    )
    journal_id = fields.Many2one(
        string="Journal",
        comodel_name="account.journal",
        compute="_compute_journal_id",
        store=True,
        readonly=False,
        precompute=True,
        domain=[("type", "=", "sale")],
        check_company=True,
        help="If set, the SO will invoice in this journal; "
        "otherwise the sales journal with the lowest sequence is used.",
    )
    document_tax_mode = fields.Selection(
        selection=[("tax_excluded", "Tax Excl."), ("tax_included", "Tax Incl.")],
        compute="_compute_document_tax_mode",
        precompute=True,
        store=True,
        readonly=False,
        required=True,
    )

    # Partner-based computes
    note = fields.Html(
        string="Terms and conditions",
        compute="_compute_note",
        inverse="_inverse_note",
        store=True,
        readonly=False,
        precompute=True,
    )

    partner_invoice_id = fields.Many2one(
        comodel_name="res.partner",
        string="Invoice Address",
        compute="_compute_partner_invoice_id",
        store=True,
        readonly=False,
        required=True,
        precompute=True,
        check_company=True,
        index="btree_not_null",
    )
    partner_shipping_id = fields.Many2one(
        comodel_name="res.partner",
        string="Delivery Address",
        compute="_compute_partner_shipping_id",
        store=True,
        readonly=False,
        required=True,
        precompute=True,
        check_company=True,
        index="btree_not_null",
    )

    fiscal_position_id = fields.Many2one(
        comodel_name="account.fiscal.position",
        string="Fiscal Position",
        compute="_compute_fiscal_position_id",
        store=True,
        readonly=False,
        precompute=True,
        check_company=True,
        help="Fiscal positions are used to adapt taxes and accounts for particular customers or"
        " sales orders/invoices. The default value comes from the customer.",
    )
    payment_term_id = fields.Many2one(
        comodel_name="account.payment.term",
        string="Payment Terms",
        compute="_compute_payment_term_id",
        store=True,
        readonly=False,
        precompute=True,
        check_company=True,  # Unrequired company
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    preferred_payment_method_line_id = fields.Many2one(
        comodel_name="account.payment.method.line",
        string="Payment Method",
        compute="_compute_preferred_payment_method_line_id",
        store=True,
        precompute=True,
        readonly=False,
        check_company=True,
        domain=[("payment_type", "=", "inbound")],
    )
    pricelist_id = fields.Many2one(
        comodel_name="product.pricelist",
        string="Pricelist",
        compute="_compute_pricelist_id",
        store=True,
        readonly=False,
        precompute=True,
        check_company=True,  # Unrequired company
        tracking=1,
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help="If you change the pricelist, the prices of all order lines will be updated"
        " accordingly.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        compute="_compute_currency_id",
        store=True,
        readonly=False,
        precompute=True,
        ondelete="restrict",
    )
    currency_rate = fields.Float(
        string="Currency Rate",
        compute="_compute_currency_rate",
        digits=0,
        store=True,
        precompute=True,
    )
    user_id = fields.Many2one(
        comodel_name="res.users",
        string="Salesperson",
        compute="_compute_user_id",
        store=True,
        readonly=False,
        precompute=True,
        index=True,
        tracking=2,
        domain=lambda self: (
            "[('all_group_ids', 'in', {}), ('share', '=', False), ('company_ids', '=', company_id)]".format(  # noqa: E501
                self.env.ref("sales_team.group_sale_salesman").ids
            )
        ),
    )
    team_id = fields.Many2one(
        comodel_name="crm.team",
        string="Sales Team",
        compute="_compute_team_id",
        store=True,
        readonly=False,
        precompute=True,
        ondelete="set null",
        change_default=True,
        check_company=True,  # Unrequired company
        tracking=True,
        index=True,
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    incoterm = fields.Many2one(
        comodel_name="account.incoterms",
        string="Incoterm",
        compute="_compute_incoterm",
        precompute=True,
        store=True,
        readonly=False,
        help="International Commercial Terms are a series of predefined commercial terms used in"
        " international transactions.",
    )
    incoterm_location = fields.Char(
        string="Incoterm Location",
        compute="_compute_incoterm_location",
        precompute=True,
        store=True,
        readonly=False,
    )

    # Lines and line based computes
    order_line = fields.One2many(
        comodel_name="sale.order.line",
        inverse_name="order_id",
        string="Order Lines",
        copy=True,
        bypass_search_access=True,
    )

    amount_untaxed = fields.Monetary(
        string="Untaxed Amount", store=True, compute="_compute_amounts", tracking=5
    )
    amount_tax = fields.Monetary(string="Taxes", store=True, compute="_compute_amounts")
    amount_total = fields.Monetary(
        string="Total", store=True, compute="_compute_amounts", tracking=4
    )
    margin = fields.Monetary(
        string="Margin", compute="_compute_margin", store=True, groups="base.group_user"
    )
    margin_percent = fields.Float(
        string="Margin (%)",
        compute="_compute_margin",
        store=True,
        groups="base.group_user",
        aggregator=None,
    )
    amount_to_pay = fields.Monetary(string="Amount to Pay", compute="_compute_amount_to_pay")
    amount_to_invoice = fields.Monetary(string="To Invoice", compute="_compute_amount_to_invoice")
    amount_invoiced = fields.Monetary(string="Already invoiced", compute="_compute_amount_invoiced")

    invoice_count = fields.Integer(string="Invoice Count", compute="_get_invoiced")
    invoice_ids = fields.Many2many(
        comodel_name="account.move",
        string="Invoices",
        compute="_get_invoiced",
        search="_search_invoice_ids",
        copy=False,
    )
    invoice_status = fields.Selection(
        selection=INVOICE_STATUS,
        string="Invoice Status",
        compute="_compute_invoice_status",
        store=True,
    )

    sale_warning_text = fields.Text(
        "Sale Warning",
        help="Internal warning for the partner or the products as set by the user.",
        compute="_compute_sale_warning_text",
    )
    show_sol_numbers = fields.Boolean(related="company_id.show_sol_numbers")

    # Payment fields
    transaction_count = fields.Integer(compute="_compute_transaction_count")
    transaction_ids = fields.Many2many(
        comodel_name="payment.transaction",
        relation="sale_order_transaction_rel",
        column1="sale_order_id",
        column2="transaction_id",
        string="Transactions",
        groups="account.group_account_invoice",
        copy=False,
        readonly=True,
    )
    authorized_transaction_ids = fields.Many2many(
        comodel_name="payment.transaction",
        string="Authorized Transactions",
        compute="_compute_authorized_transaction_ids",
        copy=False,
        groups="account.group_account_invoice",
        compute_sudo=True,
    )
    has_authorized_transaction_ids = fields.Boolean(
        string="Has Authorized Transactions",
        compute="_compute_authorized_transaction_ids",
        compute_sudo=True,
    )
    amount_paid = fields.Float(
        string="Payment Transactions Amount",
        help="Sum of transactions made in through the online payment form that are in the state"
        " 'done' or 'authorized' and linked to this order.",
        compute="_compute_amount_paid",
        compute_sudo=True,
    )
    amount_unpaid = fields.Monetary(
        string="Amount Remaining",
        help="Amount left to pay to avoid double payment or double invoicing.",
        compute="_compute_amount_unpaid",
        store=True,
    )

    # UTMs - enforcing the fact that we want to 'set null' when relation is unlinked
    campaign_id = fields.Many2one(ondelete="set null")
    medium_id = fields.Many2one(ondelete="set null")
    source_id = fields.Many2one(ondelete="set null")

    # Followup ?
    tag_ids = fields.Many2many(
        comodel_name="crm.tag",
        relation="sale_order_tag_rel",
        column1="order_id",
        column2="tag_id",
        groups="sales_team.group_sale_salesman",
        string="Tags",
    )

    # Remaining non stored computed fields (hide/make fields readonly, ...)
    country_code = fields.Char(
        related="company_id.account_fiscal_country_id.code", string="Country code"
    )
    company_price_include = fields.Selection(related="company_id.account_price_include")
    delivery_status = fields.Selection(
        [
            ("pending", "Not Delivered"),
            ("started", "Started"),
            ("partial", "Partially Delivered"),
            ("full", "Fully Delivered"),
        ],
        string="Delivery Status",
        compute="_compute_delivery_status",
        store=True,
        help="Blue: Not Delivered/Started\n\
            Orange: Partially Delivered\n\
            Green: Fully Delivered",
    )
    duplicated_order_ids = fields.Many2many(
        comodel_name="sale.order", compute="_compute_duplicated_order_ids"
    )
    expected_date = fields.Datetime(
        string="Expected Date",
        compute="_compute_expected_date",
        store=False,  # Note: can not be stored since depends on today()
        help="Delivery date you can promise to the customer, computed from the minimum lead time of"
        " the order lines.",
    )
    extra_total_fields = fields.Json(compute="_compute_extra_total_fields")
    is_expired = fields.Boolean(
        string="Is Expired", compute="_compute_is_expired", search="_search_is_expired"
    )
    is_unfulfilled = fields.Boolean(
        string="Unfulfilled Orders", search="_search_is_unfulfilled", store=False
    )
    partner_credit_warning = fields.Text(compute="_compute_partner_credit_warning")
    show_ship_button = fields.Boolean(compute="_compute_show_ship_button")
    tax_calculation_rounding_method = fields.Selection(
        related="company_id.tax_calculation_rounding_method", depends=["company_id"]
    )
    tax_country_id = fields.Many2one(
        comodel_name="res.country",
        compute="_compute_tax_country_id",
        # Avoid access error on fiscal position when reading a sale order with company != user ones
        compute_sudo=True,
    )
    tax_totals = fields.Json(compute="_compute_tax_totals", exportable=False)
    terms_type = fields.Selection(related="company_id.terms_type")
    type_name = fields.Char(string="Type Name", compute="_compute_type_name")

    has_overages = fields.Boolean(compute="_compute_has_overages")
    invoice_overages = fields.Boolean()

    # Remaining ux fields (not computed, not stored)

    has_active_pricelist = fields.Boolean(compute="_compute_has_active_pricelist")

    analytic_account_id = fields.Many2one(
        string="Analytic Account", comodel_name="account.analytic.account"
    )

    _date_order_id_idx = models.Index("(date_order desc, id desc)")

    # === COMPUTE METHODS ===#

    @api.depends("name", "partner_id", "client_order_ref")
    @api.depends_context("sale_show_partner_name", "formatted_display_name")
    def _compute_display_name(self):
        super()._compute_display_name()
        for order in self:
            order_label = order.name
            if order.client_order_ref:
                order_label = f"{order_label} ({order.client_order_ref})"

            if self.env.context.get("sale_show_partner_name") and order.partner_id.name:
                if self.env.context.get("formatted_display_name"):
                    order.display_name = f"{order_label} \t --{order.partner_id.name}--"
                else:
                    order.display_name = f"{order_label} - {order.partner_id.name}"
            else:
                order.display_name = order_label

    @api.depends("order_line.product_id")
    def _compute_has_archived_products(self):
        for order in self:
            order.has_archived_products = any(
                not product.active for product in order.order_line.product_id
            )

    @api.depends("company_id")
    def _compute_require_signature(self):
        for order in self:
            order.require_signature = order.company_id.portal_confirmation_sign

    @api.depends("company_id")
    def _compute_prepayment_percent(self):
        for order in self:
            if order.company_id.portal_confirmation_pay:
                order.prepayment_percent = order.company_id.prepayment_percent
            else:
                order.prepayment_percent = 0.0

    @api.depends("prepayment_percent", "amount_total")
    def _compute_prepayment_amount(self):
        for order in self:
            order.prepayment_amount = order.prepayment_percent * order.amount_total

    def _inverse_prepayment_amount(self):
        for order in self:
            if order.amount_total:
                order.prepayment_percent = order.prepayment_amount / order.amount_total
            else:
                order.prepayment_percent = 0.0

    @api.depends("company_id")
    def _compute_validity_date(self):
        today = fields.Date.context_today(self)
        for order in self:
            days = order.company_id.quotation_validity_days
            if days > 0:
                order.validity_date = today + timedelta(days)
            else:
                order.validity_date = False

    def _compute_journal_id(self):
        self.journal_id = False

    @api.depends("partner_id", "company_id")
    def _compute_note(self):
        use_invoice_terms = (
            self.env["ir.config_parameter"].sudo().get_bool("account.use_invoice_terms")
        )
        if not use_invoice_terms:
            return
        for order in self:
            if order.state != "draft":
                continue
            order = order.with_company(order.company_id)
            if order.terms_type == "html" and order.env.company.invoice_terms_html:
                baseurl = html_keep_url(order._get_note_url() + "/terms")
                context = {"lang": order.partner_id.lang or self.env.user.lang}
                order.note = order.env._("Terms & Conditions: %s", baseurl)
                del context
            elif not is_html_empty(order.env.company.invoice_terms):
                if order.partner_id.lang:
                    order = order.with_context(lang=order.partner_id.lang)
                order.note = order.env.company.invoice_terms

    def _inverse_note(self):
        for sales_order in self:
            sales_order.note = self.env["account.move"]._set_links_to_new_tab(sales_order.note)

    @api.model
    def _get_note_url(self):
        return self.env.company.get_base_url()

    @api.depends("partner_id")
    def _compute_partner_invoice_id(self):
        for order in self:
            order.partner_invoice_id = (
                order.partner_id.address_get(["invoice"])["invoice"] if order.partner_id else False
            )

    @api.depends("partner_id")
    def _compute_partner_shipping_id(self):
        for order in self:
            order.partner_shipping_id = (
                order.partner_id.address_get(["delivery"])["delivery"]
                if order.partner_id
                else False
            )

    @api.depends("partner_shipping_id", "partner_id", "company_id")
    def _compute_fiscal_position_id(self):
        cache = {}
        for order in self:
            if not order.partner_id:
                order.fiscal_position_id = False
                continue
            key = (order.company_id.id, order.partner_id.id, order.partner_shipping_id.id)
            if key not in cache:
                cache[key] = (
                    self
                    .env["account.fiscal.position"]
                    .with_company(order.company_id)
                    ._get_fiscal_position(order.partner_id, order.partner_shipping_id)
                    .id
                )
            order.fiscal_position_id = cache[key]

    @api.depends("partner_id")
    def _compute_payment_term_id(self):
        for order in self:
            order = order.with_company(order.company_id)
            order.payment_term_id = order.partner_id.property_payment_term_id

    @api.depends("partner_id", "company_id")
    def _compute_preferred_payment_method_line_id(self):
        for order in self:
            order = order.with_company(order.company_id)
            order.preferred_payment_method_line_id = (
                order.partner_id.property_inbound_payment_method_line_id
            )

    @api.depends("partner_id", "company_id")
    def _compute_pricelist_id(self):
        for order in self:
            if order.state != "draft":
                continue
            if not order.partner_id:
                order.pricelist_id = False
                continue
            order = order.with_company(order.company_id)
            order.pricelist_id = order.partner_id.property_product_pricelist

    @api.depends("pricelist_id", "company_id")
    def _compute_currency_id(self):
        for order in self:
            order.currency_id = order.pricelist_id.currency_id or order.company_id.currency_id

    @api.depends("currency_id", "date_order", "company_id")
    def _compute_currency_rate(self):
        for order in self:
            order.currency_rate = self.env["res.currency"]._get_conversion_rate(
                from_currency=order.company_id.currency_id,
                to_currency=order.currency_id,
                company=order.company_id,
                date=(order.date_order or fields.Datetime.now()).date(),
            )

    @api.depends("company_id")
    def _compute_has_active_pricelist(self):
        for order in self:
            order.has_active_pricelist = bool(
                self.env["product.pricelist"].search(
                    [("company_id", "in", (False, order.company_id.id)), ("active", "=", True)],
                    limit=1,
                )
            )

    @api.depends("partner_id")
    def _compute_user_id(self):
        for order in self:
            if order.partner_id and not (order._origin.id and order.user_id):
                # Recompute the salesman on partner change
                #   * if partner is set (is required anyway, so it will be set sooner or later)
                #   * if the order is not saved or has no salesman already
                order.user_id = (
                    order.partner_id.user_id
                    or order.partner_id.commercial_partner_id.user_id
                    or (self.env.user.has_group("sales_team.group_sale_salesman") and self.env.user)
                )

    @api.depends("user_id")
    def _compute_team_id(self):
        cached_teams = {}
        for order in self:
            default_team_id = order._default_team_id()
            user_id = order.user_id.id
            company_id = order.company_id.id
            key = (default_team_id, user_id, company_id)
            if key not in cached_teams:
                cached_teams[key] = (
                    self
                    .env["crm.team"]
                    .with_context(default_team_id=default_team_id)
                    ._get_default_team_id(
                        user_id=user_id,
                        domain=self.env["crm.team"]._check_company_domain(company_id),
                    )
                )
            order.team_id = cached_teams[key]

    @api.depends("partner_id")
    def _compute_incoterm(self):
        for order in self:
            order.incoterm = order.partner_id.incoterm_id or order.company_id.incoterm_id

    @api.depends("partner_id")
    def _compute_incoterm_location(self):
        for order in self:
            order.incoterm_location = order.partner_id.incoterm_location

    def _default_team_id(self):
        return self.env.context.get("default_team_id", False) or self.team_id.id

    def _get_priced_lines(self):
        return self.order_line.filtered(lambda x: not x.display_type)

    @api.depends("order_line.price_subtotal", "currency_id", "company_id", "payment_term_id")
    def _compute_amounts(self):
        AccountTax = self.env["account.tax"]
        for order in self:
            order_lines = order._get_priced_lines()
            base_lines = [line._prepare_base_line_for_taxes_computation() for line in order_lines]
            base_lines += order._add_base_lines_for_early_payment_discount()
            AccountTax._add_tax_details_in_base_lines(base_lines, order.company_id)
            AccountTax._round_base_lines_tax_details(base_lines, order.company_id)
            tax_totals = AccountTax._get_tax_totals_summary(
                base_lines=base_lines,
                currency=order.currency_id or order.company_id.currency_id,
                company=order.company_id,
            )
            order.amount_untaxed = tax_totals["base_amount_currency"]
            order.amount_tax = tax_totals["tax_amount_currency"]
            order.amount_total = tax_totals["total_amount_currency"]

    @api.depends("amount_total")
    def _compute_amount_to_pay(self):
        """Compute the amount paid online to settle the order, the order total by default.

        Override to charge another amount upfront, e.g. only the prorated first period of a subscription
        """
        for order in self:
            order.amount_to_pay = order.amount_total

    def _add_base_lines_for_early_payment_discount(self):
        """Add the necessary lines in case of mixed early payment discount.

        When applying a payment term with an early payment discount, and when said payment term
        computes the tax on the 'mixed' setting, the tax computation is always based on the
        discounted amount untaxed.

        :returns: array containing the necessary lines (can be empty)
        :rtype: list
        """
        self.ensure_one()
        epd_lines = []
        if (
            self.payment_term_id.early_discount
            and self.payment_term_id.early_pay_discount_computation == "mixed"
            and self.payment_term_id.discount_percentage
        ):
            percentage = self.payment_term_id.discount_percentage
            currency = self.currency_id or self.company_id.currency_id
            for line in self._get_priced_lines():
                line_amount_after_discount = (line.price_subtotal / 100) * percentage
                epd_lines.append(
                    self.env["account.tax"]._prepare_base_line_for_taxes_computation(
                        record=self,
                        price_unit=-line_amount_after_discount,
                        quantity=1.0,
                        currency_id=currency,
                        sign=1,
                        special_mode="total_excluded",
                        special_type="early_payment",
                        tax_ids=line.tax_ids.flatten_taxes_hierarchy().filtered(
                            lambda tax: tax.amount_type != "fixed"
                        ),
                    )
                )
                epd_lines.append(
                    self.env["account.tax"]._prepare_base_line_for_taxes_computation(
                        record=self,
                        price_unit=line_amount_after_discount,
                        quantity=1.0,
                        currency_id=currency,
                        sign=1,
                        special_mode="total_excluded",
                        special_type="early_payment",
                    )
                )
        return epd_lines

    @api.depends("order_line.invoice_lines")
    def _get_invoiced(self):
        # The invoice_ids are obtained thanks to the invoice lines of the SO
        # lines, and we also search for possible refunds created directly from
        # existing invoices. This is necessary since such a refund is not
        # directly linked to the SO.
        for order in self:
            invoices = order.order_line.invoice_lines.move_id.filtered(
                lambda r: r.move_type in ("out_invoice", "out_refund", "out_receipt")
            )
            order.invoice_ids = invoices
            order.invoice_count = len(invoices)

    @api.depends("transaction_ids")
    def _compute_transaction_count(self):
        if not self.env.user.has_group("account.group_account_invoice"):
            self.transaction_count = 0
            return
        for order in self:
            order.transaction_count = len(order.transaction_ids)

    def _search_invoice_ids(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        if operator == "in" and value:
            falsy_domain = []
            if False in value:
                # special case for [('invoice_ids', '=', False)], i.e. "Invoices is not set"
                #
                # We cannot just search [('order_line.invoice_lines', '=', False)]
                # because it returns orders with uninvoiced lines, which is not
                # same "Invoices is not set" (some lines may have invoices and some
                # don't)
                #
                # A solution is using the 'not any' operators with inverted search first
                # ("orders with invoiced lines").
                falsy_domain = [
                    (
                        "order_line",
                        "not any",
                        [("invoice_lines.move_id.move_type", "in", ("out_invoice", "out_refund", "out_receipt"))],
                    )
                ]
                if len(value) == 1:
                    return falsy_domain
            self.env.cr.execute(
                SQL(
                    """
                    SELECT array_agg(so.id)
                        FROM sale_order so
                        JOIN sale_order_line sol ON sol.order_id = so.id
                        JOIN sale_order_line_invoice_rel soli_rel ON soli_rel.order_line_id = sol.id
                        JOIN account_move_line aml ON aml.id = soli_rel.invoice_line_id
                        JOIN account_move am ON am.id = aml.move_id
                    WHERE
                        am.move_type in ('out_invoice', 'out_refund', 'out_receipt') AND
                        am.id = ANY(%s)
                    """,
                    list(value),
                )
            )
            so_ids = self.env.cr.fetchone()[0] or []
            return [("id", "in", so_ids)] + falsy_domain
        return [
            (
                "order_line.invoice_lines",
                "any",
                [
                    ("move_id.move_type", "in", ("out_invoice", "out_refund", "out_receipt")),
                    ("move_id", operator, value),
                ],
            )
        ]

    @api.depends("state", "order_line.invoice_status", "invoicing_closed")
    def _compute_invoice_status(self):
        """
        Compute the invoice status of a SO. Possible statuses:
        - no: if the SO is not in status 'sale' or 'done', we consider that there is nothing to
          invoice. This is also the default value if the conditions of no other status is met.
        - to invoice: if any SO line is 'to invoice', the whole SO is 'to invoice'
        - invoiced: if all SO lines are invoiced, the SO is invoiced.
        - upselling: if all SO lines are invoiced or upselling, the status is upselling.
        """
        confirmed_orders = self.filtered(lambda so: so.state == "sale")
        (self - confirmed_orders).invoice_status = "no"
        closed_orders = confirmed_orders.filtered("invoicing_closed")
        closed_orders.invoice_status = "invoiced"
        orders_to_compute = confirmed_orders - closed_orders
        if not orders_to_compute:
            return
        lines_domain = [("is_downpayment", "=", False), ("display_type", "=", False)]
        line_invoice_status_all = [
            (order.id, invoice_status)
            for order, invoice_status in self.env["sale.order.line"]._read_group(
                lines_domain + [("order_id", "in", orders_to_compute.ids)],
                ["order_id", "invoice_status"],
            )
        ]
        for order in orders_to_compute:
            line_invoice_status = [d[1] for d in line_invoice_status_all if d[0] == order.id]
            if any(invoice_status == "to invoice" for invoice_status in line_invoice_status):
                if any(invoice_status == "no" for invoice_status in line_invoice_status):
                    # If only discount/delivery/promotion lines can be invoiced, the SO should not
                    # be invoiceable.
                    invoiceable_domain = lines_domain + [("invoice_status", "=", "to invoice")]
                    invoiceable_lines = order.order_line.filtered_domain(invoiceable_domain)
                    special_lines = invoiceable_lines.filtered(
                        lambda sol: not sol._can_be_invoiced_alone()
                    )
                    if invoiceable_lines == special_lines:
                        order.invoice_status = "no"
                    else:
                        order.invoice_status = "to invoice"
                else:
                    order.invoice_status = "to invoice"
            elif line_invoice_status and all(
                invoice_status == "invoiced" for invoice_status in line_invoice_status
            ):
                order.invoice_status = "invoiced"
            elif line_invoice_status and all(
                invoice_status in ("invoiced", "upselling")
                for invoice_status in line_invoice_status
            ):
                order.invoice_status = "upselling"
            else:
                order.invoice_status = "no"

    @api.depends("transaction_ids")
    def _compute_authorized_transaction_ids(self):
        for trans in self:
            trans.authorized_transaction_ids = trans.transaction_ids.filtered(
                lambda t: t.state == "authorized"
            )
            trans.has_authorized_transaction_ids = bool(trans.authorized_transaction_ids)

    @api.depends("transaction_ids.state", "transaction_ids.amount")
    def _compute_amount_paid(self):
        """Sum of the amount paid through all transactions for this SO."""
        for order in self:
            order.amount_paid = sum(
                tx.amount for tx in order.transaction_ids if tx.state in ("authorized", "done")
            )

    @api.depends("amount_total", "amount_paid", "amount_invoiced", "transaction_ids.invoice_ids")
    def _compute_amount_unpaid(self):
        for order in self:
            online_payments_invoices = order.transaction_ids.filtered(
                lambda tx: tx.state in {"authorized", "done"}
            ).invoice_ids
            offline_invoice_lines = order.order_line.invoice_lines.filtered(
                lambda line: (
                    line.parent_state in {"draft", "posted"}
                    and line.move_id not in online_payments_invoices
                )
            )
            offline_invoice_amount = sum(
                math.copysign(line.price_total, -line.balance) for line in offline_invoice_lines
            )

            order.amount_unpaid = max(
                order.amount_total - order.amount_paid - offline_invoice_amount, 0
            )

    def _get_advantages(self):
        """Compute advantages (tax included/excluded) for a sale order.

        :return: Tuple of advantage tax excluded and advantage tax included
        :rtype: tuple(float, float)
        """

        def grouping_function(base_line, tax_data):  # noqa: ARG001
            return base_line["special_type"] not in ("global_discount", "loyalty_discount")

        self.ensure_one()
        AccountTax = self.env["account.tax"]
        order_lines = self._get_priced_lines()

        # Original lines
        base_lines = [line._prepare_base_line_for_taxes_computation() for line in order_lines]
        AccountTax._add_tax_details_in_base_lines(base_lines, self.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, self.company_id)
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            base_lines, grouping_function
        )
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(
            base_lines_aggregated_values
        )
        # Lines without discount, except if negative (=surcharge)
        base_lines_undiscounted = [
            line._prepare_base_line_for_taxes_computation(discount=min(line.discount, 0))
            for line in order_lines
        ]
        AccountTax._add_tax_details_in_base_lines(base_lines_undiscounted, self.company_id)
        AccountTax._round_base_lines_tax_details(base_lines_undiscounted, self.company_id)
        base_lines_undiscounted_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            base_lines_undiscounted, grouping_function
        )
        values_undiscounted_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(
            base_lines_undiscounted_aggregated_values
        )

        # Computation of totals
        total_excl = total_incl = undiscounted_total_excl = undiscounted_total_incl = 0.0
        for values in values_per_grouping_key.values():
            total_excl += values["total_excluded_currency"]
            total_incl += values["total_excluded_currency"] + values["tax_amount_currency"]
        for grouping_key, values in values_undiscounted_per_grouping_key.items():
            if grouping_key:
                undiscounted_total_excl += values["total_excluded_currency"]
                undiscounted_total_incl += (
                    values["total_excluded_currency"] + values["tax_amount_currency"]
                )
        advantage_tax_excl = total_excl - undiscounted_total_excl
        advantage_tax_incl = total_incl - undiscounted_total_incl

        if not float_is_zero(advantage_tax_incl, precision_rounding=self.currency_id.rounding):
            return advantage_tax_excl, advantage_tax_incl

        return 0, 0

    @api.depends(
        "order_line.qty_delivered", "order_line.product_uom_qty", "state", "order_line.product_id"
    )
    def _compute_delivery_status(self):
        for order in self:
            lines_to_deliver = order.order_line.filtered(
                lambda line: line.product_id.type == "consu"
            )
            if order.state != "sale" or not lines_to_deliver:
                order.delivery_status = False
            elif all(
                line.qty_delivered >= line.product_uom_qty
                if line.product_uom_qty > 0
                else line.qty_delivered <= line.product_uom_qty
                for line in lines_to_deliver
            ):
                order.delivery_status = "full"
            elif any(line.qty_delivered for line in lines_to_deliver):
                order.delivery_status = "partial"
            else:
                order.delivery_status = "pending"

    @api.depends("client_order_ref", "origin", "partner_id")
    def _compute_duplicated_order_ids(self):
        draft_orders = self.filtered(lambda o: o.state == "draft")
        order_to_duplicate_orders = draft_orders._fetch_duplicate_orders()
        for order in draft_orders:
            order.duplicated_order_ids = [Command.set(order_to_duplicate_orders.get(order.id, []))]
        (self - draft_orders).duplicated_order_ids = False

    def _fetch_duplicate_orders(self):
        """Fetch duplicated orders.

        :return: Dictionary mapping order to its related duplicated orders.
        :rtype: dict
        """
        orders = self.filtered(lambda order: order.id and order.client_order_ref)
        if not orders:
            return {}

        self.env["sale.order"].flush_model([
            "company_id",
            "partner_id",
            "client_order_ref",
            "origin",
            "state",
        ])

        accessible_orders = self.env["sale.order"]._search([])

        result = self.env.execute_query(
            SQL(
                """
                SELECT sale_order.id AS order_id,
                       array_agg(duplicate_order.id) AS duplicate_ids
                  FROM sale_order
                  JOIN sale_order AS duplicate_order
                    ON sale_order.company_id = duplicate_order.company_id
                   AND sale_order.id != duplicate_order.id
                   AND duplicate_order.state != 'cancel'
                   AND sale_order.partner_id = duplicate_order.partner_id
                   AND (
                        sale_order.origin = duplicate_order.name
                        OR sale_order.client_order_ref = duplicate_order.client_order_ref
                       )
                   AND duplicate_order.id IN %(accessible_orders)s
                 WHERE sale_order.id IN %(orders)s
              GROUP BY sale_order.id
            """,
                orders=tuple(orders.ids),
                accessible_orders=accessible_orders.subselect(),
            )
        )
        return {order_id: set(duplicate_ids) for order_id, duplicate_ids in result}

    @api.depends("order_line.customer_lead", "date_order", "state")
    def _compute_expected_date(self):
        """For service and combo (non-goods) products, we avoid computing the expected date.

        This method is extended in sale_stock to take the picking_policy of SO into account.
        """
        self.mapped("order_line")  # Prefetch indication
        for order in self:
            if order.state == "cancel":
                order.expected_date = False
                continue
            dates_list = order.order_line.filtered(
                lambda line: (
                    (not line.product_id or line.product_id.type == "consu")
                    and not line.display_type
                    and not line._is_delivery()
                )
            ).mapped(lambda line: line and line._expected_date())
            if dates_list:
                order.expected_date = order._select_expected_date(dates_list)
            else:
                order.expected_date = False

    def _select_expected_date(self, expected_dates):
        self.ensure_one()
        return min(expected_dates)

    def _compute_is_expired(self):
        today = fields.Date.context_today(self)
        for order in self:
            order.is_expired = (
                order.state in ("draft", "sent")
                and order.validity_date
                and order.validity_date < today
            )

    def _search_is_expired(self, operator, value):  # noqa: ARG002
        expired_domain = [("state", "in", ("draft", "sent")), ("validity_date", "<", "today")]
        if operator == "in":
            return expired_domain
        return ["!", "&"] + expired_domain

    def _search_is_unfulfilled(self, operator, value):  # noqa: PLR6301
        if operator not in {"=", "!="}:
            return NotImplemented

        if (operator == "=" and value) or (operator == "!=" and not value):
            effective_operator = "any"
        else:
            effective_operator = "not any"

        line_domain = Domain.custom(
            to_sql=lambda table: SQL("%s < %s", table.qty_delivered, table.product_uom_qty)
        ) & Domain([("product_id.product_tmpl_id.type", "!=", "service")])
        return Domain("state", "=", "sale") & Domain("order_line", effective_operator, line_domain)

    def _compute_show_ship_button(self):
        self.show_ship_button = False

    @api.depends("company_id", "fiscal_position_id")
    def _compute_tax_country_id(self):
        for record in self:
            if record.fiscal_position_id.foreign_vat:
                record.tax_country_id = record.fiscal_position_id.country_id
            else:
                record.tax_country_id = record.company_id.account_fiscal_country_id

    @api.depends("order_line.amount_to_invoice")
    @api.depends_context("credit_limit")
    def _compute_amount_to_invoice(self):
        for order in self:
            order.amount_to_invoice = sum(order.order_line.mapped("amount_to_invoice"))

    @api.depends("order_line.amount_invoiced")
    def _compute_amount_invoiced(self):
        for order in self:
            order.amount_invoiced = sum(order.order_line.mapped("amount_invoiced"))

    @api.depends("company_id", "partner_id", "amount_total")
    def _compute_partner_credit_warning(self):
        for order in self:
            order = order.with_company(order.company_id)
            order.partner_credit_warning = ""
            show_warning = (
                order.state in ("draft", "sent") and order.company_id.account_use_credit_limit
            )
            if show_warning:
                order.partner_credit_warning = self.env[
                    "account.move"
                ]._build_credit_warning_message(
                    order.sudo(),  # ensure access to `credit` & `credit_limit` fields
                    current_amount=(order.amount_total / order.currency_rate),
                )

    @api.depends_context("lang")
    @api.depends("order_line.price_subtotal", "currency_id", "company_id", "payment_term_id")
    def _compute_tax_totals(self):
        AccountTax = self.env["account.tax"]
        for order in self:
            order_lines = order._get_priced_lines()
            base_lines = [line._prepare_base_line_for_taxes_computation() for line in order_lines]
            base_lines += order._add_base_lines_for_early_payment_discount()
            AccountTax._add_tax_details_in_base_lines(base_lines, order.company_id)
            AccountTax._round_base_lines_tax_details(base_lines, order.company_id)
            order.tax_totals = AccountTax._get_tax_totals_summary(
                base_lines=base_lines,
                currency=order.currency_id or order.company_id.currency_id,
                company=order.company_id,
            )

    @api.depends("order_line.margin", "amount_untaxed")
    def _compute_margin(self):
        if not all(self._ids):
            for order in self:
                order.margin = sum(order.order_line.mapped("margin"))
                order.margin_percent = order.amount_untaxed and order.margin / order.amount_untaxed
        else:
            # On batch records recomputation (e.g. at install), compute the margins
            # with a single read_group query for better performance.
            # This isn't done in an onchange environment because (part of) the data
            # may not be stored in database (new records or unsaved modifications).
            grouped_order_lines_data = self.env["sale.order.line"]._read_group(
                [("order_id", "in", self.ids)], ["order_id"], ["margin:sum"]
            )
            mapped_data = {order.id: margin for order, margin in grouped_order_lines_data}
            for order in self:
                order.margin = mapped_data.get(order.id, 0.0)
                order.margin_percent = order.amount_untaxed and order.margin / order.amount_untaxed

    @api.depends(
        "margin",
        "order_line",
        "order_line.discount",
        "order_line.price_unit",
        "order_line.product_uom_qty",
    )
    def _compute_extra_total_fields(self):
        for order in self:
            basic_group = {"sequence": 1, "name": "basic", "lines": []}
            _excl, incl = order._get_advantages()
            if incl:
                basic_group["lines"].append({
                    "label": self.env._("Total Advantage"),
                    "value": abs(incl),
                })
            if order.margin:
                basic_group["lines"].append({
                    "label": self.env._(
                        "Margin (%(percent).0f%%)", percent=order.margin_percent * 100
                    ),
                    "value": order.margin,
                })

            order.extra_total_fields = [basic_group]

    @api.depends("state")
    @api.depends_context("lang")
    def _compute_type_name(self):
        for record in self:
            if record.state in ("draft", "sent", "cancel"):
                record.type_name = record.env._("Quotation")
            else:
                record.type_name = record.env._("Sales Order")

    # portal.mixin override
    def _compute_access_url(self):
        super()._compute_access_url()
        for order in self:
            order.access_url = f"/my/orders/{order.id}"

    @api.depends("partner_id.name", "partner_id.sale_warn_msg", "order_line.sale_line_warn_msg")
    def _compute_sale_warning_text(self):
        for order in self:
            warnings = OrderedSet()
            if partner_msg := order.partner_id.sale_warn_msg:
                warnings.add(
                    (order.partner_id.name or order.partner_id.display_name) + " - " + partner_msg
                )
            if partner_parent_msg := order.partner_id.parent_id.sale_warn_msg:
                parent = order.partner_id.parent_id
                warnings.add((parent.name or parent.display_name) + " - " + partner_parent_msg)
            for line in order.order_line:
                if product_msg := line.sale_line_warn_msg:
                    warnings.add(line.product_id.display_name + " - " + product_msg)
            order.sale_warning_text = "\n".join(warnings)

    @api.depends("commitment_date", "expected_date")
    def _compute_delivery_date(self):
        for order in self:
            order.delivery_date = order.commitment_date or order.expected_date

    @api.depends("order_line.qty_overage")
    def _compute_has_overages(self):
        for order in self:
            order.has_overages = any(line.qty_overage for line in order.order_line)

    @api.depends("company_id")
    def _compute_document_tax_mode(self):
        for order in self:
            if not order.document_tax_mode:
                company = order.company_id or self.env.company
                order.document_tax_mode = company.account_price_include

    # === CONSTRAINT METHODS ===#

    @api.constrains("company_id", "order_line")
    def _check_order_line_company_id(self):
        for order in self:
            invalid_companies = order.order_line.product_id.company_id.filtered(
                lambda c: order.company_id not in c._accessible_branches()
            )
            if invalid_companies:
                bad_products = order.order_line.product_id.filtered(
                    lambda p: p.company_id and p.company_id in invalid_companies
                )
                raise ValidationError(
                    order.env._(
                        "Your quotation contains products from company %(product_company)s whereas"
                        " your quotation belongs to company %(quote_company)s. \nPlease change the"
                        " company of your quotation or remove the products from other companies"
                        "(%(bad_products)s).",
                        product_company=", ".join(invalid_companies.sudo().mapped("display_name")),
                        quote_company=order.company_id.display_name,
                        bad_products=", ".join(bad_products.mapped("display_name")),
                    )
                )

    @api.constrains("prepayment_percent")
    def _check_prepayment_percent(self):
        for order in self:
            if not (0 <= order.prepayment_percent <= 1.0):
                raise ValidationError(
                    order.env._("Prepayment percentage must be a valid percentage.")
                )

    # === ONCHANGE METHODS ===#

    def onchange(self, values, field_names, fields_spec):
        self_with_context = self
        if not field_names:
            self_with_context = self.with_context(
                # Some warnings should not be displayed for the first onchange
                sale_onchange_first_call=True,
                # invoice & delivery address with higher `customer_rank` should take priority
                res_partner_search_mode="customer",
            )
        return super(SaleOrder, self_with_context).onchange(values, field_names, fields_spec)

    @api.onchange("commitment_date", "expected_date")
    def _onchange_commitment_date(self):
        """Warn if the commitment dates is sooner than the expected date."""
        if (
            self.commitment_date
            and self.expected_date
            and self.commitment_date < self.expected_date
        ):
            return {
                "warning": {
                    "title": self.env._("Requested date is too soon."),
                    "message": self.env._(
                        "The delivery date is sooner than the expected date."
                        " You may be unable to honor the delivery date."
                    ),
                }
            }

    @api.onchange("company_id")
    def _onchange_company_id_warning(self):
        if self.env.context.get("sale_onchange_first_call"):
            return None
        if self.order_line and self.state == "draft":
            return {
                "warning": {
                    "title": self.env._("Warning for the change of your quotation's company"),
                    "message": self.env._(
                        "Changing the company of an existing quotation might need some "
                        "manual adjustments in the details of the lines. You might "
                        "consider updating the prices."
                    ),
                }
            }

    @api.onchange("company_id")
    def _onchange_company_id(self):
        for order in self:
            # This can't be caught by a python constraint as it is only triggered at save
            # and a compute method needs this data to be set correctly before saving
            if not order.company_id:
                raise ValidationError(
                    order.env._(
                        "The company is required, please select one before making any other changes"
                        " to the sale order."
                    )
                )

    @api.onchange("fiscal_position_id")
    def _onchange_fpos_id_recompute_taxes(self):
        if self.order_line:
            self._recompute_taxes()

    @api.onchange("pricelist_id")
    def _onchange_pricelist_id_recompute_prices(self):
        # DO NOT ADD the `pricelist_id` as dependency to the order lines compute methods as it
        # would trigger unwanted recomputations as the orm recomputes all depending fields
        # regardless of whether the field was effectively modified.
        if self.order_line and not self.env.context.get("sale_onchange_first_call"):
            self._recompute_prices()

    @api.onchange("currency_id")
    def _onchange_currency_id_recompute_prices(self):
        if self.order_line:
            self._recompute_prices()

    @api.onchange("prepayment_amount")
    def _onchange_prepayment_amount(self):
        if self.amount_total:
            self.prepayment_percent = self.prepayment_amount / self.amount_total

    @api.onchange("order_line")
    def _onchange_order_line(self):
        linked_lines_by_line = self.order_line._get_linked_lines_by_line()
        for line in self.order_line:
            if line.display_type == "line_subsection" and not line.parent_id:
                line.display_type = "line_section"
            combo_item_lines = linked_lines_by_line[line].filtered("combo_item_id")
            if line.product_template_id.type != "combo":
                if combo_item_lines:
                    # Delete any linked combo item lines if the line's product is no longer a combo
                    # product.
                    self.order_line = [
                        Command.delete(linked_line.id) for linked_line in combo_item_lines
                    ]
            elif line.selected_combo_items:
                selected_combo_items = json.loads(line.selected_combo_items)
                if selected_combo_items and len(selected_combo_items) != len(
                    line.product_template_id.sudo().combo_ids
                ):
                    raise ValidationError(
                        line.env._(
                            "The number of selected combo items must match the number of available"
                            " combo choices."
                        )
                    )

                # Delete any existing combo item lines.
                delete_commands = [
                    Command.delete(linked_line.id) for linked_line in combo_item_lines
                ]
                # Create a new combo item line for each selected combo item.
                create_commands = [
                    Command.create({
                        "product_id": combo_item["product_id"],
                        "product_uom_qty": line.product_uom_qty,
                        "combo_item_id": combo_item["combo_item_id"],
                        "product_no_variant_attribute_value_ids": [
                            Command.set(combo_item["no_variant_attribute_value_ids"])
                        ],
                        "product_custom_attribute_value_ids": [Command.clear()]
                        + [
                            Command.create(attribute_value)
                            for attribute_value in combo_item["product_custom_attribute_values"]
                        ],
                        # Combo item lines should come directly after their combo product line.
                        "sequence": line.sequence + item_index + 1,
                        # If the linked line exists in DB, populate linked_line_id, otherwise
                        # populate linked_virtual_id.
                        "linked_line_id": line.id if line._origin else False,
                        "linked_virtual_id": line.virtual_id if not line._origin else False,
                    })
                    for item_index, combo_item in enumerate(selected_combo_items)
                ]
                # Shift any lines coming after the combo product line so that the combo item lines
                # come first.
                update_commands = [
                    Command.update(
                        order_line.id, {"sequence": order_line.sequence + len(selected_combo_items)}
                    )
                    for order_line in self.order_line
                    if order_line.sequence > line.sequence
                ]

                # Clear `selected_combo_items` to avoid applying the same changes multiple times.
                line.selected_combo_items = False
                self.order_line = delete_commands + create_commands + update_commands
            elif (
                combo_item_lines
                # Only update the combo item lines if the line's combo choices haven't changed.
                and combo_item_lines.combo_item_id.combo_id == line.product_template_id.combo_ids
            ):
                lines_to_sync = combo_item_lines.filtered(
                    lambda cil: (
                        cil.product_uom_qty != line.product_uom_qty or cil.discount != line.discount
                    )
                )
                if lines_to_sync:
                    lines_to_sync.update({
                        "product_uom_qty": line.product_uom_qty,
                        "discount": line.discount,
                    })

    # === CRUD METHODS ===#

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", self.env._("New")) == self.env._("New"):
                seq_date = (
                    fields.Datetime.context_timestamp(
                        self, fields.Datetime.to_datetime(vals["date_order"])
                    )
                    if "date_order" in vals
                    else None
                )
                vals["name"] = self.env["ir.sequence"].with_company(
                    vals.get("company_id")
                ).next_by_code("sale.order", sequence_date=seq_date) or self.env._("New")

        orders = super().create(vals_list)
        # The lines created with their order are not logged: their next changes are compared with
        # the orders once created
        if pending_line_changes := self._get_pending_line_changes():
            for order in orders:
                pending_line_changes["old_values"].pop(order.id, None)
        return orders

    def _get_copiable_order_lines(self):
        """Return the order lines that can be copied to a new order."""
        return self.order_line.filtered(lambda sol: not sol.is_downpayment)

    def copy_data(self, default=None):
        default = dict(default or {})
        default_has_no_order_line = "order_line" not in default
        default.setdefault("order_line", [])
        vals_list = super().copy_data(default=default)
        if default_has_no_order_line:
            for order, vals in zip(self, vals_list):
                vals["order_line"] = [
                    Command.create(line_vals)
                    for line_vals in order._get_copiable_order_lines().copy_data()
                ]
        return vals_list

    @api.ondelete(at_uninstall=False)
    def _unlink_except_draft_or_cancel(self):
        for order in self:
            if order.state not in ("draft", "cancel"):
                raise UserError(
                    order.env._(
                        "You can not delete a sent quotation or a confirmed sales order."
                        " You must first cancel it."
                    )
                )

    def write(self, vals):
        if "pricelist_id" in vals and any(so.state == "sale" for so in self):
            raise UserError(self.env._("You cannot change the pricelist of a confirmed order !"))
        if "order_line" not in vals and "pricelist_id" not in vals:
            return super().write(vals)
        with self._log_line_changes():
            return super().write(vals)

    # === ACTION METHODS ===#

    @api.readonly
    def action_open_discount_wizard(self):
        self.ensure_one()
        return {
            "name": self.env._("Discount"),
            "type": "ir.actions.act_window",
            "res_model": "sale.order.discount",
            "views": [(False, "form")],
            "view_mode": "form",
            "target": "new",
        }

    def action_draft(self):
        orders = self.filtered(lambda s: s.state in ["cancel", "sent"])
        return orders.write({
            "state": "draft",
            "signature": False,
            "signed_by": False,
            "signed_on": False,
        })

    def action_quotation_send(self):
        """Open a wizard to compose an email, with relevant mail template loaded by default."""
        self.filtered(
            lambda so: so.state in ("draft", "sent")
        ).order_line._validate_analytic_distribution()

        ctx = {
            "default_model": "sale.order",
            "default_res_ids": self.ids,
            "default_composition_mode": "comment",
            "email_notification_allow_footer": True,
            "hide_mail_template_management_options": True,
            "proforma": self.env.context.get("proforma", False),
        }

        if len(self) > 1:
            ctx["default_composition_mode"] = "mass_mail"
        else:
            ctx.update({"force_email": True})
            if not self.env.context.get("hide_default_template"):
                mail_template = self._find_mail_template()
                if mail_template:
                    ctx.update({"default_template_id": mail_template.id, "mark_so_as_sent": True})
            else:
                for order in self:
                    order._portal_ensure_token()

        action = {
            "name": self.env._("Send"),
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "mail.compose.message",
            "views": [(False, "form")],
            "view_id": False,
            "target": "new",
            "context": ctx,
        }
        if (
            self.env.context.get("check_document_layout")
            and not self.env.context.get("discard_logo_check")
            and (self.env.su or self.env.user._is_admin())
            and not self.env.company.external_report_layout_id
        ):
            layout_action = self.env["ir.actions.report"]._action_configure_external_report_layout(
                action
            )
            # Need to remove this context for windows action
            action.pop("close_on_report_download", None)
            layout_action["context"]["dialog_size"] = "extra-large"
            return layout_action
        return action

    def _find_mail_template(self):
        """Get the appropriate mail template for the current sales order based on its state.

        If the SO is confirmed, we return the mail template for the sale confirmation.
        Otherwise, we return the quotation email template.

        :return: The correct mail template based on the current status
        :rtype: record of `mail.template` or `None` if not found
        """
        self.ensure_one()
        if self.env.context.get("proforma"):
            return self.env.ref("sale.email_template_proforma", raise_if_not_found=False)
        if self.state != "sale":
            return self.env.ref("sale.email_template_edi_sale", raise_if_not_found=False)
        return self._get_confirmation_template()

    def _get_confirmation_template(self):
        """Get the mail template sent on SO confirmation (or for confirmed SO's).

        :return: `mail.template` record or None if default template wasn't found
        """
        self.ensure_one()
        default_confirmation_template_id = (
            self.env["ir.config_parameter"].sudo().get_int("sale.default_confirmation_template")
        )
        default_confirmation_template = (
            self.env["mail.template"].browse(default_confirmation_template_id).exists()
        )
        if default_confirmation_template:
            return default_confirmation_template
        return self.env.ref("sale.mail_template_sale_confirmation", raise_if_not_found=False)

    def action_quotation_sent(self):
        """Mark the given draft quotation(s) as sent.

        :raise: UserError if any given SO is not in draft state.
        """
        if any(order.state != "draft" for order in self):
            raise UserError(self.env._("Only draft orders can be marked as sent directly."))

        self.write({"state": "sent"})

    def action_confirm(self):
        """Confirm the given quotation(s) and set their confirmation dates.

        If the corresponding setting is enabled, also locks the Sale Order.

        :return: True
        :rtype: bool
        :raise: UserError if trying to confirm cancelled SO's
        """
        for order in self:
            error_msg = order._confirmation_error_message()
            if error_msg:
                raise UserError(error_msg)

        self.order_line._validate_analytic_distribution()

        self.write(self._prepare_confirmation_values())

        # Context key 'default_name' is sometimes propagated up to here.
        # We don't need it and it creates issues in the creation of linked records.
        context = self.env.context.copy()
        context.pop("default_name", None)
        context.pop("default_user_id", None)

        self.with_context(context)._action_confirm()
        self.filtered(lambda so: so._should_be_locked()).action_lock()

        if self.env.context.get("send_email"):
            self._send_order_confirmation_mail()

        return True

    def _should_be_locked(self):
        self.ensure_one()
        # Public user can confirm SO, so we check the group on any record creator.
        return self.env["res.groups"]._is_feature_enabled("sale.group_auto_done_setting")

    def _confirmation_error_message(self):
        """Return whether order can be confirmed or not if not then return error message."""
        self.ensure_one()
        if self.state not in {"draft", "sent"}:
            return self.env._("Some orders are not in a state requiring confirmation.")

        return False

    def _prepare_confirmation_values(self):
        """Prepare the sales order confirmation values.

        Note: self can contain multiple records.

        :return: Sales Order confirmation values
        :rtype: dict
        """
        return {"state": "sale", "date_order": fields.Datetime.now()}

    def _action_confirm(self):
        """Provide a hook method between confirmation and lock/confirmation mail generation."""

    def _send_order_confirmation_mail(self):
        """Send a mail to the SO customer to inform them that their order has been confirmed.

        :return: None
        """
        for order in self:
            mail_template = order._get_confirmation_template()
            order._send_order_notification_mail(mail_template)

    def _send_payment_succeeded_for_order_mail(self):
        """Send a mail to the SO customer to inform them that a payment has been initiated.

        :return: None
        """
        mail_template = self.env.ref(
            "sale.mail_template_sale_payment_executed", raise_if_not_found=False
        )
        for order in self:
            order._send_order_notification_mail(mail_template)

    def _send_order_notification_mail(self, mail_template, allow_deferred_sending=True):
        """Send a mail to the customer.

        If the `sale.async_emails` ICP is set and `allow_deferred_sending` is true, order status
        emails are sent asynchronously through a cron.

        Note: self.ensure_one()

        :param mail.template mail_template: the template used to generate the mail
        :param bool allow_deferred_sending: Whether the email can be sent asynchronously.
        :return: None
        """
        self.ensure_one()

        if not mail_template:
            return

        if self.env.su:
            # sending mail in sudo was meant for it being sent from superuser
            self = self.with_user(SUPERUSER_ID)

        async_send = self.env["ir.config_parameter"].sudo().get_bool("sale.async_emails")
        cron = self.env.ref("sale.send_pending_emails_cron", raise_if_not_found=False)
        cron_enabled = cron and cron.sudo().active
        if async_send and cron_enabled and allow_deferred_sending:
            if self.pending_email_template_id and mail_template == self.env.ref(
                'sale.mail_template_sale_payment_executed', raise_if_not_found=False
            ):
                # Only one email can wait, and the waiting one is what the customer expects.
                return
            # Schedule the email to be sent asynchronously.
            self.pending_email_template_id = mail_template
            cron._trigger()
        else:  # Async emails are disabled, either by the user or we are in the cron job.
            # Send the email synchronously.
            self.with_context(mail_notify_force_send=True).message_post_with_source(
                mail_template,
                email_layout_xmlid="mail.mail_notification_light",
                subtype_xmlid="mail.mt_comment",
            )

    def _validate_order(self):
        """Confirm the sale order and send a confirmation email.

        :return: None
        """
        self.with_context(send_email=True).action_confirm()

    @api.model
    def _cron_send_pending_emails(self):
        """Find and send pending order status emails asynchronously.

        :return: None
        """
        pending_email_orders = self.search([("pending_email_template_id", "!=", False)])
        self.env["ir.cron"]._commit_progress(remaining=len(pending_email_orders))
        for order in pending_email_orders:
            order = (
                order.with_prefetch()
            )  # Avoid pre-fetching after each cache invalidation due to committing.
            order._send_order_notification_mail(
                order.pending_email_template_id, allow_deferred_sending=False
            )  # Resume the email sending.
            order.pending_email_template_id = None
            remaining_time = self.env["ir.cron"]._commit_progress(processed=1)
            if not remaining_time:
                break

    def action_close_invoicing(self):
        """Mark sales orders as manually closed for invoicing."""
        draft_orders = self.filtered(lambda o: o.state != "sale")
        if draft_orders:
            orders_name = ", ".join(draft_orders.mapped("name"))
            raise UserError(
                self.env._(
                    "Cannot close %(orders_name)s: must be in 'Sales Order' state.",
                    orders_name=orders_name,
                )
            )
        orders_to_close = self.filtered(lambda o: not o.invoicing_closed)
        self.invoicing_closed = True
        orders_to_close._message_log_batch(
            bodies={order.id: self.env._("Invoicing closed") for order in orders_to_close}
        )

    def action_reopen_order(self):
        """Reopen invoicing for manually closed sales orders."""
        orders_to_reopen = self.filtered("invoicing_closed")
        orders_to_reopen.invoicing_closed = False
        orders_to_reopen._message_log_batch(
            bodies={order.id: self.env._("Invoicing reopened") for order in orders_to_reopen}
        )

    def action_lock(self):
        self.locked = True

    def action_unlock(self):
        self.locked = False

    def action_cancel(self):
        """Cancel sales order and related draft invoices."""
        if any(order.locked for order in self):
            raise UserError(self.env._("You cannot cancel a locked order. Please unlock it first."))
        return self._action_cancel()

    def _action_cancel(self):
        inv = self.invoice_ids.filtered(lambda inv: inv.state == "draft")
        inv.button_cancel()
        return self.write({"state": "cancel"})

    @api.readonly
    def action_preview_sale_order(self):
        self.ensure_one()
        url = urljoin(self.get_base_url(), self.get_portal_url())
        return {"type": "ir.actions.act_url", "target": "new", "url": url}

    def _recompute_taxes(self):
        lines_to_recompute = self.order_line.filtered(lambda line: not line.display_type)

        lines_to_recompute.with_context(recompute_unit_price_on_tax_change=True)._compute_tax_ids()

    def _recompute_prices(self):
        lines_to_recompute = self._get_update_prices_lines()
        lines_to_recompute.invalidate_recordset(["pricelist_item_id"])
        lines_to_recompute.with_context(force_price_recomputation=True)._compute_price_unit()
        # Special case: we want to overwrite the existing discount on _recompute_prices call
        # i.e. to make sure the discount is correctly reset
        # if pricelist rule is different than when the price was first computed.
        lines_to_recompute.discount = 0.0
        lines_to_recompute._compute_discount()

    @api.readonly
    def action_open_business_doc(self):
        self.ensure_one()
        return {
            "name": self.env._("Order"),
            "type": "ir.actions.act_window",
            "res_model": "sale.order",
            "res_id": self.id,
            "views": [(False, "form")],
        }

    def _get_order_creation_context(self):
        return {}

    # INVOICING #

    def _prepare_invoice(self):
        """
        Prepare the dict of values to create the new invoice for a sales order. This method may be
        overridden to implement custom invoice generation (making sure to call super() to establish
        a clean extension chain).
        """
        self.ensure_one()

        txs_to_be_linked = self.sudo().transaction_ids.filtered(
            lambda tx: (
                tx.state in ("pending", "authorized")
                or (
                    tx.state == "done"
                    and tx.payment_id.move_id.state == "posted"
                    and not tx.payment_id.is_reconciled
                )
            )
        )

        values = {
            "ref": self.client_order_ref or self.name,
            "move_type": "out_invoice",
            "narration": self.note,
            "currency_id": self.currency_id.id,
            "campaign_id": self.campaign_id.id,
            "medium_id": self.medium_id.id,
            "source_id": self.source_id.id,
            "utm_reference": f"{self.utm_reference._name},{self.utm_reference.id}"
            if self.utm_reference
            else False,
            "team_id": self.team_id.id,
            "partner_id": self.partner_invoice_id.id,
            "partner_shipping_id": self.partner_shipping_id.id,
            "fiscal_position_id": (
                self.fiscal_position_id
                or self.fiscal_position_id._get_fiscal_position(self.partner_invoice_id)
            ).id,
            "invoice_origin": self.name,
            "invoice_payment_term_id": self.payment_term_id.id,
            "preferred_payment_method_line_id": self.preferred_payment_method_line_id.id,
            "invoice_user_id": self.user_id.id,
            "payment_reference": self.reference,
            "transaction_ids": [Command.set(txs_to_be_linked.ids)],
            "company_id": self.company_id.id,
            "invoice_line_ids": [],
            "user_id": self.user_id.id,
            "invoice_incoterm_id": self.incoterm.id,
            "incoterm_location": self.incoterm_location,
            "document_tax_mode": self.document_tax_mode,
        }
        if self.journal_id:
            values["journal_id"] = self.journal_id.id
        return values

    @api.readonly
    def action_view_invoice(self, invoices=False):
        if not invoices:
            invoices = self.mapped("invoice_ids")
        action = self.env["ir.actions.actions"]._for_xml_id("account.action_move_out_invoice_type")
        if len(invoices) > 1:
            action["domain"] = [("id", "in", invoices.ids)]
        elif len(invoices) == 1:
            form_view = [(self.env.ref("account.view_move_form").id, "form")]
            if "views" in action:
                action["views"] = form_view + [
                    (state, view) for state, view in action["views"] if view != "form"
                ]
            else:
                action["views"] = form_view
            action["res_id"] = invoices.id
        else:
            action = {"type": "ir.actions.act_window_close"}

        context = {"default_move_type": "out_invoice"}
        if len(self) == 1:
            context.update({
                "default_partner_id": self.partner_id.id,
                "default_partner_shipping_id": self.partner_shipping_id.id,
                "default_invoice_payment_term_id": self.payment_term_id.id
                or self.partner_id.property_payment_term_id.id
                or self
                .env["account.move"]
                .default_get(["invoice_payment_term_id"])
                .get("invoice_payment_term_id"),
            })
        action["context"] = context
        return action

    def action_view_payment_transaction(self):
        action = self.env["ir.actions.act_window"]._for_xml_id("payment.action_payment_transaction")
        if len(self.transaction_ids) == 1:
            action["view_mode"] = "form"
            action["res_id"] = self.transaction_ids.id
            action["views"] = []
        else:
            action["domain"] = [("id", "in", self.transaction_ids.ids)]
        return action

    def _get_invoice_grouping_keys(self):
        return [
            "company_id",
            "partner_id",
            "partner_shipping_id",
            "currency_id",
            "fiscal_position_id",
            "invoice_incoterm_id",
            "incoterm_location",
            "document_tax_mode",
        ]

    def _nothing_to_invoice_error_message(self):
        return self.env._(
            "Cannot create an invoice. No items are available to invoice.\n\n"
            "To resolve this issue, please ensure that:\n"
            "   \u2022 The products have been delivered before attempting to invoice them.\n"
            "   \u2022 The invoicing policy of the product is configured correctly.\n\n"
            "If you want to invoice based on ordered quantities instead:\n"
            "   \u2022 For consumable or storable products, open the product, go to the"
            " 'General Information' tab and change the 'Invoicing Policy' from 'Delivered"
            " Quantities' to 'Ordered Quantities'.\n"
            "   \u2022 For services (and other products), change the 'Invoicing Policy' to"
            " 'Prepaid/Fixed Price'.\n"
        )

    def _get_update_prices_lines(self):
        """Determine the lines whose prices should be recomputed on pricelist change."""
        return self.order_line.filtered(lambda line: not line.display_type)

    def _get_invoiceable_lines(self, final=False):
        """Return the invoiceable lines for order `self`."""
        down_payment_line_ids = []
        invoiceable_line_ids = []
        section_line_ids = []
        subsection_line_ids = []
        precision = self.env["decimal.precision"].precision_get("Product Unit")

        for line in self.order_line:
            if line.display_type == "line_section":
                section_line_ids = [line.id]  # Start a new section.
                subsection_line_ids = []
                continue
            if line.display_type == "line_subsection":
                subsection_line_ids = [line.id]  # Start a new subsection.
                continue
            if line.display_type != "line_note" and float_is_zero(
                line.qty_to_invoice, precision_digits=precision
            ):
                continue
            if (
                line.qty_to_invoice > 0
                or (line.qty_to_invoice < 0 and final)
                or line.display_type == "line_note"
            ):
                if line.is_downpayment:
                    # Keep down payment lines separately, to put them together
                    # at the end of the invoice, in a specific dedicated section.
                    down_payment_line_ids.append(line.id)
                    continue
                # If the invoicable line is under subsection
                if subsection_line_ids:
                    if line.display_type:
                        subsection_line_ids.append(line.id)
                        continue
                    # Extend the subsection lines too if at least one invoicable line is under
                    # subsection
                    invoiceable_line_ids.extend(section_line_ids + subsection_line_ids)
                    subsection_line_ids = []
                    section_line_ids = []
                # If the invoicable line is under section
                elif section_line_ids:
                    if line.display_type:
                        section_line_ids.append(line.id)
                        continue
                    invoiceable_line_ids.extend(section_line_ids)
                    section_line_ids = []
                    subsection_line_ids = []
                invoiceable_line_ids.append(line.id)

        return self.env["sale.order.line"].browse(invoiceable_line_ids + down_payment_line_ids)

    def _create_account_invoices(self, invoice_vals_list):
        """Small method to allow overriding the behavior right after an invoice is created."""
        # Manage the creation of invoices in sudo because a salesperson must be able to generate an
        # invoice from a sale order without "billing" access rights. However, he should not be able
        # to create an invoice from scratch.
        AccountMoveSudo = (
            self.env["account.move"].sudo().with_context(default_move_type="out_invoice")
        )
        moves = AccountMoveSudo.browse()
        for company_id, vals_list_for_company in groupby(
            invoice_vals_list, lambda vals: vals.get("company_id")
        ):
            moves |= AccountMoveSudo.with_company(company_id).create(list(vals_list_for_company))

        return moves

    def _create_invoices(self, final=False, grouped=False):
        """Create invoice(s) for the given Sales Order(s).

        :param bool final: if True, refunds will be generated if necessary
        :param bool grouped: if True, invoices are grouped by SO id.
            If False, invoices are grouped by keys returned by :meth:`_get_invoice_grouping_keys`
        :returns: created invoices
        :rtype: `account.move` recordset

        :raises: UserError if one of the orders has no invoiceable lines.
        """
        if not self.env["account.move"].has_access("create"):
            try:
                self.check_access("write")
            except AccessError:
                return self.env["account.move"]

        # 1) Create invoices.
        invoice_vals_list = []
        invoice_item_sequence = 0  # Incremental sequencing to keep the lines order on the invoice.
        for order in self:
            if order.partner_invoice_id.lang:
                order = order.with_context(lang=order.partner_invoice_id.lang)
            order = order.with_company(order.company_id)

            invoice_vals = order._prepare_invoice()
            invoiceable_lines = order._get_invoiceable_lines(final)

            if all(line.display_type for line in invoiceable_lines):
                continue

            invoice_line_vals = []
            down_payment_section_added = False
            for line in invoiceable_lines:
                if not down_payment_section_added and line.is_downpayment:
                    # Create a dedicated section for the down payments
                    # (put at the end of the invoiceable_lines)
                    invoice_line_vals.append(
                        Command.create(
                            order._prepare_down_payment_section_line(sequence=invoice_item_sequence)
                        )
                    )
                    down_payment_section_added = True
                    invoice_item_sequence += 1

                optional_values = {"sequence": invoice_item_sequence}

                # When creating the final invoice, we want to express the lines representing
                # the full order but negate the already created down payment lines.
                # At this point, on the sale order, the down payment lines have a non-empty
                # 'extra_tax_data' containing a price unit greater than zero and a quantity of 0.0.
                if line.is_downpayment:
                    optional_values["quantity"] = -1.0
                    optional_values["extra_tax_data"] = self.env[
                        "account.tax"
                    ]._reverse_quantity_base_line_extra_tax_data(line.extra_tax_data)

                invoice_line_vals.extend(
                    Command.create(vals)
                    for vals in line._prepare_invoice_lines_vals_list(**optional_values)
                )
                invoice_item_sequence += 1

            invoice_vals["invoice_line_ids"] += invoice_line_vals
            invoice_vals_list.append(invoice_vals)

        if not invoice_vals_list and self.env.context.get("raise_if_nothing_to_invoice", True):
            raise UserError(self._nothing_to_invoice_error_message())

        # 2) Manage 'grouped' parameter: group by (partner_id, partner_shipping_id, currency_id).
        if not grouped:
            new_invoice_vals_list = []
            invoice_grouping_keys = self._get_invoice_grouping_keys()
            invoice_vals_list = sorted(
                invoice_vals_list,
                key=lambda x: [x.get(grouping_key) for grouping_key in invoice_grouping_keys],
            )
            for _grouping_keys, invoices in groupby(
                invoice_vals_list,
                key=lambda x: [x.get(grouping_key) for grouping_key in invoice_grouping_keys],
            ):
                origins = set()
                payment_refs = set()
                refs = set()
                ref_invoice_vals = None
                for invoice_vals in invoices:
                    if not ref_invoice_vals:
                        ref_invoice_vals = invoice_vals
                    else:
                        ref_invoice_vals["invoice_line_ids"] += invoice_vals["invoice_line_ids"]
                    origins.add(invoice_vals["invoice_origin"])
                    payment_refs.add(invoice_vals["payment_reference"])
                    refs.add(invoice_vals["ref"])
                ref_invoice_vals.update({
                    "ref": ", ".join(refs)[:2000],
                    "invoice_origin": ", ".join(origins),
                    "payment_reference": (len(payment_refs) == 1 and payment_refs.pop()) or False,
                })
                new_invoice_vals_list.append(ref_invoice_vals)
            invoice_vals_list = new_invoice_vals_list

        # 3) Create invoices.

        # As part of the invoice creation, we make sure the sequence of multiple SO do not interfere
        # in a single invoice. Example:
        # SO 1:
        # - Section A (sequence: 10)
        # - Product A (sequence: 11)
        # SO 2:
        # - Section B (sequence: 10)
        # - Product B (sequence: 11)
        #
        # If SO 1 & 2 are grouped in the same invoice, the result will be:
        # - Section A (sequence: 10)
        # - Section B (sequence: 10)
        # - Product A (sequence: 11)
        # - Product B (sequence: 11)
        #
        # Resequencing should be safe, however we resequence only if there are less invoices than
        # orders, meaning a grouping might have been done. This could also mean that only a part
        # of the selected SO are invoiceable, but resequencing in this case shouldn't be an issue.
        if len(invoice_vals_list) < len(self):
            SaleOrderLine = self.env["sale.order.line"]
            for invoice in invoice_vals_list:
                sequence = 1
                for line in invoice["invoice_line_ids"]:
                    line[2]["sequence"] = SaleOrderLine._get_invoice_line_sequence(
                        new=sequence, old=line[2]["sequence"]
                    )
                    sequence += 1

        moves = self._create_account_invoices(invoice_vals_list)

        # 4) Some moves might actually be refunds: convert them if the total amount is negative
        # We do this after the moves have been created since we need taxes, etc. to know if the
        # total is actually negative or not
        if final and (moves_to_switch := moves.sudo().filtered(lambda m: m.amount_total < 0)):
            with self.env.protecting([moves._fields["team_id"]], moves_to_switch):
                moves_to_switch.action_switch_move_type()
                self.invoice_ids._set_reversed_entry(moves_to_switch)

        moves._link_analytic_lines_to_invoice()

        for move in moves:
            move.message_post_with_source(
                "mail.message_origin_link",
                render_values={"self": move, "origin": move.line_ids.sale_line_ids.order_id},
                subtype_xmlid="mail.mt_note",
            )
        return moves

    # MAIL #

    def _discard_tracking(self):
        self.ensure_one()
        return self.state == "draft" and request and request.env.context.get("catalog_update")

    def _track_finalize(self):
        """Override of `mail` to prevent logging changes when the SO is in a draft state."""
        if (
            len(self) == 1
            # The method _track_finalize is sometimes called too early or too late and it
            # might cause a desynchronization with the cache, thus this condition is needed.
            and self.id in self._fields["state"]._get_cache(self.env)
            and self._discard_tracking()
        ):
            self._track_clear()
        return super()._track_finalize()

    def message_post(self, **kwargs):
        if self.env.context.get("mark_so_as_sent"):
            self.filtered(lambda o: o.state == "draft").with_context(tracking_disable=True).write({
                "state": "sent"
            })
            kwargs["notify_author_mention"] = kwargs.get("notify_author_mention", True)
        return super().message_post(**kwargs)

    def _notify_get_recipients_groups(self, message, model_description):
        # Give access button to users and portal customer as portal is integrated
        # in sale. Customer and portal group have probably no right to see
        # the document so they don't have the access button.
        groups = super()._notify_get_recipients_groups(message, model_description)
        if not self:
            return groups

        self.ensure_one()
        if self.env.context.get("proforma"):
            for group in [
                g for g in groups if g[0] in ("portal_customer", "portal", "follower", "customer")
            ]:
                group[2]["has_button_access"] = False
            return groups

        # portal customers have full access (existence not granted, depending on partner_id)
        try:
            customer_portal_group = next(group for group in groups if group[0] == "portal_customer")
        except StopIteration:
            pass
        else:
            access_opt = customer_portal_group[2].setdefault("button_access", {})
            if self.state in ("draft", "sent"):
                access_opt["title"] = self.env._("View Quotation")

        return groups

    def _notify_by_email_prepare_rendering_context(
        self,
        message,
        model_description=False,
        force_email_company=False,
        force_email_lang=False,
        force_record_name=False,
        force_header=False,
        force_footer=False,
    ):
        render_context = super()._notify_by_email_prepare_rendering_context(
            message,
            model_description=model_description,
            force_email_company=force_email_company,
            force_email_lang=force_email_lang,
            force_record_name=force_record_name,
            force_header=force_header,
            force_footer=force_footer,
        )
        lang_code = render_context.get("lang")
        record = render_context["record"]
        subtitles = [
            f"{record.name} - {record.partner_id.name}" if record.partner_id.name else record.name
        ]
        if self.amount_total:
            # Do not show the price in subtitles if zero (e.g. e-commerce orders are created empty)
            subtitles.append(
                format_amount(self.env, self.amount_total, self.currency_id, lang_code=lang_code)
            )

        render_context["subtitles"] = subtitles
        return render_context

    def _phone_get_number_fields(self):
        """No phone or mobile field is available on sale model. Instead SMS will
        fallback on partner-based computation using ``_mail_get_partner_fields``."""
        return []

    @contextmanager
    def _log_line_changes(self):
        """Log the changes of the order lines made within the context at the end of the
        transaction, in a single message per order with the changes of the order totals. Nothing is
        logged on quotation drafts, whose totals and pricelist are tracked as fields, nor when the
        changes fail, as they are rolled back.

        The orders are compared with their state before their first change of the transaction: the
        intermediate states (e.g. reward lines reset before being removed) aren't logged, and the
        totals of successive messages follow each other. The product catalog logs its changes when
        leaving it, see `log_catalog_line_changes`.
        """
        if not (pending_line_changes := self._prepare_line_changes_log()):
            yield
            return
        pending_line_changes["running"] += 1
        try:
            yield
        finally:
            pending_line_changes["running"] -= 1
            if (
                not pending_line_changes["running"]
                and self.env.cr.cache.get(PENDING_LINE_CHANGES_KEY) is pending_line_changes
            ):
                # Flushed in the middle of the changes: logged at the end of the transaction again
                del self.env.cr.cache[PENDING_LINE_CHANGES_KEY]
                self.env.cr.precommit.data[PENDING_LINE_CHANGES_KEY] = pending_line_changes
                self.env.cr.precommit.add(self._post_pending_line_changes)

    def _prepare_line_changes_log(self):
        """Save the state of the orders before their first change of the transaction, to log the
        changes of their lines at the end of it (see `_log_line_changes`).

        :return: The pending line changes, or None when the changes of the orders aren't logged.
        :rtype: dict | None
        """
        if (
            self._track_disabled()
            or self.env.context.get("skip_intercompany_sync")
            or self.env.context.get("catalog_update")
        ):
            return None
        orders = self.filtered(lambda order: order.id and order.state != "draft")
        pending_line_changes = self._get_pending_line_changes()
        if not pending_line_changes:
            if not orders:  # e.g. eCommerce carts
                return None
            pending_line_changes = {"old_values": {}, "running": 0}
            self.env.cr.precommit.data[PENDING_LINE_CHANGES_KEY] = pending_line_changes
            self.env.cr.precommit.add(self._post_pending_line_changes)
        for order in orders:
            pending_line_changes["old_values"].setdefault(
                order.id, order._get_line_changes_values()
            )
        return pending_line_changes

    def _get_pending_line_changes(self):
        """Return the line changes to log at the end of the transaction, if any: in the precommit
        data, or in the cursor cache while the transaction is flushed in the middle of the changes
        (e.g. by the stock rules of the lines), which clears the precommit data."""
        return self.env.cr.precommit.data.get(PENDING_LINE_CHANGES_KEY) or self.env.cr.cache.get(
            PENDING_LINE_CHANGES_KEY
        )

    def _post_pending_line_changes(self):
        """Log the line changes of the transaction, see `_log_line_changes`."""
        pending_line_changes = self.env.cr.precommit.data.get(PENDING_LINE_CHANGES_KEY)
        if not pending_line_changes:
            return
        if pending_line_changes["running"]:
            # Flushed in the middle of the changes: kept until they are done
            self.env.cr.cache[PENDING_LINE_CHANGES_KEY] = pending_line_changes
            return
        for order_id, old_values in pending_line_changes["old_values"].items():
            if order := self.browse(order_id).exists():
                order._post_line_changes(old_values)

    def _get_line_changes_values(self):
        """Return the values of the order compared to log the changes of its lines."""
        self.ensure_one()
        return {
            "pricelist": self.pricelist_id.id,
            **{fname: self[fname] for fname in LINE_CHANGES_TRACKED_FIELDS},
            "lines": {
                line.id: {
                    "product": line.product_id.id,
                    "name": line.product_id.display_name or line.name,
                    "qty": line.product_uom_qty,
                    "uom": line.product_uom_id.name,
                    "price_unit": line.price_unit,
                    "technical_price_unit": line.technical_price_unit,
                    "discount": line.discount,
                }
                # The lines without quantity (e.g. optional products) are logged as added
                # when their quantity is set
                for line in self.order_line._filter_logged_lines()
                if line.product_uom_qty
            },
        }

    def _post_line_changes(self, old_values):
        """Log the changes of the order lines and totals since ``old_values``, see
        ``_get_line_changes_values``.

        The unit prices and discounts are logged only when set manually, and not when the pricelist
        changes. The totals are logged even when no line change is, with the other tracked fields of
        the order, in a single message at the end of the transaction.
        """
        self.ensure_one()
        new_values = self._get_line_changes_values()
        pricelist_changed = old_values["pricelist"] != new_values["pricelist"]
        old_lines, new_lines = old_values["lines"], new_values["lines"]

        def format_line(line_values):
            return self.env._(
                "%(product)s (Quantity: %(qty)s, Unit Price: %(price)s)",
                product=line_values["name"],
                qty=self._format_line_quantity(line_values["qty"], line_values["uom"]),
                price=format_amount(self.env, line_values["price_unit"], self.currency_id),
            )

        updated_logs, added_logs, removed_logs = [], [], []
        for line_id, old in old_lines.items():
            new = new_lines.get(line_id)
            if not new or new["product"] != old["product"]:
                removed_logs.append(self.env._("Removed: %s", format_line(old)))
        for line_id, new in new_lines.items():
            old = old_lines.get(line_id)
            if not old or new["product"] != old["product"]:
                added_logs.append(self.env._("Added: %s", format_line(new)))
                continue
            changes = self._get_line_update_changes(
                self.order_line.browse(line_id), old, new, pricelist_changed=pricelist_changed
            )
            if changes:
                updated_logs.append(
                    Markup('%s:<div class="ps-3">%s</div>')
                    % (new["name"], Markup("<br/>").join(changes))
                )

        body_parts = []
        if pricelist_changed and self.pricelist_id:
            body_parts.append(
                self.env._("Prices updated (Pricelist: %s)", self.pricelist_id.display_name)
            )
        if logs := updated_logs + added_logs + removed_logs:
            items = Markup().join(
                Markup("<li>%s</li>") % log for log in logs[:MAX_LOGGED_LINE_CHANGES]
            )
            if (hidden_count := len(logs) - MAX_LOGGED_LINE_CHANGES) > 0:
                # Aligned with the changes, without bullet
                items += Markup('<li class="list-unstyled">%s</li>') % (
                    self.env._("... and 1 more change")
                    if hidden_count == 1
                    else self.env._("... and %s more changes", hidden_count)
                )
            body_parts.append(
                Markup("<strong>%s</strong><ul>%s</ul>")
                % (self.env._("Order lines updated:"), items)
            )
        changed_tracked_values = {
            fname: old_values[fname]
            for fname in LINE_CHANGES_TRACKED_FIELDS
            if self.currency_id.compare_amounts(old_values[fname], new_values[fname])
        }
        body = Markup("<br/>").join(body_parts)
        if changed_tracked_values:
            # In the same message as the other tracked fields of the order
            self._track_add({self.id: changed_tracked_values}, body=body)
        elif body:
            self._message_log(body=body, message_type="tracking")

    def _format_line_quantity(self, quantity, uom_name=None):
        """Return the quantity of a line in the user's language, without trailing zeros (e.g. "2",
        "2.5"), followed by its unit when given (e.g. "2 Units")."""
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        decimals = float_repr(quantity, digits).rstrip("0").partition(".")[2]
        formatted_quantity = formatLang(self.env, quantity, digits=len(decimals))
        return f"{formatted_quantity} {uom_name}" if uom_name else formatted_quantity

    def _get_line_update_changes(self, line, old, new, *, pricelist_changed):
        """Return the logs of the quantity, unit price and discount changes of a line.

        :param sale.order.line line: The line, with its new values.
        :param dict old: The values of the line before the change, see
            ``_get_line_changes_values``.
        :param dict new: The values of the line after the change.
        :param bool pricelist_changed: Whether the pricelist of the order changed, which recomputes
            the prices and discounts.
        :rtype: list[str]
        """
        changes = []
        qty_changed = line.product_uom_id.compare(old["qty"], new["qty"])
        if qty_changed or old["uom"] != new["uom"]:
            # The unit once at the end, unless it changed too
            old_qty = self._format_line_quantity(
                old["qty"], old["uom"] if old["uom"] != new["uom"] else None
            )
            new_qty = self._format_line_quantity(new["qty"], new["uom"])
            changes.append(self.env._("Quantity: %(old)s -> %(new)s", old=old_qty, new=new_qty))
            if self.state == "sale":
                if line.product_id.type == "consu":
                    changes.append(
                        self.env._(
                            "Delivered Quantity: %s",
                            self._format_line_quantity(line.qty_delivered, new["uom"]),
                        )
                    )
                changes.append(
                    self.env._(
                        "Invoiced Quantity: %s",
                        self._format_line_quantity(line.qty_invoiced, new["uom"]),
                    )
                )
        if pricelist_changed:
            return changes

        precision_get = self.env["decimal.precision"].precision_get
        price_precision = precision_get("Product Price")
        discount_precision = precision_get("Discount")
        # A recomputed price also updates the technical price, a manual one doesn't
        if float_compare(
            old["price_unit"], new["price_unit"], precision_digits=price_precision
        ) and not float_compare(
            old["technical_price_unit"],
            new["technical_price_unit"],
            precision_digits=price_precision,
        ):
            changes.append(
                self.env._(
                    "Unit Price: %(old)s -> %(new)s",
                    old=format_amount(self.env, old["price_unit"], self.currency_id),
                    new=format_amount(self.env, new["price_unit"], self.currency_id),
                )
            )
        # The pricelist only recomputes the discount when the quantity changes
        if float_compare(
            old["discount"], new["discount"], precision_digits=discount_precision
        ) and (
            not qty_changed
            or float_compare(
                new["discount"], line._get_pricelist_discount(), precision_digits=discount_precision
            )
        ):
            changes.append(
                self.env._(
                    "Discount: %(old)s%% -> %(new)s%%", old=old["discount"], new=new["discount"]
                )
            )
        return changes

    def _track_prepare(self, field_names):
        """Override of `mail` to not track the totals and the pricelist of sent and confirmed
        orders as fields: they are logged with the line changes (see `_log_line_changes`), in a
        single message even when the stock rules of the lines flush the tracking."""
        field_names = set(field_names)
        line_changes_fnames = {*LINE_CHANGES_TRACKED_FIELDS, "pricelist_id"}
        if line_changes_fnames.isdisjoint(field_names):  # e.g. most computes
            return super()._track_prepare(field_names)
        drafts = self.filtered(lambda order: order.state == "draft")
        super(SaleOrder, self - drafts)._track_prepare(field_names - line_changes_fnames)
        return super(SaleOrder, drafts)._track_prepare(field_names)

    def _track_log_get_default_subtype(self, track_init_values):
        self.ensure_one()
        if "state" in track_init_values and self.state == "sale":
            return self.env.ref("sale.mt_order_confirmed")
        if "state" in track_init_values and self.state == "sent":
            return self.env.ref("sale.mt_order_sent")
        return super()._track_log_get_default_subtype(track_init_values)

    def _get_model_description(self, model_name):
        if not self:
            return super()._get_model_description(model_name)
        return self.type_name

    # PAYMENT #

    def _force_lines_to_invoice_policy_order(self):
        """Force the qty_to_invoice to be computed as if the invoice_policy
        was set to "Ordered quantities", independently of the product configuration.

        This is needed for the automatic invoice logic, as we want to automatically
        invoice the full SO when it's paid.
        """
        for line in self.order_line:
            if line.state == "sale":
                # No need to set 0 as it is already the standard logic in the compute method.
                line.qty_to_invoice = line.product_uom_qty - line.qty_invoiced

    def payment_action_capture(self):
        """Capture all transactions linked to this sale order."""
        self.ensure_one()
        payment_utils.check_rights_on_recordset(self)

        return (
            self
            .sudo()  # To bypass the checks on the rights on the transactions
            .transaction_ids.with_context(suggested_amount=self.amount_total)
            .action_capture()
        )

    def get_portal_last_transaction(self):
        self.ensure_one()
        return self.sudo().transaction_ids._get_last()

    def _get_order_lines_to_report(self):
        down_payment_lines = self.order_line.filtered(
            lambda line: (
                line.is_downpayment and not line.display_type and not line._get_downpayment_state()
            )
        )

        def show_line(line):
            if line.is_downpayment:
                return (
                    # Only show the down payment section if down payments were posted
                    (line.display_type and down_payment_lines)
                    # Only show posted down payments
                    or line in down_payment_lines
                )
            return line.display_type == "line_section" or not (
                line.parent_id.collapse_composition or line.parent_id.parent_id.collapse_composition
            )

        return self.order_line.filtered(show_line)

    def _get_default_payment_link_values(self):
        """Override of `payment` to compute the default values of the payment link wizard."""
        self.ensure_one()

        prepayment_amount = self._get_prepayment_required_amount()
        if self.state in ("draft", "sent") and self.prepayment_percent > 0:
            # Suggest the amount needed to confirm the quote.
            suggested_amount = max(prepayment_amount - self.amount_paid, 0)
        else:  # The order is confirmed or doesn't require payment.
            suggested_amount = max(self.amount_total - self.amount_paid, 0.0)
        return {
            "currency_id": self.currency_id.id,
            "partner_id": self.partner_invoice_id.id,
            "amount": suggested_amount,
            "amount_paid": self.amount_paid,
            "prepayment_amount": prepayment_amount,
        }

    # EDI #

    def _get_edi_builders(self):
        return []

    def create_document_from_attachment(self, attachment_ids):
        """Create the sale orders from given attachment_ids and redirect newly create order view.

        :param list attachment_ids: List of attachments process.
        :return: An action redirecting to related sale order view.
        :rtype: dict
        """
        attachments = self.env["ir.attachment"].browse(attachment_ids)
        if not attachments:
            raise UserError(self.env._("No attachment was provided"))

        orders = self.with_context(
            default_partner_id=self.env.user.partner_id.id
        )._create_records_from_attachments(attachments)

        return orders._get_records_action(name=self.env._("Generated Orders"))

    # PORTAL #

    def _has_to_be_signed(self):
        """Determine whether a sale order has to be signed.

        A sale order has to be signed when:
        - its state is 'draft' or `sent`
        - it's not expired;
        - it requires a signature;
        - it's not already signed.

        Note: self.ensure_one()

        :return: Whether the sale order has to be signed.
        :rtype: bool
        """
        self.ensure_one()
        return (
            self.state in ["draft", "sent"]
            and not self.is_expired
            and self.require_signature
            and not self.signature
        )

    def _has_to_be_paid(self):
        """Determine whether a sale order has to be paid.

        A sale order has to be paid when:
        - its state is 'draft' or 'sent';
        - it is not expired;
        - the prepayment percent is strictly positive;
        - the total amount is strictly positive.
        - confirmation amount is not reached

        Note: self.ensure_one()

        :return: Whether the sale order has to be paid.
        :rtype: bool
        """
        self.ensure_one()
        return (
            self.state in ["draft", "sent"]
            and not self.is_expired
            and self.prepayment_percent > 0
            and self.amount_total > 0
            and not self._is_confirmation_amount_reached()
        )

    def _get_portal_return_action(self):
        """Return the action used to display orders when returning from customer portal."""
        self.ensure_one()
        return self.env.ref("sale.action_quotations_with_onboarding")

    def _get_name_portal_content_view(self):
        """Determine the template used to display the SO on the portal.

        This method can be inherited by localizations who want to localize the online quotation
        view.
        """
        self.ensure_one()
        return "sale.sale_order_portal_content"

    def _get_name_tax_totals_view(self):
        """Determine the template used to display tax totals.

        This method can be inherited by localizations who want to localize the taxes displayed on
        the portal and sale order report.
        """
        return "sale.document_tax_totals"

    def _get_report_base_filename(self):
        self.ensure_one()
        return f"{self.type_name} {self.name}"

    # === CORE METHODS OVERRIDES ===#

    def _compute_field_value(self, field):
        if field.name != "invoice_status" or self.env.context.get("mail_activity_automation_skip"):
            return super()._compute_field_value(field)

        filtered_self = self.filtered(
            lambda so: (
                so.ids
                and (so.user_id or so.partner_id.user_id)
                and so._origin.invoice_status != "upselling"
            )
        )
        super()._compute_field_value(field)

        upselling_orders = filtered_self.filtered(lambda so: so.invoice_status == "upselling")
        upselling_orders._create_upsell_activity()

    # === BUSINESS METHODS ===#

    def _create_upsell_activity(self):
        if not self:
            return

        self.activity_unlink(["mail.mail_activity_data_todo"])
        for order in self:
            order_ref = order._get_html_link()
            customer_ref = order.partner_id._get_html_link()
            order.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=order.user_id.id or order.partner_id.user_id.id,
                note=order.env._(
                    "Upsell %(order)s for customer %(customer)s",
                    order=order_ref,
                    customer=customer_ref,
                ),
            )

    def _prepare_analytic_account_data(self, prefix=None, plan_id=None):
        """Prepare SO analytic account creation values.

        :return: `account.analytic.account` creation values
        :rtype: dict
        """
        self.ensure_one()
        name = self.name
        if prefix:
            name = prefix + ": " + self.name
        if not plan_id:
            plan_id, _other_plans = self.env["account.analytic.plan"]._get_all_plans()
        return {
            "name": name,
            "code": self.client_order_ref,
            "company_id": self.company_id.id,
            "plan_id": plan_id.id,
            "partner_id": self.partner_id.id,
        }

    def _prepare_down_payment_section_line(self, **optional_values):
        """Prepare the values to create a new down payment section.

        :param dict optional_values: any parameter that should be added to the creation values
        :return: `account.move.line` creation values
        :rtype: dict
        """
        self.ensure_one()
        context = {"lang": self.partner_id.lang}
        down_payments_section_line = {
            "display_type": "line_section",
            "name": self.env._("Down Payments"),
            "product_id": False,
            "product_uom_id": False,
            "quantity": 0,
            "discount": 0,
            "price_unit": 0,
            "account_id": False,
            **optional_values,
        }
        del context
        return down_payments_section_line

    def _create_down_payment_lines_from_base_lines(self, down_payment_base_lines):
        """Add the base lines passed as parameter as sale order lines into the current sale order.

        :param down_payment_base_lines: A list of base lines
                                        (see '_prepare_base_line_for_taxes_computation').
        :return The newly created SO lines.
        """
        self.ensure_one()
        sequence = max(self.order_line.mapped("sequence") or [10]) + 1
        return (
            self
            .env["sale.order.line"]
            .with_context(sale_no_log_for_new_lines=True)
            .create([
                {
                    **self._prepare_down_payment_line_values_from_base_line(base_line),
                    "sequence": sequence + index,
                }
                for index, base_line in enumerate(down_payment_base_lines)
            ])
        )

    def _create_down_payment_section_line_if_needed(self):
        """Add the down section line if not already there on the current SO.

        :return The newly created SO line or None if the section was already there.
        """
        self.ensure_one()
        # If a down payment is already there, then the section is not needed and
        # has already been created.
        if any(line.display_type and line.is_downpayment for line in self.order_line):
            return None

        sequence = max(self.order_line.mapped("sequence") or [10]) + 1
        return (
            self
            .env["sale.order.line"]
            .with_context(sale_no_log_for_new_lines=True)
            .create({**self._prepare_down_payment_line_section_values(), "sequence": sequence})
        )

    def _prepare_down_payment_line_section_values(self):
        """Prepare the values to create a section line for the down payment on the current SO.

        :return: A dictionary to create a new SO section line.
        """
        self.ensure_one()
        return {"order_id": self.id, "display_type": "line_section", "is_downpayment": True}

    def _prepare_down_payment_line_values_from_base_line(self, base_line):
        """Convert the base line passed as parameter representing a down payment into a
        dictionary to be converted into a sale order line in the current sale order.

        :param base_line: A base line (see '_prepare_base_line_for_taxes_computation').
        :return: A dictionary to create a new SO line.
        """
        self.ensure_one()
        extra_tax_data = self.env["account.tax"]._export_base_line_extra_tax_data(base_line)
        return {
            "order_id": self.id,
            "is_downpayment": True,
            "product_uom_qty": 0.0,
            "price_unit": base_line["price_unit"],
            "tax_ids": [Command.set(base_line["tax_ids"].ids)],
            "analytic_distribution": base_line["analytic_distribution"],
            "extra_tax_data": extra_tax_data,
        }

    def _get_prepayment_required_amount(self):
        """Return the default prepayment amount.

        :return: The default prepayment amount.
        :rtype: float
        """
        self.ensure_one()

        if self.prepayment_percent == 0:
            return 0
        return self.currency_id.round(self.amount_to_pay * self.prepayment_percent)

    def _is_confirmation_amount_reached(self):
        """Return whether `self.amount_paid` is higher than the prepayment required amount.

        Note: self.ensure_one()

        If no prepayment is required, the full amount must be paid to prevent partial (e.g., split)
        payments from confirming the order.

        :return: Whether `self.amount_paid` is higher than the prepayment required amount.
        :rtype: bool
        """
        self.ensure_one()
        if not self.prepayment_percent:
            return self._is_paid()
        amount_comparison = self.currency_id.compare_amounts(
            self._get_prepayment_required_amount(), self.amount_paid
        )
        return amount_comparison <= 0

    def _generate_downpayment_invoices(self):
        """Generate invoices as down payments for sale order.

        :return: The generated down payment invoices.
        :rtype: recordset of `account.move`
        """
        generated_invoices = self.env["account.move"]

        for order in self:
            downpayment_wizard = order.env["sale.advance.payment.inv"].create({
                "sale_order_ids": order,
                "advance_payment_method": "downpayment",
                "amount": self.env.context.get("downpayment_fixed_amount", order.amount_paid),
            })
            generated_invoices |= downpayment_wizard._create_invoices(order)

        return generated_invoices

    def deliver_sold_quantity(self):
        invalid_targets = self.filtered(
            lambda o: (
                o.state != "sale"
                or any(line.qty_delivered_method != "manual" for line in o.order_line)
            )
        )
        if invalid_targets:
            raise UserError(
                self.env._(
                    "The following sale orders %(invalid_orders)s can't be delivered. Cancelled all"
                    " deliveries.",
                    invalid_orders=", ".join(invalid_targets.mapped("name")),
                )
            )
        for order in self:
            for line in order.order_line:
                line.qty_delivered = line.product_uom_qty

    def _get_or_create_analytic_account(self, plan_id):
        self.ensure_one()

        if not self.analytic_account_id:
            self.analytic_account_id = self.env["account.analytic.account"].create(
                self._prepare_analytic_account_data(plan_id=plan_id)
            )
        return self.analytic_account_id

    # === CATALOG === #

    def get_catalog_line_changes_values(self):
        """Return the values of the lines when opening the product catalog, to log their changes
        when leaving it (see `log_catalog_line_changes`), or False when they aren't logged."""
        self.ensure_one()
        return self.state != "draft" and self._get_line_changes_values()

    def log_catalog_line_changes(self, old_values):
        """Log the line changes made in the product catalog in a single message, as the catalog
        writes each change in its own request.

        :param dict old_values: The values returned by `get_catalog_line_changes_values` when
            opening the catalog.
        """
        self.ensure_one()
        self.check_access("write")
        # The line ids are strings once serialized in JSON
        lines = {int(line_id): values for line_id, values in old_values["lines"].items()}
        self._post_line_changes({**old_values, "lines": lines})

    def _get_action_add_from_catalog_extra_context(self):
        return {
            **super()._get_action_add_from_catalog_extra_context(),
            "order_customer_id": self.partner_id.id,
            "product_catalog_digits": self.order_line._fields["price_unit"].get_digits(self.env),
        }

    def _get_catalog_currency(self):
        return self.currency_id or super()._get_catalog_currency()

    def _get_product_catalog_default_prices(self, products, **kwargs) -> dict:
        # Override the default price computation to consider the pricelist prices instead.
        return self.pricelist_id._get_products_price(
            quantity=1.0,
            products=products,
            currency=self._get_catalog_currency(),
            date=self.date_order,
            **kwargs,
        )

    def _is_readonly(self) -> bool:
        """Return whether the sale order is read-only or not based on the state or the lock status.

        A sale order is considered read-only if its state is 'cancel' or if the sale order is
        locked.
        """
        return super()._is_readonly() or self.state == "cancel" or self.locked

    def _get_product_catalog_product_data(self, product, **kwargs) -> dict:
        product_data = super()._get_product_catalog_product_data(product, **kwargs)
        if product.sale_line_warn_msg:
            product_data.update(warning=product.sale_line_warn_msg)
        return product_data

    def _has_sections(self) -> bool:
        return True

    # === Product Documents === #

    def _get_product_documents(self):
        self.ensure_one()

        documents = (
            self.order_line.product_id.product_document_ids
            | self.order_line.product_template_id.product_document_ids
        )
        return self._filter_product_documents(documents).sorted()

    def _filter_product_documents(self, documents):
        return documents.filtered(
            lambda document: (
                document.attached_on_sale == "quotation"
                or (self.state == "sale" and document.attached_on_sale == "sale_order")
            )
        )

    # === TOOLING ===#

    def _is_partially_paid(self):
        """Return whether the sales order has a confirmed partial payment.

        The order is not considered "partially" paid if it's fully paid.

        :return: Whether the order is partially paid
        :rtype: bool
        """
        self.ensure_one()

        if self.state == "cancel":
            return False  # Allow resetting the cart when it's canceled from the backend

        if self._is_paid():
            return False

        return any(self.transaction_ids.filtered(lambda tx: tx.state in {"authorized", "done"}))

    def _is_paid(self):
        """Return whether the sale order is paid or not based on the linked transactions.

        A sales order is considered paid if the sum of all the paid (i.e., `authorized` or `done`)
        transactions' amount is equal to or higher than the amount to pay.

        :return: Whether the order is considered paid
        :rtype: bool
        """
        self.ensure_one()
        return self.currency_id.compare_amounts(self.amount_paid, self.amount_to_pay) >= 0

    def _check_not_partially_paid(self):
        """Check if the order is partially paid, and raises an error if so.

        :rtype: None
        :raise UserError: If the error is partially paid
        """
        if self._is_partially_paid():
            raise UserError(
                self.env._(
                    "It seems that there is already a payment in progress for your order; you can't"
                    " modify it anymore."
                )
            )

    def _get_lang(self):
        self.ensure_one()

        if self.partner_id.lang and not self.partner_id.is_public:
            return self.partner_id.lang

        return self.env.lang

    @api.model
    def get_import_templates(self):
        return [
            {
                "label": self.env._("Template for Quotations"),
                "template": "/sale/static/xls/quotations_import_template.xlsx",
            }
        ]

    # For `sale_management`, to control optional products on portal
    def _can_be_edited_on_portal(self):
        self.ensure_one()
        return self.state in ("draft", "sent")

    # === DASHBOARD METHODS ===#

    @api.model
    def retrieve_sale_dashboard(self, period_days):
        """Retrieve statistics for the Sales dashboard for a given period (number of days).

        :param int period_days: The number of days used to filter orders.
        :return: A dictionary containing all computed dashboard statistics.
        :rtype: dict
        """
        dashboard_data = {
            "sales_amount": {"total": 0, "gain": None},
            "orders": {"total": 0, "gain": None},
            "to_upsell": 0,
            "to_fulfill": 0,
            "to_confirm": 0,
            "to_invoice": 0,
            "currency_id": self.env.company.currency_id.id,
        }

        confirmed_domain = Domain("state", "=", "sale")

        current_totals = self._get_sale_period_totals(period_days, confirmed_domain)
        previous_totals = self._get_sale_period_totals(period_days, confirmed_domain, previous=True)

        self._fill_dashboard_gains(dashboard_data, current_totals, previous_totals)

        dashboard_data.update({
            "to_upsell": self.search_count(
                Domain("invoice_status", "=", "upselling") & confirmed_domain
            ),
            "to_fulfill": self.search_count(Domain("is_unfulfilled", "=", True) & confirmed_domain),
            "to_confirm": self.search_count(Domain("state", "in", ["sent"])),
            "to_invoice": self.search_count(
                Domain("invoice_status", "=", "to invoice") & confirmed_domain
            ),
        })

        return dashboard_data

    def _fill_dashboard_gains(self, dashboard_data, current_totals, previous_totals):
        """Fill dashboard_data period entries with totals and gain percentages.

        :param dict dashboard_data: The dashboard dict to update in place.
        :param dict current_totals: Totals for the current period, keyed by metric name.
        :param dict previous_totals: Totals for the previous period, keyed by metric name.
        """
        for key, current_total in current_totals.items():
            previous_total = previous_totals[key]
            dashboard_data[key]["total"] = current_total
            dashboard_data[key]["gain"] = (
                float_round(
                    ((current_total - previous_total) / previous_total) * 100,
                    precision_rounding=0.01,
                )
                if previous_total
                else None
            )

    def _get_period_domain(self, field, period_days, previous=False):  # noqa: PLR6301
        """Build a domain to filter records for a given time period.

        :param str field: The datetime field used for date filtering.
        :param int period_days: Number of days representing the target period.
        :param bool previous: When True, returns a domain for the previous equivalent period.
        :return: Domain used to filter records by date range.
        """
        if not previous:
            return Domain(field, ">", f"today -{period_days}d +1d")
        return Domain(field, ">", f"today -{period_days * 2}d +1d") & Domain(
            field, "<", f"today -{period_days}d +1d"
        )

    def _get_sale_period_totals(self, period_days, extra_domain, previous=False):
        """Calculate aggregated order and sales statistics for a given period.

        :param int period_days: Number of days for the period.
        :param Domain extra_domain: Additional domain criteria.
        :param bool previous: When True, computes totals for the previous equivalent period.
        :return: A dictionary containing total orders and total sales for the given period.
        :rtype: dict
        """
        # sale.report exposes date_order as 'date'
        period_domain = self._get_period_domain("date", period_days, previous=previous)
        aggregated_data = self.env["sale.report"]._read_group(
            domain=period_domain & extra_domain,
            aggregates=["price_total:sum", "order_reference:count_distinct"],
        )
        total_sales, total_orders = aggregated_data[0]
        return {
            "orders": total_orders,
            "sales_amount": float_round(total_sales or 0.0, precision_rounding=0.01),
        }
