# 26 · MG-MMS implementation status

Controlling brief: 2026-12-02. The stated **MG-SP07 common-code slice is Verified**.
MG-SP08 reviewed laytime subset has passed native clean/upgrade, concurrency and bilingual browser gates. The full claims phase remains In Progress. SP05 and SP06 owner merges are retained.
See [SP07 verification](sp07_verification.md) for source-bound evidence and limits.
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

The complete MG-SP08–MG-SP20 phase criteria remain pending. Delivered subsets of earlier phases are recorded below.
Existing code supplies reusable subsets (vessels, voyages, shipment references,
approval and audit) and is documented as such. A rootmenu or pre-existing form
does not make a later phase complete.

- Delivered chartering, responsibility and estimation slices are documented below; laytime/claims are In Progress in the isolated SP08 branch.
- General Cargo and SP07 port/document common-code slices are Verified within their documented limits.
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

## MG-SP06 · General Cargo · 2026-12-13

The stated operational common-code slice is **Verified** locally and in actual
GitHub Actions. No owner UAT is Accepted; licensed Enterprise/Odoo.sh and
production release remain independent gates.

Continues from the repaired PR6, owner-merged as
`fa77dbf3aea3be4d1a9ae73b7b70287406239034`. The additive
`mg_general_cargo` bridge reuses shipment, line, voyage allocation, hold and
hatch identities. Customer-carried packages and observations create no owned
inventory, valuation, parallel ledger or inferred shipment delivery.

| Gate | Status | Executed evidence |
|---|---|---|
| SP06-DOMAIN | Verified | Explicit managed cargo, kg/tonne conversion, bounded source/package/hold planning, technical references and protected committed terms |
| SP06-FACTS | Verified | Immutable chronological load/discharge and survey facts, effective filed correction heads, native creation/receipt/filing clocks and preserved stored bytes |
| SP06-SCOPE | Verified | Whole-source company/vessel/fixture scope, archived assigned assets, captured historical scope, private files and source-authorized native/import/JSON-2 paths |
| SP06-INSTALL | Verified |16-addon clean installation346 methods,0 failures/0 errors; all14 test-bearing modules executed |
| SP06-UPGRADE | Verified |All16 addons upgraded;346 methods,0/0, same frozen source |
| SP06-COMPAT | Verified |Both-suite21-addon local upgrade/regression377 methods,0/0, all19 test-bearing modules; remote clean and upgrade377/377 |
| SP06-RACE | Verified |Four distinct physical PostgreSQL races: allocation capacity, stale destination after rebinding, loading bounds and one correction lineage |
| SP06-PRESERVE | Verified |Exact released SP05 source274 verified blobs/15-addon baseline; old-source installation and real workflows upgraded with IDs/authority/clocks/snapshots/bytes preserved and no fabricated cargo/financial facts |
| SP06-UI | Verified |24 EN/AR desktop/mobile native forms,8 correction dialogs,2 real-record Kanban views; actual independent approval,76-byte private upload/download/freeze, correction, new discharge and operational completion; zero page errors |
| SP06-CI | Verified |Six workflows passed onb0c2618214359ab052043ac6d062a12fa6ff7859; SP02–SP06 each377 clean/377 upgrade, foundation62/62; SP06 additionally passed physical races and released-source preservation |
| SP06-EE/UAT | Blocked |Licensed Enterprise/Odoo.sh, owner acceptance and independently approved production release remain separate gates |

Application commit: `b0c2618214359ab052043ac6d062a12fa6ff7859`.
Canonical16-addon fingerprint:
`97c59c4afde92f648649c931687451c48ba16daf6d21a87c742363005e09ad22`.
Full21-addon regression fingerprint:
`59b1dc31d7d895170f4d68b6f6be9f75a6e02856b4fa845930f42ba88355a1a4`.
The actual released-SP05 baseline was35f2b23188355747dbb73a0d744f43df86b1f06b,
treeee836d7bdd8efff9665fdb7ca4a2ec53167e10fd. Every final local proof binds
the same frozen16-addon source; mixed regression additionally binds all legacy
addons. Later documentation and CI checkout optimization retain those bytes.

