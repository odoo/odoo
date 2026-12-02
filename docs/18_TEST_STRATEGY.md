# MG-MMS test strategy

## Scope and evidence levels

MG-SP00 verifies the actual checkout, source series, capabilities and environment
boundaries. MG-SP01 verifies usable maritime master data and its shared security,
governance and native user interface. Later commercial, technical and financial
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

`bash scripts/mms_validate.sh` refuses database names outside `mg_*test*`, runs
source/static checks, installs `mg_maritime_suite`, runs foundation and preserved
maritime/shipment regressions, upgrades the actual modules, and rejects missing,
empty or failing Odoo test-result summaries. Set `MG_DB_NAME` to a **new** database
name for a clean-install claim. Use a separate unoccupied `MG_TEST_HTTP_PORT` when
running multiple test processes; Odoo test mode can start HTTP despite `--no-http`.

A separate executable preservation rehearsal,
`.venv/bin/python scripts/mms_preservation.py`, starts from legacy maritime addons,
commits fixture IDs/values/history/external IDs, installs the new suite and checks
the same records in a fresh process. Its report is `.runtime/mms-preservation.json`.

The local test job uses Community source. Its CI job name and JSON evidence state
this explicitly. The GitHub Actions workflow is configured; it is not remotely
Verified until a real workflow run URL and successful artifact are recorded.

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

Final local evidence is kept under `.runtime/mms-*` and selected safe reports may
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
