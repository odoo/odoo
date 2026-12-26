# MG-SP00–MG-SP03 user acceptance scenarios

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

## SP03 owner acceptance scenarios

Use isolated fixture companies and an explicitly assigned Agreement Manager,
preparer and independent approver. The scenarios define owner acceptance; source
or automated-test presence alone does not mark them Accepted. The contract
manager must review real contractual terms separately from software checks.

| ID | Scenario and steps | Acceptance criterion | Owner/evidence |
|---|---|---|---|
| UAT-03-01 | Open an existing vessel after upgrading SP02, inspect Vessel 360° and follow each visible smart button | Existing vessel/child IDs and master values remain; actions open actual permitted voyages, cargo, equipment, maintenance, crew, certificates, inventory or analytic records; no fabricated financial KPI or future-module button | Fleet owner; before/after IDs and drill-down record references |
| UAT-03-02 | Prepare an agreement covering one or several permitted vessels; enter the reference, type, validity dates, explicit parties and cost responsibilities | A draft contract version is retained; party/cost allocation is not inferred from type; dates, company and child-vessel consistency are checked on the server | Commercial/legal owner; contract and version IDs |
| UAT-03-03 | Enter different responsible party, cost bearer, payer and revenue beneficiary, then enable rebilling with an explicit recipient | Every role remains separately attributable to the configured standard Contact; rebilling without the required recipient fails; no invoice, ledger balance or bank payment is created by the matrix | Finance owner; responsibility record and unchanged accounting counts |
| UAT-03-04 | Submit under an explicit policy for `mg.vessel.agreement`; attempt self approval and direct state/version/context changes | Independent SP02 approval applies; protected metadata and history cannot be forged; actor/principal and immutable material snapshot are recorded | Governance owner; request, snapshot and decision IDs |
| UAT-03-05 | Try activation before approval, with expired authority and as an operator without Agreement Manager access; then activate with current independent approval and the explicit manager role | Only an authorized manager activates complete approved terms; activation evidence is retained; missing vessel party/cost coverage blocks activation | Agreement owner; user/group snapshot and activation metadata |
| UAT-03-06 | After activation try changing terms, replacing attached evidence bytes, rebinding a child and deleting the version | Activated terms/evidence and prior approval remain protected; amendment is the supported change path; no silent historical rewrite | Internal auditor; rejection evidence and unchanged hashes |
| UAT-03-07 | Use the amendment wizard with an effective start/end and reason, inspect the copied draft, independently approve and activate it | New sequential version and predecessor link retained; original contract dates, payload and snapshot remain; new cutover is explicit | Contract owner; original/new version IDs and snapshots |
| UAT-03-08 | Resolve the same vessel/cost category before and on the amendment cutover | Before-cutover uses the earlier applicable version; on/after-cutover uses the new applicable version, subject to its end date; no duplicate allocation | Finance/commercial owner; date, contract/version and party outputs |
| UAT-03-09 | Query a date outside all contract validity, or two overlapping matching agreements without an explicit series selection | Missing or ambiguous responsibility stops for review; the engine does not choose the first visible agreement or silently apply type defaults | Finance owner; resolver request and error evidence |
| UAT-03-10 | Restrict a user to vessel A; try a shared A+B agreement, its request, decisions, child records and attachment URLs | All-vessel aggregate scope prevents partial shared-contract disclosure; guessed IDs and additional operation roles do not widen access | Internal auditor; actual accumulated privileges and response evidence |
| UAT-03-11 | Try a foreign-company vessel, category or contact, including direct API/import/default-context and child target writes | Server/company/parent checks reject inconsistent links; source permission does not authorize an unassigned destination vessel | Security/data owner; positive and negative reference checks |
| UAT-03-12 | Allow the approval deadline to pass after a contract was activated, then resolve a date within its legal validity | Activation evidence remains historical authority; approval expiry alone neither rewrites activated terms nor changes the contractual validity period | Governance/legal owner; activation evidence and as-of result |
| UAT-03-13 | Open agreement, amendment and Vessel 360° in Arabic/English on desktop/mobile; follow each actual navigation/action | Direction, labels, long names, accessible controls and native drill-downs remain usable; errors are reported with record/build references | Arabic/English users; screenshots and defect records |

## Sign-off record

For each scenario record environment, build/revision, user/group snapshot,
fixture references, expected/actual result, defect ID if any, evidence location,
reviewer and timestamp. Only the designated business/process owner may mark
**Accepted**. Test automation establishes **Verified** for the behavior it covers;
it does not replace operational UAT, technical certification or legal review.

Future-phase UAT must add the remaining commercial estimation/laytime, General
Cargo tally/stowage, bunker/PMS, crew/QHSE/environment, financial closing,
concurrent budgets, payment separation and ship-to-shore scenarios before those
capabilities are released. This document does not imply those functions exist in
the foundation release.

SP03 policy applicability scenario: configure only a single-vessel-scoped policy,
then submit a multi-vessel agreement. It must fail with no applicable route; an
explicit agreement company/model policy is required. Shared amount/date/department/
risk/budget conditions and all-vessel access remain independently enforced.

## SP04 owner acceptance (not yet Accepted)