[Draft PR#9](https://github.com/yalnajjar2/odoo1/pull/9) targets19.0 without
modifying the default branch or production databases. Review:
[SP06 verification](sp06_verification.md), [validation](evidence/sp06-validation.json),
[mixed regression](evidence/sp06-mixed-result.json),
[physical races](evidence/sp06-concurrency.json),
[released-source preservation](evidence/sp06-preservation.json),
[native browser workflow](evidence/sp06-ui.json),
[actual remote CI](evidence/sp06-ci-result.json).

Native creation rehearsal found and corrected generated identity/receipt fields
blocking unsaved forms, and native empty evidence collections being rejected.
Server-required values remain protected; only an exact empty collection is a
create no-op and attachment commands remain rejected. The dedicated regression
is included among65 cargo methods. Prior345/376-method source results are not
substituted for these final gates.

Browser cleanup archived synthetic accounts/policy/company/assets and removed
private credentials/actions. Native stock and financial counts stayed unchanged
at zero. Screenshots remain local gitignored review artifacts. Planning totals
remain10 tonnes/10 packages while effective loading/discharge are9/9 and onboard
is zero; these are test observations, not production transactions or accounting.

Per-voyage aggregate planning does not implement time-phased hold reuse or
operational re-stow optimization. Controlled legal documents/PDA/FDA, laytime,
bunker valuation, scheduled PMS, complete maritime finance/close and encrypted
offline capture remain later tracked capabilities. See document28. MG-SP07 adds the verified port/document slice documented below.


## MG-SP07 · Ports, agency and controlled documents · 2026-12-13

The stated common-code slice is **Verified**. Application commit
`6b67390131a38c7ec403f10661394dcf91ff4e81`;18-addon SHA256
`4b4c78c170bb1f1ca32117744ccb097fe5d653e94556ec3e8761cdb1f36cd0a6`.
All application gates used identical bytes; subsequent evidence/document changes
retain this fingerprint. PR10 was owner-merged asa601dc7cc53. No merge was performed by the development agent.

| Gate | Status | Executed evidence |
|---|---|---|
| SP07-NATIVE | Verified |18-addon clean393 / upgrade393;23-addon compatibility clean424 / upgrade424; zero failures/errors locally and in GitHub Actions |
| SP07-RACE | Verified |Four physical PostgreSQL races: submission/evidence, competing appointment, document revision and issuance; one winning source/artifact, authorized fresh retry |
| SP07-PRESERVE | Verified |Actual released SP06 installation,300 verified Git blobs; native old workflows upgraded preserving IDs, approvals, clocks and private bytes without fabricating new financial/document facts |
| SP07-UI | Verified |Four EN/AR desktop/mobile workflows,16 native forms, independent approval/accounting review/issuance, four genuine stored PDF downloads; zero browser errors |
| SP07-CI | Verified |Seven workflows passed on the application commit; SP07 run49164754827 includes both profiles, four races and released-source preservation |
| SP07-EE | Blocked |Licensed Enterprise source and Odoo.sh staging access absent |
| SP07-UAT | Blocked |No owner UAT acceptance or production release approval recorded |

The workflow associates existing posted whole supplier bills and registered
payments with an approved FDA and immutable independent accounting review.
It does not certify bank execution or implement global treasury settlement.
Controlled documents use configured dated issuing authority and independently
approved content; canonical private PDFs and replacement/cancellation history
are retained. One reviewed-content template is implemented, not a catalog of
jurisdiction-specific legal forms, digital signatures or a legal eBL network.
Official FAL exchange and partial invoice allocation are Not Implemented.
Native stock/financial counts did not increase during browser execution.
[Full evidence index](sp07_verification.md). MG-SP08 is In Progress separately;
its calculation tests do not establish completion of the claims phase.


## MG-SP08 · Reviewed contractual laytime subset · 2026-12-14

The whole phase remains **In Progress**. The following executed gates cover the
stated counting/review subset; full dispute/agreement/recognition/settlement is
Not Implemented. Source preservation passed; followup remote verification passed on identical application bytes.

Application commit `bbc4cacbccae856bd419c3c948807233a9d21db7`.
19-addon SHA256 `faec1186c58a6744ccb225889f6876cbbdea036ff011e3cbb13afe17d1f2a361`.
24-addon compatibility SHA256 `3737d431bada8ed1843c0deb0c49ed4e1b23b117b0388a559d96226b9e411785`.

| Gate | Status | Actual outcome |
|---|---|---|
| SP08-COUNT | Verified |27 methods:13 independent interval/calendar/exception examples and14 native ORM source/review/security workflows |
| SP08-INSTALL | Verified |19-addon clean420 and upgrade420,0 failures/errors; [native proof](evidence/sp08-maritime-validation.json) |
| SP08-COMPAT | Verified |24-addon mixed clean451 and upgrade451,0 failures/errors; [compatibility proof](evidence/sp08-mixed-validation.json) |
| SP08-RACE | Verified |Five physical races: canonical calculation, submitted child, one successor, first voyage anchor and first port anchor; [race proof](evidence/sp08-concurrency.json) |
| SP08-UI | Verified |Four native EN/AR desktop/mobile calculation/result/independent-review workflows,0 page errors,0 native stock/finance transactions; [UI proof](evidence/sp08-ui.json) |
| SP08-PRESERVE | Verified |334 checked SP07 Git blobs, real approved appointment/PDA and issued PDF; IDs, hashes, bytes and shipment projection retained after upgrade; [preservation proof](evidence/sp08-preservation.json) |
| SP08-CI | Verified |Eight GitHub workflows passed on58a3f1fb; SP08 run49392762363 repeated420/420,451/451, five physical races and real SP07 PDF preservation; [remote evidence](evidence/sp08-ci-result.json) |
| SP08-CLAIMS | Not Implemented |Complete commercial dispute/agreement/accounting recognition/settlement lifecycle, time-bar escalation and additional claim subtypes |
| SP08-EE/UAT | Blocked |Licensed Enterprise/Odoo.sh and owner UAT absent |

PR11 was owner-merged asa8128d78d85 on its initial applicationfb300430.
It does not include the subsequent source-anchor/Arabic fixes. The development
agent did not merge either PR. The followup branch retains the owner merge;
no application IDs or old source history were recreated. New review branch:
`feature/mg-mms19-sp08-hardening-verification`.


Followup [PR12](https://github.com/yalnajjar2/odoo1/pull/12) was merged into19.0
as46cffd83719. The development agent did not execute that merge. Eight remote CI
workflows passed on58a3f1fb6fffe3cf4a8d5b1a9aedb9e264aac369. Later documentation
updates retain identical application/validation code; no production merge or
release is performed by the agent. The whole claims phase remains In Progress.

## SP08 claim lifecycle reconstruction checkpoint

**In Progress / Implemented — Not Verified.** The reviewed laytime subset on released `0fa37e3` retains its historical evidence. Unpublished lifecycle source was lost when Cloud execution restored an old checkout. A new feature branch reconstructs claim preparation, independent agreements and native accounting association/settlement. Twenty-five native test methods are authored, not yet executed at this checkpoint. CI clean/upgrade, physical claim races, bilingual browser checks, exact released-SP08 preservation, Enterprise/Odoo.sh and owner UAT remain gates. See [recovery record](evidence/SP08_CLAIM_RECOVERY.md). No later phase is marked complete by this work.

## SP08 claim native verification and remaining gates

Corrected source `d649dfba11eacfffc9573594f4fc3b035b37d91f` passed GitHub Actions `49737806585`: maritime 445 clean +445 upgrade on fingerprint `e0016a32ca1890245285547799873e47fa35aa08e254b1d2a5b5aa3c1ea8e7cf`; mixed 476 clean +476 upgrade on `b657495751f1cb0ff8d76ecd2cf244804946c13218aafdd0f7a1f40f14059078`. All 25 new claim native methods passed. Retained five calculation/source races and exact SP07 preservation passed. These results verify that source only.

Followup adds six physical claim/accounting races, eight native EN/AR desktop/mobile receivable/payable workflows, additional Arabic terms and exact released-SP08 calculation/authority preservation. **In Progress / Implemented — Not Verified** until these additions execute on their new source fingerprint. Phase acceptance, Enterprise/Odoo.sh, owner UAT and production migration remain distinct. PR15 was owner-merged as `460f5c1ab6addf93b3e9e8c48487ec983a4c8b10`; no agent merge or production deployment occurred.


## التحقق النهائي المحلي للمرحلة الثامنة

اجتازت الشيفرة المشتركة الفعلية في Odoo 19 اختبارات التثبيت والترقية: 445/445 للحزمة البحرية و476/476 للحزمة المشتركة، دون إخفاقات. اجتازت مسارات المطالبات الثمانية بالعربية والإنجليزية على الهاتف والحاسوب، وستة اختبارات تزامن باتصالات PostgreSQL مستقلة، وحفظ السجلات السابقة من الإصدار المرجعي (350 ملفًا مرجعيًا).

الأدلة القابلة للمراجعة في `docs/evidence/sp08-final-common/`. بصمة الإضافات البحرية: `0ee8a820833cf4c0d586d07882cf626faf25ebbbae9e1f7de8be72646f067678`. لا تعني هذه النتائج قبول Enterprise أو Odoo.sh أو قبول المستخدم النهائي. القيود التجارية الأوسع غير المشمولة تظل في سجل المتطلبات؛ المرحلة التاسعة قيد التنفيذ، ولا توجد موافقة نشر إنتاجي.


## تحديث المرحلة التاسعة

بدأ تنفيذ سجل خزانات الوقود `mg_bunker`. النطاق والاختبارات والمتبقي موثقة في [سجل تنفيذ المرحلة التاسعة](sp09_execution_ar.md). المرحلة التاسعة In Progress؛ لا توجد أرصدة ROB أو حركات وقود أو تكامل محاسبي مكتمل في هذه الشريحة.


## حالة المطالبة الشاملة

راجع [حالة المراحل الـ21](31_FULL_BRIEF_STATUS_AR.md). شريحة قراءات الوقود منفذة وقيد التحقق؛ مقارنة ROB بالمخزون وحركات الوقود والتقييم المحاسبي والعمل دون اتصال لم تكتمل.


## حزمة التثبيت المرحلي وربط الوقود بالرحلات

أضيف ربط القراءات بالرحلات وحماية إعادة إسناد السفينة، مع نجاح 15 اختبار تثبيت و15 ترقية و128 اختبار انحدار مشترك. الأدلة في evidence/sp09-voyage/native-results.json. حزمة الإضافات المرحلية تتضمن دليل نشر عربيًا وبيان الملفات والبصمات؛ لا تمثل اكتمال المرحلة التاسعة أو اعتماد الإنتاج أو Enterprise/Odoo.sh.
