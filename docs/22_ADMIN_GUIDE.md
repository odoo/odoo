# MG-MMS 19 administrator guide

Scope: MG-SP00 assessment and MG-SP01 maritime foundation. Refer to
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
| Maritime Operator | Existing `mg_logistics_core.group_logistics_user` | Operational records within enabled companies; existing operational ACLs apply. Not restricted to a single vessel. |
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

**Vessel-level assignment restrictions are Not Implemented in MG-SP01.** The
Vessel Master/Chief Engineer designations do not filter operational records to
one vessel. Do not provision field access that depends on this missing control.
Its design, implementation and compound-role tests belong to MG-SP02. Company
record rules are active independently of this future capability.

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

## Approvals, audit and operational states

The reused approval engine matches explicit company/model/amount policies. No
match or multiple matches block submission. Independent approvers, sequential
or parallel quorum, expiry, protected state writes and material-change
invalidation are the existing behavior. The full delegation/risk/department
matrix, emergency authority and anti-splitting policies are later-phase work.
Configure no policy from example test values.

The audit model permits append through private server workflows and prevents
ordinary edits/deletions. A database administrator is outside that application
control boundary. Audit-reader permission does not authorize policy changes.
The maritime-only foundation must not be described as having a completed
financial closing engine merely because a voyage can pass an administrative
review/closure state.

## Upgrades and operational incidents

Follow `21_DEPLOYMENT_GUIDE.md` and `25_BACKUP_RECOVERY.md`. Keep external
integrations neutralized in development/staging; no provider connection is
verified by the foundation. Ship-to-shore offline capture is not present in this
phase, so do not collect sensitive approvals or payments through a supposed
offline interface. Before upgrading, back up database and filestore, preserve
technical IDs, run migration checks on a restored copy, and retain rollback
instructions. Production access and release acceptance require separate approval.
