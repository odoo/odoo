# MG-MMS 19 administrator guide

Scope: MG-SP00/SP01 baseline, MG-SP02 governance/security and the MG-SP03 vessel-management slice. Refer to
`26_IMPLEMENTATION_STATUS.md` and the executed test report before treating a
capability as Verified. Enterprise/Odoo.sh acceptance requires the licensed
Enterprise target; local Community test results do not establish that outcome.

## Installation and company preparation

Install the current `mg_maritime_suite` from the configured custom addons path.
Keep the earlier `mg_logistics_*`, `mg_vessel` and `mg_voyage` technical IDs: the
maritime application extends their records and does not rename or duplicate them.
The maritime suite does not require the earlier land transport installation.
Never uninstall a historical addon on a database with live records merely to
hide its menus. Validate an upgrade and backup first.

Configure legal entities through standard Odoo Companies. Kuala Lumpur is the
corporate management context and Turkey the maritime legal-entity context from
the project brief, not authority to create entities, charts of accounts, country
localizations or exchange rates automatically. Validate each entity's actual
legal name, ownership, currency, timezone and allowed users before production.
The maritime profile/classifications are descriptive settings; they do not
replace Odoo's company security boundaries or legal registration.

Countries, currencies, contacts, products, units, stock locations, employees,
equipment and analytic accounts remain their native Odoo records. Configure
financial localization and standard application permissions separately. No
financial authority limits or production approval policy are shipped.

## Assign designations separately from permissions

`mg_maritime_governance` provides the twenty job titles listed in the brief as
native Odoo groups under **Maritime Role Designations**. A title grants internal
user membership only. In particular, **Chief Financial Officer**, **Accountant**,
**Treasury Officer**, **Internal Auditor**, **System Administrator** and
**Integration Service User** are not automatic grants of the corresponding
sensitive application permissions.

Functional permissions are selected explicitly:

| Bundle | Actual implication | Practical limit |
|---|---|---|
| Maritime Operator | Existing `mg_logistics_core.group_logistics_user` | Operational records within enabled companies; assigned-vessel global rules apply when explicitly activated. |
| Maritime Configurator | Operator plus existing `group_logistics_manager` | Master-data and shared approval-policy configuration. No standard accounting/payment/user-administration authority. |
| Audit Reader, separately assigned | Existing `group_logistics_auditor` | Read append-only logistics audit metadata within enabled companies. Does not change or delete events. |
| Standard Odoo application roles | Explicit native roles chosen by authorized administration | Grant only the required Accounting, Purchase, Inventory, Maintenance, HR, or Settings rights. Job title does not select these. |

Use native **Settings → Users → Access Rights** with an authorized access-rights
administrator. A Maritime Configurator is not a user-administration role. Do not
share accounts between a master, engineer, integration service and shore staff.
No passwords, API keys, real employees or production users are installed by this
addon.

Odoo ACLs and group rules accumulate. Review the user's complete group set, not
just one title, using a dedicated test account before rollout. Adding standard
Accounting or Settings roles changes effective privileges. The test suite checks
that adding all twenty titles to the maritime operator does not itself add
accounting/payment/configuration authority; it cannot certify an arbitrary later
organization-specific group combination.

## Explicit vessel scope

The **Assigned Vessels Only** group activates global rules over the static
`Assigned Maritime Vessels` field on the native user Access Rights form. Empty
assignments mean no access to vessel-owned records. Adding Operations Manager,
Maintenance or HR roles does not override that global rule. **Explicit
Fleet-Wide Access** overrides the vessel restriction only; company and application
permissions still apply. Titles such as Vessel Master do not select either group.

Use a settings administrator to assign these reviewed groups/vessels on the
native user form. A Governance Officer has the typed
`res.users.action_set_maritime_vessels(vessel_ids)` operation for other internal
users within enabled companies; it grants no general native user-administration
ACL. Officers cannot alter their own vessel scope. Do not add user-administrator
rights merely to call that allowlisted operation. Revocation clears cached rule
domains. Recheck the user's company membership and accumulated groups afterward.

A route principal must have source-write access at submission and vote. Assign
reviewers only the vessel/company/application scope their approved duties need;
delegating a seat does not supply missing source access. Settings administrators
and superuser remain administrative trust boundaries.

