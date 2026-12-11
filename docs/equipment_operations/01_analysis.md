# EQ-SP01: verified analysis and architecture

Audit date: 2026-12-11. Target: Odoo 19.0, Odoo.sh. No production deployment.
Repository: yehia1002005-bit/odoo. Default remote branch: 20.0 at cbdc8b10d48fd409ed280b75b7138b9bd76cc9f4.
Existing work branch was clean. Isolated worktree/branch: codex/equipment-operations-19,
based on remote 19.0 at 82f6b4675db56be3328e5450885d823023339017.
No AGENTS.md found. Original /workspace/odoo checkout is preserved.

## Reference source audit

These are source reviews, NOT successful installation or security certifications.
No reference code is copied or added as a dependency. Licenses below are manifest
licenses; individual files require review before any future reuse.

| Source / inspected 19.0 SHA | Available functions and quality evidence | Gap, dependencies, license, risk, decision |
|---|---|---|
| OCA/fleet / c61073c1473167fed6c9d22ab061e9e536a7e893 | Fuel logs, inspections/templates, vehicle usage, purchasing; modular ORM addons; tests in fuel/inspection/usage modules | Vehicle focus; no unified dispatch or equipment accounting; AGPL-3 manifests, fleet/account_fleet/purchase dependencies. Review elevated reads in fuel/service modules before reuse. Version manifests say 19; runtime compatibility not tested. Retain as optional candidates, no dependency. |
| OCA/maintenance / 14a5a6be2273775ee2dcbde33de4d0c9004def4a | Hierarchies, certifications, plans, contracts, equipment status, purchase/project/timesheet links; most modules include tests | No operating requests, concurrent reservations, service billing or productivity. LGPL-3 and AGPL-3 mixed by module; contract/helpdesk/maintenance_product may pull external dependencies. Sequence/certification/plan sudo sites need contextual review. Source claims 19; not runtime-tested. Use native Properties for category-specific data; avoid external dependency initially. |
| JayVora-SerpentCS/fleet_management / 336259f218a2f403f41865b516e3362f64fb1916 | fleet_operations and fleet_rent include tests; dealership, vehicle rental and accounting | LGPL-3 manifests; fleet/stock/account/sale/purchase. Vehicle-centric workflows differ from multi-equipment operations. fleet_rent/models/fleet_rent.py:27 reads vehicle_owner with sudo; financial aggregate logic needs currency/source review. Branch/version 19 is not proof of installability. No reuse. |
| FlousFlow/constructflow / 959abc7054d37fd1908d0f1d6363c5beff47a331 | BOQ, project control, material requests, daily labor/equipment logs, progress certificates; tests present | Broad construction app, LGPL-3; project/account/stock/stock_account/purchase and openpyxl. Not dispatch platform. hooks.py updates translated views/menus/fields through SQL, increasing upgrade/cache maintenance risk. Not independently runtime-tested. Do not import the monolith. |
| abgrxenda/rental_management | GitHub returned 404 | May be missing/private; source, license, dependencies and security unverifiable. Excluded. |

Security pattern searches were triage, not proof of exploitable vulnerabilities.
OCA's modularity and test coverage are favorable maintenance signals, not guarantees.

## Native functions verified against checked-out 19.0 source

| Native addon/model | Reuse / gap | Bridge plan |
|---|---|---|
| maintenance / maintenance.equipment, maintenance.equipment.category | Equipment, serial, model, company, vendor, category properties, native MTBF/MTTR (calendar-day definitions, not operating-hour metrics) | Extend the canonical record; never duplicate it. |
| maintenance / maintenance.request | stage_id.done, archive, equipment_id, schedule_date, schedule_end, duration, maintenance_type | Use native requests. Dispatch must reject relevant open corrective maintenance and overlapping planned maintenance. |
| fleet / fleet.vehicle, fleet.vehicle.odometer | Road vehicle identity and odometer | Optional one-to-one equipment link; define authoritative meter before syncing. |
| hr / hr.employee | Employee and user/company linkage | Optional bridge; core dispatch identifies operators by res.users. Qualification records include company/category/expiry. |
| stock / stock.move, stock.picking | Fuel/spares actual movement | Optional bridge; done movement is issue, not measured consumption. |
| sale / sale.order.line | Contracted service quantity and standard invoicing | Optional bridge; approved operating log billing allocation must be unique. |
| account / account.move, account.move.line | Posted financial truth, invoice/currency/tax handling | No automatic duplicate journals from operational cost records. |
| analytic / account.analytic.account | Cost dimensions | Optional analytics bridge; never sum currencies without conversion. |
| project / project.project, project.task | Project linkage | Optional bridge. |
| Enterprise Planning, Documents, Spreadsheet, account_asset, Approvals, web_gantt | Enterprise source/runtime not present | Blocked pending licensed environment. No speculative field or view references. |

