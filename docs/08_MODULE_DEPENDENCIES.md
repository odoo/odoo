# Module Dependencies

## Current physical policy

SP07 Verified common-code slice expands the actual maritime closure to18 addons by adding
mg_maritime_documents → mg_port_agency → mg_general_cargo. No circular edge or
Enterprise dependency is introduced. The generated docs/dependencies.mmd is the
current manifest graph. SP08 adds mg_laytime_claims over documents and composes19 addons; full new-profile verification is In Progress. The following foundation description records SP06.

The manifest is authoritative. mg_maritime_suite composes mg_maritime_core, mg_maritime_governance, mg_maritime_dashboard, mg_maritime_security, mg_maritime_audit, mg_vessel_management and mg_general_cargo (which brings mg_voyage_control, mg_voyage_estimation and mg_chartering). Core extends retained mg_logistics_core, mg_logistics_approval, mg_vessel and mg_voyage. Voyage already depends on vessel, approval and mg_shipment. Shared/domain anchors never depend back on maritime wrappers. Governance/dashboard depend on core; security/audit depend on governance, never the reverse. Shared approval owns immutable requests/decisions and exposure locks; the governance extension owns policy versions/delegation.

The generated graph must be refreshed from actual manifests before release. The new suite's installed closure must exclude mg_land_transport and mg_container. Existing legacy addons remain on disk; preserving them is not permission to pull them into the maritime suite.

## M01–M26 capability mapping

Future rows are design boundaries, not installed empty packages.

| Code | Capability | Physical boundary / dependency direction |
|---|---|---|
| M01 | Core | mg_maritime_core over retained shared/domain anchors, current slice |
| M02 | Governance | mg_maritime_governance + shared mg_logistics_approval + mg_maritime_security + mg_maritime_audit; current SP02 slice |
| M03 | Vessel | Existing mg_vessel extended by M01; no reverse edge |
| M04 | Ownership | mg_vessel_management → maritime governance/security and retained vessel anchors; current SP03 slice |
| M05 | Chartering | mg_chartering → mg_vessel_management + native sale_crm/sale_management; SP04 Verified for the stated SP04 common-code slice |
| M06 | Estimation | mg_voyage_estimation → mg_chartering; SP04 Verified for the stated SP04 common-code slice |
| M07 | Voyage | Retained mg_voyage → vessel/shipment/approval; mg_voyage_control → mg_voyage_estimation adds the active SP05 bridge |
| M08 | General Cargo | mg_general_cargo → mg_voyage_control + native stock; SP06 stated common-code slice Verified; evidence in document26 |
| M09 | Ports | mg_port_agency → mg_general_cargo + native account/purchase; SP07 verified common-code subset |
| M10 | Documents | mg_maritime_documents → mg_port_agency; native QWeb/attachments and retained shipment-document projection; optional Sign/Documents blocked |
| M11 | Laytime/claims | In Progress mg_laytime_claims → mg_maritime_documents → ports/cargo/chartering; no accounting recognition from calculation |
| M12 | Bunker | Future mg_bunker → voyage/Stock/Purchase/governance |
| M13 | PMS | Future mg_marine_pms → vessel/Maintenance/Stock/Purchase/governance |
| M14 | Hull | Future mg_hull_integrity → PMS |
| M15 | Drydock | Future mg_drydock → PMS/hull/Project |
| M16 | Supply | Future mg_marine_supply → vessel/Purchase/Stock/shared approval+budget |
| M17 | Crew | Future mg_crew → vessel/HR/governance; optional payroll bridge |
| M18 | QHSE | Future mg_marine_qhse → vessel/PMS/crew |
| M19 | Insurance | Future mg_marine_insurance → vessel/QHSE/Accounting |
| M20 | Environment | Future mg_marine_environment → bunker/QHSE |
| M21 | Accounting | Future mg_maritime_accounting → operational domains + Accounting/Analytic |
| M22 | Budget/treasury | Future mg_maritime_treasury → maritime accounting/shared budget service |
| M23 | Intercompany | Future mg_maritime_intercompany → accounting/treasury |
| M24 | Ship/shore | Future mg_ship_shore → selected operations + retained integration service |
| M25 | Dashboards | mg_maritime_dashboard → current core; later per-domain bridges |
| M26 | Suite | mg_maritime_suite → implemented maritime packages, expanded after gates |

A shared budget-control physical module may be introduced below M16/M22 when implemented, preventing a supply/finance cycle. It is not a placeholder package now. Old mg_logistics_accounting and mg_logistics_suite are legacy, land-dependent modules outside the new product closure.

## Validation

Parse manifests and topologically sort. Fail missing dependencies/cycles. Install the suite on an empty DB and assert no land/container dependency. Verify upgrades preserve retained IDs/data. Model bridges above domains prevent mutual operational/financial imports. Current manifests, generated graph and tests must agree before Verified.


## Generated actual maritime manifest graph

Arrows point from prerequisite to dependent. Standard Odoo applications are shown;
exactly 16 custom addons are selected by the current manifests. This is the
source profile under SP06 implementation; runtime installation/upgrade evidence
is recorded separately in document26. It is not the future M01–M26 module plan.