## Master-data setup and controls

1. Create maritime contacts and descriptive service-role flags on native Contacts.
   A contact being an agent, owner or crew agency grants no login authority.
2. Configure company-owned maritime locations and ports; enter UN/LOCODE and
   timezone from verified reference material. A format check does not prove a
   code's official allocation. Terminals remain associated with their port.
3. Configure vessel and certificate classifications. Do not assume a regulatory
   requirement applies to every flag, tonnage, voyage or cargo.
4. Create the vessel with a unique internal code and IMO number where applicable.
   Existing checksum rules validate format; they do not verify an external registry.
5. Record general cargo holds, hatches and cranes with approved source references,
   capacities, dimensions and safe working loads. These are master limits, not a
   stability, stress or heavy-lift approval calculation.
6. Configure standard maintenance equipment, crew references and certificates
   through their existing apps and maritime links, with the needed application ACLs.

Cross-company relational links are rejected on the server. A user with access to
multiple companies must still select matching company records. Do not publish
private vessel attachments or store medical/financial crew files in general
vessel chatter; specialist data privacy controls remain later-phase work.

## Policy configuration and recorded approval

1. Use **Approval Policies** with explicitly authorized policy administration.
   Configure company/source model, minimum/maximum company-currency amount,
   independent named approvers, quorum/route mode and validity days. Zero maximum
   means unbounded. Do not derive production authority from test fixtures.
2. In **Scope and Routing**, set optional effective dates, department, vessel,
   voyage, budget reference, risk and anti-split window. Empty optional conditions
   mean unrestricted for that condition. The budget reference does not check a
   budget balance. Exactly one matching policy must remain after conditions and
   normalized aggregate amount are applied.
3. Choose parallel/quorum, sequential or exclusive mode. Sequential order is the
   retained ascending user-ID principal order and requires every selected user;
   it is not an arbitrary stage designer. Creator, actual submitter and beneficiary
   cannot approve, including by delegated seats.
4. Configure **Emergency and Escalation** only from approved policy. Emergency
   needs its own independent route/quorum and the requester's explicit group and
   reason. Escalation creates reviewer activities, never new approval authority.
5. Review **Immutable Versions**. A material policy edit records a new version;
   existing requests keep their old evidence and fail live policy validity until
   a new authorized submission. Do not edit history or force state fields.

Submission converts source currency with Odoo's server-date rate, captures
immutable material/policy JSON and records the actual submitter. Child terms are
part of the voyage snapshot. Source changes invalidate authority. The source
Governance page links to its current request, deadline and digest; request
history shows actual actor/principal decisions and opens the original transaction.

With anti-split hours enabled, company/model/beneficiary requests in pending or
approved status within the configured window contribute their base normalized
amount once. A shared company lock/revision protects concurrent submissions.
A beneficiary is required. This is a deterministic related-request control, not
a budget reservation or fuzzy fraud-detection service.

## Temporary delegation

The explicit **Governance Officer** group grants configuration/delegation duties,
not native financial posting, payments or user administration. Use **Approval
Delegations** to create a draft containing principal, delegate, company, dates,
optional model/policy and optional company-currency cap. A second officer who is
neither requester nor party selects **Activate Independently**. An active grant
cannot be edited: use **Revoke** and create a replacement. Chains/cycles and
overlapping duplicate grants are blocked. One actual actor fills only one seat.

## Audit and operational states

Use the separately authorized audit reader or manager to inspect **Security
Audit History**. Successful native user/group/ACL/rule/API-key mutations retain
permission metadata and original actor; credential values and key labels/secrets
are omitted. Events remain company scoped. Ordinary users cannot forge/edit/delete
history. A database administrator or trusted addon is outside this application
immutability boundary. See `sp02_audit.md` for the reviewed hooks and exceptions.

Before SP02 rollout, identify legacy approved or ongoing voyages. The system
does not invent prior immutable approval evidence. A Governance Officer selects
**Request Reapproval**; independent current-route decisions occur without
resetting operational state/timestamps/history. Rejection leaves that state
intact, safety suspension remains available, and approval never automatically
resumes it. Financial review/close requires current valid approval. The voyage's
administrative close still is not the complete later maritime financial-close
wizard or a certificate of settled liabilities.

