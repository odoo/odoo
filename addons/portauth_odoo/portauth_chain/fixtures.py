"""The valid buyer chain and the deny fixtures that must each be rejected for one reason."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from odoo.addons.portauth_odoo.portauth_chain.keys import KEY_NAMES, KeyConfigError, load_private_jwk
from odoo.addons.portauth_odoo.portauth_chain.profiles import (
    AGENTS,
    DEMO_CONTEXT,
    AuthorizationContext,
    d1_claims,
    d2_claims,
    d3_claims,
    new_credential_id,
    request_context,
    root_claims,
)
from odoo.addons.portauth_odoo.portauth_chain.tokens import decode_unverified, sign

Signers = Mapping[str, dict[str, Any]]
Claims = dict[str, Any]

# Key that signs each link: the root's issuer, then the agent that holds the parent.
LINK_SIGNERS = ("buyer_issuer", "coordinator", "procurement", "ap")
CONTEXT_FIELDS = (
    "authorizationContext.poId",
    "authorizationContext.lineId",
    "authorizationContext.originalPrice",
    "authorizationContext.currency",
)
ROOT, D1, D2, D3 = range(4)


def chain_claims(ctx: AuthorizationContext, now: datetime, root: Optional[Claims] = None, *,
                 bill_id: Optional[str] = None, product_id: int | str = 1) -> list[Claims]:
    """With `bill_id`, d2 (and so d3) binds payment to that one bill; needs Person 2's `d2_claims(..., bill_id=)`."""
    root = root if root is not None else root_claims(ctx, now)
    d1 = d1_claims(root, now, product_id=product_id)
    d2 = d2_claims(d1, now) if bill_id is None else d2_claims(d1, now, bill_id=bill_id)
    return [root, d1, d2, d3_claims(d2, now)]


def sign_chain(claims: list[Claims], signers: Signers) -> list[str]:
    return [sign(link, signers[name]) for link, name in zip(claims, LINK_SIGNERS)]


def build_valid_chain(
    signers: Signers,
    ctx: AuthorizationContext,
    now: datetime,
    root_token: Optional[str] = None,
    *,
    bill_id: Optional[str] = None,
    product_id: int | str = 1,
) -> list[str]:
    """Root plus d1–d3. Pass `root_token` to delegate from a root the live issuer signed."""
    if root_token is None:
        return sign_chain(chain_claims(ctx, now, bill_id=bill_id, product_id=product_id), signers)
    claims = chain_claims(ctx, now, root=decode_unverified(root_token), bill_id=bill_id, product_id=product_id)
    return [root_token, *sign_chain(claims, signers)[1:]]


def payment_context(ctx: AuthorizationContext, *, product_id: int | str = 1) -> dict[str, Any]:
    """A payment the valid chain permits, so each deny fixture fails only for its own reason."""
    return request_context(
        ctx, "vendor_payment:register", vendorRef="V-VENDOR", amount=7000.0, priceIncreasePct=4.9,
        productId=str(product_id), journalCode="BNK1"
    )


# Builds a chain from signers, context, time, optional root token and keyword `bill_id`;
# with a live root token it reuses that root, because PortAuth treats a root its issuer
# never stored as revoked.
Builder = Callable[..., list[str]]


@dataclass(frozen=True)
class DenyFixture:
    name: str
    proves: str
    expected_error: str
    build: Builder
    expected_constraint: Optional[str] = None


def _start(ctx: AuthorizationContext, now: datetime, root_token: Optional[str],
           bill_id: Optional[str] = None, product_id: int | str = 1) -> list[Claims]:
    return chain_claims(ctx, now, root=decode_unverified(root_token) if root_token else None,
                        bill_id=bill_id, product_id=product_id)


def _finish(claims: list[Claims], signers: Signers, root_token: Optional[str]) -> list[str]:
    tokens = sign_chain(claims, signers)
    if root_token and claims[ROOT] == decode_unverified(root_token):
        tokens[ROOT] = root_token
    return tokens


