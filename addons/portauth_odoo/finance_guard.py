"""Receiver-side derivation shared by the guarded vendor-bill methods.

Everything the verifier sees is read from loaded records and the signed
baseline. For a bill post these are the bill and its linked PO line. For a
payment, the wizard's amount and journal were set by the request in an earlier,
unguarded wizard create or write; the adapter reads them from the wizard record
and checks them against the bill before the verifier sees them. The guarded
call's own RPC context is cut down to TRUSTED_CONTEXT_KEYS and never
contributes. PO, line and bill IDs are not compared with the credential here:
PortAuth compares the derived values with the signed ones.
"""

import contextvars
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable

from odoo.tools import float_compare

from odoo.addons.portauth_odoo.portauth_chain.po_context import ProfileError, baseline_from_chain, bill_binding_from_chain, price_increase_pct

from . import guard, ingress
from .finance_seed import decimal_string

POST_OPERATION = "vendor_bill:post"
PAY_OPERATION = "vendor_payment:register"
# The agent entry points keep only these request context keys, so no RPC context
# flag (abnormal-invoice, deprecation, reversal, redirect or sync switches)
# reaches the guarded post or payment.
TRUSTED_CONTEXT_KEYS = ("lang", "tz", "allowed_company_ids")

# Server code sets this only around the ORM call it has just authorized; no RPC input reaches it.
_authorized_mutation = contextvars.ContextVar("portauth_authorized_mutation", default=False)


def bill_resource(bill) -> str:
    return f"/vendor-bills/{bill.id}"


def payment_resource(bill) -> str:
    return f"/vendor-bills/{bill.id}/payments"


@contextmanager
def authorized_mutation():
    token = _authorized_mutation.set(True)
    try:
        yield
    finally:
        _authorized_mutation.reset(token)


def in_authorized_mutation() -> bool:
    return _authorized_mutation.get()


def with_trusted_context(records):
    """`records` with the request context replaced by its TRUSTED_CONTEXT_KEYS entries."""
    context = records.env.context
    return records.with_context({key: context[key] for key in TRUSTED_CONTEXT_KEYS if key in context})


def execute(env, *, operation: str, resource: str, fingerprint_data: dict, action: Callable[[], Any]) -> Any:
    """Route a financial mutation through the required shared gate/replay helper."""
    return guard.execute_authorized(
        env,
        operation=operation,
        resource=resource,
        fingerprint_data=fingerprint_data,
        action=action,
    )


def refuse_unguarded(records, operation: str) -> None:
    """Refuse an agent's financial ORM call that is not part of an authorized action.

    Humans and server code are unaffected; the guarded bill and payment methods
    open the window around the calls they have just authorized.
    """
    if in_authorized_mutation() or not ingress.is_agent(records.env.user):
        return
    guard.reject(operation, "unsupported_financial_path", headers=ingress.current())


def lock_bill(bill):
    """Lock the bill, then its PO and lines in the PO adapter's order, so neither
    side can change between derivation and the authorized mutation."""
    env = bill.env
    env.flush_all()
    env.cr.execute("SELECT id FROM account_move WHERE id = %s FOR UPDATE", [bill.id])
    order_ids = sorted(bill.invoice_line_ids.purchase_line_id.order_id.ids)
    if order_ids:
        env.cr.execute("SELECT id FROM purchase_order WHERE id IN %s ORDER BY id FOR UPDATE", [tuple(order_ids)])
        env.cr.execute(
            "SELECT id FROM purchase_order_line WHERE order_id IN %s ORDER BY id FOR UPDATE", [tuple(order_ids)])
    env.invalidate_all()


