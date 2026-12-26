# MG-MMS test strategy

## Scope and evidence levels

MG-SP00 verifies the actual checkout, source series, capabilities and environment
boundaries. MG-SP01 verifies usable maritime master data and its shared security,
governance and native user interface. MG-SP02 tests versioned approval, delegated
authority, assigned-vessel evidence and security-change audit on real models.
MG-SP03 adds versioned ownership/management agreements, explicit cost roles,
multi-vessel authority scope, amendments and real Vessel360 drilldowns.
Later commercial, technical and financial
requirements remain tracked acceptance tests until their vertical slices exist.

Use the statuses **Not Implemented**, **In Progress**, **Blocked**,
**Implemented — Not Verified**, **Verified**, **Accepted**. A file containing a
test does not establish Verified; the test must run against the intended model
and edition. Accepted additionally requires the process owner's UAT decision.

## Test layers

| Layer | Technique | Required checks |
|---|---|---|
| Source assessment | Safe `mms_assess.py` JSON | Actual 19.0 version, preserved model IDs, module availability, edition boundary |
| Static addon integrity | `check_addons.py` | Manifest data files, acyclic custom dependencies, syntax, XML references, ACL declarations, PO syntax |
| Model and business invariants | Odoo `TransactionCase` | Required/unique fields, finite nonnegative capacities, port codes, relation consistency, immutable history |
| Security | Real `with_user` and company contexts | ACLs, accumulated groups, company and vessel restrictions, attachment/report exposure, context-default forgery |
| Workflow | Public action calls and direct-write attempts | Safe transitions, independent approval, invalidation, material field/child changes |
| Installation | New isolated database | Real module loading, data files, views, constraints and actual test methods |
| Upgrade/preservation | Existing fixture references followed by full addon upgrade | Stable IDs, XML IDs, history and unchanged pre-existing valid values |
| Native client | Browser smoke/HttpCase where applicable | Real server actions, visible links, RTL/LTR, keyboard/mobile behavior; no static mock UI claims |
| Infrastructure | Owned database + filestore backup/restore | Dump/restore, attachment bytes and baseline counts; separate production acceptance |
| Enterprise/Odoo.sh | Licensed development build | Exact Enterprise version, optional integrations, build tests, staging UAT |

## Current automated entry point

Run from the supplied full checkout after runtime setup, against a **new** owned
`mg_*test*` database. This is actual Community19 validation, not Enterprise:

```bash
MG_DB_NAME=mg_mms_sp03_test MG_TEST_HTTP_PORT=18082 \
  bash scripts/sp03_validate.sh
```

The script derives the real maritime manifest closure, requires governance,
security, audit and vessel management, and rejects land/container/legacy-finance coupling. It runs
source/PO/traceability checks, clean installation, all selected test-bearing
modules and full module upgrades. Missing, empty or failing test summaries fail
the run. A custom-source fingerprint in `.runtime/sp03-validation.json` binds
results to the addon files. The evidence packager rejects changed addon sources.

The default `all` mode refuses to claim a clean install over an existing
database. For a separately identified explicit upgrade run use:

```bash
MG_DB_NAME=mg_mms_sp03_test SP03_VALIDATION_MODE=upgrade \
  bash scripts/sp03_validate.sh
```

For the separate legacy-plus-maritime regression, select another new disposable
database and set `SP03_INCLUDE_LEGACY=1`. This deliberately tests the old suite
too; it does not add legacy addons to the new maritime manifest/package closure.
Use an unoccupied `MG_TEST_HTTP_PORT`: Odoo tests may start HTTP despite
`--no-http`. Root coordinates shared database/port ownership.

## SP03 critical test coverage

- Version/company/reference uniqueness; safe create/context defaults; protected
  workflow, predecessor, activation and cutover fields; no direct-state/import
  authority injection.
- Explicit company/model/shared-condition agreement policy; single-vessel-scoped
  policies must fail closed for a multi-vessel source rather than expanding
  one vessel's authority implicitly.
- Independent approval over explicit material vessel/party/responsibility lines;
  child edits lock and touch the parent revision, and approved/activated terms
  cannot be overwritten.
- Explicit manager activation, minimum configured coverage, no type-derived
  cost/payer/revenue party defaults and no automatic accounting effects.
- Amendment copies create a new draft with explicit date/reason; series locking,
  stale-snapshot retry and unique version keys protect concurrency. Preserve
  original effective dates, snapshots and historical as-of resolution.
- Missing, ambiguous and hidden competing responsibility candidates fail closed;
  company/vessel/category scope and original caller rights govern resolution.
