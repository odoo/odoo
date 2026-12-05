from urllib.parse import quote

from odoo import api, fields, models

from odoo.addons.portauth_odoo.portauth_chain.po_context import ProfileError, baseline_from_chain, number, price_increase_pct

from .. import guard, ingress

OPERATION = "purchase_order:write_line"
ALLOWED_FIELDS = frozenset({"price_unit", "product_id", "name"})


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    portauth_has_posted_bill = fields.Boolean(
        compute="_compute_portauth_has_posted_bill",
        help="Used by the Controller follow-up form to keep prices locked after a vendor bill is posted.",
    )

    @api.depends("invoice_lines.move_id.state")
    def _compute_portauth_has_posted_bill(self):
        for line in self:
            line.portauth_has_posted_bill = any(
                invoice.state == "posted" for invoice in line.invoice_lines.mapped("move_id")
            )

    def _portauth_projected_total(self, price, product):
        order = self.order_id
        taxes = self.env["account.tax"]
        base_lines = []
        for line in order.order_line.filtered(lambda line: not line.display_type):
            base = line._prepare_base_line_for_taxes_computation()
            if line == self:
                base.update(price_unit=price, product_id=product)
            base_lines.append(base)
        taxes._add_tax_details_in_base_lines(base_lines, order.company_id)
        taxes._round_base_lines_tax_details(base_lines, order.company_id)
        totals = taxes._get_tax_totals_summary(base_lines, order.currency_id, order.company_id)
        return number(totals["total_amount_currency"])

    def _portauth_candidate(self, vals, headers, *, preview=False):
        def refuse(reason):
            guard.reject(OPERATION, reason, headers=headers)

        if len(self) != 1 or not self.id or not isinstance(vals, dict) or not vals or set(vals) - ALLOWED_FIELDS:
            refuse("unsupported_line_update")
        self.check_access("write")
        self.check_access("read")
        order = self.order_id
        order.check_access("read")
        # All guarded line edits lock in the same order. Normal Odoo transaction
        # retries rebuild the context; no request-level permission cache is used.
        self.env.flush_all()
        self.env.cr.execute("SELECT id FROM purchase_order WHERE id = %s FOR UPDATE", [order.id])
        self.env.cr.execute(
            "SELECT id FROM purchase_order_line WHERE order_id = %s ORDER BY id FOR UPDATE", [order.id])
        order.invalidate_recordset()
        order.order_line.invalidate_recordset()
        if order.state != "draft" or self.display_type or self.is_downpayment:
            refuse("unsupported_line_state")
        if not order.partner_id.ref:
            refuse("vendor_reference_missing")
        if "name" in vals and (not isinstance(vals["name"], str) or not vals["name"].strip()):
            refuse("invalid_line_description")
        product = self.product_id
        if "product_id" in vals:
            if isinstance(vals["product_id"], bool) or not isinstance(vals["product_id"], int):
                refuse("invalid_product")
            product = self.env["product.product"].browse(vals["product_id"]).exists()
            if not product:
                refuse("invalid_product")
            product.check_access("read")
            if "price_unit" not in vals:
                refuse("product_price_required")
        if (not product.active or not product.purchase_ok or product.uom_id != self.product_uom_id
                or (product.company_id and product.company_id != order.company_id)):
            refuse("unsupported_product")
        try:
            try:
                baseline = baseline_from_chain(headers.chain)
            except ProfileError:
                # A keyboard-replenishment grant carries business limits but
                # is issued before an isolated run order exists. Resolve its
                # immutable original price from the administrator-seeded run
                # record; never infer it from an agent-editable PO line.
                scenario = self.env["portauth.finance.scenario"].sudo().search(
                    [("line_id", "=", self.id)], limit=1)
                if not scenario or scenario.original_price <= 0:
                    raise
                from odoo.addons.portauth_odoo.portauth_chain.po_context import Baseline
                baseline = Baseline(order.name, str(self.id), scenario.original_price,
                                    order.currency_id.name)
            price = number(vals.get("price_unit", self.price_unit))
            increase = price_increase_pct(price, baseline.original_price)
            amount = self._portauth_projected_total(price, product)
        except ProfileError:
            refuse("invalid_authorization_context")
        context = {
            "vendorRef": order.partner_id.ref,
            "amount": amount,
            # A preview verifies the proposed order without reserving spend.
            # The final protected mutation supplies the real amount here.
            "committedAmount": 0 if preview else amount,
            "priceIncreasePct": increase,
            "authorizationContext": {
                "poId": order.name, "lineId": str(self.id),
                "originalPrice": baseline.original_price, "currency": order.currency_id.name,
            },
            "productId": str(product.id),
            "substituteAttributes": {
                value.attribute_id.name: value.name
                for value in product.product_template_attribute_value_ids
            },
        }
        resource = f"/purchase-orders/{quote(order.name, safe='')}/lines/{self.id}"
        snapshot = (order.id, order.name, order.state, order.company_id.id,
                    order.partner_id.id, order.currency_id.id, self.product_qty,
                    self.product_uom_id.id, self.discount, tuple(sorted(self.tax_ids.ids)))
        return resource, context, price, product, snapshot

    def check_offer(self, vals):
        """Evaluate the proposed write without changing the order or issuing a write receipt.

        A preview is advisory. The ordinary write method must re-derive context
        and re-authorize inside its own transaction, including revocation.
        """
        headers = guard.request_headers(OPERATION)
        resource, context, _, _, _ = self._portauth_candidate(vals, headers, preview=True)
        return guard.preview_authorization(self.env, OPERATION, resource, context)

    def write(self, vals):
        if not ingress.is_agent(self.env.user):
            return super().write(vals)
        headers = guard.request_headers(OPERATION)
        with self.env.cr.savepoint():
            resource, context, price, product, snapshot = self._portauth_candidate(vals, headers)
            authorization = guard.require_authorized(self.env, OPERATION, resource, context)
            if authorization.replayed:
                return authorization.business_result if authorization.business_result is not None else True
            result = super().write(vals)
            # Flush recomputations before comparing what was actually persisted
            # with the action the engine allowed. No second verifier call.
            self.env.flush_all()
            order = self.order_id
            actual = (order.id, order.name, order.state, order.company_id.id,
                      order.partner_id.id, order.currency_id.id, self.product_qty,
                      self.product_uom_id.id, self.discount, tuple(sorted(self.tax_ids.ids)))
            if (actual != snapshot or self.product_id != product or self.price_unit != price
                    or {v.attribute_id.name: v.name for v in product.product_template_attribute_value_ids}
                    != context["substituteAttributes"]
                    or order.currency_id.compare_amounts(order.amount_total, context["amount"]) != 0):
                guard.reject(OPERATION, "authorized_state_changed", headers=headers)
            guard.remember_result(self.env, authorization, result)
            return result
