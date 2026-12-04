"""Keep chartering approval on the native Sales transaction boundary.

The only elevated read below classifies a quotation by its bridge ID.  Commercial
data, authorization and all mutations continue under the actual user's rights.
"""

from contextlib import contextmanager
from contextvars import ContextVar
import math

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare


# Unlike an Odoo context value, this capability cannot arrive over RPC/import.
_NATIVE_TRANSITION = ContextVar("mg_chartering_native_sale_transition", default=None)

_HEADER_TERMS = frozenset({
    "company_id", "partner_id", "partner_invoice_id", "partner_shipping_id",
    "pricelist_id", "currency_id", "payment_term_id", "fiscal_position_id",
    "validity_date", "note", "client_order_ref", "order_line", "opportunity_id",
})
_ORDER_DERIVED = frozenset({
    "amount_untaxed", "amount_tax", "amount_total", "currency_id", "tax_totals",
    "invoice_ids", "invoice_count", "invoice_status", "amount_invoiced",
    "amount_to_invoice", "amount_paid",
})
_LINE_TERMS = frozenset({
    "order_id", "sequence", "product_id", "name", "product_uom_qty",
    "product_uom_id", "price_unit", "technical_price_unit", "discount", "tax_ids",
    "analytic_distribution", "display_type", "is_downpayment", "combo_item_id",
    "linked_line_id", "product_custom_attribute_value_ids",
    "product_no_variant_attribute_value_ids", "extra_tax_data",
})
_LINE_DERIVED = frozenset({
    "price_subtotal", "price_tax", "price_total", "currency_id",
    "price_reduce_taxexcl", "price_reduce_taxinc", "qty_invoiced",
    "qty_invoiced_posted", "qty_to_invoice", "invoice_lines", "invoice_status",
    "untaxed_amount_invoiced", "amount_invoiced", "untaxed_amount_to_invoice",
    "amount_to_invoice", "qty_invoiced_at_date", "qty_to_invoice_at_date",
})


@contextmanager
def _native_transition(orders, states):
    """Issue a transaction-, actor- and record-scoped Python-only capability."""
    token = _NATIVE_TRANSITION.set((
        orders.env.cr, orders.env.uid, frozenset(orders.ids), frozenset(states),
    ))
    try:
        yield
    finally:
        _NATIVE_TRANSITION.reset(token)


def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


