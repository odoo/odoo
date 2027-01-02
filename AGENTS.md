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

## Delivered SP07 and next slice

SP07 common code is Verified on application6b673901;18-addon fingerprint4b4c78c1.
See docs/sp07_verification.md for exact hashes,393/424 clean/upgrade methods,
four physical races, actual SP06 preservation and bilingual native PDF workflows.
PR10 was owner-merged asa601dc7cc53. SP07 evidence docs are retained as a forward change; no production deployment is authorized by this status.
Keep source-bound evidence current. Preserve native accounting as authoritative;
registered payment is not bank execution and private PDF is not legal eBL.

Next MG-SP08 is developed separately on feature/mg-mms19-sp08-hardening-verification.
Reuse immutable filed port events and real fixed fixtures. Explicit contractual
calendars/rates/notice/exceptions are mandatory; no seeded financial or legal
policy. Calculations alone never create or recognize claims in Accounting.
Do not classify SP08 as Verified before actual native security/workflow tests.


## Active MG-SP08 invariants

Develop mg_laytime_claims on the isolated feature branch. Keep SP07 source
fingerprint/evidence historical; never relabel it as validation of SP08 changes.
Use actual fixed fixtures and immutable filed port events. Contract terms must
be explicitly confirmed; preserve exact interval calculations and notional
expiry audit. Native approved statements are not recognized claims/invoices.
Full commercial dispute/recognition/settlement lifecycle remains pending.


## SP08 resumable verification checkpoint

Owner merged initial PR11 asa8128d78 while the draft was in progress. Followup
sourcebbc4cacb contains original-source anchoring and actual native Arabic PO
reference fixes. Do not substitute initialfb300430 for current source evidence.
Frozen19-addon sourcefaec1186 passed420 clean/420 upgrade;24-addon mixed3737d431
passed451/451. Five physical races and four native bilingual browser scenarios
passed; fixture accounts/company were archived and credentials removed. Exact
hashes and boundary are in document26. Complete prior-SP07 PDF preservation and
followup CI/review; full claims lifecycle remains pending. Do not start from scratch.


SP08 followup PR12 has no merge conflicts; eight remote workflows passed on
58a3f1fb (SP08 run49392762363 repeats420/420,451/451, five races and334-blob
prior-source/PDF preservation). Evidence is in docs/evidence/sp08-ci-result.json.
Keep the complete SP08 phase In Progress: remaining claims dispute/agreement,
recognition/settlement and time-bar scope are not implemented. The19-addon
package covers only the explicitly Verified reviewed-calculation subset.


PR12 was merged into19.0 as46cffd83719 after the eight green workflows. The
agent did not execute the merge. Documentation/remote-CI evidence continues on
docs/mg-mms19-sp08-delivery-evidence, preserving identical app sourcefaec1186.
Next implementation must continue the remaining SP08 claims lifecycle from this
base; do not relabel the complete phase as finished or jump over financial
recognition/settlement requirements. The current package is the reviewed
calculation subset with explicit phase_status In Progress.

## SP08 claim native verification and remaining gates

Corrected source `d649dfba11eacfffc9573594f4fc3b035b37d91f` passed GitHub Actions `49737806585`: maritime 445 clean +445 upgrade on fingerprint `e0016a32ca1890245285547799873e47fa35aa08e254b1d2a5b5aa3c1ea8e7cf`; mixed 476 clean +476 upgrade on `b657495751f1cb0ff8d76ecd2cf244804946c13218aafdd0f7a1f40f14059078`. All 25 new claim native methods passed. Retained five calculation/source races and exact SP07 preservation passed. These results verify that source only.

Followup adds six physical claim/accounting races, eight native EN/AR desktop/mobile receivable/payable workflows, additional Arabic terms and exact released-SP08 calculation/authority preservation. **In Progress / Implemented — Not Verified** until these additions execute on their new source fingerprint. Phase acceptance, Enterprise/Odoo.sh, owner UAT and production migration remain distinct. PR15 was owner-merged as `460f5c1ab6addf93b3e9e8c48487ec983a4c8b10`; no agent merge or production deployment occurred.

Do not treat a feature PR merge as phase acceptance. Continue remaining SP08 gates before SP09 implementation; later capabilities remain tracked. Native claim settlement is reconciliation only; no bank-execution assertion is authorized.

## Active continuation checkpoint

SP08 final common-code lifecycle validation is recorded in docs/evidence/sp08-final-common.
Native clean/upgrade maritime445/445, mixed476/476; eight EN/AR claim UI workflows,
six physical claim races and exact350-blob source preservation passed. Do not rerun
these unchanged sources without a new reason. Enterprise/Odoo.sh and owner UAT are
separate unverified gates. Continue SP09 bunker implementation; do not restart earlier
phases. Preserve PR6 canonical voyage bridge and original model/XML identifiers.

## SP09 first vertical slice

mg_bunker now implements only technical tank identity/capacity registry. It does
not implement ROB, valued inventory movements, consumption, adjustments or bunker
accounting. Do not equate capacity with stock. Seven native tests cover technical
validation, company/vessel ACL rules, archived scope and attachment isolation.
See docs/sp09_execution_ar.md and retain explicit wider phase gaps.

## SP09 readings continuation

Added mg.bunker.reading immutable observed quantities and event/receipt clocks,
append-only corrections and sequential UUID retry entry point. This does not
implement book ROB, inventory reconciliation, valuation, offline client or physical
concurrency verification. Preserve observations separately from native stock.
Whole-brief phase status is in docs/31_FULL_BRIEF_STATUS_AR.md (Arabic).

## Staging bundle and voyage capture scope

Build with scripts/build_staging_bundle.py after committing inputs. Includes
20 actual custom modules (suite closure + optional bunker), no Odoo runtime, DB
or secrets. Arabic installation/rollback guide is deployment/INSTALL_AR.md.
Latest bunker voyage-link source: clean15, upgrade15, shared voyage/claims128
passed. Evidence docs/evidence/sp09-voyage/native-results.json. Native parent
counter elevation is limited and documented in docs/sp09_execution_ar.md;
physical concurrency verification and stock/valuation remain pending.
