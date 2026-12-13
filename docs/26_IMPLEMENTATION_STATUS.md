# 26 · MG-MMS implementation status

Controlling brief: 2026-12-02. Current delivery scope is **MG-SP05**, retaining the verified MG-SP00 / MG-SP01 / MG-SP02 / MG-SP03 / MG-SP04 baseline.
Statuses apply to the stated capability, not to every requirement bearing the
same module name. No status is Accepted without business-owner UAT.

## Current phase gates

| Gate | Scope | Status | Evidence |
|---|---|---|---|
| SP00-REPO | Local checkout identity, remote/default branch and matching source SHA | Verified | GitHub repo/branch readback; `00_ENVIRONMENT_ASSESSMENT.md` |
| SP00-BENCH | Public primary-source functional study before detailed foundation design | Verified | `03_MARITIME_BENCHMARKING.md`, `benchmark_sources.json` |
| SP00-ARCH | Resumable system/data/functional/UX architecture and phase requirement register | Verified | 30 numbered docs, INDEX and 101-reference register; runtime PO/traceability checker |
| SP00-EE | Licensed Enterprise source inspection and Enterprise runtime installation | Blocked | Enterprise source absent from selected environment |
| SP00-SH | Actual Odoo.sh development/staging project connection | Blocked | Project access and hosting subscription context not supplied |
| SP01-MASTER | Company/contact/port and General Cargo vessel master extensions | Verified | Eight foundation methods in 34-test clean/upgrade runs; final reverse-equipment guard included |
| SP01-ROLES | Explicit functional access and job-title role foundation | Verified | Six governance methods; full SP02 policy matrix not implied |
| SP01-UI | Real-data scoped maritime OWL overview and native drilldowns | Verified | Five backend methods plus four Chromium language/viewport scenarios; native drilldowns |
| SP01-INSTALL | Clean install and upgrade of maritime dependency profile | Verified | Fresh install 34/0/0; final upgrade 34/0/0 on mg_mms_release_test |
| SP01-COMPAT | Existing identifiers and historical addon compatibility | Verified | Two composition methods, 64-test mixed regression and committed-fixture preservation report |
| SP01-UAT | Named company-owner acceptance in Enterprise staging | Blocked | Enterprise staging and owner UAT have not occurred |

## MG-SP02 coordinated release gates

The following common-code gates passed the final current-source runs. Earlier
SP01 counts below remain historical foundation evidence. Enterprise/Odoo.sh and
business-owner acceptance remain separate gates.

| Gate | Scope | Status | Evidence / outstanding check |
|---|---|---|---|
| SP02-POLICY | Immutable request/decision/policy versions, contextual routing, route modes and live expiry | Verified | 85-method clean install and 85-method upgrade, 0/0; native JSON-2 and import bypass tests; `evidence/sp02-validation.json` |
| SP02-DELEGATION | Independently activated, scoped, dated, capped delegation; actor-seat conflicts; escalation/emergency | Verified | Independent routes, dated/capped delegation, company-currency conversion, conflicts and escalation/emergency tests in both runs |
| SP02-SCOPE | Global assigned-vessel/company rules, accumulated roles, revocation and private evidence | Verified | 15 ORM/HTTP methods including target-parent rebinding, accumulated roles, principal revocation and native compatibility; 0/0 |
| SP02-AUDIT | Native successful permission mutations, original actor/ID metadata, no secrets | Verified | Eight native permission/API-key audit methods, 0/0; original actors and no secret payloads |
| SP02-RACE | Independent physical connections for quorum and related exposure | Verified | Two physical-connection rehearsals passed: quorum/duplicate vote and cross-vessel aggregate200; evidence JSON reports |
| SP02-UPGRADE | Previous-source record/attachment preservation and explicit ongoing reapproval | Verified | Genuine SP01 archive-source upgrade preserved IDs/values/in-progress/actual_start/file bytes; fresh independent reapproval and old public/token denial passed |
| SP02-ASSURANCE | All future report/export consumers, external JSON-2, medical privacy and penetration review | Not Implemented | Scope-specific later assurance; current native tests do not imply completion |
| SP02-EE/UAT | Enterprise/Odoo.sh staging and owner acceptance | Blocked | Licensed source/project and owner UAT not available |

