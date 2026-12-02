# 26 · MG-MMS implementation status

Controlling brief: 2026-12-02. Current delivery scope is **MG-SP02**, retaining the verified MG-SP00 / MG-SP01 baseline.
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

The following source is implemented. Final release results must be filled from
the coordinated current-source runs; earlier SP01 counts below remain historical
foundation evidence and are not a substitute.

| Gate | Scope | Status | Evidence / outstanding check |
|---|---|---|---|
| SP02-POLICY | Immutable request/decision/policy versions, contextual routing, route modes and live expiry | Implemented — Not Verified | Source tests linked in document27; final install/upgrade summary pending |
| SP02-DELEGATION | Independently activated, scoped, dated, capped delegation; actor-seat conflicts; escalation/emergency | Implemented — Not Verified | Current Odoo methods present; final release evidence pending |
| SP02-SCOPE | Global assigned-vessel/company rules, accumulated roles, revocation and private evidence | Implemented — Not Verified | ORM/HTTP source tests present; final release evidence pending |
| SP02-AUDIT | Native successful permission mutations, original actor/ID metadata, no secrets | Implemented — Not Verified | Eight TransactionCase methods; final release evidence pending |
| SP02-RACE | Independent physical connections for quorum and related exposure | In Progress | `scripts/sp02_concurrency.py`; record final actual outcome |
| SP02-UPGRADE | Previous-source record/attachment preservation and explicit ongoing reapproval | In Progress | No fabricated approval backfill; state-preserving reapproval implementation requires final upgrade evidence |
| SP02-ASSURANCE | All future report/export consumers, external JSON-2, medical privacy and penetration review | Not Implemented | Scope-specific later assurance; current native tests do not imply completion |
| SP02-EE/UAT | Enterprise/Odoo.sh staging and owner acceptance | Blocked | Licensed source/project and owner UAT not available |

See [implemented SP02 design](sp02_design.md), [security matrix](12_SECURITY_MATRIX.md)
and [approval matrix](13_APPROVAL_MATRIX.md). Governance acceptance does not
supply financial policy, budget balances, bank execution or statutory waivers.

## Beyond this delivery

MG-SP03–MG-SP20 remain Not Implemented for their complete phase criteria.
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