def _mutating(mutate: Callable[[list[Claims], datetime], None]) -> Builder:
    def build(signers: Signers, ctx: AuthorizationContext, now: datetime, root_token: Optional[str] = None, *,
              bill_id: Optional[str] = None, product_id: int | str = 1) -> list[str]:
        claims = _start(ctx, now, root_token, bill_id, product_id)
        mutate(claims, now)
        return _finish(claims, signers, root_token)

    return build


def _constraint(link: Claims, field: str) -> dict[str, Any]:
    return next(c for c in link["constraints"] if c.get("field") == field)


def _add_permission(claims: list[Claims], now: datetime) -> None:
    claims[D3]["permissions"].append("purchase_order:write_line")


def _raise_amount_cap(claims: list[Claims], now: datetime) -> None:
    _constraint(claims[D2], "amount")["value"] = 15000


def _add_vendor(claims: list[Claims], now: datetime) -> None:
    _constraint(claims[D1], "vendorRef")["allowed"].append("V-OTHER")


def _drop_constraint(claims: list[Claims], now: datetime) -> None:
    claims[D2]["constraints"] = [c for c in claims[D2]["constraints"] if c["field"] != "priceIncreasePct"]


def _change_po(claims: list[Claims], now: datetime) -> None:
    _constraint(claims[D1], "authorizationContext.poId")["pattern"] = "P00002"


def _change_original_price(claims: list[Claims], now: datetime) -> None:
    _constraint(claims[D2], "authorizationContext.originalPrice")["value"] = 1100.0


def _expire_leaf(claims: list[Claims], now: datetime) -> None:
    claims[D3].update(iat=int((now - timedelta(minutes=2)).timestamp()),
                      nbf=int((now - timedelta(minutes=2)).timestamp()),
                      exp=int((now - timedelta(minutes=1)).timestamp()))


def _wrong_audience(claims: list[Claims], now: datetime) -> None:
    claims[ROOT]["aud"] = "urn:portauth:receiver:unknown"


def _wrong_vendor(signers: Signers, ctx: AuthorizationContext, now: datetime,
                 root_token: Optional[str] = None, *, bill_id: Optional[str] = None,
                 product_id: int | str = 1) -> list[str]:
    claims = _start(ctx, now, root_token, bill_id, product_id)
    # A live root's signature belongs to the issuer service, not the local
    # fixture signer. The smoke runner issues a wrong-vendor root through that
    # service; only create descendants here when a live root was supplied.
    first_link = 1 if root_token else 0
    for link in claims[first_link:]:
        _constraint(link, "vendorRef")["allowed"] = ["V-OTHER"]
    return _finish(claims, signers, root_token)


def _break_link(claims: list[Claims], now: datetime) -> None:
    claims[D2]["delegatedFrom"] = new_credential_id()


def _oversize(claims: list[Claims], now: datetime) -> None:
    _constraint(claims[D3], "vendorRef")["denied"] = [f"V-BLOCKED-{i:05d}" for i in range(1500)]


def _unsupported_constraint(claims: list[Claims], now: datetime) -> None:
    claims[D3]["constraints"].append({"type": "GeoFenceConstraint", "field": "geo"})


def _bad_signature(signers: Signers, ctx: AuthorizationContext, now: datetime, root_token: Optional[str] = None, *,
                   bill_id: Optional[str] = None, product_id: int | str = 1) -> list[str]:
    claims = _start(ctx, now, root_token, bill_id, product_id)
    tokens = _finish(claims, signers, root_token)
    impostor = dict(signers["procurement"], kid=signers["coordinator"]["kid"])
    tokens[D1] = sign(claims[D1], impostor)
    return tokens


def _malformed(signers: Signers, ctx: AuthorizationContext, now: datetime, root_token: Optional[str] = None, *,
               bill_id: Optional[str] = None, product_id: int | str = 1) -> list[str]:
    tokens = build_valid_chain(signers, ctx, now, root_token, bill_id=bill_id, product_id=product_id)
    tokens[D2] = "not-a-jwt"
    return tokens


