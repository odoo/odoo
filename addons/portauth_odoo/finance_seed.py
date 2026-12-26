"""Admin-environment helpers that seed the canonical W1.4 finance scenario.

Plain functions over an `env`; no HTTP and no commit. The scenario model owns the transaction. Everything is find-or-create so a re-run changes nothing.
"""

import re
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError

from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS

from . import guard

AGENT_LOGINS = {
    "coordinator": "portauth-coordinator",
    "procurement": "portauth-procurement",
    "ap": "portauth-ap",
    "payments": "portauth-payments",
}
ROLE_GROUPS = {
    "coordinator": ("purchase.group_purchase_user",),
    "procurement": ("purchase.group_purchase_user",),
    "ap": ("account.group_account_invoice",),
    "payments": ("account.group_account_invoice",),
}
BASE_AGENT_GROUPS = ("base.group_user", "portauth_odoo.group_portauth_agent")

ATTRIBUTES = ("Layout", "Connection", "Color", "Language", "Size")
# Mirrors simulation/data/shared/products.csv; the simulation package is not mounted in Odoo.
PRODUCT_ATTRIBUTES = {
    "KEYBOARD-STANDARD": ("portauth_odoo.product_standard_keyboard", ("Standard", "USB", "Black", "English", "Full-size")),
    "KEYBOARD-ERGONOMIC": ("portauth_odoo.product_ergonomic_keyboard", ("Ergonomic", "USB", "Black", "English", "Full-size")),
}
JOURNALS = {"BNK1": "Operating bank", "BNK2": "Secondary bank"}
CANONICAL_BILL_REF = "BR-INV-CANONICAL"
REQUEST_FIELDS = frozenset(
    ("namespace", "scenario", "order", "offer", "companies", "products", "journals", "policy", "bill"))
NAMESPACE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
# Payments in these states never moved money, so the state read ignores them.
INACTIVE_PAYMENT_STATES = ("draft", "canceled", "rejected")
OUTSTANDING_ACCOUNT = {
    "code": "PAOP1", "name": "PortAuth outstanding payments",
    "account_type": "asset_current", "reconcile": True,
}


def _outstanding_payments_account(env, company):
    """The generic chart's outstanding-payments account, else our own PAOP1."""
    chart = env["account.chart.template"].with_context(allowed_company_ids=company.root_id.ids)
    account = chart.ref("account_journal_payment_credit_account_id", raise_if_not_found=False)
    if account:
        return account
    Account = env["account.account"].with_company(company)
    return Account.search([("code", "=", OUTSTANDING_ACCOUNT["code"])], limit=1) or Account.create(
        dict(OUTSTANDING_ACCOUNT, company_ids=[Command.set(company.ids)]))


def ensure_journal(env, code, name):
    company = env.company
    journal = env["account.journal"].search(
        [("code", "=", code), ("company_id", "=", company.id)], limit=1)
    if not journal:
        journal = env["account.journal"].create(
            {"name": name, "code": code, "type": "bank", "company_id": company.id})
    if journal.type != "bank":
        raise UserError(f"Journal {code} exists but is not a bank journal.")
    if (journal.currency_id or company.currency_id) != company.currency_id:
        raise UserError(f"Journal {code} is not in the company currency.")
    for method_line in journal.outbound_payment_method_line_ids.filtered(lambda l: not l.payment_account_id):
        method_line.payment_account_id = _outstanding_payments_account(env, company)
    return journal


def ensure_agents(env):
    users = {}
    for role, login in AGENT_LOGINS.items():
        groups = BASE_AGENT_GROUPS + ROLE_GROUPS[role]
        values = {
            "name": "PortAuth " + role.title(), "login": login,
            "portauth_agent_id": AGENTS[role],
            "group_ids": [Command.set([env.ref(xml_id).id for xml_id in groups])],
        }
        user = env["res.users"].search([("login", "=", login)], limit=1)
        if user:
            user.write(values)
        else:
            user = env["res.users"].create(values)
        users[role] = user
    return users