Certificate evidence must be private, company/source compatible and immutable
once referenced. Upload a new attachment to replace evidence; do not modify its
bytes, rebind it, issue a token or make it public. Original-actor source access
is checked even on old public/token binary paths.

## Upgrades and operational incidents

Follow `21_DEPLOYMENT_GUIDE.md` and `25_BACKUP_RECOVERY.md`. Keep external
integrations neutralized in development/staging; no provider connection is
verified by the foundation. Ship-to-shore offline capture is not present in this
phase, so do not collect sensitive approvals or payments through a supposed
offline interface. Before upgrading, back up database and filestore, preserve
technical IDs, run migration checks on a restored copy, and retain rollback
instructions. Production access and release acceptance require separate approval.

## SP03 agreement administration and Vessel 360°

`mg_vessel_management` extends the existing vessel record and provides a
versioned contractual record in `mg.vessel.agreement`. Each approved/activated
version retains its own identity and terms under the same company reference.
The suite adds this capability; it does not replace the vessel, contact,
approval, inventory or analytic records already in use.

Assign the explicit **Agreement Manager** group only to approved contract
administrators. It is separate from independent approval authority. An operator
may prepare and participate in an eligible independent route, but cannot infer
activation authority from an operations or job-title designation. The manager
must still have enabled-company and all-covered-vessel access. Configure a
company/model approval policy for `mg.vessel.agreement` and review conflicts,
amount/currency and delegation as in SP02. No production policy is seeded.

For shared agreements, a user restricted to assigned vessels must have access to
all covered vessels. Access to A does not reveal a joint A+B contract, its terms,
request, decisions or attachments. Children also require source and destination
vessel access. Verify the actual accumulated role set; a finance or maintenance
role must not quietly widen maritime contract scope. Do not solve an access
error by publishing evidence or granting a shared superuser account.

Prepare approved standard Contacts, vessel references and company cost
categories (`mg.reference.type`, kind `cost`). The contract administrator records
the agreement type, covered vessels and inclusive validity dates, then explicitly
records parties and responsibilities. Each covered vessel needs party and cost
responsibility coverage before activation. The financial dimensions are separate:
responsible party, cost bearer, payer, revenue beneficiary and, where applicable,
rebilling recipient. Agreement type supplies no automatic allocation; the
administrator must enter the actual reviewed terms. These records are not a
parallel ledger and do not create invoices, payment execution or balances.

Use the native submission/decision workflow first, then the manager activation
action with current independent approval. Terms are protected after approval and
activation. Review the recorded activation actor/time and immutable approval
snapshot. A contract's recorded validity dates govern as-of responsibility after
activation; later approval-deadline expiry alone does not change those terms.
The software does not establish that a contract is legally enforceable.

Amend activated terms through the amendment wizard, supplying an effective start,
optional end and reason. Review the copied draft and change only the new version;
submit it to independent approval and then activate it explicitly. The new
version identifies its predecessor, while the older dates, material terms and
snapshot remain retained. The explicit supersession date defines cutover; dates
before it retain the older applicable version. Concurrent amendments must not
create duplicate version numbers or fork the series.

Missing or multiple applicable responsibility rows stop resolution. If several
agreements may apply, select the reviewed agreement series or correct the terms;
never add a type-based fallback or choose the first visible record. Private
candidate checking also stops a hidden match from being silently ignored.
Investigate the contract, vessel, cost category and requested date with an
appropriately scoped administrator without exposing other vessels' terms.

Vessel 360° exposes working links only to installed, authorized data: agreements,
voyages and cargo references, equipment/maintenance, crew, certificates and native
inventory/analytic records where available. Smart-button access is checked again
on the server. A native analytic link is not a new vessel P&L, financial-close
wizard, bunker ledger, full PMS, insurance engine or future commercial module.
Master owner/manager contacts remain the vessel's recorded profile; an agreement
version does not silently overwrite that profile or invent historical changes.

For acceptance, use the SP03 UAT cases and actual evidence in document26. Keep
Enterprise/Odoo.sh staging, legal/financial policy review, later consumer
integrations and owner sign-off as separate gates.

