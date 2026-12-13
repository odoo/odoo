# MG-MMS 19 engineering instructions

## Current product and scope

MAJESTIC GLOBAL SHIPPING — MG-MMS19. The controlling maritime brief is dated
2026-12-02. MG-SP00–SP05 are retained; PR6 was repaired and owner-merged into19.0.
The delivered MG-SP06 general-cargo common-code slice is locally Verified:
16-addon clean346/upgrade346 and21-addon mixed377 methods, plus actual source
preservation, physical races and bilingual native workflows. Six remote CI
workflows passed on the frozen application source; exact hashes/runs are in
 document26. No Enterprise/Odoo.sh or owner UAT acceptance is implied.
Preserve all operational IDs, source approvals and immutable evidence. Existing
logistics/land addons remain for compatibility outside the16-addon maritime
profile. Later capabilities remain tracked rather than placeholder addons.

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

## SP05 operational invariants

- Actual departure fixes voyage identity: never return an executed voyage to draft or overwrite its original start.
- Planned reservations use half-open intervals; actual in-progress/suspended execution is exclusive per vessel independently of scheduled dates.
- Full commercial fixture/estimate scope intersects voyage, children, evidence, requests and native file delivery.
- Child planned terms remain in approval snapshots; typed execution facts use a separate shared parent revision. Never trust public context flags.
- Filed daily reports and stored evidence bytes are immutable; corrections append new revisions. UUID retries authorize their source before returning existing IDs.
- Readiness evidence records configured administrative checks; planning snapshots do not reserve money, and administrative close is not full financial closing.

## SP05 branch reconciliation

The user requested repairing PR6 against19.0 before continuing SP06. The target already contains the canonical mg_voyage_control bridge. Do not reactivate the old parallel foundational sp05.py/port_call.py/operations.py schema; retain the target's planned/actual hooks and forward-port useful tests to the bridge. See docs/sp05_pr6_resolution.md. No production merge or deployment is implied.

## MG-SP06 delivered invariants

- Develop general cargo by inheriting retained shipment/line/allocation/hold identities. Customer-carried cargo creates no owned inventory or parallel ledger.
- Preserve genuine SP05 live approval hashes when new optional cargo fields are empty. Planned quantities and filed tally facts are different dimensions; corrections append versions.
- Whole-source shipment scope is derived from the pre-SP06 voyage domain to avoid recursive rules, then intersects voyage/child/history/file access.
- Source quantities are kg on shipment lines, tonnes on voyage allocations; conversions are explicit. Native stock.package.type supplies package classifications only, not customer stock ownership.
- PR6 is merged into19.0 and its applicable CI passed; MG-SP06 continues from that merged baseline.

## Active slice: MG-SP07

Inspect existing mg.voyage.port.call, mg.location, mg.shipment.document and native
Purchase/Accounting/attachments before creating port or document models. Reuse
retained identities. PDA/FDA, controlled document issue and settlement must gain
source/approval/company/vessel guards and real native tests. Do not infer bank
execution from registered payments or legal eBL from a PDF. Optional Enterprise
Documents/Sign hooks remain blocked until licensed source is inspected. SP07 is In Progress on feature/mg-mms19-sp07-port-agency-documents. The suite
now includes mg_port_agency and mg_maritime_documents (18 maritime addons).
Local targeted ORM/PDF checks are recorded in docs/sp07_design.md; complete
clean/upgrade, physical races, source preservation and bilingual browser gates
remain mandatory before Verified. Continue from this source; do not recreate
these models or revive experimental SP05 schemas.
