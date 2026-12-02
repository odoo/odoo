# MG-MMS 19 user guide

This guide covers the MG-SP01 foundation and MG-SP02 governance/security. Consult the implementation
status register for each capability. A job title or visible application name is
not evidence that every commercial, technical or financial workflow is complete.

## Sign-in, company and language

Use your individual Odoo account. The access-rights administrator selects your
allowed companies and explicit functional/application permissions. Select the
correct company before creating a record. Legal entities retain independent
records and accounting; corporate management in Kuala Lumpur does not merge
those entities.

Arabic or English can be selected in your Odoo preferences after language
activation. Odoo supplies the direction/layout behavior. Report missing labels
or right-to-left issues to administration. A translated web page does not prove
that an Arabic PDF template has passed print acceptance.

A designation such as Vessel Master or Chief Financial Officer identifies an
organizational responsibility. It does not automatically grant operational,
accounting or administration authority. The explicit Assigned Vessels Only role and approved vessel assignments
activate asset restrictions; the designation alone does not. Company and
application permissions still intersect, including accumulated functional roles.

## Maritime Control Center

Open the Maritime Control Center application made available to your user. The
foundation workspace uses actual records within your effective permissions and
provides working drilldowns. An empty result means that no matching data is
available; do not substitute demonstration values. The complete eight executive
and specialist financial dashboards belong to later phases.

## Locations, ports and maritime contacts

Search existing locations before creating another. Your master-data
administrator records the company, name/code, location type and country, and
port/terminal, timezone and UN/LOCODE data when applicable. Validate codes against
an authorized source: a format check does not verify the official allocation.
Use native Odoo Countries, Currencies and Contacts rather than parallel records.

Maritime contact flags classify owners, operators, technical managers, agents,
charterers and crew agencies. A descriptive classification grants neither login
access nor authority to pay or approve a transaction.

## Vessel 360° foundation

1. Search the vessel by name, internal code or IMO number.
2. Record the legal company, vessel type, identity and existing owner/management
   contact references. Enter IMO where applicable; the format/checksum must pass.
3. Enter approved general-cargo particulars: holds, hatches, dimensions, capacity
   limits, cranes and safe working load, with their technical source reference.
4. Open available linked records through the vessel's smart buttons.
5. Use your authorized vessel form to update ownership, management, flag or
   operating status. The implemented history retains the covered changes.

Hold and crane master records are technical inputs. They do not calculate
approved stability, stress or heavy-lift plans, and do not replace the master's
and technical authority's responsibilities. Never record an estimate as a
certified operating limit.

## Existing voyages, certificates and approvals

Existing voyage records retain the `mg.voyage` identifier. Select a compatible
vessel, company, ports and schedule, then complete the information required by
the enabled workflow. The current overlap/readiness checks are operational
controls, not a legal certificate of readiness.

Submission requires one explicit applicable approval policy and eligible
independent approvers. Material changes invalidate prior approval when covered
by the workflow. Imports, APIs and direct state edits do not substitute for
approval actions. No production monetary delegation limits are supplied.

An administrative voyage closing state does not demonstrate a complete
financial settlement. Chartering, estimates, claims, fuel, budgets and specialist
maritime accounting are tracked by their own development and verification
phases. Do not infer completion from a workflow state or menu label.

## Submit and review an approval

1. Complete the voyage, itinerary/cargo terms, schedule and beneficiary. On
   **Governance**, record department, risk and budget reference when applicable.
   The budget reference selects a route; it is not evidence of available funds.
2. Submit using the workflow action. Exactly one explicit policy must match
   company/model/conditions and normalized amount. Standard Odoo converts the
   amount into company currency at the submission date. Configured related
   beneficiary requests may contribute to the exposure band.
3. Follow the current approval-request link from Governance to inspect immutable
   transaction/policy snapshots, route, deadline and decisions. Do not edit the
   recorded state or history directly.
4. An independent authorized reviewer signs in with their own account and uses
   Approve or Reject on the source transaction. Source-write access and a current
   eligible route seat are both required. Creator, actual submitter and
   beneficiary cannot approve, including through a delegated principal.
5. The request stays pending until its route requirement is met. Parallel quorum
   requires distinct actors; sequential requires all principals in retained
   ascending user-ID order; exclusive requires one eligible independent vote.

Material edits, policy-version changes and expiry prevent use of old authority.
History remains visible but does not prove current validity. Obtain a fresh
submission through the authorized workflow rather than forcing state fields.

## Delegation, escalation and emergency routes

A governance officer prepares a dated, scoped grant and a different independent
officer activates it. A delegate uses their own account; history records the
principal and actual actor. Delegation never supplies missing source access or
lets one person occupy multiple approval seats. Scope, optional cap, validity
and revocation are checked at decision time.

If explicitly authorized, record a reason and use **Request Emergency Route**.
The configured alternative still requires independent approval and mandatory
readiness. Escalation creates review activities without granting new authority.
Never delay safety incident reporting while waiting for a finance approval.

## Reapproval of an ongoing voyage

A legacy ongoing voyage may retain its operational state without a SP02 immutable
request. The system does not invent historical approval. A Governance Officer
uses **Request Reapproval** and the current independent route reviews it while
operational state, actual times and history remain intact. Rejection does not
return execution to planning. Safety suspension remains available; later approval
does not automatically resume it. Financial review/close needs current valid
authority and remains distinct from the future complete financial-close wizard.

## Attachments, access errors and reporting

Attach private source files to their correct authorized record. Do not rebind a
foreign company's document or publish a private vessel attachment. Native
attachment checks follow the linked record, even for old public/token binary
URLs. New maritime evidence cannot be published, token-shared or rebound. Once
referenced by a certificate its bytes cannot be edited/deleted; upload new
evidence for replacement. If access is refused, ask
administration to review your combined groups and company selection; do not
share credentials or disable rules.

Do not place personal medical or financial crew information in general vessel
chatter. The current scope has no verified offline capture or ship portal. Use the approved
secure online system, and never approve sensitive financial actions offline.
Report defects with record reference, time, steps and expected result, omitting
passwords, API keys and unrelated personal information.