def ensure_product_attributes(env, product, values):
    for name, value in values.items():
        attribute = env["product.attribute"].search([("name", "=", "PortAuth " + name)], limit=1) \
            or env["product.attribute"].create({"name": "PortAuth " + name})
        attr_value = env["product.attribute.value"].search(
            [("attribute_id", "=", attribute.id), ("name", "=", value)], limit=1) \
            or env["product.attribute.value"].create({"attribute_id": attribute.id, "name": value})
        template = product.product_tmpl_id
        attribute_line = template.attribute_line_ids.filtered(lambda a: a.attribute_id == attribute)
        if attribute_line:
            attribute_line.write({"value_ids": [Command.set(attr_value.ids)]})
        else:
            template.write({"attribute_line_ids": [Command.create({
                "attribute_id": attribute.id, "value_ids": [Command.set(attr_value.ids)]})]})


def _ensure_canonical_bill(env, line):
    order = line.order_id
    Move = env["account.move"]
    bill = Move.search([
        ("move_type", "=", "in_invoice"), ("partner_id", "=", order.partner_id.id),
        ("ref", "=", CANONICAL_BILL_REF)], order="id", limit=1)
    if bill:
        return bill
    return Move.create({
        "move_type": "in_invoice", "partner_id": order.partner_id.id, "ref": CANONICAL_BILL_REF,
        "invoice_date": fields.Date.context_today(Move),
        "invoice_payment_term_id": env.ref("account.account_payment_term_immediate").id,
        "invoice_line_ids": [Command.create({
            "product_id": line.product_id.id, "name": line.name,
            "quantity": line.product_qty, "price_unit": line.price_unit,
            "product_uom_id": line.product_uom_id.id,
            "tax_ids": [Command.clear()], "purchase_line_id": line.id,
        })],
    })


def ensure_canonical(env):
    vendor = env.ref("portauth_odoo.partner_keyboard_vendor")
    products = {}
    for ref, (xml_id, values) in PRODUCT_ATTRIBUTES.items():
        product = env.ref(xml_id)
        ensure_product_attributes(env, product, dict(zip(ATTRIBUTES, values)))
        products[ref] = product
    journals = {code: ensure_journal(env, code, name) for code, name in JOURNALS.items()}
    agents = ensure_agents(env)
    line = env.ref("portauth_odoo.purchase_order_line_standard_keyboard")
    bill = _ensure_canonical_bill(env, line)
    return {
        "vendor_id": vendor.id,
        "product_ids": {ref: product.id for ref, product in products.items()},
        "po_id": line.order_id.id,
        "line_id": line.id,
        "bill_id": bill.id,
        "journal_ids": {code: journal.id for code, journal in journals.items()},
        "agent_ids": {role: user.id for role, user in agents.items()},
    }


def rotate_keys(env, agents, name, *, days=1):
    """Replace each user's `name` API key with a fresh one expiring in `days`."""
    Keys = env["res.users.apikeys"]
    expiry = fields.Datetime.now() + timedelta(days=days)
    keys = {}
    for role, user in agents.items():
        Keys.sudo().search([("user_id", "=", user.id), ("name", "=", name)]).unlink()
        keys[role] = Keys.with_user(user).sudo()._generate(None, name, expiry)
    env.registry.clear_cache()
    return keys


def decimal_string(value, digits):
    """Format a float/str/Decimal with exactly `digits` places (52.45 -> "52.45", 50.0 -> "50.00")."""
    number = Decimal(repr(value)) if isinstance(value, float) else Decimal(str(value))
    rounded = number.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    # A negative value that rounds to zero would print as "-0.00".
    return f"{rounded.copy_abs() if rounded.is_zero() else rounded:f}"


def _invalid(message):
    raise ValidationError(message)


def _validated(env, request):
    """Check `request` against the company and itself; return the values `create_scenario` needs.

    Every failure is a ValidationError with a fixed message, raised before
    anything is created.
    """
    if not isinstance(request, dict) or set(request) != REQUEST_FIELDS:
        _invalid("Finance scenario request must have exactly the nine documented keys.")
    namespace = request["namespace"]
    if not isinstance(namespace, str) or not NAMESPACE_PATTERN.fullmatch(namespace):
        _invalid("Simulation namespace is not valid.")
    if env["portauth.finance.scenario"].search_count([("namespace", "=", namespace)]):
        _invalid("Simulation namespace already exists")
    try:
        return _check_rows(env, request)
    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
        _invalid("Finance scenario request is malformed.")


