# MG-SP00 / MG-SP01 / MG-SP02 user acceptance scenarios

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
| UAT-01-07 | Use the explicit Assigned Vessels Only role and configured assignments, and attempt an unassigned vessel through lists, direct IDs and reports | Access intersects company and approved vessel assignment; managers' wider role is explicitly documented | Marine operations manager; access evidence |
| UAT-01-08 | Submit/approve a preserved voyage or transport-independent maritime document; try direct state write, forged context defaults and self-approval | Server guards remain active and approval is independently attributable | Internal auditor; audit events |
| UAT-01-09 | Upgrade the maritime addons on a copy containing existing fixture ships, voyages, locations and history | Existing record/XML IDs still resolve, relationships and history persist, no land addon is silently uninstalled | System administrator; migration comparison |
| UAT-01-10 | Open Maritime Control Center with permitted roles; follow every visible action and inspect source counts | Links open real records; counts use authorized data; absent future capabilities are not shown as working buttons | Operations manager; screenshots/record drill-down |
| UAT-01-11 | Switch to Arabic and English, inspect desktop and narrow screens, keyboard focus and long names | Direction, labels, wrapping, contrast and actions remain usable; translations do not change business identifiers | Arabic/English users; viewport screenshots |
| UAT-00-02 | Perform a restore exercise of approved test backup including matching filestore; read an attachment after restore | Byte hash and baseline records match; time and result recorded; source/target remain isolated | System administrator; restore report |
| UAT-00-03 | Install on licensed Odoo 19 Enterprise/Odoo.sh development build and review build logs | Exact target edition and versions recorded; clean/upgrade/security tests pass | Project administrator; Odoo.sh build URL; currently Blocked |

## SP02 owner acceptance scenarios

Use approved test authority bands and two independent officer accounts; do not
copy development fixture thresholds into production policies. Record actual
screen labels in each selected language.

| ID | Scenario and steps | Acceptance criterion | Owner/evidence |
|---|---|---|---|
| UAT-02-01 | Configure a company/model policy with effective dates, optional department/vessel/voyage/budget key/risk, route and amount band; submit matching and nonmatching voyages | Exactly one applicable policy submits; missing/ambiguous policy blocks; normalized company-currency amount and immutable request/policy history are visible | Governance owner; policy/request IDs and source amounts |
| UAT-02-02 | Submit a voyage, inspect Governance and linked request, make independent decisions; try editing request/version/decision | Route reaches configured quorum only; history records principal and actual actor; direct history mutation fails | Internal auditor; request and decision references |
| UAT-02-03 | Test parallel quorum, exclusive and sequential policies with the approved test users | Exclusive needs one eligible vote; quorum needs distinct actors; sequential follows displayed retained principal user-ID order | Governance owner; route evidence |
| UAT-02-04 | Creator/actual submitter/beneficiary attempts a direct or delegated vote; one delegate attempts two seats | All conflicts and duplicate actor seats fail without adding an unauthorized decision | Internal auditor; errors and unchanged history |
| UAT-02-05 | Officer A creates a dated model/policy-scoped capped delegation; A and parties try activation; officer B activates; delegate votes inside and outside scope/date/cap | Only independent activation succeeds; grant never supplies missing source access; expiry/revocation takes effect on the next vote | Governance owner; grant and decision references |
| UAT-02-06 | Change approved material terms or policy version, then try a consuming action | Old authority fails without rewriting its snapshot; new authorized submission/approval is required | Operations/governance; before/after revisions |
| UAT-02-07 | Request a configured emergency route with a reason; trigger overdue escalation | Emergency still needs independent approval/readiness; escalation creates reviewer activities and changes no route/quorum | Governance/QHSE; request, activities and readiness result |
| UAT-02-08 | Submit related same-beneficiary requests on different vessels, including requests hidden from the preparer; compare aggregate amount and independent concurrent retries | Configured aggregation band is applied using base amounts once; concurrency cannot use stale available authority | Finance/governance; redacted exposure and race report |
| UAT-02-09 | Restrict a user to ship A while also assigning operations-manager/maintenance/HR roles; try ship B and its children, policy, request and attachments | Asset restriction still intersects company/app access through lists, IDs, API and binary paths; explicit fleet override remains separately attributable | Internal auditor; complete user/group/assignment snapshot |
| UAT-02-10 | Revoke or replace a user's vessel assignment, refresh and retry an already known record/file URL; try own-scope changes and record reparenting | Revocation applies immediately; user cannot move hidden source/target records into scope or change their own grant | Security administrator; positive/negative access checks |
| UAT-02-11 | Upload private certificate evidence, attempt publication, token issuance, rebinding, byte replacement/deletion and old-token access as an unauthorized user | Source access required; certificate evidence is immutable; replacement uses a new attachment; no hidden bytes returned | Technical owner/internal auditor; redacted file hashes and responses |
| UAT-02-12 | Change native user/company/group/ACL/rule permissions and generate/remove a test API key, then inspect audit with company-scoped reader | Original actor and permission IDs retained; no credential/key values or descriptions; ordinary users cannot forge/edit/delete audit | Security administrator/internal auditor; safe event IDs |
| UAT-02-13 | Upgrade a SP01 copy containing a voyage already in progress, then request independent reapproval and reject/approve while testing safety suspension | Existing IDs/state/timestamps/history survive; no invented approval; reapproval never resets execution or automatically resumes a safety suspension | Marine operations/governance; preservation comparison |
| UAT-02-14 | Use Arabic/English on desktop/mobile to inspect policy tabs, delegation activation/history, request/source navigation and voyage decisions | Native controls work, current role controls are clear, direction/layout remain usable; owner records any translation/interaction defects | Arabic/English owner users; screenshots/build reference |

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