See [implemented SP02 design](sp02_design.md), [security matrix](12_SECURITY_MATRIX.md)
and [approval matrix](13_APPROVAL_MATRIX.md). Governance acceptance does not
supply financial policy, budget balances, bank execution or statutory waivers.

## Beyond this delivery

MG-SP05–MG-SP20 remain Not Implemented for their complete phase criteria; the current SP04 slice and remaining commercial scope are recorded below.
Existing code supplies reusable subsets (vessels, voyages, shipment references,
approval and audit) and is documented as such. A rootmenu or pre-existing form
does not make a later phase complete.

- Chartering, responsibility matrix, estimates/scenarios, laytime/claims: Not Implemented.
- Complete port agency, General Cargo allocations/tally and document issuance: Not Implemented.
- ROB/stock-linked bunkers, PMS scheduling, hull and drydock: Not Implemented.
- Full crew, QHSE, versioned statutory applicability, insurance/environment: Not Implemented.
- Maritime-only financial closing, budgets, treasury/intercompany: Not Implemented.
- Real provider connections and encrypted tested offline ship/shore: Not Implemented.
- Eight full operational/financial dashboards and full KPI catalog: Not Implemented.
- Production migration, Enterprise acceptance and Odoo.sh production release: Blocked.

See `27_REQUIREMENTS_TRACEABILITY.md` for requirement-level status and test
links, and `28_KNOWN_LIMITATIONS.md` for practical restrictions. Historical
43-test logistics release evidence is not used as a claim of new Enterprise
verification.

## Retained SP00/SP01 executed evidence

| Verification | Result | Artifact in workspace / source archive |
|---|---|---|
| Canonical clean installation | 34 methods; 0 failures; 0 errors | `.runtime/mms-install.log` / `verification/mms-install.log` |
| Final full maritime upgrade | 34 methods; 0 failures; 0 errors | `.runtime/mms-upgrade.log` / `verification/mms-upgrade.log` |
| Mixed legacy+maritime regression | 64 methods; 0 failures; 0 errors | `.runtime/mms-legacy-final64.log` / `verification/mms-legacy-final64.log` |
| Native browser smoke |Desktop 1440×1080 and mobile 390×844; English LTR/Arabic RTL; all four native lists on desktop; keyboard vessel drilldown; refresh; no page JS errors or horizontal workspace overflow| `docs/evidence/mms-ui-results.json` |
| Selected design-token contrast |Normal text 4.5:1 and large metric/focus 3:1 thresholds passed; not full accessibility certification| `docs/evidence/mms-contrast.json` |
| PO importer and traceability |Actual Odoo 19 reader processed 884 translation records; 101 requirements / 52 sections; 29 executable-test references; 0errors | `.runtime/mms-traceability.json` / `verification/mms-traceability.json` |
| Committed legacy fixture upgrade |Vessel/voyage/locations/shipment/history IDs, old values and XML ID unchanged in a fresh process after suite install+upgrade| `.runtime/mms-preservation.json` / `verification/mms-preservation.json` |
| Backup+filestore restore |Base-only disposable database+attachment hash and standard row counts matched; owned test databases removed| `.runtime/mms-backup-restore.json` / `verification/mms-backup-restore.json` |

The test counts are Odoo's actual test-result method totals, not per-module
fixture/setup counters. Tests ran on Community 19 source at the inspected vendor
baseline with Python 3.12 / PostgreSQL 16.16. Source-only package checksums identify
the delivered custom files. These results do not verify Enterprise/Odoo.sh,
certify general maritime compliance, or accept the current or later phases.

The browser revealed a missing native `views` list in dynamic drilldown actions;
this was fixed and added to backend assertions. An Arabic catalog was corrected
to include Odoo module-provenance comments; actual importer and browser checks
then passed. Earlier failing development logs remain local and are not release
evidence. UI screenshots use isolated test fixtures, not production vessel data.

