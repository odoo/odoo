# 29 · MG-MMS19 MG-SP03 cumulative release notes

Date: 2026-12-03. Target: Odoo19 Enterprise / Odoo.sh. The supplied runtime is
actual Community19; licensed Enterprise applications, Odoo.sh staging and owner
acceptance remain separate gates. Final results and source identifiers belong in
[implementation status](26_IMPLEMENTATION_STATUS.md), not in an inferred file count.

## SP03 changes over the retained baseline

- Added `mg_vessel_management` for versioned ownership/management agreements over
  retained vessel and approval identities, with native models/views and an
  explicit activation permission.
- Added vessel parties and explicit cost responsibility: responsible party, cost
  bearer, payer, revenue beneficiary and rebilling decision. Agreement type does
  not supply financial allocations or seed an operative policy.
- Added an amendment wizard creating a new draft version with dates/reason,
  preserved original terms, independent approval and recorded effective cutover.
- Added date/category/vessel responsibility resolution requiring one authorized
  applicable result, including fail-closed hidden ambiguity.
- Extended all-vessel company/asset rules and typed approval-history/evidence
  protection for shared multi-vessel agreements.
- Added real Vessel360 links to implemented agreements and existing operational,
  technical and native inventory/analytic records. No invented P&L, future-module
  button or duplicate ledger is part of this delivery.
- Added guarded SP03 clean-install/upgrade CI and source-bound packaging. The
  archive includes numbered documents00–30, retained evidence and current safe
  release reports; private runtime accounts, database/filestore and secrets stay
  excluded.

## Compatibility and rollout

The actual maritime closure contains twelve custom addons after installation of
`mg_vessel_management`; manifests are authoritative. Existing vessel, voyage,
shipment, location, authority and audit identities remain. No company, vessel,
functional currency, legal party, cost rule, threshold or agreement is created as
production data. Existing card contacts/history are not silently replaced by
contract activation.

Restore a staging copy and upgrade every changed dependency before use. Verify
existing IDs/values/history and SP02 approval/evidence controls, then configure
explicit policy, contract manager permissions and covered vessels. Multi-vessel
shared terms require authority for every covered vessel. No financial entry or
bank execution follows merely from activation or resolution.

An approval deadline controls activation authority. Already activated contract
terms follow recorded effective dates/cutover; a later policy expiry does not
silently rewrite legal responsibility. A reviewed new amendment makes material
changes. Finance/payment consumers still need their later independent controls.

## Verification boundary

The SP03 test source/runner covers the new domain and retained common-code
regressions. Until final executed results are entered in document26, new controls
are **Implemented — Not Verified** or **In Progress** as tracked there. Existing
SP02 results below are retained historical evidence; they do not establish SP03
or target Enterprise acceptance. Production promotion and owner UAT are separate.

See [SP03 design](sp03_design.md), [deployment](21_DEPLOYMENT_GUIDE.md) and
[known limitations](28_KNOWN_LIMITATIONS.md). Complete commercial chartering,
certified loading, bunker/PMS/crew/QHSE/insurance, maritime accounting, treasury,
ship-shore and full BI remain later domains, not implied by Vessel360 navigation.

---

# Retained MG-SP02 release notes

Date: 2026-12-02. Target: Odoo19 Enterprise / Odoo.sh. Available verification
runtime: actual Community19 source, Python3.12, PostgreSQL16.16. Enterprise
installation, Odoo.sh staging and owner acceptance remain separate gates.

## Changes over SP00/SP01

- Extended retained approval identities with immutable material/policy requests,
  append-only principal/actor decisions and policy version history.
- Added effective company/model/department/vessel/voyage/budget-key/risk routing,
  company-currency normalization, quorum/sequential/exclusive modes, expiry and
  live source-access/policy checks.
- Added independently activated dated/capped delegation, explicit policy-defined
  emergency routes and review-only escalation.
- Added related company/model/beneficiary exposure aggregation with a protected
  shared company revision/lock for concurrent submissions.
- Added `mg_maritime_security`: static vessel assignments, explicit restriction
  and fleet override groups, accumulated-role rules, source/target checks and
  private evidence with original-actor native binary authorization.
- Added `mg_maritime_audit`: successful native permission-mutation history,
  original actor and ID metadata, no credential or API-key payloads.
- Added explicit ongoing-voyage reapproval preserving operational state, actual
  timestamps/history and safety suspension; no invented historical approval.
- Added critical Odoo ORM/HTTP tests, physical-connection race rehearsals,
  source-bound validation/package tooling and bilingual operating documentation.

## Compatibility and upgrade behavior

The suite version is `19.0.2.0.0`. Its actual closure is eleven custom addons;
`mg_maritime_security` and `mg_maritime_audit` are additive dependencies. Existing
`mg.vessel`, `mg.voyage`, `mg.shipment`, `mg.location`, policy and audit identities
remain. Legacy land/container/land-coupled accounting are outside this profile and
are neither silently migrated nor uninstalled.

Upgrade every changed installed dependency on a restored staging copy first.
Legacy approved states have no fabricated immutable SP02 request and fail closed
when new validity checks consume authority. An explicit governance reapproval
obtains current independent evidence without resetting execution. Review company
and static vessel assignments and existing evidence access before rollout.
See [deployment](21_DEPLOYMENT_GUIDE.md) and [design](sp02_design.md).

No chart, legal entity, functional currency, ship, named personnel, authority
band or financial policy is provisioned as an operational fact. The version does
not grant financial posting, payment execution, statutory waivers or Enterprise
application rights through a maritime job title.

## Verification and release gates