## Architecture decisions

1. A single initial application `equipment_operations_management` owns the tightly
   coupled equipment, request, assignment, operating log and meter concerns.
   Do not create both a facade application and a redundant core addon.
2. Native Maintenance is a mandatory dependency because it owns the canonical
   equipment record. Heavy integrations remain optional bridge addons.
3. Odoo res.company (parent hierarchy) represents legal companies/branches.
   Locations are company-scoped physical operating sites. Finer site access is
   explicit per-user allowed locations, with global rules intersecting company rules.
4. Server methods enforce roles/transitions independently of buttons; state history
   and chatter record actors/time. Posted/approved records cannot be deleted or
   edited; corrections require explicit traceable workflows, not context bypass flags.
5. Reservations use half-open UTC intervals [start,end). Lock resource rows in a
   deterministic order, update a lock revision to force a retry under PostgreSQL
   repeatable-read, then check conflicts. Python search-only checks are insufficient.
6. Meter readings lock their meter, forbid decrease versus neighboring readings,
   retain immutable approved values and use a separate meter on replacement.
7. Do not display fake production KPIs. Only approved logs can feed aggregates.
   No mixed-UoM quantity sum or mixed-currency financial sum.
8. Enterprise install/upgrade, mobile/RTL, concurrency and large-volume tests each
   require actual evidence; source inspection is not their substitute.

## Process

```mermaid
flowchart LR
  D[Draft request] --> S[Submitted]
  S --> A[Independent approval]
  S --> R[Rejected / returned]
  A --> W[One or more work orders]
  W --> C[Resource / qualification / maintenance checks]
  C --> B[Concurrent-safe reservation]
  B --> X[Execution and time segments]
  X --> L[Operator submission]
  L --> V[Supervisor approval]
  V --> F[Commercial bridge: standard invoicing]
  V --> K[Operational KPI analysis]
```

## ERD (logical target; implementation status in delivery matrix)

```mermaid
erDiagram
  RES_COMPANY ||--o{ LOCATION : owns
  MAINTENANCE_CATEGORY ||--o{ MAINTENANCE_EQUIPMENT : classifies
  LOCATION ||--o{ MAINTENANCE_EQUIPMENT : locates
  MAINTENANCE_EQUIPMENT ||--o{ METER : has
  METER ||--o{ METER_READING : records
  REQUEST ||--o{ WORK_ORDER : authorizes
  WORK_ORDER ||--o{ ASSIGNMENT : dispatches
  MAINTENANCE_EQUIPMENT ||--o{ ASSIGNMENT : reserves
  RES_USERS ||--o{ ASSIGNMENT : operates
  RES_USERS ||--o{ QUALIFICATION : holds
  MAINTENANCE_CATEGORY ||--o{ QUALIFICATION : qualifies
  ASSIGNMENT ||--o{ OPERATION_LOG : executes
  OPERATION_LOG ||--o{ TIME_SEGMENT : partitions
  MAINTENANCE_EQUIPMENT ||--o{ MAINTENANCE_REQUEST : maintains
```

## Phase gates

EQ-SP01 source and architecture review: completed with unavailable Enterprise and
rental reference explicitly recorded. EQ-SP02 onward must be validated in order.
No phase is accepted on the strength of a manifest or syntax check alone.
