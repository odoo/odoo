# MG-SP01 maritime foundation — as built

Status: **Verified** for MG-SP01 foundation behavior on the supplied Odoo19
Community runtime. Final clean installation and full maritime-suite upgrade on a
new `mg_mms_release_test` database both passed **34 test methods, 0 failures,
0 errors**, including all eight foundation methods and the final reverse-equipment
integrity guard. Evidence: `.runtime/mms-install.log`, `.runtime/mms-upgrade.log`
and `.runtime/mms-validation.json` (2026-12-02 UTC). The Arabic catalog also parsed
successfully through the actual Odoo19 `PoFileReader` after module-provenance
comments were added: 75 translated msgids yielded 101 translation records.
Enterprise/Odoo.sh verification remains **Blocked** by unavailable licensed
runtime/access; owner UAT has not been marked **Accepted**.

## Reuse and boundaries

`mg_maritime_core` extends existing `res.company`, `res.partner`, `mg.location`,
`mg.reference.type`, `mg.vessel` and `maintenance.equipment`; no duplicate
company, port, contact, currency, unit, equipment or vessel registry was created.
Original identifiers such as `mg_vessel.vessel_form` and
`mg_voyage.action_voyages` remain in use. New maritime navigation is rooted at
`mg_maritime_core.menu_maritime_root`; old logistics/land menus are not renamed.

The dependency graph is:

```mermaid
flowchart LR
  mg_logistics_core --> mg_maritime_core
  mg_logistics_approval --> mg_maritime_core
  mg_vessel --> mg_maritime_core
  mg_voyage --> mg_maritime_core
```

These dependencies transitively reuse native Maintenance, HR, Analytic and Stock,
and the pre-existing unified shipment foundation. There is no dependency on land
transport, containers or the earlier accounting bridge which depends on land.

## Delivered data and behavior

| Model | Additions and rules |
|---|---|
| `res.company` | `mg_maritime_enabled`, `mg_maritime_role`: configurable profiles; no actual legal entities, currencies or operational business assumptions are seeded. |
| `res.partner` | Eight maritime contact classification flags for vessel owner, operator, technical manager, port agent, charterer, crew agency, classification society and shipyard. Flags classify contacts; they do not grant security roles. |
| `mg.location` | `unlocode`, `maritime_timezone`, `parent_port_id`, `terminal_ids`, restrictions; normalized five-character UN/LOCODE syntax, country prefix, unique company code, terminal/port country and company consistency. Company migration of existing locations is blocked. Official UN directory registration is not queried. |
| `mg.reference.type` | Added cargo-package and operating-area classifications; source/version and effective date range. Existing commodity/cargo/rank/certificate classifications remain standard shared references. |
| `mg.vessel` | Beneficial owner, ISM company, shipyard, delivery date, bale/grain capacities, deck load, recorded technical condition/reference, hold/hatch/crane relations, native smart buttons. All vessel numeric dimensions/capacities also reject negative, NaN and infinite values. |
| `mg.vessel.hold` | Vessel-owned code/name, source reference, volume, weight and tank-top limits, dimensions; unique code per vessel. |
| `mg.vessel.hatch` | Vessel/hold, dimensions and hatch-cover limit; hold and hatch must share a vessel. |
| `mg.vessel.crane` | Vessel-owned crane register, working-load/outreach values, certificate metadata, optional native Maintenance Equipment relation constrained to the same vessel. |
| `maintenance.equipment` | Protected crane binding revision; a linked equipment record cannot later move to another vessel or company. Optional crane/equipment binding requires native Maintenance write permission. |

Technical master company is derived from the parent vessel. Direct company
writes and reparenting are prohibited. Creation explicitly resolves the parent
and writes the real company to defeat forged `default_company_id` context values.
Global company record rules apply to all three new concrete models. Operations
users have read access; Operations Managers have create/write/delete access.
Vessel-specific crew/user access is a later governance acceptance item, not a
claim of this initial shared-master implementation.

## Concurrency and elevation

Crane registration locks and increments a protected revision on linked native
equipment. Equipment reassignment locks the same row before checking incoming
crane links. This ensures a stale REPEATABLE READ transaction cannot miss a newly
committed binding without a serialization conflict. No raw SQL or new ledger is
used.

The reverse equipment guard performs a narrow `sudo()` read of crane relation
IDs after checking the caller's native equipment write authorization. This is
necessary to enforce incoming referential integrity even for Maintenance managers
who have no maritime record ACL. It returns no crane names/documents or business
data, changes no crane and grants no broader user permissions. Source comments
document the boundary.

## Interfaces and localization

Native inherited company/contact/location/vessel forms, lists and master actions
provide the usable interface. Cargo Hold, Hatch and Crane smart buttons filter by
the existing vessel ID and still enforce server rules. Arabic `i18n/ar.po` covers
the new navigation, fields and reference-state labels. Native Odoo supplies RTL
layout; visual and import acceptance is reported by the coordinating release.

## Acceptance tests

`mg_maritime_core.tests.test_foundation.TestMaritimeFoundation`:

1. `test_company_profile_and_standard_identity`
2. `test_unlocode_and_terminal_consistency`
3. `test_unique_master_identifiers`
4. `test_vessel_cargo_equipment_and_smart_buttons`
5. `test_nonfinite_and_negative_capacities_rejected`
6. `test_company_isolation_and_context_forgery`
7. `test_hatch_hold_and_crane_equipment_vessel_consistency`
8. `test_reference_version_dates`

The class uses actual Odoo TransactionCase, including SQL uniqueness, native
record-rule and ACL enforcement, context forgery, forward/reverse equipment
consistency and preserved original XML IDs. Data survival across module upgrade
requires the separate coordinating upgrade smoke test; a TransactionCase alone
does not prove an install/upgrade sequence.

## Explicit non-goals for MG-SP01

These master capacities are user-entered references to approved plans/manuals.
They are not approved stability, longitudinal strength, lift, securing or stowage
calculations. No legal, class, flag, master or engineering decision is inferred
from the fields. Zero values represent unspecified master data, not operational
clearance. Commercial contracts/responsibility allocation, cargo loading/tallies,
bunker/PMS workflows, full compliance applicability, Enterprise bridges and
production deployment remain their later phase requirements.
