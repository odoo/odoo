# Security Matrix

ACLs grant model operations; global company rules restrict company-owned records. Relation validation rejects foreign-company links even for users enabled in both companies. Field groups protect personnel/medical/financial data. Actions/reports recheck source access; attachments remain private and follow their source. Menu/OWL visibility is never authorization.

## Baseline and requested role catalog

Retained Operations User can read/create/write operational vessel/voyage records; Operations Manager adds allowed configuration/deletion of unused records. Audit Reader reads protected audit history. Maritime role labels map first-slice privileges deliberately. They do not automatically grant standard Accounting/Payroll/System Administration rights or constitute an approved organizational DoA.

| Role | Intended scope / boundary |
|---|---|
| Board | Authorized group oversight; no implied posting |
| CEO | Management review; not unrestricted administrator |
| CFO | Financial policy/review; standard financial access separately assigned |
| Commercial Director | Charter/fixture supervision; configured authority |
| Marine Operations Manager | Voyage execution; no statutory waiver |
| Technical Manager | Technical decisions under later matrix |
| Technical Superintendent | Equipment/work follow-up, not accounting |
| Marine Superintendent | Marine supervision and tested vessel scope |
| Crew Manager | Assignment work, separate sensitive HR/payroll access |
| Procurement Manager | Purchasing process, independent approval |
| Accountant | Native Accounting controls/localization |
| Treasury Officer | Preparation/evidence, independent authorization |
| Storekeeper | Native stock; third-party cargo is not owned inventory |
| Vessel Master | Assigned-vessel reporting; legal responsibility retained |
| Chief Engineer | Assigned-vessel technical reports; no offline financial approval |
| Designated Person Ashore | Safety oversight without finance blocking reports |
| QHSE Officer | Scoped incident/audit/CAPA access |
| Internal Auditor | Read evidence; no audit alteration |
| System Administrator | Controlled system configuration |
| Integration Service User | Least-privilege adapter, no shared superuser |

No individuals are preassigned. Test role combinations with standard groups as well as individual roles. Role labels alone never activate vessel restrictions or confer financial authority.

## SP02 explicit security roles

| Role | Actual boundary |
|---|---|
| Governance Officer | Policy/delegation configuration and typed assignment of other internal users' vessels within enabled companies; no own scope changes, native user administration or financial posting rights |
| Emergency Approval Requester | May submit a reasoned policy-defined alternative route; cannot auto-approve or waive mandatory readiness |
| Assigned Vessels Only | Activates global assigned-vessel rules; an empty assignment yields no vessel access |
| Explicit Fleet-Wide Access | Explicit asset-scope override only; company rules and application ACLs remain authoritative |

`mg_maritime_security` applies global conditional rules to vessels, holds/hatches/
cranes, voyages/children, maritime maintenance/equipment, scoped policies/versions
and approval requests/decisions. Assigned-vessel restriction intersects even
accumulated Operations Manager, Maintenance and HR privileges. Settings
administration/superuser remains an explicit trust boundary. Assignment and
protected scope-group changes are server checked; revocation clears rule caches.

## Server/attachment rules

Direct state/approval internals are protected, including context defaults and
native imports. Parent-derived company is checked before child insertion.
Finance/report authority requires standard roles separately. Destination-parent
access is checked before relation changes, including context defaults and batches;
an old-row rule cannot authorize another vessel. Delegation requires the
principal's current source-write access at decision time. Maritime source
attachments remain private/tokenless and cannot be rebound. Certificate-bound
evidence bytes cannot be edited or deleted. Native binary delivery rechecks the
original caller even if an existing public flag or token returned a sudo record.

`mg_maritime_audit` records successful native user/group/ACL/rule/API-key changes
using original actors and permission identifiers. No credentials or API-key
material enters the log. Ordinary users cannot create forged audit events or
edit/delete history. See [audit design](sp02_audit.md) and [SP02 design](sp02_design.md)
for the limited technical elevations; none provides an arbitrary business-read
or workflow bypass.

## Acceptance and evidence boundaries

The source tests positive and negative company/vessel access, accumulated roles,
revocation, self/context forgery, child and maintenance scope, attachment
publication/rebinding/tokens, native HTTP downloads and workflow RPC/import
bypass. Audit tests exercise user/group/ACL/rule changes, secret omission and
ordinary-user immutability. The final run results are maintained in
[implementation status](26_IMPLEMENTATION_STATUS.md).

This is not a full penetration assessment, a complete personal/medical-data
review, verification of every future QWeb/export/report consumer, or provider
integration. The native JSON-2 bearer endpoint is tested for an authorized read
and submission and denial of direct-state/private-method bypass; this does not
verify an external provider. Wider release gates remain explicit in the
requirement register and later slices. No future role or menu inherits a waiver
from this delivery.

## MG-SP03 agreements and evidence

The explicit Vessel Agreement Manager may activate independently approved
versions; it grants no accounting, payment or user-administration authority.
Operational users prepare draft terms and independently vote under configured
company/model policies. Global company and complete assigned-vessel scope apply
to versions, party/cost rules, authority history and amendment wizards, including
revocation and archived excluded vessels. Normal related-record filtering cannot
hide the excluded half of a multi-vessel agreement.

Stored nonempty binary evidence with a matching checksum is snapshotted and
frozen permanently on submission. URL evidence is rejected. Original-caller
private attachment/binary authorization remains required; active/cancelled
contract history cannot be reset to rewrite terms. See `sp03_design.md` for
reviewed fixed-scope metadata lookups and `evidence/sp03-validation.json` for
actual ORM/HTTP tests. User/medical/financial-domain and penetration assurance
beyond these consumers remain later gates. UI captures stay in the local
release archive; public GitHub review contains structured text evidence.