- Multi-vessel agreements and authority history require all covered vessels;
  accumulated groups, target-parent rebinding, private attachments and native
  binary/API access must not expose partial shared terms.
- Vessel360 counts and actions follow source/destination model rights. Native
  equipment, HR, inventory and analytic records remain their existing identities;
  no test treats an analytic link as a finished maritime P&L.

The runner records addon fingerprints before and after execution, rejecting a
source change during the run. A release archive requires both clean install and
upgrade results; an upgrade-only run is useful for diagnosis but not sufficient
release evidence. Source syntax checks and this strategy are not executed tests.
Actual root-coordinated outcomes belong in document26.

## Retained SP02 critical test coverage

- Immutable material/policy snapshots, policy revisions, child write protection,
  live scope/expiry and source-access revalidation; old authority is never
  manufactured during an upgrade.
- Quorum, exclusive and retained user-ID sequential order; creator, actual
  submitter and beneficiary conflicts including delegated principal seats.
- Independently activated dated/capped grants; expiry, revocation, immutable
  active terms, no chains/cycles or overlapping duplicate grants.
- Configured emergency routes retain independent approval/readiness;
  review-only escalation grants no authority.
- Related company/model/beneficiary exposure uses base amounts once, including
  inaccessible related vessels through restricted metadata aggregation.
- Company/asset scope across accumulated groups, immediate revocation, own-scope
  forgery, source and target reparenting, maintenance links and private evidence.
- Actual authenticated native web RPC and import bypass attempts; actual binary
  downloads and old token/public-record paths recheck source access.
- Native user/group/ACL/rule/API-key audit actor/ID history and secret omission;
  safe standard user creation remains a regression gate.
- Ongoing reapproval preserves execution timestamps/history and rejection state;
  safety suspension remains possible and is not undone by later approval.

Two physical-connection rehearsals are separate from TransactionCase methods:

```bash
.venv/bin/python scripts/sp02_concurrency.py --database mg_mms_sp02_test
.venv/bin/python scripts/sp02_exposure_concurrency.py --database mg_mms_sp02_test
```

The first races votes on one real voyage. The second submits different voyages,
vessels and policies for one beneficiary, isolating the shared company exposure
lock. Their reports record actual backend IDs, contention, retry and outcome.
Fixtures are owned, cancelled/archived afterward and immutable evidence remains.
No source-file test alone proves concurrency safety.

## Upgrade and native client rehearsals

The SP02 upgrade rehearsal starts with the packaged SP01 addon source, persists
old voyage/approval/public-token evidence and then upgrades the same database
with current source. Compare IDs, values, history and operational state in a fresh
process. New evidence must be an explicit independent reapproval; legacy
approval flags alone must fail the new validity contract. Final commands and
outcome belong to document26 and the preservation report, not a static assertion
in this strategy.

Foundation `mms_preservation.py` and backup/restore evidence remain historical
baseline checks. The dedicated SP02 native client seed/smoke scripts exercise
policy, request, delegation and voyage forms in Arabic/English and desktop/mobile,
plus an independent approval action. Fixture accounts live only in ignored
private `.runtime` files and must be archived/removed after the browser run.

Public CI `.github/workflows/mg-mms-sp03.yml` runs the current Community vessel
management/common-code job with legacy regression. The SP02 workflow remains
independent historical reproduction.
Remote verification requires its real successful run URL/artifact; configuration
alone does not establish that outcome. Enterprise/Odoo.sh remains a separate
licensed installation, upgrade and owner-UAT gate.

## Critical acceptance matrix for later phases

- Voyage allocation: adjacent intervals permitted, conflicting reservations
  rejected, stale-snapshot races tested with independent DB connections.
- Cargo: approved hold/hatch/crane capacities, allocation totals, tally and damage
  histories; do not equate cargo record checks with certified stability analysis.
- Bunker: tank balances, approved adjustments, idempotent receipt/consumption,
  standard stock moves and no duplicate financial cost.
- PMS: calendar/hour/condition scheduling, no duplicate task generation,
  completion evidence, materials and technical approvals.
- Crew/compliance: dated assignments, mandatory qualifications, applicability
  dates, medical privacy and statutory readiness conditions.
- Finance: posting source, localization, no parallel balance, no duplicate
  commitment/actual/payment cost and drill-down to posted entries.
- Budget/payment: independent concurrent transactions, split/partial documents,
  all public confirmation/posting routes, beneficiary/currency changes and repeats.
- Ship-to-shore: encrypted local drafts, authorization rechecked at sync,
  idempotency, delayed events, conflicts and no offline financial approval.

