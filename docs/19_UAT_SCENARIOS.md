# MG-SP00 / MG-SP01 user acceptance scenarios

These scenarios are executable acceptance instructions, not a claim that UAT was
performed. Use authorized isolated fixture companies, ships and users. Do not
create Majestic Global legal entities or select operating currencies by inference.
Current status remains **Not Implemented** for owner UAT until an authorized user
records the result and signs the evidence.

| ID | Scenario and steps | Acceptance criterion | Owner/evidence |
|---|---|---|---|
| UAT-00-01 | Open environment assessment and compare local branch/source with the intended deployment checkout | Exact 19.0 source and feature branch identified; Enterprise/Odoo.sh limitation visible | System administrator; signed assessment |
| UAT-01-01 | Enable maritime configuration for fixture company A and select profile/roles explicitly | Settings persist only for A; no automatic legal entity, ship, currency or authority limit is provisioned | Operations manager; settings read-back |
| UAT-01-02 | Create port/terminal location with country and valid UN/LOCODE; attempt invalid country prefix or duplicate code within A | Valid reference saves; invalid/duplicate values fail on server, including imported/API values | Data steward; record IDs and error evidence |
| UAT-01-03 | Add legal owner/operator/technical-manager/agency roles to existing Contacts | Standard partner remains the single record; roles are clear and company checks are preserved | Data steward; partner reference |
| UAT-01-04 | Open an existing `mg.vessel`, add General Cargo technical profile, hold/hatch/crane masters | Stable vessel ID retained; technical dimensions and origin/source are visible; no stability certification claim | Technical superintendent; before/after reference |
| UAT-01-05 | Attempt negative, NaN/infinite or contradictory hold/hatch/crane capacity values through UI and RPC/import | Server validation rejects invalid values; direct child creation cannot bypass parent-company boundaries | Technical manager; reproducible errors |
| UAT-01-06 | Assign operating staff A to fixture company A; try to read/edit B vessel/location/master IDs and their attachments/reports | Cross-company data remains inaccessible even with guessed IDs or additional allowed operation groups | Internal auditor; user/group snapshot |
| UAT-01-07 | Use the configured vessel-limited role, if delivered, and attempt an unassigned vessel through lists, direct IDs and reports | Access intersects company and approved vessel assignment; managers' wider role is explicitly documented | Marine operations manager; access evidence |
| UAT-01-08 | Submit/approve a preserved voyage or transport-independent maritime document; try direct state write, forged context defaults and self-approval | Server guards remain active and approval is independently attributable | Internal auditor; audit events |
| UAT-01-09 | Upgrade the maritime addons on a copy containing existing fixture ships, voyages, locations and history | Existing record/XML IDs still resolve, relationships and history persist, no land addon is silently uninstalled | System administrator; migration comparison |
| UAT-01-10 | Open Maritime Control Center with permitted roles; follow every visible action and inspect source counts | Links open real records; counts use authorized data; absent future capabilities are not shown as working buttons | Operations manager; screenshots/record drill-down |
| UAT-01-11 | Switch to Arabic and English, inspect desktop and narrow screens, keyboard focus and long names | Direction, labels, wrapping, contrast and actions remain usable; translations do not change business identifiers | Arabic/English users; viewport screenshots |
| UAT-00-02 | Perform a restore exercise of approved test backup including matching filestore; read an attachment after restore | Byte hash and baseline records match; time and result recorded; source/target remain isolated | System administrator; restore report |
| UAT-00-03 | Install on licensed Odoo 19 Enterprise/Odoo.sh development build and review build logs | Exact target edition and versions recorded; clean/upgrade/security tests pass | Project administrator; Odoo.sh build URL; currently Blocked |

## Sign-off record

For each scenario record environment, build/revision, user/group snapshot,
fixture references, expected/actual result, defect ID if any, evidence location,
reviewer and timestamp. Only the designated business/process owner may mark
**Accepted**. Test automation establishes **Verified** for the behavior it covers;
it does not replace operational UAT, technical certification or legal review.

Future-phase UAT must add contractual responsibility/estimation/laytime, General
Cargo tally/stowage, bunker/PMS, crew/QHSE/environment, financial closing,
concurrent budgets, payment separation and ship-to-shore scenarios before those
capabilities are released. This document does not imply those functions exist in
the foundation release.