## SP04 roles and scope

| Role | Authority | Boundary |
|---|---|---|
| Chartering Desk User | MG operational source CRUD and native own-sales access | No accounting access, policy configuration or fixing authority |
| Chartering Manager | Native Sales management, maritime configuration, fix/cancel | Independent approval still required; accounting roles remain explicit |
| Audit Reader | Source read under company/vessel rules | Native quotation/accounting reads require their native ACLs |
| Assigned-vessel user | Complete-source assigned vessels only | Added Sales Manager role cannot widen the global asset restriction |

Fixture/estimate source rules also protect child records, typed request/decision links and private evidence. Shared CRM/quotation visibility requires the complete linked maritime scope. Native unbound Sales/CRM remains usable without MG field access. Attachment binary authorization remains the original actor's.

## MG-SP05 scope and immutable evidence

| Surface | Server boundary |
|---|---|
| Voyage and operational children | Enabled company, vessel assignment and complete linked fixture/study scope intersect globally; extra functional groups cannot widen vessel scope. |
| Readiness/close history | Original stored vessel plus current authorized voyage scope; no public create/write/delete or parent-command forgery. |
| Budget-basis/forecast history | History scope plus retained source-estimate scope, including its multi-vessel commercial source after draft anchors are cleared. |
| Approval requests/decisions | Original-actor native source subquery also covers requests made before SP05; cached rules do not retain evaluated source IDs. |
| Report ingest/replay | Authenticate and authorize voyage write before returning an old UUID result; payload/parent conflict rejected. |
| Report documents | Native private source-bound binary access; filed bytes/checksum permanent; no rebinding, public token or late draft-file edits after financial handover. |
| State, actual clocks, history/revision | Typed server actions only; JSON-2, import and context defaults cannot manufacture execution, filing or evidence. |

Narrow metadata elevation is limited to reservation/execution existence and immutable version allocation. It does not read commercial terms, financial balances, report bytes or hidden personal data. Live tests and HTTP/import/download checks are recorded separately in document26; source presence alone is not security acceptance.

## MG-SP06 complete cargo-source scope

| Surface | Required server boundary |
|---|---|
| Shipment/lines/packages | Enabled company and complete optional commercial fixture plus every linked voyage's base vessel/commercial scope; an A+B shipment is not a partial A-only source. |
| Voyage/allocation and retained operational history | Expanded scope also intersects its cargo shipments, preserving the same complete-source restriction through parent/child reads. |
| Tally/survey/correction | Original allocation, shipment and voyage authority; source-derived company/vessel; no rebind, public filing/clock/lineage/default forgery or editable filed predecessor. |
| Effective quantities | Actor-visible facts only; existence-only checks fail closed if required source facts are hidden. No elevated financial/personal/file content. |
| Bound evidence | Native private binary access as the original caller; stored bytes and binding permanent after filing; closed/reviewed/cancelled sources reject changes. |
| Planning and technical masters | Source edits serialize on connected voyage before shipment/vessel; committed terms cannot be widened by child-only writes or extra functional groups. |

Security helpers use the pre-cargo base voyage domain when deriving shipment visibility, then expand voyage scope from those complete shipments. This avoids recursive shipment→voyage→shipment rule expansion. Company consistency and global asset/source rules remain independent of UI visibility and native role-group accumulation. Native stock package-type read permission does not grant warehouse, stock-adjustment or accounting authority. Actual ORM/HTTP/import/file evidence remains a separate acceptance gate.

### SP06 historical source scope

A cargo source requires every participating vessel and its applicable fixture
scope, including archived assets. Its finite domain consumes the pre-cargo
voyage domain, preventing recursive shipment/voyage rule expansion. Requests
and readiness/planning history additionally intersect the scope captured when
created; later source detachment cannot expose old multi-vessel snapshots.
Legacy empty captured scope is not backfilled. Only the narrowly bounded
invalidation hook reads fixed request relationship/status metadata with
elevation, rechecks the original actor's current source/company/write authority
and can write the literal invalidated status. It does not elevate snapshot
reads or create approval authority; see ADR23 and the native security tests.

Native observation creation accepts only an empty evidence collection as a
no-op. Uploads require a saved original-actor-accessible source. Stored bytes
freeze on filing; URL/public/token sharing, rebinding and company changes
cannot bypass that source. Unrelated private native attachment operations keep
their standard behavior.

## MG-SP07 role additions — In Progress

Agency Operations prepares company/source-scoped appointments and quote/claim
lines. Agency Manager approves and activates appointments. Agency Finance
independently approves PDA/FDA and records native financial references/review;
it implies native Accounting read-only access, not payment execution. Native
invoice/payment rules also intersect reference and review snapshots. Missing
access to any reference fails review rather than silently dropping it.

Document Preparation prepares scoped draft content. Document Manager approves
and may issue only if independently configured in the dated issuing authority.
Maker/beneficiary/related-contact conflicts are rejected on the server. Actual
and represented approvers must hold the relevant domain authority. Raw workflow,
creator, capture scope, issue facts and artifact writes are rejected, including
context defaults. Read-only audit ACLs do not grant operational write authority.

Frozen agency evidence and issued document bytes cannot be edited/deleted or
shared by public/token access. Archived sources remain searchable only within
original company/vessel scope. A private source-query hook extends archived
file access without sudo or a public-context authorization switch.


## MG-SP08 native statement controls

Laytime Analyst operates only accessible actual voyage/fixture sources; Commercial Claims Review is required for both actual and represented approver. Standard source roles are independently required. Global company/full-source/captured-vessel rules intersect case, children, immutable results, approvals and source metadata audit. No unsigned uploads can be bound as contractual evidence. Reviewed statements cannot reset or mutate; reasoned revisions preserve originals.