1. Create a native CRM opportunity and Sales freight quotation; bind a fixture covering the intended vessels and activated agreement dates. Submit as preparer, approve as another user, fix as chartering manager. Check native order and invoice source links.
2. Change a quotation before fixing and verify previous authority is revoked. Attempt direct API state/counter forgery and confirm denial. Confirm partial vessel assignment cannot read a shared source or evidence.
3. Reproduce the 5-day/1000-tonne commercial example in SP04 design, then create a fuel-price scenario and revised forecast. Confirm original inputs/results remain unchanged.
4. Configure a native analytic account, post native income/expense with distributions, compare separate company-currency actuals and drill to journal items. Verify draft entries do not count.
5. Review the documented blocked downpayment/financial amendment paths before any business rollout. Record named-owner approval separately from automated evidence.

## MG-SP05 owner scenarios — pending acceptance

| Scenario | Expected result / acceptance evidence |
|---|---|
| Ballast versus laden readiness | Ballast needs no invented customer cargo; laden/unknown cargo requirements and applicable configured checks remain enforced. |
| Adjacent plans, actual execution | Adjacent half-open plans can coexist; second actual start/resume on one vessel is blocked, including a multi-record request and after the first planned end. |
| Leg/port execution | Planned terms remain unchanged; independent actual states/clocks do not silently complete the voyage; active sailing/arrived children block completion. |
| Suspension and identity | Resume rechecks current readiness and retains first departure; reset/replan cannot reassign a departed voyage. |
| Report and correction | Save/upload/file a report, verify its bytes/facts are frozen; create a reasoned correction, preserve original event time and lineage, file the next revision. |
| Duplicate delivery | Authorized exact UUID retry returns one existing ID; changed content/parent and unauthorized replay fail. Unknown position remains distinct from measured0/0. |
| Planning histories | Capture approved estimate baseline and revised forecast; original value/hash/source remains intact with no journal/budget balance. |
| Historical permissions | A-only user cannot read shared A+B commercial snapshots even after draft voyage links are cleared; foreign-company records/files remain denied. |
| Administrative handover | Review/close/reopen appends evidence; confirm users understand this does not certify full financial close or statutory readiness. |
| Bilingual use | Exercise actual native actions in Arabic RTL/English LTR on desktop/mobile, including validation text and private upload. |

Record named owner, date, version, actual result and defects before Accepted. Automated or engineering browser evidence is not owner sign-off.

## MG-SP06 cargo owner scenarios — pending acceptance

1. Configure the real vessel's hold/hatch/technical source references and limits. An unconfigured limit must not appear as certified unlimited capacity or a completed technical approval.
2. Create a maritime shipment using native customer/shipper/consignee/notify contacts and products; record line kg/m³/pieces and physical-package detail. Keep these carried goods separate from company-owned inventory. Complete the native shipment routing prerequisites before planning.
3. Allocate the same retained shipment line to voyage holds using tonnes and explicit stowage evidence. Reject foreign-company/other-vessel hold or hatch links and source/hold over-allocation. Check that sequential voyages do not double the source line merely because the transport has multiple stages.
4. Approve the voyage independently and verify cargo plan terms cannot change through API/import or a child-only edit after commitment. Readiness must report missing managed-cargo evidence without inventing a certified stability result.
5. Start actual operations, file a partial loading tally and then a partial discharge. A discharge above effective loading must fail for both weight and packages. The result is a cargo observation, not a journal or stock valuation posting.
6. Attach stored binary evidence to a saved draft, file it, and verify content, binding and bytes remain permanent. Create a reasoned correction: the old filed head remains effective while the correction is draft, and only the replacement head contributes after filing.
7. Allocate a shipment across vessels A and B. A user assigned only A must not read combined shipment/package/tally/survey terms or private files; adding another functional group must not widen this global source boundary.
8. Record condition, shortage, damage and securing evidence. Verify no claim settlement, technical certificate or accounting recognition is inferred. After financial handover, new observations/file changes must fail through the same server boundary.
9. Review the actual bilingual mobile/desktop workflow, upgrade preservation and concurrency evidence. Record Accepted only through a named owner sign-off; automated tests establish Verified only for their documented scope.

## SP07 scenarios awaiting owner acceptance

1. Configure a dated company appointment policy, financial routes and document
   issuing authority with distinct maker, approver and issuer accounts.
2. Approve/activate an appointment for a retained port call; reject raw-state,
   wrong-voyage, supplier-contact and self-approval attempts.
3. Quote a PDA, explain an FDA variance and reference actual posted supplier
   bills/registered payments. Review all accessible references independently,
   change a native bill and verify that close requires another current review.
4. File actual NOR/SOF/service events with source references and ordered clocks;
   verify immutability and preserve separate planning/actual times.
5. Approve EN/AR document content, issue a PDF independently, download unchanged
   bytes and verify that a shipment projection references the same attachment.
6. Prepare a successor, approve/issue it independently and retain predecessor
   bytes. Record cancellation without deleting its original artifact/history.
7. Repeat on a phone in Arabic RTL, using the native More menu for secondary
   status actions. Revoke vessel/company/native-bill access and verify source,
   history, report and attachment confidentiality.

Local automated evidence does not set these scenarios to Accepted. Jurisdiction
wording, actual legal authority, full treasury settlement and licensed optional
bridges need their separately documented gates.
