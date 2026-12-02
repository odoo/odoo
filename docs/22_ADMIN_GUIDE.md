# MG-MMS 19 administrator guide

Scope: MG-SP00/SP01 baseline plus MG-SP02 governance and security. Refer to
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