Final actual counts, source fingerprint, concurrency/preservation/UI reports and
remote CI URL belong to [implementation status](26_IMPLEMENTATION_STATUS.md).
Current common-code clean/upgrade runs passed85 methods each, and the mixed
regression passed115, all0 failures/0 errors. Physical-connection races, genuine
SP01-source preservation and16 bilingual responsive form renders passed.
See linked status evidence for exact boundaries; owner acceptance remains open.
Retained SP01 evidence remains historical foundation evidence.

Public common-code CI is independent of licensed Enterprise/Odoo.sh staging.
Feature branch review does not merge or deploy production. All later full
commercial/technical/financial/ship-shore/BI capabilities remain tracked in
`BACKLOG.md` and [limitations](28_KNOWN_LIMITATIONS.md); parity with commercial
benchmark products is not asserted.

MG-SP03 actual common-code release evidence: clean119/upgrade119/mixed149 methods, all0 failures/0 errors; genuine SP02 archive upgrade, physical-connection amendment race and8 native EN/AR desktop/mobile form renders plus real activation/amendment workflow passed. Enterprise/Odoo.sh and owner acceptance remain separate. See document26 for scope and artifacts.

## 19.0.4.0.0 · MG-SP04

Adds `mg_chartering` and `mg_voyage_estimation` to the actual suite closure. Preserves prior IDs and adds native CRM/Sales commercial controls, versioned studies and posted analytic drilldowns. See [SP04 design](sp04_design.md), document26 for actual evidence and document28 for unimplemented commercial/Enterprise gates. No production data was changed.

Final common-code verification:225 local clean/225 upgrade and255 mixed methods; SP04 CI255/255, plus independent preservation/concurrency and20 bilingual/responsive forms. Final application commit476faa465430ef7a468d1725a4f59b072f1e9e9f. No owner UAT or production release is implied.

## 19.0.5.0.0 — MG-SP05 common-code operational slice

- Added the additive `mg_voyage_control` bridge and 15-addon maritime installation profile while preserving retained operational IDs and legacy compatibility.
- Added explicit voyage types/commercial anchors, stable legal/reference identity, actual execution exclusion, independent sea-leg/port states and protected actual clocks.
- Added immutable configured-readiness, administrative close/reopen and approved-estimate budget-basis/forecast histories.
- Extended retained noon reports to ten types with separate clocks, explicit position presence, filed-fact/file protection, correction lineage and source-authorized UUID/digest replay.
- Added complete commercial-source/historical scope, native import/JSON-2/private-download tests and the SP05 validation/preservation/race/UI/package tooling.

This note describes source changes. Executed outcomes, source/artifact hashes and review links belong to document26. No Enterprise/Odoo.sh, owner UAT, full financial close, bunker/PMS consequences or offline client acceptance is inferred.

SP05 local verification:281 clean/281 upgrade/311 mixed methods,0/0; actual preservation/concurrency and36 bilingual responsive native forms passed. Remote CI and final review evidence: document26.

SP05 final CI: five workflows passed on35f2b23188355747dbb73a0d744f43df86b1f06b; SP02–SP05 each311/311, foundation62/62,0/0, source hashes and physical races matched local evidence.

## 19.0.6.0.0 — MG-SP06 general cargo common-code slice

Adds native cargo/package/hold planning, immutable chronological loading,
discharging and survey evidence, reasoned corrections, captured source scope
and private stored files over existing operational identities. Customer cargo
creates no owned inventory or parallel financial ledger. New observations use
protected server identity/receipt generation and native form saves.

Actual final outcomes:346 clean/346 upgrade/377 mixed local methods,0/0;
released-source preservation, four physical races and24 bilingual native forms,
8 correction dialogs and2 Kanban views passed. Six remote workflows passed on
b0c2618214359ab052043ac6d062a12fa6ff7859; five domain workflows377/377 and
foundation62/62. See document26 and sp06_verification.md for exact fingerprints,
run URLs and the scoped acceptance boundary. Enterprise/Odoo.sh, owner UAT,
time-phased re-stow and later domain capabilities are not accepted by this slice.

## 19.0.7.0.0 — SP07 In Progress

Adds native port appointments, PDA/FDA sources, immutable independent accounting
review and native bill/payment drilldown. Reuses port calls, locations and voyage
events for filed NOR/SOF/service facts. Adds configured maritime document
authority versions, independent issuance, real QWeb PDFs and retained version/
cancellation history with one canonical shipment attachment. The maritime
manifest closure is18 addons; retained mixed closure is23. Arabic catalogs cover
501 distinct SP07 terms from native export. No production/Enterprise/Odoo.sh or
owner UAT acceptance is implied. Final source-bound verification is pending.


## MG-SP07 verified common-code delivery

Application6b673901 retains the18-addon native closure. Clean/upgrade393/393,
compatibility424/424, four physical races, actual SP06 preservation, bilingual
native PDF workflows and seven GitHub workflows passed on identical bytes.
See [verification](sp07_verification.md). No Enterprise/Odoo.sh, owner UAT or production release is implied.


## MG-SP08 verified reviewed-calculation subset

Reviewed contractual calculations retain actual fixed fixtures and filed port facts.
First source bindings touch shared voyage/port integrity rows; original authorized
source writes cannot bypass historical statements, including archives. Exact
interval snapshots are independently sealed and revised without overwriting.
Native420/420 maritime and451/451 mixed clean/upgrade methods, five physical
races, released-SP07 PDF preservation and four bilingual browser workflows passed.
No calculation recognizes income or creates Accounting/Stock transactions.
Full claim dispute/agreement/recognition/settlement remains pending.
See sp08_verification.md for source hashes and evidence.
