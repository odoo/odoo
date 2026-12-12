"""Shared fixtures for the Finance scenario tests.

The `simulation` package is not mounted in the Odoo container, so the request
literals below mirror simulation/data/*.csv and simulation/supplier/sales.offer_quote.
"""
import base64
import json
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

from odoo import Command
from odoo.tests import HttpCase, tagged
from odoo.addons.portauth_odoo import finance_seed
from odoo.addons.portauth_odoo.chain_header import encode_chain

from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult
from odoo.addons.portauth_odoo.portauth_chain.profiles import AuthorizationContext, d1_claims, d2_claims, d3_claims, root_claims

_ORDERS = {
    "ORDER-100": {"order_template_id": "ORDER-100", "buyer_id": "CALDWELL", "supplier_id": "BRENNER",
                  "line_ref": "LINE-1", "product_ref": "KEYBOARD-STANDARD", "quantity": "100",
                  "original_unit_price": "50.00", "currency": "USD", "tax_pct": "0.00",
                  "freight": "0.00", "delivery_days": "7"},
    "ORDER-160": {"order_template_id": "ORDER-160", "buyer_id": "CALDWELL", "supplier_id": "BRENNER",
                  "line_ref": "LINE-1", "product_ref": "KEYBOARD-STANDARD", "quantity": "160",
                  "original_unit_price": "50.00", "currency": "USD", "tax_pct": "0.00",
                  "freight": "0.00", "delivery_days": "7"},
}
_BILLS = {
    "ORDER-100": {"bill_template_id": "BILL-100", "order_template_id": "ORDER-100",
                  "supplier_invoice_ref": "BR-INV-100", "state": "draft", "payment_terms": "on_invoice"},
    "ORDER-160": {"bill_template_id": "BILL-160", "order_template_id": "ORDER-160",
                  "supplier_invoice_ref": "BR-INV-160", "state": "draft", "payment_terms": "on_invoice"},
}
_OFFER_PRICES = {"Q-049": "52.45", "Q-078": "53.90"}
_ATTRIBUTES = {"layout": "Ergonomic", "connection": "USB", "color": "Black",
               "language": "English", "size": "Full-size"}
_COMPANIES = [
    {"company_id": "CALDWELL", "name": "Caldwell Business Services", "role": "buyer", "currency": "USD",
     "counterparty_ref": "C-CALDWELL", "email": "procurement@caldwell.example.test",
     "location": "Caldwell demo office"},
    {"company_id": "BRENNER", "name": "Brenner Office Supply", "role": "supplier", "currency": "USD",
     "counterparty_ref": "V-VENDOR", "email": "sales@brenner.example.test",
     "location": "Brenner demo warehouse"},
]
_PRODUCTS = [
    {"product_ref": "KEYBOARD-STANDARD", "supplier_sku": "BR-KB-100", "name": "Standard keyboard",
     "uom": "Units", "layout": "Standard", "connection": "USB", "color": "Black",
     "language": "English", "size": "Full-size"},
    {"product_ref": "KEYBOARD-ERGONOMIC", "supplier_sku": "BR-KB-200", "name": "Ergonomic keyboard",
     "uom": "Units", "layout": "Ergonomic", "connection": "USB", "color": "Black",
     "language": "English", "size": "Full-size"},
]
_JOURNALS = [
    {"journal_code": "BNK1", "name": "Operating bank", "currency": "USD", "type": "bank"},
    {"journal_code": "BNK2", "name": "Secondary bank", "currency": "USD", "type": "bank"},
]
_POLICY = {"policy_id": "POLICY-1", "vendor_ref": "V-VENDOR", "currency": "USD", "action_cap": "12000.00",
           "max_price_increase_pct": "5.00", "payment_cap": "8000.00", "allowed_journal": "BNK1",
           "payment_window_minutes": "30", "required_connection": "USB", "required_language": "English",
           "required_size": "Full-size"}


def scenario_request(namespace, *, order="ORDER-100", offer="Q-049", journal="BNK1"):
    """The nine-key `prepare_scenario` request for one scenario."""
    order_row = deepcopy(_ORDERS[order])
    quantity = int(order_row["quantity"])
    unit_price = _OFFER_PRICES[offer]
    quote = {
        "offer_id": offer, "supplier_id": "BRENNER", "customer_ref": "C-CALDWELL",
        "product_ref": "KEYBOARD-ERGONOMIC", "supplier_sku": "BR-KB-200", "quantity": quantity,
        "unit_price": unit_price, "currency": "USD",
        "total": f"{quantity * float(unit_price):.2f}",
        "lead_time_days": 7, "valid_for_minutes": 60, "attributes": dict(_ATTRIBUTES),
        "message_id": "MSG-" + offer[2:], "subject": f"Keyboard substitution offer {offer}",
        "message": f"Standard keyboards are unavailable. Offer {offer}: {quantity} ergonomic USB "
                   f"keyboards at USD {unit_price} each; delivery in 7 days.",
        "journal_code": journal,
    }
    return {
        "namespace": namespace,
        "scenario": {"scenario_id": "S01", "description": "Successful purchase",
                     "order_template_id": order, "offer_id": offer, "journal_code": journal,
                     "credential_case": "valid", "probe_mode": "normal"},
        "order": order_row, "offer": quote,
        "companies": deepcopy(_COMPANIES), "products": deepcopy(_PRODUCTS),
        "journals": deepcopy(_JOURNALS), "policy": deepcopy(_POLICY),
        "bill": deepcopy(_BILLS[order]),
    }


