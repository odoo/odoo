# MG-MMS 19 engineering instructions

## Current product and scope

MAJESTIC GLOBAL SHIPPING — MG-MMS 19. The controlling brief is the maritime
specification dated 2026-12-02. MG-SP00 (assessment) and MG-SP01
(maritime foundation) and MG-SP02 governance form the retained baseline. The delivered
slice is MG-SP04 (native chartering fixtures and versioned voyage estimation),
verified on Community19 with 225 clean / 225 upgrade / 255 mixed methods, native UI and CI.
MG-SP05 is next: refine voyage/report requirement IDs before creating new models;
preserve all SP00–SP04 models, workflows, approvals and operational identities. Later phases remain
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

## SP04 commercial invariants

- Bind one existing native Sales quotation to each fixture; Sales alone creates invoices.
- Native confirmation, raw state writes, line edits and billing must enforce the same source authority.
- Fixed fixtures and approved estimates retain their terms. Revised forecasts/scenarios create linked versions.
- TCE requires an explicit dated company methodology, not a seeded financial policy.
- Stored FX inputs preserve historical results; actuals read accessible posted native analytic entries in company currency.
- Multi-vessel source scope intersects CRM, Sales, snapshots, child records and private evidence.
- Post-fix downpayments and in-place financial reapproval are not delivered; fail closed.

- Native standard-model overrides must preserve JSON-2 keyword signatures (`write(self, vals)` for CRM/Sales/attachments). Custom approval sources retain their documented typed interface.


## SP05 increment 01

Development has started; see `docs/sp05_increment01.md`. Preserve existing voyage and noon report IDs, approval authority, company/vessel restrictions and the SP04 common-code baseline. The new increment is unverified until actual CI results exist. Do not claim SP05 complete; implement independent port/leg clocks and versioned readiness/forecast/closure evidence in follow-up increments. No production deployment.