## Retained foundation code review

Feature branch: `feature/mg-mms19-sp00-sp01`. [Draft pull request1](https://github.com/yalnajjar2/odoo1/pull/1) targets `19.0`; it does not merge or deploy production. [GitHub workflow](https://github.com/yalnajjar2/odoo1/actions/workflows/mg-mms.yml) records remote CI separately from the completed local results.

## Final MG-SP02 executed evidence

Code review: [draft PR2](https://github.com/yalnajjar2/odoo1/pull/2), stacked on
PR1's feature branch. Tested code commit `234acf0a832cf5b15778199213f15fdecf97459a`;
custom-source SHA-256 `893a90eb660b93129ace0c7aaaad9ac55c7adaafac1fb9347b34aa75bf3aacfb`.
The package rejects a mismatch with this tested addon fingerprint.

| Verification | Actual result | Evidence |
|---|---|---|
| Clean maritime installation | 85 methods, 0 failures, 0 errors | [Validation](evidence/sp02-validation.json); archive `verification/sp02-install.log` |
| Maritime upgrade | 85 methods, 0 failures, 0 errors | Same validation report; `verification/sp02-upgrade.log` |
| Mixed legacy/maritime regression | 115 methods, 0 failures, 0 errors | [Mixed result](evidence/sp02-mixed-result.json); `verification/sp02-mixed-final.log` |
| Quorum concurrency | Separate PG backends; concurrent vote blocked, independent retry reaches quorum, duplicate rejected | [Vote race](evidence/sp02-concurrency.json) |
| Cross-vessel anti-splitting | Distinct source/vessel/policy rows; shared company lock blocks race; retry selects aggregate200 from100+100 | [Exposure race](evidence/sp02-exposure-concurrency.json) |
| Genuine prior-source upgrade | 90 SP01 custom source files checksum-verified; committed identities, values and file bytes preserved; fail-closed legacy authority; ongoing reapproval verified | [Preservation](evidence/sp02-preservation.json) |
| Native UI | 16 form renderings across EN/AR desktop/mobile, correct LTR/RTL, no overflow/JS errors, four transaction drills; real independent approval and state-preserving reapproval buttons | [Browser report](evidence/sp02-ui.json) |
| Native JSON-2 bearer API | Authorized read/submission200; protected state/private helper403 | `TestSP02HTTP.test_json2_bearer_api_enforces_workflow_and_private_boundary` in actual runs |
| PO and traceability | Actual Odoo importer reads1287 translation records; 101 requirements covering52 brief sections; no reference/import errors | `verification/sp02-traceability.json` |

Tests used isolated Community19 databases, Python3.12 and PostgreSQL16.16.
Earlier failing development runs were corrected and are not final evidence.
These results verify the stated common-code controls, not complete future
financial consumers, maritime statutory compliance, Enterprise/Odoo.sh, or UAT.
Remote CI completed successfully for the tested application sources:
[SP02 governance](https://github.com/yalnajjar2/odoo1/actions/runs/46890074703)
ran115 methods on clean install and115 on upgrade plus both physical-connection
races; [foundation CI](https://github.com/yalnajjar2/odoo1/actions/runs/46890073780)
ran62 methods on install and62 on upgrade plus legacy fixture preservation.
[CI report](evidence/sp02-ci-result.json) binds outcomes to the tested commit.
The subsequent documentation/evidence/package-only commit does not change the
tested addon fingerprint; archive hashes, contents and links were checked locally.

## MG-SP03 · Vessel360 and contractual responsibility · 2026-12-03

This verified common-code slice adds the twelfth custom addon,
`mg_vessel_management`. The full future Vessel360 financial/fuel/technical
catalog remains In Progress (MG-REQ-08-004); current native-source links have
a separate verified criterion (MG-REQ-08-005). No item is Accepted without owner UAT.

| Gate | Status | Actual evidence |
|---|---|---|
| SP03-AGREEMENT | Verified | Immutable company/reference/version records; independent approval, manager activation, amendment cutover and unchanged originals; actual Odoo methods |
| SP03-RESPONSIBILITY | Verified | Explicit cost/party matrix; as-of resolver rejects missing, ambiguous and inaccessible competing terms; no entries/payments |
| SP03-SECURITY | Verified | All-vessel scope including archived ships; requests/decisions/wizard revocation; private uploaded evidence frozen permanently; URLs rejected; real HTTP/RPC tests |
| SP03-360 | Verified | Current contracts/voyages/cargo/maintenance/equipment/crew/stock/analytic drilldowns, extended history and MMSI uniqueness; native all-plan analytic source tested |
| SP03-INSTALL | Verified | Clean install119 methods, upgrade119 methods, both0 failures/0 errors; addon fingerprint checked before/after |
| SP03-COMPAT | Verified | Mixed legacy/maritime clean install149 methods,0/0; genuine released-SP02 source upgrade preserves existing records/authority/evidence |
| SP03-RACE | Verified | Physical PG backends1381/1383; competing amendment rejected; retry detects outstanding draft; cancelled version2 retained before version3 |
| SP03-UI | Verified | Eight native form renders across EN/AR desktop/mobile; correctRTL/LTR, no overflow/JS errors; six native drilldowns and actual approve/activate/amendment wizard |
| SP03-EE/UAT | Blocked | Licensed Enterprise/Odoo.sh environment, legal policy/owner acceptance and production release remain separate |

[Validation](evidence/sp03-validation.json), [mixed regression](evidence/sp03-mixed-result.json),
[amendment race](evidence/sp03-concurrency.json), [prior-source preservation](evidence/sp03-preservation.json),
[browser result](evidence/sp03-ui.json), [implemented design](sp03_design.md).

The source fingerprint is `091389a3ded00313aeaa454d0ece662824ff234ca4a4babca76648a41416ab66`.
Actual Odoo19 PO parsing read1482 records; traceability covers104 requirements
across52 sections with132 executable references. The34 new addon methods run
inside the119/149 totals, not as extra asserted test executions.

The SP02 release archive checksum and129 extracted old custom source files were
verified before the upgrade rehearsal. Existing vessel/history/certificate,
shipment/voyage/leg/cargo and immutable approval-request/decision IDs, snapshots,
policy hash/votes, in-progress state, actual_start and private certificate bytes
were unchanged. The upgrade created no assumed management contract.

Tests used isolated Community19/Python3.12/PostgreSQL16 development databases.
Contract activation is internal administration; it is not legal signature,
statutory approval, accounting recognition or bank execution. Current approval
routing uses an explicit company/model policy, without expanding a single-vessel
policy to a multi-vessel source. Native financial/stock/HR permissions remain
independently required. Remote code review/CI results are recorded separately.

### MG-SP03 remote review and CI

[Draft PR3](https://github.com/yalnajjar2/odoo1/pull/3) is stacked on the SP02
feature branch; it merges/deploys nothing. Application commit
`b64ad4946672e4dca141b1a1cd0654931da6afb2` passed all three remote workflows:
[SP03](https://github.com/yalnajjar2/odoo1/actions/runs/47175181345),
[governance](https://github.com/yalnajjar2/odoo1/actions/runs/47175181159) and
[foundation](https://github.com/yalnajjar2/odoo1/actions/runs/47175181070).
SP03 executed149 methods on clean install and149 on upgrade, with0 failures/
errors and a successful independent-connection amendment race. The combined
source fingerprint matches the local checkout. [CI evidence](evidence/sp03-ci-result.json)
records the exact tested commit and hashes. Subsequent documentation/evidence-only
updates keep those addon bytes unchanged and skip redundant application tests.

The native UI report verifies layout/direction, six current-source drilldowns and
real independent approval/activation/amendment actions, not comprehensive
cross-browser/accessibility certification. Public GitHub review contains the
structured text report. Automatic approval review declined public publication of
two UI screenshots because they could include test names/identifiers; all new UI
images remain in the local delivery archive and are gitignored.

## MG-SP04 · Chartering and voyage estimation · 2026-12-04

The stated common-code vertical slice is **Verified**. The broader chartering
market desk, schedules/settlements and later financial close remain separate
requirements; no owner UAT status is Accepted.

| Gate | Status | Executed evidence |
|---|---|---|
| SP04-FIXTURE | Verified | One permanently bound native quote; independent approval and manager fix; native final/partial billing, quantity/counter protections and stale master-data rejection |
| SP04-ESTIMATE | Verified | Operational days/fuel, signed revenue/cost, contribution/result, explicit dated TCE, unit economics and captured native FX |
| SP04-VERSIONS | Verified | Approved original immutable; forecast/scenario copies and sensitivity factors retain source/lineage; separate posted analytic result with native GL permissions |
| SP04-SECURITY | Verified | Complete fixture/contract asset scope intersects native CRM/Sales, children, requests/decisions, private files and JSON-2/RPC/import; submitted bytes remain frozen |
| SP04-INSTALL | Verified | Final frozen-source clean225 and upgrade225 methods, all0 failures/0 errors |
| SP04-COMPAT | Verified | Full19-addon mixed regression255 methods,0/0, including both suite composition/governance tests |
| SP04-PRESERVE | Verified | Actual released-SP03 source198 blobs; IDs, executing voyage, activated agreement, decisions, snapshots and stored evidence bytes preserved through additive upgrade |
| SP04-RACE | Verified | Independent PostgreSQL backends reject simultaneous scenario allocation; retry advances revision and cancelled numbers remain retained |
| SP04-UI | Verified |20 EN/AR desktop/mobile forms,4 Kanban renders,4 Vessel360 drilldowns, exact Arabic labels/states/KPIs and zero page errors/overflow; actual independent approvals, native fix and10% fuel scenario preserve original |
| SP04-CI | Verified | Actual GitHub Actions results for the final application commit; per-workflow summaries in sp04-ci-result.json |
| SP04-EE/UAT | Blocked | Licensed Enterprise/Odoo.sh, owner acceptance and approved production release remain separate gates |

Final application commit: `476faa465430ef7a468d1725a4f59b072f1e9e9f`.
Canonical14-addon fingerprint: `7d2420c4862892bcc9b55bd9ac06f935a0bd6d921a461df5c71c69de46f7d6b4`.
Full19-addon regression fingerprint: `68a9de704ef6cce03ac02d215248e4c495fb15eb60786a4df91fc2173e56be3c`.

[Draft PR#4](https://github.com/yalnajjar2/odoo1/pull/4) is stacked on PR#3;
default/production branches and production databases are unchanged. Evidence:
[validation](evidence/sp04-validation.json), [mixed regression](evidence/sp04-mixed-result.json),
[preservation](evidence/sp04-preservation.json), [concurrency](evidence/sp04-concurrency.json),
[native UI](evidence/sp04-ui.json), [remote CI](evidence/sp04-ci-result.json).
Screenshots remain local review artifacts in the source archive; public GitHub
review uses structured text evidence. Synthetic UI accounts/policies/company
were archived and the private password file removed after verification.

Native Sales remains the sole custom billing path. Post-fix downpayments,
bound Sales-generated refunds and in-place financial reapproval are blocked
pending typed future workflows; native Accounting permissions remain independent.
Posted analytic results describe the selected accessible account scope, not full
voyage P&L or financial close. No bank execution, legal signature or external
provider integration is implied.

## MG-SP05 · Voyage control and daily reports · 2026-12-11

The stated operational common-code slice is **Verified** locally. Broader
technical consequences, financial budget control and certified voyage financial
close remain separate requirements; no owner UAT status is Accepted.

| Gate | Status | Executed evidence |
|---|---|---|
| SP05-CONTROL | Verified | Permanent reference/legal entity; executed identity and departure preserved; half-open reservation and independent actual execution exclusion, including batch calls |
| SP05-PASSAGES | Verified | Independent sea-leg sailing/completion and port arrival/departure, typed server clocks, active children block parent completion |
| SP05-REPORTS | Verified | Ten report types, explicit unknown position, separate factual clocks, immutable filed content/files, correction lineage and source-authorized UUID/digest replay |
| SP05-EVIDENCE | Verified | Immutable configured readiness input facts and administrative close/reopen; approved-estimate planning versions preserve original source scope after anchor changes |
| SP05-SECURITY | Verified | Complete commercial/vessel/company scope on source, children, historical JSON, approvals and files; native JSON-2/import/download and forged state/default tests |
| SP05-INSTALL | Verified | Final15-addon clean281 and upgrade281 methods, all0 failures/0 errors; all13 test-bearing modules executed |
| SP05-COMPAT | Verified | Full20-addon mixed regression311 methods,0/0; both suites and all18 test-bearing modules included |
| SP05-PRESERVE | Verified | Actual released-SP04 source248 verified blobs; IDs, executing voyage/live approval/departure, fixed native Sales fixture, approved estimate and private bytes preserved |
| SP05-RACE | Verified | Independent physical PostgreSQL backends reject simultaneous planning/execution and duplicate report creation; exact retry retains receipt/authority/revision |
| SP05-UI | Verified |36 EN/AR desktop/mobile native forms,2 Kanban; real independent approval, passage/port execution, binary upload/download/freeze, correction, forecastv2 and administrative close/reopen; zero page errors |
| SP05-CI | Verified | Five actual GitHub Actions workflows passed on35f2b23188355747dbb73a0d744f43df86b1f06b; SP02–SP05 each311 clean/311 upgrade, foundation62/62; independent SP05 races and source hashes match local |
| SP05-EE/UAT | Blocked | Licensed Enterprise/Odoo.sh, owner acceptance and production release remain separate gates |

Application commit: `7699b8dc7de580bfff7d0e8d2247c50919ac4b4c`.
Canonical15-addon fingerprint: `3e6dc54ad553cf074f8264a1b450f50ac95fbcf6ee95d583c596a1c9df1eda1b`.
Full20-addon regression fingerprint: `941f77e183dec98ef4e3c17f47d3287f323c59c023d91afab8454441dc54c820`.
The actual SP04 baseline was commit `45858a60661af9eb77f5919a00ddfddc344c3e30`,
tree `e649625a0a0c98e7658facef91dba938a8ee0ed0`. Every current proof binds the
same frozen15-addon source; mixed regression additionally binds all legacy addons.

[Original PR#8](https://github.com/yalnajjar2/odoo1/pull/8) targeted PR#4. The repository owner subsequently merged that completed implementation into the current19.0 target. The requested [PR#6 repair](https://github.com/yalnajjar2/odoo1/pull/6) updates its feature branch only; it does not modify19.0 or a production database. Evidence:
[validation](evidence/sp05-validation.json), [mixed regression](evidence/sp05-mixed-result.json),
[preservation](evidence/sp05-preservation.json), [concurrency](evidence/sp05-concurrency.json),
[native UI](evidence/sp05-ui.json). Review details: [SP05 verification](sp05_verification.md).
Screenshots are local, gitignored archive artifacts; public review contains only
structured text evidence. Synthetic UI accounts/policies/company were archived,
temporary actions removed and the private password file deleted after testing.

These planning histories reserve no money and create no journal entries. Reported
ROB is not inventory reconciliation. Administrative close does not certify full
financial close or statutory readiness. The retained legacy accounting profile
keeps its own native posted-accounting guard. No bank execution, provider
connection, encrypted offline client or complete ship-to-shore synchronization
is asserted by this release.

### MG-SP05 remote verification

Final CI commit: `35f2b23188355747dbb73a0d744f43df86b1f06b`. The earlier implementation commit7699b8dc7de580bfff7d0e8d2247c50919ac4b4c and the final CI commit contain identical addon bytes; the latter also corrects the historical SP04 validation script to accept the additive15-addon bridge. All original required-module and forbidden-legacy guards remain.

[SP05](https://github.com/yalnajjar2/odoo1/actions/runs/48679809500), [SP04](https://github.com/yalnajjar2/odoo1/actions/runs/48679809259), [SP03](https://github.com/yalnajjar2/odoo1/actions/runs/48679809220) and [SP02](https://github.com/yalnajjar2/odoo1/actions/runs/48679809321) each executed311 clean and311 upgrade methods,0 failures/0 errors. All20-addon source hashes equal the local mixed fingerprint. [Foundation](https://github.com/yalnajjar2/odoo1/actions/runs/48679809178) executed62/62 and preserved legacy values. SP05 additionally verified reservation/execution/report races against the canonical15-addon hash. [Structured remote evidence](evidence/sp05-ci-result.json) records actual runs, steps and method summaries. Subsequent documentation/evidence-only updates keep those tested addon bytes unchanged.

### PR6 reconciliation after owner merges

The user reported the older SP05 request conflicting with19.0. A real merge at target52d73ea5c9532529ca629e1a073db3ac3f8abf75 identified55 unmerged paths. The resolution retains the target's canonical15-addon bridge, removes the competing unmerged foundational implementation and adapts its useful native posted-GL close/reopen regression. MG-SP06 is excluded. The canonical maritime implementation fingerprint remains unchanged; fresh mixed validation and GitHub state are recorded in [the resolution note](sp05_pr6_resolution.md) and [structured evidence](evidence/sp05-pr6-resolution.json).

Fresh PR6 repair validation:312 clean-install and312 upgrade methods,0/0, across20 custom addons andall18 test-bearing modules. The15-addon runtime code remains identical to the completed SP05 implementation; the additional method strengthens the optional legacy accounting-profile closing guard. [Actual repair validation](evidence/sp05-pr6-validation.json).

## MG-SP06 — In Progress · General Cargo

Development continues from19.0 after the repository owner merged the repairedPR6 asfa77dbf3aea3be4d1a9ae73b7b70287406239034. PR6 resolution95d0ce9d5e37a4a8dda8c731d672dd9a917311f3 passed312 clean/312 upgrade methods both locally and in its applicableSP05 workflow, plus foundation62/62.

The new mg_general_cargo bridge reuses shipment, line, voyage allocation, hold and hatch identities; packages and versioned loading/discharging/condition observations are customer cargo records, not owned inventory or financial balances. Its initial native16-addon schema and six view files installed successfully. Ongoing source/permission/concurrency corrections and Arabic/native UI verification are **In Progress**; no currentSP06 capability is Accepted or fully Verified. Final tests will be run against frozen sources rather than inferred from syntax/module counts.

SP06 critical native run (`.runtime/sp06-dev3.log`):64 methods,0 failures/0 errors. Corrected native survey relation normalization, archived assigned-vessel visibility, empty technical-source locking, original-actor test fixtures and the delivery-before-handover test. Full frozen-source installation/upgrade, physical concurrency, upgrade preservation and bilingual browser gates remain pending; this is not a complete SP06 release.

SP06 compatibility rerun (`.runtime/sp06-dev5.log`):71 selected native methods,0 failures/0 errors, including all64 cargo methods and the previously failing governance/voyage-security cases. Four independent PostgreSQL race scenarios passed against frozen16-addon source `eda7a579b08be3fb525ff7251261cc1b49b2d2b46faa5a270331f98251f4de8d`. Full installation/upgrade, mixed regression, preservation and browser acceptance are still running; these partial proofs do not close the phase.

Native creation rehearsal found readonly generated identity/receipt fields blocking new forms, followed by the native empty attachment collection being rejected. Views now defer those required values to the existing protected server factory; only an exact empty collection is accepted, with attachment commands still rejected. The dedicated native regression passed (1 method,0/0). Final source `97c59c4afde92f648649c931687451c48ba16daf6d21a87c742363005e09ad22` adds that method (65 cargo methods in total); prior345-method clean/376-method mixed runs precede this correction and are diagnostic, not final-source release gates. Clean/upgrade, mixed-profile upgrade, preservation and browser proofs are being rerun.
