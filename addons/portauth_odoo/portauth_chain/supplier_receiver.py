"""Supplier-owned context and mutation enforcement; PortAuth remains the verifier."""
import hashlib
import json
import re
from urllib.parse import quote
from uuid import uuid4

from odoo.addons.portauth_odoo.portauth_chain.authorization import authorize
from odoo.addons.portauth_odoo.portauth_chain.denials import failing_constraint
from odoo.addons.portauth_odoo.portauth_chain.keys import kid_for
from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS, BUYER_ISSUER_ID
from odoo.addons.portauth_odoo.portauth_chain.tokens import decode_unverified
from odoo.addons.portauth_odoo.portauth_chain.values import identifier, money
import jwt

ROUTES = {"/order/check": ("accept", "vendor_order:submit", AGENTS["procurement"]),
          "/order/accept": ("accept", "vendor_order:submit", AGENTS["procurement"]),
          "/remittance": ("remit", "vendor_remittance:send", AGENTS["payments"])}
VERIFIER_TIMEOUT = 8.0


def _validate_request(action, body, chain, key):
    fields = {"namespace", "po_ref", "line_id", "offer_id"}
    if action == "remit":
        fields |= {"payment_ref", "bill_ref"}
    try:
        if not isinstance(body, dict) or set(body) != fields:
            raise ValueError
        for value in body.values():
            identifier(value)
        if (not isinstance(key, str) or not re.fullmatch(r"[\x21-\x7e]{1,128}", key)
                or not isinstance(chain, (list, tuple)) or not 1 <= len(chain) <= 5
                or any(not isinstance(token, str) or not token for token in chain)
                or sum(len(token) for token in chain) > 32768):
            raise ValueError
    except (ValueError, TypeError):
        return False
    return True


def _inspect_credentials(chain, root_kid):
    """Return the root-authority mismatch and any required-claim failure."""
    try:
        root = decode_unverified(chain[0])
        authority_failure = (root.get("iss") != BUYER_ISSUER_ID
                             or jwt.get_unverified_header(chain[0]).get("kid") != root_kid)
        for token in chain:
            claims = decode_unverified(token)
            audience = claims.get("aud")
            audiences = [audience] if isinstance(audience, str) else audience
            if (not isinstance(audiences, list) or not audiences
                    or any(not isinstance(value, str) or not value.strip() for value in audiences)
                    or type(claims.get("exp")) is not int):
                return authority_failure, "required_claim_missing"
        return authority_failure, None
    except (ValueError, TypeError, jwt.PyJWTError):
        return False, "credential_incomplete"


def _authorization_context(data, payment, *, preview):
    total = money(data["unit_price"]) * data["quantity"]
    context = dict(
        vendorRef=data["vendor_ref"], amount=float(total),
        committedAmount=0 if preview else float(total),
        priceIncreasePct=float((money(data["unit_price"]) / money(data["original_price"]) - 1) * 100),
        productId=str(data["buyer_product_id"]),
        authorizationContext=dict(
            poId=data["po_ref"], lineId=data["line_id"],
            originalPrice=float(money(data["original_price"])), currency=data["currency"]),
    )
    if payment:
        context["journalCode"] = payment["journal_code"]
        context["billId"] = payment["bill_ref"]
    return context


def _resource(action, data, payment):
    if action == "accept":
        return f"/purchase-orders/{quote(data['po_ref'], safe='')}/lines/{quote(data['line_id'], safe='')}"
    return f"/vendor-bills/{quote(payment['bill_ref'], safe='')}/payments"


class Receiver:
    def __init__(self, path, *, engine_url, store_factory, verifier=None, root_kid=None):
        self.__capability = object()
        self.store = store_factory(path, self.__capability)
        self.engine_url = engine_url
        self.verifier = verifier or authorize
        self.root_kid = root_kid or kid_for("buyer_issuer")

    def handle(self, route, body, chain, key):
        if route not in ROUTES:
            return 404, {"status": "ERROR", "constraint": "not_found"}
        action, operation, presenter = ROUTES[route]
        namespace = body.get("namespace", "") if isinstance(body, dict) else ""
        audit_id = None
        with self.store.transaction() as db:
            def finish(status, reason, *, outcome="denied", receipt=None, http=403):
                result = receipt or dict(status=status, constraint=reason, decision_id="supplier:" + str(uuid4()),
                                         audit_record_id=audit_id or "", outcome=outcome)
                self.store.record_attempt(db, str(namespace)[:128], str(key)[:128], result, audit_id, action)
                return http, result

            if not _validate_request(action, body, chain, key):
                return finish("DENY", "invalid_request")

            # An additional root-authority gate, NOT signature verification. The
            # independent engine must still verify every JWT and delegation link.
            authority_failure, credential_error = _inspect_credentials(chain, self.root_kid)
            if credential_error:
                return finish("DENY", credential_error)
            row = self.store.supplier(db, namespace)
            if not row:
                return finish("DENY", "unknown_namespace")
            data = json.loads(row["data"])
            if any(body[k] != data[k] for k in ("po_ref", "line_id", "offer_id")):
                return finish("DENY", "resource_binding_mismatch")
            payment = json.loads(row["payment"]) if row["payment"] else None
            if action == "remit" and (not row["accepted"] or not payment
                    or any(body[k] != payment[k] for k in ("payment_ref", "bill_ref"))):
                return finish("DENY", "payment_not_observed")

            context = _authorization_context(data, payment, preview=route == "/order/check")
            fingerprint = hashlib.sha256(json.dumps([route, body, list(chain)], sort_keys=True).encode()).hexdigest()
            cached = self.store.receipt(db, namespace, key)
            if cached and cached["fingerprint"] != fingerprint:
                return finish("DENY", "idempotency_conflict")
            try:
                result = self.verifier(credentials=list(chain), presenter_id=presenter, operation=operation,
                                       resource=_resource(action, data, payment),
                                       context=context, idempotency_key=key, engine_url=self.engine_url,
                                       timeout=VERIFIER_TIMEOUT)
            except Exception:
                return finish("ERROR", "verifier_unavailable", http=503, outcome="not_committed")
            audit_id = result.decision_id
            if not result.allowed:
                reason = {"issuer_untrusted": "untrusted_issuer"}.get(result.error, result.error or "authorization_denied")
                reason = failing_constraint(result) or reason
                unavailable = reason in {"verifier_unavailable", "invalid_response", "tier1_revocation_unavailable"}
                return finish("ERROR" if unavailable else "DENY", reason, http=503 if unavailable else 403,
                              outcome="not_committed" if unavailable else "denied")
            if authority_failure:
                return finish("DENY", "untrusted_issuer")
            if not audit_id:
                return finish("ERROR", "invalid_response", http=503, outcome="not_committed")
            if cached:
                return finish("PERMIT", "", receipt=json.loads(cached["response"]), http=200)
            if row["accepted" if action == "accept" else "remitted"]:
                return finish("DENY", "already_recorded")
            if route == "/order/check":
                # Record the engine evaluation, but create no order/receipt.
                # The eventual acceptance always performs a fresh verification.
                return finish("PERMIT", "", outcome="checked", http=200)
            self.store.mutate(self.__capability, namespace, action, body, db=db)
            _, receipt = finish("PERMIT", "", outcome="committed", http=200)
            self.store.save_receipt(db, namespace, key, fingerprint, receipt)
            return 200, receipt