DENY_FIXTURES: tuple[DenyFixture, ...] = (
    DenyFixture("widen_added_permission", "Payments cannot grant itself the PO-write right AP never had.",
                "delegation_widened", _mutating(_add_permission)),
    DenyFixture("widen_raised_amount_cap", "AP cannot raise the $12,000 cap it received.",
                "delegation_widened", _mutating(_raise_amount_cap)),
    DenyFixture("widen_added_vendor", "Procurement cannot add a vendor the root did not approve.",
                "delegation_widened", _mutating(_add_vendor)),
    DenyFixture("widen_dropped_constraint", "AP cannot drop the 5% price-increase cap.",
                "delegation_widened", _mutating(_drop_constraint)),
    DenyFixture("widen_changed_po", "A delegate cannot retarget the chain to another purchase order.",
                "delegation_widened", _mutating(_change_po)),
    DenyFixture("widen_changed_original_price", "A delegate cannot rewrite the signed original price.",
                "delegation_widened", _mutating(_change_original_price)),
    DenyFixture("expired", "A leaf past its 30-minute window is refused.",
                "credential_expired", _mutating(_expire_leaf)),
    DenyFixture("wrong_audience", "A root minted for another receiver is refused at the buyer.",
                "audience_mismatch", _mutating(_wrong_audience)),
    DenyFixture("wrong_vendor", "A credential for another vendor is refused at the payment boundary.",
                "constraint_failed", _wrong_vendor, expected_constraint="vendorRef"),
    DenyFixture("broken_link", "A delegation that does not name its parent credential breaks the chain.",
                "delegation_chain_broken", _mutating(_break_link)),
    DenyFixture("bad_signature", "A link signed by the wrong agent's key fails signature verification.",
                "signature_invalid", _bad_signature),
    DenyFixture("malformed", "A link that is not a JWT is refused before any evaluation.",
                "credential_incomplete", _malformed),
    DenyFixture("oversized", "A chain header over 32 KiB is refused at ingress.",
                "chain_too_large", _mutating(_oversize)),
    DenyFixture("unsupported_constraint", "An unknown constraint type fails closed.",
                "constraint_unknown", _mutating(_unsupported_constraint)),
)
# Fixtures that mutate root-level claims and therefore need a freshly signed
# root and delegated chain for the fixture's trust configuration.
ROOT_MUTATING = frozenset({"wrong_audience", "wrong_vendor"})
# Odoo ingress, not the engine, enforces the 32 KiB header limit.
INGRESS_ENFORCED = frozenset({"oversized"})


def write_fixtures(out_dir: Path, signers: Signers, ctx: AuthorizationContext, now: datetime,
                   root_token: Optional[str] = None) -> list[Path]:
    def write(path: Path, proves: str, expected_error: Optional[str], credentials: list[str]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        body = {
            "proves": proves,
            "expectedError": expected_error,
            "presenterId": AGENTS["payments"],
            "requestContext": payment_context(ctx),
            "credentials": credentials,
        }
        path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        return path

    written = [
        write(out_dir / "valid.json", "Root plus three narrowing delegations is accepted.", None,
              build_valid_chain(signers, ctx, now, root_token)),
    ]
    for fixture in DENY_FIXTURES:
        written.append(write(out_dir / "deny" / f"{fixture.name}.json", fixture.proves,
                             fixture.expected_error, fixture.build(signers, ctx, now, root_token)))
    return written


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(".portauth/fixtures"))
    parser.add_argument("--root", type=Path, help="root JWT from issue_root to build the valid chain on")
    args = parser.parse_args(argv)

    try:
        signers = {name: load_private_jwk(name) for name in KEY_NAMES}
    except KeyConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    root_token = args.root.read_text(encoding="utf-8").strip() if args.root else None
    written = write_fixtures(args.out, signers, DEMO_CONTEXT, datetime.now(timezone.utc), root_token)
    print(f"Wrote {len(written)} fixture files to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