SP03 approval-policy boundary: configure an explicit `mg.vessel.agreement`
company/model route with normalized amount and applicable shared effective-date,
department, risk and budget-reference conditions. A single-vessel `vessel_id`
policy does not match this multi-vessel source. Do not infer approval authority
for an A+B agreement from A's route. All-vessel record permissions and contract
as-of dates remain distinct checks.

## Chartering and estimation setup

Assign Chartering Desk User and explicit native Sales access; assign Chartering Manager only to designated fixing/configuration staff. Configure independent company/model approval policies and dated TCE methodologies with no assumed financial defaults. Maintain native FX rates and correct service products/taxes/UOM. Assign all covered vessels to restricted users or use the explicit fleet-wide role. Actuals need an appropriate native accounting role; the maritime role never grants it. Review expiry/master changes before billing fixed fixtures.

## MG-SP05 voyage control administration

Upgrade the actual suite and verify the Voyage Control Center, passages, port calls and vessel reports under the intended users' accumulated groups/company selections. Assign complete fixture/study vessel scope; restricting a user to one vessel cannot expose an A+B commercial source. Original planning-source scope remains effective even after an editable voyage clears its anchors. Do not work around scope errors by widening every user to fleet-wide access.

Configure explicit voyage approval routes and vessel readiness inputs; no default financial authority or legal applicability matrix is supplied. A new voyage receives a generated stable reference and explicit type; its legal entity cannot be changed later. Fixture/study anchors must match and carry live authority before commitment. Draft planning evidence requires an approved study, manager authority and a reason.

Reports may be prepared as drafts, then receive stored binary attachments after the draft has been saved. Filed facts/files are permanent; corrections are new linked drafts with reasons. Files also lock at financial handover. Do not upload medical/payroll information into general operational reports. Late exact authorized UUID retries return the existing identity; inspect state rather than assuming a retry changes it. New ingestion after handover/closure requires an implemented authorized later process, not direct state edits.

Readiness history captures configured facts and administrative close records review evidence. Full statutory compliance, reconciled bunker/stock consequences, financial close and encrypted offline client are outside this slice. Use the implementation-status record to distinguish tested common code from Enterprise/Odoo.sh or owner acceptance.

## MG-SP06 cargo configuration and control

Use native partners/products/units/package types and the existing vessel hold/hatch/crane masters. Enter real technical source references, capacity limits and approved stowage references; no ship list, authority amount or regulatory applicability is seeded as policy. A zero/unconfigured capacity is not an engineering approval. Preserve legacy shipments' unknown managed-cargo/hold/package facts until an authorized source mapping exists.

Assign complete company and vessel scope for shared cargo. A shipment linked to A and B cannot be exposed as a complete source to an A-only operator; additional accounting/sales/operations roles must not relax the global restriction. File upload/download requires the original source authority and private binding. Source IDs and native menu visibility are not authority.

Filing protects observations and stored bytes. Operational corrections append a reasoned successor; do not reset a filed tally/survey into draft or edit its predecessor. Keep physical package and planned allocation changes inside their allowed planning state. Confirm readiness from the actual configured technical data, then record operational loading/discharging facts through typed actions. Cargo evidence does not execute payment, recognize a claim or certify statutory readiness. Financial handover/closure remains a boundary for new observations/file changes.


## MG-SP08 reviewed calculation setup

Install the19-addon maritime suite and grant Laytime Analyst or Commercial
Claims Review as appropriate, together with original charter/voyage access.
Company and full-vessel rules still apply to accumulated roles. Configure an
actual dated mg.laytime.case approval policy with independently authorized
reviewers and the company's approved delegation limits; no operative policy,
rate, financial threshold or regulatory calendar is seeded by installation.

Operators must use a genuinely fixed charter source and immutable filed port
facts. The statement currency/counterparty come from that source. Set an
explicit IANA working-calendar timezone and DST boundary policy when the
contract uses weekly windows. Timezone choice is independent of the user's
screen timezone. Enter actual agreed rates, allowances, notice and exceptions.
A foreign-currency financial review requires a dated native exchange rate.

Reviewed versions and calculation snapshots are permanent; use reasoned new
versions and archival. Unsigned uploads cannot be rebound as calculation
source evidence. Calculation/approval does not create or recognize an invoice,
payment or inventory transaction. Full claims lifecycle remains pending.