```mermaid
flowchart LR
    analytic --> mg_shipment
    analytic --> mg_vessel
    base --> mg_logistics_core
    hr --> mg_vessel
    mail --> mg_logistics_core
    maintenance --> mg_vessel
    mg_chartering --> mg_voyage_estimation
    mg_general_cargo --> mg_maritime_suite
    mg_logistics_approval --> mg_maritime_core
    mg_logistics_approval --> mg_maritime_governance
    mg_logistics_approval --> mg_voyage
    mg_logistics_core --> mg_logistics_approval
    mg_logistics_core --> mg_maritime_core
    mg_logistics_core --> mg_shipment
    mg_logistics_core --> mg_vessel
    mg_maritime_audit --> mg_maritime_suite
    mg_maritime_core --> mg_maritime_dashboard
    mg_maritime_core --> mg_maritime_governance
    mg_maritime_core --> mg_maritime_suite
    mg_maritime_dashboard --> mg_maritime_suite
    mg_maritime_governance --> mg_maritime_audit
    mg_maritime_governance --> mg_maritime_security
    mg_maritime_governance --> mg_maritime_suite
    mg_maritime_governance --> mg_vessel_management
    mg_maritime_security --> mg_maritime_suite
    mg_maritime_security --> mg_vessel_management
    mg_shipment --> mg_voyage
    mg_vessel --> mg_maritime_core
    mg_vessel --> mg_voyage
    mg_vessel_management --> mg_chartering
    mg_vessel_management --> mg_maritime_suite
    mg_voyage --> mg_maritime_core
    mg_voyage_control --> mg_general_cargo
    mg_voyage_estimation --> mg_voyage_control
    product --> mg_shipment
    sale_crm --> mg_chartering
    sale_management --> mg_chartering
    stock --> mg_general_cargo
    stock --> mg_vessel
    web --> mg_maritime_dashboard
```

Custom closure: `mg_chartering`, `mg_general_cargo`, `mg_logistics_approval`, `mg_logistics_core`, `mg_maritime_audit`, `mg_maritime_core`, `mg_maritime_dashboard`, `mg_maritime_governance`, `mg_maritime_security`, `mg_maritime_suite`, `mg_shipment`, `mg_vessel`, `mg_vessel_management`, `mg_voyage`, `mg_voyage_control`, `mg_voyage_estimation`.

## Planned capability dependency boundaries

This diagram is design only; the referenced future modules are not created as placeholders.

```mermaid
flowchart TD
    M01[Maritime foundation] --> M04[Ownership responsibility]
    M04 --> M05[Chartering]
    M05 --> M06[Voyage estimation]
    M01 --> M07[Voyage operations]
    M07 --> M08[General cargo]
    M07 --> M09[Ports and agency]
    M05 --> M11[Laytime and claims]
    M09 --> M11
    M08 --> M10[Maritime documents]
    M09 --> M10
    M07 --> M12[Bunker]
    M01 --> M13[PMS]
    M13 --> M14[Hull]
    M14 --> M15[Drydock]
    M13 --> M16[Marine supply]
    M01 --> M17[Crew]
    M13 --> M18[QHSE]
    M17 --> M18
    M18 --> M19[Insurance]
    M12 --> M20[Environment]
    M07 --> M21[Maritime accounting bridges]
    M16 --> M21
    M21 --> M22[Treasury]
    M22 --> M23[Intercompany]
    M07 --> M24[Ship to shore]
    M13 --> M24
    M21 --> M25[Full BI dashboards]
    M18 --> M25
```

Approval/audit/budget service dependencies sit below consuming domains; the
future supply module never depends on a treasury module that depends on supply.
Financial metadata is added through higher-level bridges to prevent reverse
imports into the shared vessel/voyage anchors.

## SP03 boundary

`mg_vessel_management` owns versioned ownership/management agreements, explicit
party/cost responsibility lines, the amendment wizard, multi-vessel authority
bridge and Vessel360 navigation. It consumes shared approval/security; those
shared addons do not import it. The security classification extension is an
overridable domain hook, not a dependency back into the agreement addon.
Actual final manifests and generated runtime graph remain authoritative.

## SP04 boundary — Verified for the stated SP04 common-code slice

`mg_chartering` depends on the implemented agreement/security closure and native
`sale_crm`/`sale_management`. `mg_voyage_estimation` depends on chartering; the suite
adds estimation and obtains chartering transitively. Neither new addon is imported
by a lower-level shared model. Native Sales supplies its existing Accounting
integration; the estimate reads posted analytic/journal sources rather than adding
a posting or reverse dependency. Optional Enterprise products remain separate.

The graph above and [standalone Mermaid source](mms-module-dependencies.mmd) are
generated from the current manifests and have an acyclic sixteen-addon custom
closure. Source graph validation is distinct from installation/upgrade execution;
see [implementation status](26_IMPLEMENTATION_STATUS.md) for actual test results.

## MG-SP05 dependency boundary

The suite now selects `mg_voyage_control`; it selects `mg_voyage_estimation` transitively. The bridge owns new operational behavior/views/history above the retained anchors and introduces no reverse import into the shared voyage/governance/security models. Later port-agency accounting, bunker, technical and financial consumers extend these sources through higher-level modules. Native approval/security helpers remain overridable hooks without circular dependencies. The graph is manifest-derived; runtime verification is separate.

## MG-SP06 dependency boundary

`mg_general_cargo` depends on the retained voyage-control/commercial/governance closure and native `stock` for `stock.package.type`. It extends shipment/line/allocation and existing hold/hatch masters rather than importing higher cargo logic into a lower anchor. The suite selects the new bridge and receives voyage-control transitively. Source units, cargo observations and private evidence do not add an inventory ownership or accounting subledger. Full maritime accounting, budget, agency, bunker and integration consumers remain higher future boundaries.


## اعتماديات شريحة سجل الخزانات

`mg_bunker → mg_maritime_security → mg_maritime_governance → mg_maritime_core`. لا اعتماد عكسي؛ الوحدة اختيارية ولم تضاف لحزمة التثبيت الشاملة.
