# 26 · MG-MMS implementation status

Controlling brief: 2026-12-02. Delivery scope is **MG-SP00 / MG-SP01**.
Statuses apply to the stated capability, not to every requirement bearing the
same module name. No status is Accepted without business-owner UAT.

## Current phase gates

| Gate | Scope | Status | Evidence |
|---|---|---|---|
| SP00-REPO | Local checkout identity, remote/default branch and matching source SHA | Verified | GitHub repo/branch readback; `00_ENVIRONMENT_ASSESSMENT.md` |
| SP00-BENCH | Public primary-source functional study before detailed foundation design | Verified | `03_MARITIME_BENCHMARKING.md`, `benchmark_sources.json` |
| SP00-ARCH | Resumable system/data/functional/UX architecture and phase requirement register | Verified | 30 numbered docs, INDEX and101-reference register; runtime PO/traceability checker |
| SP00-EE | Licensed Enterprise source inspection and Enterprise runtime installation | Blocked | Enterprise source absent from selected environment |
| SP00-SH | Actual Odoo.sh development/staging project connection | Blocked | Project access and hosting subscription context not supplied |
| SP01-MASTER | Company/contact/port and General Cargo vessel master extensions | Verified | Eight foundation methods in34-test clean/upgrade runs; final reverse-equipment guard included |
| SP01-ROLES | Explicit functional access and job-title role foundation | Verified | Six governance methods; full SP02 policy matrix not implied |
| SP01-UI | Real-data scoped maritime OWL overview and native drilldowns | Verified | Five backend methods plus four Chromium language/viewport scenarios; native drilldowns |
| SP01-INSTALL | Clean install and upgrade of maritime dependency profile | Verified | Fresh install34/0/0; final upgrade34/0/0 on mg_mms_release_test |
| SP01-COMPAT | Existing identifiers and historical addon compatibility | Verified | Two composition methods,64-test mixed regression and committed-fixture preservation report |
| SP01-UAT | Named company-owner acceptance in Enterprise staging | Blocked | Enterprise staging and owner UAT have not occurred |

## Beyond this delivery

MG-SP02–MG-SP20 remain Not Implemented for their complete phase criteria.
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

## Final executed evidence

| Verification | Result | Artifact in workspace / source archive |
|---|---|---|
| Canonical clean installation |34 methods;0 failures;0 errors| `.runtime/mms-install.log` / `verification/mms-install.log` |
| Final full maritime upgrade |34 methods;0 failures;0 errors| `.runtime/mms-upgrade.log` / `verification/mms-upgrade.log` |
| Mixed legacy+maritime regression |64 methods;0 failures;0 errors| `.runtime/mms-legacy-final64.log` / `verification/mms-legacy-final64.log` |
| Native browser smoke |Desktop1440×1080 andmobile390×844; EnglishLTR/ArabicRTL; all4native lists on desktop; keyboard vessel drilldown; refresh; no pageJS errors or horizontal workspace overflow| `docs/evidence/mms-ui-results.json` |
| Selected design-token contrast |Normal text4.5:1 and large metric/focus3:1 thresholds passed; not full accessibility certification| `docs/evidence/mms-contrast.json` |
| PO importer and traceability |Actual Odoo19 reader processed884translation records;101requirements/52sections;29executable-test references;0errors| `.runtime/mms-traceability.json` / `verification/mms-traceability.json` |
| Committed legacy fixture upgrade |Vessel/voyage/locations/shipment/history IDs, oldvalues andXMLID unchanged in a freshprocess aftersuiteinstall+upgrade| `.runtime/mms-preservation.json` / `verification/mms-preservation.json` |
| Backup+filestore restore |Base-only disposable database+attachment hash and standard rowcounts matched; ownedtestDBs removed| `.runtime/mms-backup-restore.json` / `verification/mms-backup-restore.json` |

The test counts are Odoo's actual test-result method totals, not per-module
fixture/setup counters. Tests ran on Community19 source at the inspected vendor
baseline with Python3.12/PostgreSQL16.16. Source-only package checksums identify
the delivered custom files. These results do not verify Enterprise/Odoo.sh,
certify general maritime compliance, or accept MG-SP02–20.

The browser revealed a missing native `views` list in dynamic drilldown actions;
this was fixed and added to backend assertions. An Arabic catalog was corrected
to include Odoo module-provenance comments; actual importer and browser checks
then passed. Earlier failing development logs remain local and are not release
evidence. UI screenshots use isolated test fixtures, not production vessel data.
