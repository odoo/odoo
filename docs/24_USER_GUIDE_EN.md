# MG-MMS 19 user guide

This guide covers the MG-SP01 maritime foundation. Consult the implementation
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
accounting or administration authority. Vessel-specific assignment restrictions
are not implemented in MG-SP01; a master with shared operator permissions is
not automatically limited to one ship.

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

## Attachments, access errors and reporting

Attach private source files to their correct authorized record. Do not rebind a
foreign company's document or publish a private vessel attachment. Native
attachment checks follow the linked record. If access is refused, ask
administration to review your combined groups and company selection; do not
share credentials or disable rules.

Do not place personal medical or financial crew information in general vessel
chatter. MG-SP01 has no verified offline capture or ship portal. Use the approved
secure online system, and never approve sensitive financial actions offline.
Report defects with record reference, time, steps and expected result, omitting
passwords, API keys and unrelated personal information.