class SaleOrder(models.Model):
    _inherit = "sale.order"

    mg_charter_fixture_id = fields.Many2one(
        "mg.charter.fixture", string="Maritime Fixture", readonly=True,
        default=False, copy=False, index=True, ondelete="restrict", check_company=True,
        groups="mg_logistics_core.group_logistics_user",
    )

    _mg_fixture_unique = models.Constraint(
        "unique(mg_charter_fixture_id)",
        "A maritime fixture can be bound to only one native quotation.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        safe_values = []
        for values in vals_list:
            values = dict(values)
            if values.get("mg_charter_fixture_id"):
                raise AccessError(_("Bind maritime quotations through the fixture workflow."))
            # Do not pass even False through a group-restricted field: native
            # Sales users must still create ordinary unbound quotations.
            values.pop("mg_charter_fixture_id", None)
            safe_values.append(values)
        context = dict(self.env.context)
        context.pop("default_mg_charter_fixture_id", None)
        return super(SaleOrder, self.with_context(context)).create(safe_values)

    def _mg_charter_fixtures(self):
        """Return authorized sources, without exposing source data via sudo.

        A normal Sales user must retain access to an unbound quotation, including
        when the bridge field is absent from that user's field-level access.
        The fixed-field read obtains IDs only; the returned sources use the
        original environment and must pass their complete write record rules.
        """
        metadata = self.sudo().with_context(prefetch_fields=False).read(
            ["mg_charter_fixture_id"], load=None,
        )
        fixture_ids = {row["mg_charter_fixture_id"] for row in metadata if row["mg_charter_fixture_id"]}
        fixtures = self.env["mg.charter.fixture"].browse(sorted(fixture_ids))
        if fixtures:
            self.check_access("write")
            fixtures.check_access("write")
        # Unbound paths delegate authorization to native Sales. In particular,
        # native Accounting can invoice a readable order without Sales write
        # authority; maritime classification must not add an unrelated ACL.
        return fixtures

    def _mg_bind_charter_fixture(self, fixture):
        """Typed private binder; never accepts arbitrary model names or values."""
        self.ensure_one()
        if not isinstance(fixture, models.BaseModel) or fixture._name != "mg.charter.fixture":
            raise TypeError("Expected a maritime fixture record")
        fixture.ensure_one()
        if fixture.env.cr is not self.env.cr or fixture.env.uid != self.env.uid:
            raise AccessError(_("Bind the quotation using the original transaction and user."))
        self.check_access("write")
        fixture.check_access("write")
        # Source first is the common lock order for submission, edits and confirm.
        fixture.lock_for_update()
        self.lock_for_update(allow_referencing=True)
        self.invalidate_recordset(["mg_charter_fixture_id", "state", "company_id"])
        if fixture.sale_order_id != self or fixture.company_id != self.company_id:
            raise ValidationError(_("The fixture and its quotation must belong to the same company."))
        if fixture.lead_id != self.opportunity_id:
            raise ValidationError(_("The fixture and native quotation must reference the same commercial opportunity."))
        if self.state not in {"draft", "sent"}:
            raise UserError(_("Only a draft or sent quotation can be bound to a fixture."))
        existing = self._mg_charter_fixtures()
        if existing and existing != fixture:
            raise ValidationError(_("This quotation is already bound to another fixture."))
        if existing:
            return True
        self._mg_refresh_charter_amounts()
        # Bypass only this override's immutable bridge check, with ordinary ORM
        # company checks, access rights and downstream native write behavior.
        return super(SaleOrder, self).write({"mg_charter_fixture_id": fixture.id})

    def _mg_refresh_charter_amounts(self):
        """Recompute native derived values instead of trusting supplied totals.

        The native ORM recomputation guard performs the cache assignments; this
        creates no separate tax calculation, accounting entry or ledger.
        """
        self.check_access("read")
        for line in self.order_line:
            if not all(_finite(line[name]) for name in ("product_uom_qty", "price_unit", "discount")):
                raise ValidationError(_("Quotation quantities, prices and discounts must be finite."))
            if not all(_finite(value) for value in (line.analytic_distribution or {}).values()):
                raise ValidationError(_("Analytic distribution percentages must be finite."))
        for tax in self.order_line.tax_ids.flatten_taxes_hierarchy():
            if not _finite(tax.amount) or not all(_finite(line.factor_percent) for line in tax.repartition_line_ids):
                raise ValidationError(_("Quotation tax parameters must be finite."))
        for term in self.payment_term_id:
            if not _finite(term.discount_percentage) or not all(_finite(line.value_amount) for line in term.line_ids):
                raise ValidationError(_("Quotation payment term parameters must be finite."))
        for field_name in ("currency_id",):
            self.env.add_to_compute(self._fields[field_name], self)
        self._recompute_recordset(["currency_id"])
        lines = self.order_line
        lines.check_access("read")
        for field_name in ("currency_id", "price_subtotal", "price_tax", "price_total"):
            self.env.add_to_compute(lines._fields[field_name], lines)
        lines._recompute_recordset(["currency_id", "price_subtotal", "price_tax", "price_total"])
        # Pre-binding caller defaults must not become authoritative invoice
        # counters. The existing native invoice relations remain the source.
        counter_fields = [name for name in _LINE_DERIVED
                          if name in lines._fields and lines._fields[name].compute
                          and lines._fields[name].store]
        for field_name in counter_fields:
            self.env.add_to_compute(lines._fields[field_name], lines)
        lines._recompute_recordset(counter_fields)
        for field_name in ("amount_untaxed", "amount_tax", "amount_total"):
            self.env.add_to_compute(self._fields[field_name], self)
        self._recompute_recordset(["amount_untaxed", "amount_tax", "amount_total"])

    def _mg_has_native_transition(self, state):
        self.ensure_one()
        capability = _NATIVE_TRANSITION.get()
        return bool(
            capability and capability[0] is self.env.cr
            and capability[1] == self.env.uid and self.id in capability[2]
            and state in capability[3]
        )

    def write(self, vals):
        if "mg_charter_fixture_id" in vals:
            raise AccessError(_("The maritime fixture binding cannot be changed directly."))
        fixtures = self._mg_charter_fixtures()
        if fixtures:
            if _ORDER_DERIVED.intersection(vals):
                raise AccessError(_("Maritime quotation currency and totals are derived by native Sales."))
            if "company_id" in vals:
                raise AccessError(_("A bound maritime quotation's company cannot be changed."))
            if "opportunity_id" in vals and any(
                fixture.lead_id.id != vals["opportunity_id"] for fixture in fixtures
            ):
                raise ValidationError(_("The fixture and quotation opportunity must remain consistent."))
            fixtures.lock_for_update()
            self.lock_for_update(allow_referencing=True)
            if "state" in vals:
                target = vals["state"]
                bound_ids = set(fixtures.sale_order_id.ids)
                for order in self.filtered(lambda record: record.id in bound_ids):
                    if (
                        target in {"sale", "cancel"}
                        or order.state in {"sale", "cancel"} and target != order.state
                    ) and not order._mg_has_native_transition(target):
                        raise AccessError(_("Use the approved maritime confirmation or cancellation workflow."))
            if _HEADER_TERMS.intersection(vals):
                fixtures._mg_quote_changed()
        result = super().write(vals)
        if fixtures and _HEADER_TERMS.intersection(vals):
            fixtures.sale_order_id._mg_refresh_charter_amounts()
        return result

    def unlink(self):
        if self._mg_charter_fixtures():
            raise UserError(_("Retain bound maritime quotations and cancel them through their workflow."))
        return super().unlink()

    def action_confirm(self):
        fixtures = self._mg_charter_fixtures()
        if not fixtures:
            return super().action_confirm()
        fixtures.lock_for_update()
        self.lock_for_update(allow_referencing=True)
        fixtures._check_commercial_confirmation()
        with _native_transition(self, {"sale"}):
            result = super().action_confirm()
        confirmed = fixtures.filtered(lambda fixture: fixture.sale_order_id.state == "sale")
        confirmed._mg_mark_fixed()
        return result

    def action_cancel(self):
        fixtures = self._mg_charter_fixtures()
        if not fixtures:
            return super().action_cancel()
        if not self.env.user.has_group("mg_chartering.group_chartering_manager"):
            raise AccessError(_("Only a chartering manager can cancel a maritime quotation."))
        fixtures.lock_for_update()
        self.lock_for_update(allow_referencing=True)
        with _native_transition(self, {"cancel"}):
            result = super().action_cancel()
        # If a native extension returns a wizard, retain source state until the
        # actual native cancellation has happened. Posted invoices remain native.
        cancelled = fixtures.filtered(lambda fixture: fixture.sale_order_id.state == "cancel")
        cancelled._mg_mark_cancelled()
        return result

    def _create_invoices(self, grouped=False, final=False, date=None):
        """Use native billing once, under the current approved commercial terms.

        The shared fixture/order locks serialize two billing requests. Native
        invoice relations, rather than a caller-supplied stored counter, decide
        the remaining quantity. Master tax or payment-method edits also require
        fresh authority; a fixed source is never silently repriced for billing.
        """
        fixtures = self._mg_charter_fixtures()
        if fixtures:
            fixtures.lock_for_update()
            self.lock_for_update(allow_referencing=True)
            if any(fixture.state != "fixed" or fixture.sale_order_id.state != "sale"
                   for fixture in fixtures):
                raise UserError(_("Invoice a maritime quotation only after approved fixing."))
            fixtures._require_approved()
            fixtures.sale_order_id._mg_refresh_charter_amounts()
            for line in fixtures.sale_order_id.order_line.filtered(lambda record: not record.display_type):
                if not all(_finite(value) for value in (line.qty_invoiced, line.qty_to_invoice)):
                    raise ValidationError(_("Invoice quantities must be finite."))
                # Delivery remains a native operational fact. Billing beyond
                # the approved contractual quantity requires a new quotation;
                # native delivery-policy upselling must not enlarge authority.
                target = line.qty_invoiced + line.qty_to_invoice
                lower, upper = sorted((0.0, line.product_uom_qty))
                rounding = line.product_uom_id.rounding
                if (final and float_compare(line.qty_to_invoice, 0.0, precision_rounding=rounding) < 0
                        and float_compare(line.qty_invoiced, 0.0, precision_rounding=rounding) > 0):
                    raise UserError(_("Use the authorized native Accounting credit-note workflow. Maritime Sales refund approval is not implemented."))
                if (float_compare(target, lower, precision_rounding=rounding) < 0
                        or float_compare(target, upper, precision_rounding=rounding) > 0):
                    raise UserError(_("Invoice quantities must remain within the approved quotation. Prepare an independently approved quotation for additional services."))
        if not fixtures:
            return super()._create_invoices(grouped=grouped, final=final, date=date)
        # Let native taxes, grouping and move-type switching decide the fiscal
        # result. Roll back this entire native operation if it would create a
        # maritime credit note; catching the error cannot retain a draft refund.
        with self.env.cr.savepoint():
            moves = super()._create_invoices(grouped=grouped, final=final, date=date)
            bound_orders = fixtures.sale_order_id
            if any(move.move_type == "out_refund"
                   and move.invoice_line_ids.sale_line_ids.order_id & bound_orders
                   for move in moves):
                raise UserError(_("Use the authorized native Accounting credit-note workflow. Maritime Sales refund approval is not implemented."))
        return moves

    def action_mg_charter_fixture(self):
        self.ensure_one()
        self.check_access("read")
        # Classification reads the protected pointer only; the destination is
        # resolved and authorized again as the original user.
        fixture_id = self.sudo().with_context(prefetch_fields=False).mg_charter_fixture_id.id
        fixture = self.env["mg.charter.fixture"].browse(fixture_id).exists()
        if not fixture:
            raise UserError(_("This quotation has no maritime fixture."))
        fixture.check_access("read")
        return {"type": "ir.actions.act_window", "name": _("Maritime Fixture"),
                "res_model": "mg.charter.fixture", "res_id": fixture.id,
                "view_mode": "form", "views": [(False, "form")], "target": "current"}

    def _mg_charter_quote_payload(self):
        """Canonical live commercial terms for the immutable approval snapshot."""
        self.ensure_one()
        order = self.with_context(lang=False)
        order.check_access("read")
        order._mg_refresh_charter_amounts()

        def tax_payload(tax, ancestors=frozenset()):
            if tax.id in ancestors:
                raise ValidationError(_("A tax hierarchy cannot contain a cycle."))
            tax.check_access("read")
            if not _finite(tax.amount):
                raise ValidationError(_("Quotation tax amounts must be finite."))
            return {
                "id": tax.id, "company_id": tax.company_id.id,
                "type_tax_use": tax.type_tax_use, "tax_scope": tax.tax_scope,
                "amount_type": tax.amount_type, "amount": tax.amount,
                "sequence": tax.sequence, "price_include": tax.price_include,
                "price_include_override": tax.price_include_override,
                "include_base_amount": tax.include_base_amount,
                "is_base_affected": tax.is_base_affected, "analytic": tax.analytic,
                "tax_group_id": tax.tax_group_id.id,
                "tax_exigibility": tax.tax_exigibility,
                "cash_basis_transition_account_id": tax.cash_basis_transition_account_id.id,
                "repartition": [{
                    "id": line.id, "sequence": line.sequence,
                    "document_type": line.document_type,
                    "repartition_type": line.repartition_type,
                    "factor_percent": line.factor_percent,
                    "account_id": line.account_id.id,
                    "tag_ids": sorted(line.tag_ids.ids),
                    "use_in_tax_closing": line.use_in_tax_closing,
                } for line in tax.repartition_line_ids.sorted("id")],
                "children": [tax_payload(child, ancestors | {tax.id})
                             for child in tax.children_tax_ids.sorted("id")],
            }

        lines = []
        for line in order.order_line.sorted("id"):
            if not all(_finite(line[name]) for name in ("product_uom_qty", "price_unit", "discount")):
                raise ValidationError(_("Quotation quantities, prices and discounts must be finite."))
            distribution = dict(line.analytic_distribution or {})
            if not all(_finite(value) for value in distribution.values()):
                raise ValidationError(_("Analytic distribution percentages must be finite."))
            lines.append({
                "id": line.id, "sequence": line.sequence,
                "display_type": line.display_type, "is_downpayment": line.is_downpayment,
                "product_id": line.product_id.id, "name": line.name,
                "invoice_policy": line.product_id.invoice_policy,
                "extra_tax_data": line.extra_tax_data or False,
                "uom_factor": line.product_uom_id.factor,
                "uom_rounding": line.product_uom_id.rounding,
                "product_uom_qty": line.product_uom_qty,
                "product_uom_id": line.product_uom_id.id,
                "price_unit": line.price_unit, "discount": line.discount,
                "tax_ids": sorted(line.tax_ids.ids),
                "taxes": [tax_payload(tax) for tax in line.tax_ids.sorted("id")],
                "analytic_distribution": distribution,
            })
        term = order.payment_term_id
        return {
            "id": order.id, "company_id": order.company_id.id,
            "opportunity_id": order.opportunity_id.id,
            "partner_id": order.partner_id.id,
            "partner_invoice_id": order.partner_invoice_id.id,
            "partner_shipping_id": order.partner_shipping_id.id,
            "currency_id": order.currency_id.id,
            "currency_rounding": order.currency_id.rounding,
            "pricelist_id": order.pricelist_id.id,
            "payment_term_id": term.id,
            "payment_terms": {
                "early_discount": term.early_discount,
                "discount_percentage": term.discount_percentage,
                "discount_days": term.discount_days,
                "early_pay_discount_computation": term.early_pay_discount_computation,
                "lines": [{
                    "id": line.id, "value": line.value, "value_amount": line.value_amount,
                    "delay_type": line.delay_type, "nb_days": line.nb_days,
                    "days_next_month": line.days_next_month,
                } for line in term.line_ids.sorted("id")],
            } if term else False,
            "fiscal_position_id": order.fiscal_position_id.id,
            "validity_date": fields.Date.to_string(order.validity_date) if order.validity_date else False,
            "note": str(order.note or ""), "client_order_ref": order.client_order_ref,
            "tax_rounding_method": order.company_id.tax_calculation_rounding_method,
            "company_price_include": order.company_id.account_price_include,
            "amount_untaxed": order.amount_untaxed, "amount_tax": order.amount_tax,
            "amount_total": order.amount_total, "lines": lines,
        }


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    @api.model_create_multi
    def create(self, vals_list):
        default_order_id = self.env.context.get("default_order_id")
        order_ids = {values.get("order_id", default_order_id) for values in vals_list}
        orders = self.env["sale.order"].browse(sorted(order_id for order_id in order_ids if order_id))
        fixtures = orders._mg_charter_fixtures()
        if fixtures:
            bound_order_ids = set(fixtures.sale_order_id.ids)
            for values in vals_list:
                if values.get("order_id", default_order_id) in bound_order_ids and _LINE_DERIVED.intersection(values):
                    raise AccessError(_("Native Sales computes maritime quotation line totals."))
            fixtures._mg_quote_changed()
        lines = super().create(vals_list)
        if fixtures:
            # Context defaults cannot manufacture stored computed monetary data.
            fixtures.sale_order_id._mg_refresh_charter_amounts()
        return lines

    def write(self, vals):
        if not (_LINE_TERMS | _LINE_DERIVED).intersection(vals):
            return super().write(vals)
        self.check_access("write")
        orders = self.order_id
        if vals.get("order_id"):
            orders |= self.env["sale.order"].browse(vals["order_id"])
        fixtures = orders._mg_charter_fixtures()
        if fixtures:
            if "order_id" in vals and any(line.order_id.id != vals["order_id"] for line in self):
                raise UserError(_("A bound maritime quotation line cannot move to another quotation."))
            if _LINE_DERIVED.intersection(vals):
                raise AccessError(_("Native Sales computes maritime quotation line totals."))
            fixtures._mg_quote_changed()
        result = super().write(vals)
        if fixtures:
            fixtures.sale_order_id._mg_refresh_charter_amounts()
        return result

    def unlink(self):
        self.check_access("unlink")
        fixtures = self.order_id._mg_charter_fixtures()
        if fixtures:
            fixtures._mg_quote_changed()
        return super().unlink()
