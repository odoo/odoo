# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain


class ResPartner(models.Model):
    _inherit = "res.partner"
    _explanation = "In the Sales context, partners represent Customers. Use this to track sales"
    " history, credit limits, and pricing lists specific to the customer's relationship with the"
    " company."

    sale_order_count = fields.Integer(
        string="Sale Order Count",
        groups="sales_team.group_sale_salesman",
        compute="_compute_sale_order_count",
    )
    sale_order_ids = fields.One2many("sale.order", "partner_id", "Sales Order")
    sale_warn_msg = fields.Text("Message for Sales Order")
    incoterm_id = fields.Many2one(
        comodel_name="account.incoterms",
        string="Incoterm",
        help="International Commercial Terms are a series of predefined commercial"
        " terms used in international transactions.",
    )
    incoterm_location = fields.Char(string="Incoterm Location")
    is_onsite_address = fields.Boolean(
        string="On-site Address",
        help="A copy, under a customer, of the address where they use services on site, e.g. a"
        " hotel or an event venue. It is the delivery address of their orders with such services.",
        readonly=True,
        copy=False,
    )

    @api.model
    def _get_sale_order_domain_count(self):
        return []

    def _compute_sale_order_count(self):
        self.sale_order_count = 0
        if not self.env.user.has_group("sales_team.group_sale_salesman"):
            return

        # retrieve all children partners and prefetch 'parent_id' on them
        all_partners = self.with_context(active_test=False).search_fetch(
            [("id", "child_of", self.ids)], ["parent_id"]
        )
        sale_order_groups = self.env["sale.order"]._read_group(
            domain=Domain.AND([
                self._get_sale_order_domain_count(),
                [("partner_id", "in", all_partners.ids)],
            ]),
            groupby=["partner_id"],
            aggregates=["__count"],
        )
        self_ids = set(self._ids)

        for partner, count in sale_order_groups:
            while partner:
                if partner.id in self_ids:
                    partner.sale_order_count += count
                partner = partner.parent_id

    def _compute_application_statistics_hook(self):
        data_list = super()._compute_application_statistics_hook()
        if not self.env.user.has_group("sales_team.group_sale_salesman"):
            return data_list
        for partner in self.filtered("sale_order_count"):
            data_list[partner.id].append({
                "icon": "shopping_cart",
                "value": partner.sale_order_count,
                "label": self.env._("Sale Orders"),
            })
        return data_list

    def _has_order(self, partner_domain):
        self.ensure_one()
        sale_order = (
            self
            .env["sale.order"]
            .sudo()
            .search(Domain.AND([partner_domain, [("state", "in", ("sent", "sale"))]]), limit=1)
        )
        return bool(sale_order)

    def _can_edit_country(self):
        """Can't edit `country_id` if there is (non draft) issued SO."""
        return super()._can_edit_country() and not self._has_order([
            "|",
            ("partner_invoice_id", "=", self.id),
            ("partner_id", "=", self.id),
        ])

    def _has_confirmed_documents(self):
        """Return `True` if there is (non draft) issued SO."""
        return super()._has_confirmed_documents() or self._has_order([
            ("partner_id", "child_of", self.commercial_partner_id.id)
        ])

    def _get_delivery_address_domain(self):
        """Override of `portal` to hide the on-site addresses, which customers can't choose."""
        return super()._get_delivery_address_domain() & Domain("is_onsite_address", "=", False)

    def _can_be_edited_by_current_customer(self, **kwargs):
        """Override of `portal` to prevent customers from editing the on-site addresses."""
        return super()._can_be_edited_by_current_customer(**kwargs) and not self.is_onsite_address

    def _compute_credit_to_invoice(self):
        # EXTENDS 'account'
        super()._compute_credit_to_invoice()
        if not (commercial_partners := self.commercial_partner_id & self):
            return  # nothing to compute
        company = self.env.company
        if not company.account_use_credit_limit:
            return

        sale_orders = self.env["sale.order"].search([
            ("company_id", "=", company.id),
            (
                "partner_invoice_id",
                "any",
                [("commercial_partner_id", "in", commercial_partners.ids)],
            ),
            (
                "order_line",
                "any",
                ["|", ("untaxed_amount_to_invoice", ">", 0), ("invoice_status", "=", "no")],
            ),
            ("state", "=", "sale"),
            ("invoicing_closed", "=", False),
        ])
        for (partner, currency), orders in sale_orders.grouped(
            lambda so: (so.partner_invoice_id, so.currency_id)
        ).items():
            amount_to_invoice_sum = sum(
                orders.with_context(credit_limit=True).mapped("amount_to_invoice")
            )
            credit_company_currency = currency._convert(
                amount_to_invoice_sum, company.currency_id, company
            )
            partner.commercial_partner_id.credit_to_invoice += credit_company_currency