def payment_fingerprint(wizard) -> dict:
    """The payment's stable requested inputs, for replay and conflict detection.

    Leaves out the wizard ID, the bill's residual and its payment state, so a
    repeat on an already-paid bill derives the same identity instead of raising.
    """
    currency = wizard.currency_id
    return {
        "billId": str(wizard.line_ids.move_id.id),
        "journalId": wizard.journal_id.id,
        "journalCode": wizard.journal_id.code,
        "amount": decimal_string(wizard.amount, currency.decimal_places),
        "currency": currency.name,
        "partnerId": wizard.partner_id.id,
        "paymentDate": wizard.payment_date.isoformat() if wizard.payment_date else None,
        "partnerBankId": wizard.partner_bank_id.id or False,
        "paymentMethodLineId": wizard.payment_method_line_id.id,
    }


@dataclass(frozen=True)
class BillCandidate:
    bill: Any
    order_line: Any
    context: dict
    snapshot: tuple


def bill_snapshot(bill) -> tuple:
    """The bill values an authorized post or payment must leave unchanged."""
    lines = bill.invoice_line_ids.filtered(lambda line: line.display_type == "product")
    return (bill.id, bill.partner_id.id, bill.commercial_partner_id.id, bill.company_id.id,
            bill.currency_id.id, bill.amount_total,
            tuple((line.id, line.product_id.id, line.product_uom_id.id, line.quantity, line.price_unit,
                   line.discount, tuple(sorted(line.tax_ids.ids)), line.purchase_line_id.id)
                  for line in lines))


def _line_matches(bill_line, order_line) -> bool:
    precision = bill_line.env["decimal.precision"].precision_get
    return (bill_line.product_id == order_line.product_id
            and bill_line.product_uom_id == order_line.product_uom_id
            and float_compare(bill_line.quantity, order_line.product_qty,
                              precision_digits=precision("Product Unit")) == 0
            and float_compare(bill_line.price_unit, order_line.price_unit,
                              precision_digits=precision("Product Price")) == 0
            and float_compare(bill_line.discount, order_line.discount,
                              precision_digits=precision("Discount")) == 0
            and bill_line.tax_ids == order_line.tax_ids)


def bill_candidate(bill, headers, operation: str, *, expected_state: str) -> BillCandidate:
    """Check the bill against its PO and derive the verifier context, refusing on the first mismatch."""
    def refuse(reason):
        guard.reject(operation, reason, headers=headers)

    if bill.move_type != "in_invoice":
        refuse("unsupported_move_type")
    if bill.state != expected_state:
        refuse("unsupported_bill_state")
    bill_line = bill.invoice_line_ids.filtered(lambda line: line.display_type == "product")
    if len(bill_line) != 1 or not bill_line.purchase_line_id:
        refuse("bill_purchase_line_missing")
    order_line = bill_line.purchase_line_id
    order = order_line.order_id
    if order.state == "cancel":
        refuse("purchase_order_cancelled")
    if not order.partner_id.ref:
        refuse("vendor_reference_missing")
    # Several partners share a vendor ref; only the records themselves identify the vendor.
    if bill.commercial_partner_id != order.partner_id.commercial_partner_id:
        refuse("bill_vendor_mismatch")
    if bill.company_id != order.company_id:
        refuse("bill_company_mismatch")
    if bill.currency_id != order.currency_id:
        refuse("bill_currency_mismatch")
    if (not _line_matches(bill_line, order_line)
            or bill.currency_id.compare_amounts(bill.amount_total, order.amount_total) != 0):
        refuse("bill_po_mismatch")
    try:
        bill_binding_from_chain(headers.chain)
    except ProfileError:
        refuse("bill_binding_missing")
    try:
        baseline = baseline_from_chain(headers.chain)
        increase = price_increase_pct(order_line.price_unit, baseline.original_price)
    except ProfileError:
        refuse("invalid_authorization_context")
    context = {
        "vendorRef": order.partner_id.ref,
        "amount": bill.amount_total,
        "priceIncreasePct": increase,
        "productId": str(order_line.product_id.id),
        "authorizationContext": {
            "poId": order.name, "lineId": str(order_line.id),
            "originalPrice": baseline.original_price, "currency": order.currency_id.name,
        },
        "billId": str(bill.id),
    }
    return BillCandidate(bill, order_line, context, bill_snapshot(bill))
