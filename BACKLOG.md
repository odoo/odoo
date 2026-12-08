# MG-MMS 19 delivery backlog

Controlling scope: maritime brief of 2026-12-02. Existing logistics functionality
is retained, with independent maritime installation. Status vocabulary:
Not Implemented, In Progress, Blocked, Implemented — Not Verified, Verified,
Accepted. No item is Accepted without named owner UAT evidence.

| Phase | Deliverable / completion gate | Current work |
|---|---|---|
| MG-SP00 | Repository identity, source audit, benchmarks, dependency and Enterprise gap assessment | Verified locally — Enterprise/Odoo.sh gates remain Blocked; final evidence in numbered docs |
| MG-SP01 | Native maritime masters, company boundaries, General Cargo vessel structures, responsive control center, clean install and upgrade | Verified locally — Enterprise/Odoo.sh gates remain Blocked; final evidence in numbered docs |
| MG-SP02 | Effective/versioned DoA, transaction snapshots, delegation/escalation, conditional and vessel-specific access with accumulated-role tests | Verified for current common-code slice — 85 clean/upgrade methods, 115 mixed regression, actual races/source upgrade/UI passed; Enterprise/owner acceptance and wider later-domain assurance remain separate gates |
| MG-SP03 | Complete Vessel360 operational/technical/commercial links and ownership responsibility matrix | Verified for current common-code slice — 119 clean/upgrade and149 mixed methods, prior-source preservation, amendment concurrency and8 bilingual/responsive native forms passed; future-domain360 links and Enterprise/owner acceptance remain separate |
| MG-SP04 | Chartering, versioned estimates, sensitivity, original/forecast/actual separation | Verified for stated common-code slice — clean225/upgrade225, mixed255, real source preservation/race/UI/CI; broader freight/hire schedules and financial amendments remain In Progress |
| MG-SP05 | Voyage control, report/event clocks, readiness, forecasts and documented exceptions | In Progress — increment 01 adds voyage classification and typed operational report payload/event checks; increment 02 adds approved port calls and server-controlled actual arrival/departure; increment 03 adds leg clocks, forecast/readiness/closure evidence; independent DB race harness and additional budget/close/security tests added; actual results, report corrections, full UI/UAT remain pending |
| MG-SP06 | Cargo packages, stowage/tally/damage and technical capacity allocation | Not Implemented beyond existing shipment/cargo links and master limits |
| MG-SP07 | Port agency PDA/FDA and authorized immutable maritime documents | Not Implemented |
| MG-SP08 | Auditable contract-specific laytime and claims lifecycle | Not Implemented |
| MG-SP09 | Tanks/ROB/stock-linked fuel operations and performance | Not Implemented |
| MG-SP10 | PMS scheduling, material usage, hull surveys and Project drydock | Not Implemented beyond standard equipment/readiness references |
| MG-SP11 | Marine requisition-to-pay and vessel inventory with channel-wide gates | Not Implemented |
| MG-SP12 | Protected crew profile, qualifications, work/rest, agency/direct employment and localized payroll | Not Implemented beyond existing assignments |
| MG-SP13 | QHSE/SMS, versioned applicability, statutory readiness and insurance | Not Implemented beyond existing vessel certificate checks |
| MG-SP14 | Versioned environmental factors and applicable verified reporting | Not Implemented |
| MG-SP15 | Maritime-only standard accounting dimensions, P&L and financial close | Not Implemented; legacy land-coupled accounting is not pulled into new suite |
| MG-SP16 | Budget lifecycle/concurrency, treasury separation and intercompany controls | Not Implemented |
| MG-SP17 | Authenticated adapters and encrypted tested ship/shore offline synchronization | Not Implemented beyond preserved mock outbox subset |
| MG-SP18 | Eight real-data dashboards, KPI formulas and drilldown/export | Not Implemented beyond foundation overview and native lists |
| MG-SP19 | Enterprise UAT, asset authorization, migration, load/security/restore acceptance | Blocked in part by Enterprise/Odoo.sh access; local foundation tests proceed |
| MG-SP20 | Reviewed PR, Odoo.sh development/staging, owner UAT, signed production release | Blocked for remote hosting/production; local delivery is independently reviewable |

For each future slice, first refine its requirement IDs in `docs/requirements.json`,
then implement models, rules, workflows, native views, integration, meaningful
tests and documentation. Do not mark a capability complete because its module
name appears in the planned dependency graph.

### SP05 acceptance checkpoint (e4bd668)
- Verified Community19: 279 clean and 279 upgrade methods, no failures or errors; both concurrency harnesses passed.
- Report correction history and exact SP04 prior-source upgrade rehearsal are added but not verified until CI succeeds. Full bilingual browser review, licensed Enterprise/Odoo.sh and owner acceptance remain open.