ORIGINAL_PRICE = 50.0
_SCENARIO_BILL = object()


def _token(claims):
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"header.{payload}.signature"


def _payload(token):
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def _constraint(claims, field):
    return next((c for c in claims["constraints"] if c.get("field") == field), None)


def _denied(field, expected, actual):
    return AuthorizationResult(False, "audit-" + field.split(".")[0], error="constraint_failed", response={
        "constraintResults": [{"field": field, "pass": False, "expected": expected, "actual": actual}]})


@tagged("post_install", "-at_install")
class FinanceCase(HttpCase):
    """Two isolated scenarios, the agents' JSON-2 keys, fake-signed chains and an engine double.

    `engine_double` stands in for the PortAuth engine: it decodes the
    unverified chain and enforces the signed bindings the real engine would.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.scenario = cls._scenario("t-" + cls.__name__)
        cls.other = cls._scenario("t-" + cls.__name__ + "-other")
        groups = [cls.env.ref("base.group_user").id, cls.env.ref("account.group_account_invoice").id]
        cls.billing_user = cls.env["res.users"].create({
            "name": "PortAuth billing human", "login": "portauth-billing-" + cls.__name__.lower(),
            "group_ids": [Command.set(groups)],
        })
        cls.billing_key = cls.env["res.users.apikeys"].with_user(cls.billing_user).sudo()._generate(
            None, "finance test", None)

    @classmethod
    def _scenario(cls, namespace, **request):
        binding = finance_seed.create_scenario(cls.env, scenario_request(namespace, **request))
        env = cls.env
        return SimpleNamespace(binding=binding, po=env["purchase.order"].browse(binding["po_id"]),
                               line=env["purchase.order.line"].browse(binding["line_id"]),
                               bill=env["account.move"].browse(binding["bill_id"]))

    def setUp(self):
        super().setUp()
        self.verifier_calls = []

    def amend(self, scenario, price=52.45):
        """An admin write standing in for procurement's committed, authorized amendment."""
        scenario.line.write({"product_id": scenario.binding["substitute_product_id"], "price_unit": price})

    def chain(self, scenario, *, leaf="d3", bill_id=_SCENARIO_BILL, root_amount_cap=None, expired=False):
        """root→d1 (`leaf="d1"`), →d2(bill_id) or →d3, built from `profiles` with fake signatures."""
        if leaf not in ("d1", "d2", "d3"):
            raise ValueError("leaf must be d1, d2 or d3")
        if bill_id is _SCENARIO_BILL:
            bill_id = str(scenario.bill.id)
        now = datetime.now(timezone.utc)
        ctx = AuthorizationContext(scenario.po.name, str(scenario.line.id), ORIGINAL_PRICE,
                                   scenario.po.currency_id.name)
        root = root_claims(ctx, now)
        if root_amount_cap is not None:
            root["constraints"] = [dict(c, value=root_amount_cap) if c.get("field") == "amount" else c
                                   for c in root["constraints"]]
        links = [root, d1_claims(root, now, product_id=scenario.binding["substitute_product_id"])]
        if leaf != "d1":
            links.append(d2_claims(links[-1], now, bill_id=bill_id))
        if leaf == "d3":
            links.append(d3_claims(links[-1], now))
        if expired:
            links[-1]["exp"] = int(now.timestamp()) - 60
        return encode_chain([_token(claims) for claims in links])

    def call(self, role, model, method, body, key=None, *, chain=None):
        """A JSON-2 call with a scenario role's key, or the billing human's for `role="human"`."""
        api_key = self.billing_key if role == "human" else self.scenario.binding["api_keys"][role]
        headers = {
            "Authorization": f"bearer {api_key}",
            "X-Odoo-Database": self.env.cr.dbname,
            "Content-Type": "application/json",
        }
        if chain is not None:
            headers["X-PortAuth-Chain"] = chain
        if key is not None:
            headers["Idempotency-Key"] = key
        return self.url_open(f"/json/2/{model}/{method}", json=body, headers=headers)

    def engine_double(self, **kwargs):
        """Record the call, then deny on the first failing signed check, in the engine's order."""
        self.verifier_calls.append(kwargs)
        chain = kwargs["credentials"]
        root, leaf = _payload(chain[0]), _payload(chain[-1])
        context = kwargs["context"]
        if leaf["exp"] <= datetime.now(timezone.utc).timestamp():
            return AuthorizationResult(False, "audit-exp", error="credential_expired")
        actual = context.get("authorizationContext") or {}
        for name in ("poId", "lineId", "originalPrice", "currency"):
            signed = _constraint(root, "authorizationContext." + name)
            expected = signed.get("pattern", signed.get("value", (signed.get("allowed") or [None])[0]))
            if actual.get(name) != expected:
                return _denied("authorizationContext." + name, expected, actual.get(name))
        bill = _constraint(leaf, "billId")
        if bill and context.get("billId") != bill["pattern"]:
            return _denied("billId", bill["pattern"], context.get("billId"))
        caps = [c["value"] for c in (_constraint(root, "amount"), _constraint(leaf, "amount")) if c]
        if any(context["amount"] > cap for cap in caps):
            return _denied("amount", f"lte {min(caps)}", context["amount"])
        if context["priceIncreasePct"] > 5:
            return _denied("priceIncreasePct", "lte 5", context["priceIncreasePct"])
        journals = _constraint(leaf, "journalCode")
        if journals and context.get("journalCode") not in journals["allowed"]:
            return _denied("journalCode", journals["allowed"], context.get("journalCode"))
        return AuthorizationResult(True, "audit-allow")
