# As-Built Architecture — MG-SP00 / MG-SP01 / MG-SP02

**Brief:** maritime-only MG-MMS19, 2026-12-02. **Repository:** public fork
`yalnajjar2/odoo1`. **Current feature branch:**
`feature/mg-mms19-sp02-governance`, based on the reviewed SP00/SP01 branch.
**Vendor source:** actual Community19 at
`aa255c890a231708f4b16a467edf9a8235b0020a`. Work does not deploy production.

## Preserved domain identities

Earlier logistics addons remain on disk and retain their records. `mg.vessel`,
`mg.voyage`, `mg.shipment`, `mg.location`, shared policy/audit/history and analytic
links remain the same models/tables/IDs. New maritime wrappers use `_inherit`
and add necessary specialized models. Legacy land/container/land-dependent
accounting bundles remain outside the eleven-addon maritime closure.

| Physical addon | Delivered responsibility |
|---|---|
| `mg_logistics_core` | Company mixin, shared locations/classifications, native access/audit anchors |
| `mg_logistics_approval` | Shared explicit policy baseline, protected approval mixin, immutable request/decision evidence, company exposure synchronization |
| `mg_vessel` | Retained vessel/identity/history/certificates/crew and standard equipment/readiness links |
| `mg_shipment` | Retained unified shipment source and cargo references |
| `mg_voyage` | Retained voyage/legs/cargo/noon reports, controlled execution and reservations |
| `mg_maritime_core` | Maritime company/contact/port/General Cargo master extensions, holds/hatches/cranes and smart actions |
| `mg_maritime_governance` | Explicit functional roles, policy versions/conditions, scoped delegation, voyage material snapshot/reapproval extensions and native views |
| `mg_maritime_security` | Static vessel scope, global accumulated-role rules, guarded assignments, private source evidence/native binary checks |
| `mg_maritime_audit` | Native permission mutation metadata with original actor, IDs and secret omission |
| `mg_maritime_dashboard` | Native OWL foundation workspace and scoped design tokens, actual authorized counts/drilldowns |
| `mg_maritime_suite` | Installation composition of these implemented domains; no placeholder capability modules |

Actual manifests and the installed registry are authoritative. The generated
[dependency graph](08_MODULE_DEPENDENCIES.md), [dictionary](09_DATA_DICTIONARY.md)
and [ERD](10_ENTITY_RELATIONSHIPS.md) describe the current structure. Planned
M01–M26 capabilities are distinguished from installed physical packages.

## Runtime and trust boundaries

Native Odoo Web Client/XML/OWL/SCSS and ORM operate over the same PostgreSQL and
private filestore. Standard Companies/Contacts/Currencies/HR/Maintenance/Stock/
Analytic sources remain authoritative. No parallel identity, general ledger,
budget balance, inventory registry or enterprise database is introduced.

The shared approval service records normalized transaction/policy JSON and
digests, revision/route/deadline and actual principal/actor decisions. Live
consumers recheck policy/material/expiry and source access. Policy edits preserve
old immutable evidence but revoke its authority. Row locks, protected shared-row
revisions and uniqueness guard transitions; configured company/beneficiary
exposure includes hidden related vessels through restricted metadata only.

Dated delegation is independently activated and non-transitive. One actual
actor cannot fill two route seats or launder creator/submitter/beneficiary
conflicts. Escalation changes no authority, and emergency routing never waives
mandatory readiness. Legacy ongoing records obtain explicit new approval
without fabricated history or resetting execution/safety suspension.

Company isolation and global assigned-vessel rules intersect native functional
roles. Static assignments and explicit restricted/fleet-wide groups are
configuration, not job-title defaults. Source/target relation checks and native
attachment/binary hooks prevent moving hidden records or using old public/token
paths to bypass source access. Certificate-bound evidence bytes remain immutable.

The audit hooks follow successful native user/group/ACL/rule/API-key operations;
they record original actors and permission metadata, never credential payloads.
Reviewed narrow elevation purposes are enumerated in [SP02 design](sp02_design.md).
Settings administrators, superuser, trusted addon code and database administrators
remain explicit trust boundaries; this is not externally anchored audit storage.

## Validation boundary

Current Odoo TransactionCase/HttpCase tests cover the implemented invariants;
independent physical-connection scripts test vote and exposure contention;
SP01-source preservation and native bilingual form smoke are release rehearsals.
`scripts/sp02_validate.sh` derives the closure, runs actual install/upgrade/tests
and records a custom-source fingerprint. The evidence package refuses source
changes after validation. Final executed outcomes are in
[implementation status](26_IMPLEMENTATION_STATUS.md), never inferred from file
counts or source declarations.

## Outside the as-built scope

Licensed Enterprise integrations and Odoo.sh staging remain unavailable in this
checkout. Full ownership responsibility/chartering/estimation/laytime, cargo
stowage/tally, agency accounts, bunker/PMS/hull/drydock, crew/QHSE/environment/
insurance, maritime finance/budget/treasury/intercompany, tested encrypted offline
ship-shore and eight full dashboards remain future requirements. Broader
report/export/JSON-2/privacy/penetration acceptance needs consumer-specific
verification. Administrative voyage close is not complete financial settlement.

No production deployment, owner acceptance or certified maritime engineering/
legal/regulatory result follows from this implementation. Continue through the
existing backlog and requirement IDs; do not reconstruct valid models next session.