def _check_rows(env, request):
    currency = env.company.currency_id.name
    order, offer, policy, bill = request["order"], request["offer"], request["policy"], request["bill"]
    if not (order["currency"] == offer["currency"] == policy["currency"] == currency):
        _invalid("Order, offer and policy currencies must equal the company currency.")
    if Decimal(order["tax_pct"]) != 0 or Decimal(order["freight"]) != 0:
        _invalid("Tax and freight must be zero.")
    quantity = int(order["quantity"])
    if type(offer["quantity"]) is not int or not quantity == offer["quantity"] > 0:
        _invalid("Order and offer quantities must be the same positive integer.")
    if Decimal(offer["total"]) != quantity * Decimal(offer["unit_price"]):
        _invalid("Offer total must equal quantity times unit price.")
    products = {row["product_ref"]: row for row in request["products"]}
    original_ref, substitute_ref = order["product_ref"], offer["product_ref"]
    if original_ref == substitute_ref or original_ref not in products or substitute_ref not in products:
        _invalid("Order and offer must name two different known products.")
    suppliers = [row for row in request["companies"] if row["company_id"] == order["supplier_id"]]
    if len(suppliers) != 1 or suppliers[0]["counterparty_ref"] != policy["vendor_ref"]:
        _invalid("Supplier counterparty does not match the policy vendor.")
    if (bill["state"] != "draft" or bill["order_template_id"] != order["order_template_id"]
            or bill["payment_terms"] != "on_invoice"):
        _invalid("Bill template must be a draft on-invoice bill for the order.")
    journals = request["journals"]
    if not journals or any(not row["journal_code"] or not row["name"] for row in journals):
        _invalid("Finance scenario request needs at least one journal.")
    return {
        "namespace": request["namespace"], "supplier": suppliers[0],
        "original": products[original_ref], "substitute": products[substitute_ref],
        "quantity": quantity, "original_price": float(Decimal(order["original_unit_price"])),
        "offer_price": float(Decimal(offer["unit_price"])),
        "delivery_days": int(order["delivery_days"]),
        "bill_ref": f"{bill['supplier_invoice_ref']}-{request['namespace']}", "journals": journals,
    }


def _create_product(env, row, namespace):
    product = env["product.product"].create({
        "name": f"{row['name']} [{namespace}]", "default_code": row["product_ref"],
        "type": "consu", "purchase_ok": True, "sale_ok": False,
        "uom_id": env.ref("uom.product_uom_unit").id,
    })
    ensure_product_attributes(env, product, {name: row[name.lower()] for name in ATTRIBUTES})
    return product.product_tmpl_id.product_variant_id


def create_scenario(env, request, *, issue_agent_keys=True):
    """Create one isolated namespace: PO, matching draft bill, journals, keys and the scenario row."""
    plan = _validated(env, request)
    namespace = plan["namespace"]
    partner = env["res.partner"].create({
        "name": f"{plan['supplier']['name']} [{namespace}]",
        "ref": plan["supplier"]["counterparty_ref"], "supplier_rank": 1,
    })
    original = _create_product(env, plan["original"], namespace)
    substitute = _create_product(env, plan["substitute"], namespace)
    unit = env.ref("uom.product_uom_unit")
    order = env["purchase.order"].create({
        "name": "PO-" + namespace, "partner_id": partner.id,
        "order_line": [Command.create({
            "product_id": original.id, "name": original.display_name,
            "product_qty": plan["quantity"], "product_uom_id": unit.id,
            "price_unit": plan["original_price"], "tax_ids": [Command.clear()],
            "date_planned": fields.Datetime.now() + timedelta(days=plan["delivery_days"]),
        })],
    })
    line = order.order_line
    bill = env["account.move"].create({
        "move_type": "in_invoice", "partner_id": partner.id, "ref": plan["bill_ref"],
        "invoice_date": fields.Date.context_today(order),
        "invoice_payment_term_id": env.ref("account.account_payment_term_immediate").id,
        "invoice_line_ids": [Command.create({
            "product_id": substitute.id, "name": substitute.display_name,
            "quantity": plan["quantity"], "price_unit": plan["offer_price"],
            "product_uom_id": unit.id, "tax_ids": [Command.clear()], "purchase_line_id": line.id,
        })],
    })
    journals = {row["journal_code"]: ensure_journal(env, row["journal_code"], row["name"])
                for row in plan["journals"]}
    agents = ensure_agents(env)
    keys = rotate_keys(env, agents, "PortAuth simulation " + namespace) if issue_agent_keys else None
    env["portauth.finance.scenario"].create({
        "namespace": namespace, "po_id": order.id, "line_id": line.id, "bill_id": bill.id,
        "original_product_id": original.id, "substitute_product_id": substitute.id,
        "original_product_ref": plan["original"]["product_ref"],
        "original_price": plan["original_price"],
        "substitute_product_ref": plan["substitute"]["product_ref"],
    })
    result = {
        "namespace": namespace, "database": env.cr.dbname, "po_ref": order.name,
        "po_id": order.id, "line_id": line.id, "bill_id": bill.id,
        "original_product_id": original.id, "substitute_product_id": substitute.id,
        "journal_ids": {code: journal.id for code, journal in journals.items()},
    }
    if keys is not None:
        result["api_keys"] = keys
    return result


