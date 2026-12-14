# MG-MMS 19 user guide

This guide covers the MG-SP01 foundation, MG-SP02 governance/security and the MG-SP03 vessel-management slice. Consult the implementation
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

## Vessel agreements and responsibility versions — SP03

`mg.vessel.agreement` retains a company contract reference with a separate record
for each version. Selecting a type does not decide ownership, cost allocation or
payment responsibility. Enter the actual reviewed contractual terms; the record
alone does not establish legal enforceability.

1. Select the correct company and search the existing reference before preparing
   a new agreement. Record its relationship type, covered vessels and effective
   start and optional end date.
2. Record each vessel's explicit parties using existing Odoo Contacts. Add cost
   rules using the company's cost categories and separately identify responsible
   party, cost bearer, payer and revenue beneficiary. When rebilling is allowed,
   select its recipient explicitly.
3. Review and submit the version under the company's agreement policy. Eligible
   independent approvers use their own accounts. Preparation permission does not
   authorize self approval or activation.
4. After independent approval, a user with the explicit **Agreement Manager**
   role activates the version. Every vessel needs party and cost-rule coverage,
   and approval must be current at activation. Activation creates no invoice,
   ledger balance or bank transfer.
5. Retain the version, approval and activation references. Do not force protected
   state fields, edit retained terms or replace protected evidence bytes.

A joint A+B agreement requires access to all covered vessels. Permission for A
alone does not disclose the shared contract, request, decisions or attachments.
Ask administration to review the appropriate grant instead of moving private
files or publishing a public link.

## Amendments and as-of responsibility

Use the amendment action to open the wizard and enter an effective start,
optional end and reason. It creates a linked new draft containing the prior
business terms. Review that draft, amend only its terms, then obtain independent
approval and explicit activation. The earlier record's dates, material terms and
snapshot remain retained.

An explicit supersession date controls cutover: dates before it use the earlier
applicable version, and dates on or after it use the new applicable version
within its own end date. A later approval-deadline expiry does not rewrite terms
that were already activated. When resolving a vessel, cost category and date,
missing or multiple applicable rules stop for review unless the applicable
contract series is explicitly selected. The engine does not infer parties from
the type or choose the first visible agreement. Refer conflicts to the contract
and finance owners.

## Working Vessel 360° links

Available smart buttons open actual authorized agreements, voyages/cargo
references, equipment/maintenance, crew, certificates and native stock/analytic
records where installed and permitted. Inspect the source record for its detail.
An analytic link is not a new maritime P&L, and equipment records do not imply a
complete PMS, bunker, insurance or later commercial workflow. Vessel master
owner/manager contacts remain the recorded profile; contract activation does not
silently overwrite them.

Executed results and acceptance status belong to the implementation register.
This guide does not establish Enterprise/Odoo.sh verification or owner UAT.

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

Use an explicit company/model approval policy for `mg.vessel.agreement`.
A policy restricted by a single `vessel_id` does not match a multi-vessel
agreement source. Company-currency amount and applicable shared date/department/
risk/budget-reference conditions remain supported; all-vessel access and
contract as-of effectiveness are separate from activation approval validity.

## SP04 chartering and commercial studies

Create the opportunity and quotation in native CRM/Sales, then bind the existing quote to a fixture with vessels, laycan and agreement version. Submit for independent approval; the chartering manager fixes it through guarded native order confirmation. Quote edits before fixing revoke old authority.

Create a commercial estimate with distances/speeds/days/cargo, revenue/cost lines and fuel profiles. Choose an explicit company TCE methodology. Use the revision wizard for a scenario or revised forecast; approved originals remain unchanged. Actuals use accessible posted native analytic entries in company currency and are separate from commercial estimates. Post-fix downpayments and financial amendments are deferred; expired authority or changed billing terms fail closed.

## MG-SP05 Voyage Control Center

Create a voyage with its type, vessel, itinerary, dates and applicable cargo. Optional fixture/study anchors must match and carry independent authority before commitment. The generated reference and legal entity are permanent. Submit, obtain independent approval, inspect configured readiness and use the guarded departure action. A departed voyage cannot return to draft to change its vessel or erase departure.

Start/complete sea passages and arrive/depart port calls from their individual records. Planned dates and server actual clocks remain separate. Complete active sailing/arrived children before voyage completion. Suspension preserves departure; resume rechecks current readiness.

Prepare a vessel-report draft with its actual event time, type and readings. Explicitly mark whether coordinates are an observed position; unknown position is not a measured0/0. Save the draft before adding private stored binary evidence. File to freeze facts/files. For a correction, open the correction action on the latest filed revision, give a reason and complete the new linked draft; the original remains intact. Files also lock at financial handover.

Managers may capture an approved-estimate budget basis or forecast with a reason. Each version retains its source, currency and values; this does not reserve money or post accounting. Fuel/ROB readings are observations, not reconciled stock or recognized costs. Administrative review/close evidence does not certify complete financial closing or statutory readiness. This slice has no offline client.

## MG-SP06 General Cargo and holds

Use the existing shipment/line/voyage-allocation identities. Select customer, shipper, consignee and notify party from native contacts, and commodity/product, units and package type from native Odoo masters. Physical packages describe customer-carried cargo; creating them does not make the goods company-owned inventory.

Record line/package mass in kilograms and voyage allocation/tally mass in metric tonnes: 1 tonne = 1000 kg. Volumes use m³, dimensions metres and package counts integral pieces. Select the same vessel's hold/hatch and explicit stowage evidence. Do not exceed the source line or configured hold limits. Complete the native shipment routing requirements before planning. Configured capacities do not replace approved stability/stress software or the master's decision.

Save a loading/discharging observation as draft before uploading private binary evidence. Filing preserves its facts, actor/time and bytes. Discharged weight and packages cannot exceed effective loading. Correct a filed observation through a reasoned successor: the old head remains effective while its correction is draft, and a filed replacement substitutes its quantities without deleting history. Never reset a filed observation or rewrite its source binding.

Condition/damage/shortage/securing observations are evidence, not claim recognition, settlement or technical certification. Shared cargo requires complete vessel/commercial scope; an ID or file URL does not grant access. Financial handover/closure freezes new operational/file changes. Actual runtime verification and owner acceptance are recorded separately in document26.


## Reviewed contractual laytime — MG-SP08 subset

1. Open Laytime & Commercial Claims with access to the actual company, vessels, voyage and charter source.
2. Create a statement for a voyage bound to a genuinely fixed fixture. Reference/company/customer/currency are generated or source-derived.
3. Enter the actual contract clause, commencement, notice, calendar, allowances, pooling and agreed rates; explicitly confirm the terms.
4. Bind loading/discharging operations to their actual port call and immutable filed NOR/start/completion events. Record acceptance/reference when the contract requires it.
5. Enter local calendar windows and referenced exceptions, priorities, counted factors and phase applicability. No universal holiday/legal calendar is assumed.
6. All-Time-Saved despatch requires a sufficient future notional-expiry horizon. Review the retained intervals and counting rules through expiry.
7. Calculate Reviewed Terms and inspect input/output hashes, counted intervals and separate demurrage/despatch amounts.
8. Submit for independent review. An independently authorized reviewer approves under the configured company policy.
9. Preserve approved versions. Explain a correction, prepare a new version, recalculate and obtain independent review again.

Calculation/review does not recognize income or create invoices, payments or
stock movements. The complete dispute/recognition/settlement claim lifecycle
is not delivered by this subset. Linguistic/editorial and owner acceptance
remain separate gates.
