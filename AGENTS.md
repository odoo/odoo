# MG-MMS 19 engineering instructions

## Current product and scope

MAJESTIC GLOBAL SHIPPING — MG-MMS 19. The controlling brief is the maritime
specification dated 2026-12-02. MG-SP00 (assessment) and MG-SP01
(maritime foundation) and MG-SP02 governance form the retained baseline. The active
slice is MG-SP03 (Vessel360 and versioned ownership/responsibility agreements). Later phases remain
tracked requirements, not installed placeholder addons. Existing logistics and
land addons are preserved for data compatibility but are outside the new suite.

## Repository and runtime

- Work on a feature branch; preserve existing local code and XML IDs.
- Custom addons live in `custom_addons/`; do not edit Odoo runtime code under
  `odoo/` or vendor applications under `addons/`.
- Inspect actual Odoo 19 source before using model/field/method identifiers.
- Enterprise source and Odoo.sh access are not present in the supplied checkout.
  Never label Community test evidence as Enterprise/Odoo.sh verification.
- Keep optional Enterprise bridges separate and verify licensed source before
  implementing their hooks. Never copy proprietary Enterprise source here.

## Implementation

- Reuse `mg.vessel`, `mg.voyage`, `mg.location`, `mg.company.mixin` and the existing
  shared approval/audit modules when applicable; use `_inherit` to extend them.
- Standard Odoo is authoritative for companies, contacts, currencies, products,
  units, accounting, inventory, employees and maintenance.
- Required company boundaries, global rules and `check_company` relations must
  be enforced on the server. Guard workflow fields and context defaults.
- No hardcoded legal entities, ships, accounting codes, currencies, monetary
  authority limits or regulatory applicability claims in production data.
- Approval/role UI visibility never substitutes for authorization. Do not add
  broad `sudo()`; document any narrowly scoped necessary elevation.
- Use native row locks and shared-row revisions where child-only writes require
  protection against stale concurrent snapshots. Never maintain a second ledger.
- No external effects or production connections are needed for these phases.
- SP02 approval snapshots and decisions are append-only evidence. A legacy
  approved state without a versioned request does not manufacture prior approval.
  Reapproval must preserve an ongoing voyage's operational state.
- Vessel restrictions intersect native company rules globally. Additional HR,
  maintenance or operations groups must not widen assigned-vessel access.
- Delegation is dated, scoped and independently activated; one actual actor
  cannot occupy multiple quorum seats or approve their own submission.

- Activated vessel agreements are immutable contract versions. Create an approved
  amendment; never reset activated terms into a mutable draft. Date resolution
  must fail closed on missing, ambiguous or hidden competing responsibilities.
- Multi-vessel agreements require all covered vessels, including archived ones.
  Bound uploaded evidence is frozen permanently on submission; URL evidence is
  not accepted as immutable document bytes.

## Verification and documentation

- Critical behavior requires Odoo TransactionCase/HttpCase tests as appropriate.
- Run clean install, module upgrade and security tests; syntax checks alone do
  not establish correctness. Root coordinates shared test database use.
- Preserve IDs and test upgrade behavior from the previous addons.
- Use the exact statuses: Not Implemented; In Progress; Blocked;
  Implemented — Not Verified; Verified; Accepted. Accepted requires owner UAT.
- Update numbered docs, requirement IDs, decisions, backlog and release evidence.
- Do not claim future screens, APIs, offline behavior or benchmarks are implemented.
- No production deployment, production data, license decisions or provider
  credentials are authorized by routine implementation work.
