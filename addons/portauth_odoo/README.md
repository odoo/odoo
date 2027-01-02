# PortAuth Odoo

An Odoo addon that checks delegated PortAuth credentials before selected AI-agent
operations. The addon is installed in Odoo; PortAuth issuer and verifier
services run separately and must be reachable from the Odoo server.

## Requirements

- Odoo master (currently the 20.2 development series); validate against the exact target revision before deployment.
- The Python packages `PyJWT[crypto]` and `cryptography`.
- A configured PortAuth issuer and verifier, with public signing keys
  registered at the verifier.
- An API credential chain sent in `X-PortAuth-Chain` and an
  `Idempotency-Key` on protected agent requests.

Configure `PORTAUTH_ENGINE_URL` and `PORTAUTH_ISSUER_URL` for the Odoo server.
The defaults are `http://portauth-engine:3200` and
`http://portauth-issuer:3100`, suitable for a container network using those
service names. Keep issuer signing keys outside Odoo and outside the repository.

## Protected operations

Agent users are assigned to the **PortAuth Agent** group and linked to a
PortAuth principal by an administrator. Human users keep the ordinary Odoo
workflow. Agent writes to purchase-order lines, vendor-bill posting, and vendor
payment registration are checked against the verifier before the business
operation runs. Unsupported financial write paths are refused for agents.
Other model writes remain governed by Odoo access rights and are not a general
PortAuth boundary.

The purchase-order guard supports one existing line on a draft RFQ. Product
substitution requires the exact Odoo product ID to be bound in the delegated
credential. Bill and payment checks derive the product binding from the
purchase line connected to the bill.

## Standalone packaging

The `portauth_chain` Python helpers used by the addon are included in this
module, so an Odoo installation does not need another repository on its Python
path. These helpers only prepare context and parse credential claims; the
separate PortAuth verifier remains responsible for signature and policy checks.

The authorization engine and credential issuer are separate services and are
not included in this addon. Deploy and configure those services separately;
this module only sends derived Odoo context and credential chains to them.

## Tests

Run the addon tests against a disposable database with:

```bash
./odoo-bin --addons-path=addons -d portauth_test -i portauth_odoo --test-enable --test-tags /portauth_odoo --stop-after-init
```

The tests use verifier doubles for deterministic policy checks; the separate
capstone acceptance environment also exercises the live PortAuth services.