None of these later-phase categories is marked passed merely because a list or
placeholder model exists. Performance, penetration, backup RPO/RTO and Enterprise
integration need their own repeatable measurements and acceptance environment.

## Evidence retention

Final local SP03 evidence is kept under `.runtime/sp03-*` (retained SP02 and
foundation evidence: `.runtime/sp02-*` and `.runtime/mms-*`) and selected safe reports may
be bundled under `verification/`. Keep historical failed runs for diagnosis;
publish only clearly named final results. Never archive production database rows,
filestore, credential material or private employee/client details in GitHub CI
artifacts. Testing against production requires separate authorization.

## Native browser smoke reproduction

`scripts/mms_ui_smoke.mjs` uses Playwright with a provided disposable-user JSON
file (database,loopback base_url,action_id,accounts per language,private passwords).
Generate those accounts through an administrator only on a guarded `mg_*test*`
database; do not commit the private account file. It can use an installed compatible
browser via `MMS_BROWSER_EXECUTABLE=/usr/bin/chromium`. Test data, virtualenv and
private files remain outside Git. Local RTL assets need `rtlcss` on the server PATH.
The actual executed report and selected screenshots live in `docs/evidence/`.

## SP04 executable validation

Run `scripts/sp04_validate.sh` against a new disposable mg_*test* database for clean install and all-closure upgrade. Set SP04_INCLUDE_LEGACY=1 for preserved legacy regression. `sp04_concurrency.py` uses separate physical PostgreSQL backends; `sp04_preservation.py` installs actual previous-commit source before current-suite upgrade. Native HttpCase covers JSON-2/RPC/import/download denial. UI smoke uses real records in English/Arabic desktop/mobile and private local screenshots. Syntax checks alone do not satisfy these gates.

## MG-SP05 release gates

The actual `mg_voyage_control` `TransactionCase`/`HttpCase` suite covers execution-preserving workflow, batch/interval conflicts, configured readiness snapshots, planning-version authority, complete historical source scope, report clocks/normalization, immutable facts/files/corrections, source-authorized UUID replay, native JSON-2/import/download and accumulated company/vessel permissions. The final selected test tags must include every test-bearing addon in the real maritime closure; mixed regression must additionally select the retained legacy suite.

Use `scripts/sp05_validate.sh` against a new disposable `mg_*test*` database for clean installation and module upgrade. Use `scripts/sp05_concurrency.py` for separate physical PostgreSQL reservation, execution and UUID races; `scripts/sp05_preservation.py` for actual released-SP04 source to current registry/data preservation. `scripts/sp05_ui_seed.py` and `sp05_ui_smoke.mjs` exercise isolated native records and independent users in EN/AR desktop/mobile.

Freeze addon contents before final proofs, retain before/after fingerprints and fail missing/empty native test summaries. Package proof collection through `scripts/sp05_package.py`; syntax checks do not replace native runs. These are required procedures, not a claim that they have all passed. Final outcomes and target-platform limits belong in document26. Enterprise/Odoo.sh, owner UAT, comprehensive penetration/load/restore acceptance remain separate gates.

## MG-SP06 General Cargo acceptance gates

The new cargo bridge requires native TransactionCase/HttpCase evidence for retained shipment/line/allocation identities; finite kg/t/m³ and integer-piece quantities; net/gross relationships; physical-package limits; same-company/line/hold/hatch consistency; per-voyage source/hold capacity; configured readiness; planned-term approval freezing; source rebinding and inherited default/context attacks.

Test first filing, partial loading/discharge, correction-chain heads, a draft correction retaining its filed predecessor, replacement arithmetic, stale/competing successors and batch filing. Effective discharged weight/pieces must never exceed loaded quantities, and loading must remain within the authorized plan. Filed facts/snapshots/bytes remain immutable; financial handover closes new operational/file writes. Test original-actor binary download, complete shared A+B shipment scope for an A-only user, scope revocation, extra role groups, JSON-2 and native import. No successful test may be inferred from XML/CSV or syntax checks alone.

Separate physical PostgreSQL connections must exercise contested planning/loading and correction filing against the same locked source. A genuine released-SP05 install → fixture → additive SP06 upgrade must preserve executing voyage authority, actual clocks, filed report bytes, existing planning/readiness/review history and stable IDs without fabricated SP06 observations. Freeze addon bytes, derive actual suite/test-module closures and retain before/after fingerprints. EN/AR desktop/mobile native forms must perform actual cargo filing/correction and evidence operations with isolated accounts. Document26 alone records executed outcomes; Enterprise/Odoo.sh and owner UAT remain distinct gates.