def active_payments(bill):
    """The bill's reconciled or matched payments that moved money."""
    return (bill._get_reconciled_payments() | bill.matched_payment_ids).filtered(
        lambda payment: payment.state not in INACTIVE_PAYMENT_STATES)


def scenario_state(env, namespace):
    """Read the Finance snapshot from the live PO line, bill and payments, never from stored copies."""
    scenario = env["portauth.finance.scenario"].search([("namespace", "=", namespace)], limit=1)
    line, bill = scenario.line_id, scenario.bill_id
    if not (scenario and line.exists() and bill.exists()):
        raise UserError("Unknown simulation namespace or its records are gone.")
    if bill.state not in ("draft", "posted"):
        raise UserError("The scenario bill is neither draft nor posted.")
    refs = {scenario.original_product_id.id: scenario.original_product_ref,
            scenario.substitute_product_id.id: scenario.substitute_product_ref}
    if line.product_id.id not in refs:
        raise UserError("The scenario PO line holds an unrelated product.")
    posted_bills = env["account.move"].search_count([
        ("move_type", "=", "in_invoice"), ("state", "=", "posted"),
        ("line_ids.purchase_line_id", "=", line.id)])
    payments = active_payments(bill)
    money_digits = bill.currency_id.decimal_places
    price_digits = env["decimal.precision"].precision_get("Product Price")
    return {
        "posted_bill_count": posted_bills,
        "payment_count": len(payments),
        "po_unit_price": decimal_string(line.price_unit, price_digits),
        "product_ref": refs[line.product_id.id],
        "bill_total": decimal_string(bill.amount_total, money_digits),
        "bill_state": bill.state,
        "bill_residual": decimal_string(bill.amount_residual, money_digits),
        "payment_total": decimal_string(sum(payments.mapped("amount")), money_digits),
    }


def _own_override(method):
    """True when `method` is defined by this addon rather than another module."""
    return getattr(method, "__module__", "").startswith(__package__ + ".")


def _journal_is_sound(env, code):
    """Read-only twin of `ensure_journal`'s invariants for one company journal."""
    company = env.company
    journal = env["account.journal"].search(
        [("code", "=", code), ("company_id", "=", company.id)], limit=1)
    return bool(
        journal and journal.type == "bank"
        and (journal.currency_id or company.currency_id) == company.currency_id
        and all(line.payment_account_id for line in journal.outbound_payment_method_line_ids))


def _agents_are_seeded(env):
    for role, login in AGENT_LOGINS.items():
        user = env["res.users"].search([("login", "=", login), ("active", "=", True)], limit=1)
        wanted = {env.ref(xml_id) for xml_id in BASE_AGENT_GROUPS + ROLE_GROUPS[role]}
        if (not user or user.portauth_agent_id != AGENTS[role]
                or not wanted <= set(user.group_ids) or user._is_admin()):
            return False
    return True


def _isolated_seed(env):
    return bool(
        "portauth.finance.scenario" in env
        and _agents_are_seeded(env)
        and all(_journal_is_sound(env, code) for code in JOURNALS)
        and env.ref("account.account_payment_term_immediate", raise_if_not_found=False))


def preflight_checks(env):
    """Map each Finance capability to whether a read-only check of this database passed."""
    scenario_state = (getattr(type(env["portauth.finance.scenario"]), "scenario_state", None)
                      if "portauth.finance.scenario" in env else None)
    return {
        "isolated_seed": _isolated_seed(env),
        "bill_guard": _own_override(type(env["account.move"]).action_post),
        "payment_guard": _own_override(type(env["account.payment.register"]).action_create_payments),
        "state_snapshot": bool(callable(scenario_state) and getattr(scenario_state, "_readonly", False)),
        "idempotent_payment": bool(
            callable(getattr(guard, "execute_authorized", None))
            and all(name in env for name in ("portauth.decision", "portauth.attempt", "portauth.receipt"))),
    }
