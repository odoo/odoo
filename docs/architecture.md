# MG Logistics Suite 19 architecture

This repository contains native Odoo 19 addons under `custom_addons`. The delivered scope is an initial operational release of a larger product specification. See [scope.md](scope.md) for every requested module and its actual implementation status.

## Native modular monolith

All persistent enterprise records live in Odoo's PostgreSQL database and use the ORM. There is no separate logistics database or external application imitating Odoo. Standard countries, currencies, partners, employees, products, units, vehicles, maintenance equipment, stock locations and accounting records remain their original Odoo models. No Odoo core files are modified for the suite.

The current dependency graph matches the addon manifests. Arrows mean "depends on". Standard Odoo dependencies are shown separately below.

```mermaid
graph TD
  approval[mg_logistics_approval] --> core[mg_logistics_core]
  shipment[mg_shipment] --> core
  vessel[mg_vessel] --> core
  container[mg_container] --> shipment
  voyage[mg_voyage] --> approval
  voyage --> vessel
  voyage --> shipment
  land[mg_land_transport] --> approval
  land --> shipment
  accounting[mg_logistics_accounting] --> voyage
  accounting --> land
  accounting --> shipment
  integration[mg_logistics_integration] --> core
  suite[mg_logistics_suite] --> core
  suite --> approval
  suite --> shipment
  suite --> container
  suite --> vessel
  suite --> voyage
  suite --> land
  suite --> accounting
  suite --> integration
```

| Addon | Direct standard dependencies |
|---|---|
| `mg_logistics_core` | `base`, `mail` |
| `mg_shipment` | `product`, `analytic` |
| `mg_vessel` | `maintenance`, `hr`, `analytic`, `stock` |
| `mg_land_transport` | `fleet`, `hr`, `account`, `analytic` |
| `mg_logistics_accounting` | `account`, `sale_management`, `purchase_stock`, `analytic` |

`mg_logistics_suite` is an installation metapackage. It makes no claim that deferred capabilities have been implemented. The core intentionally combines the requested master/company/security/audit/shared-workflow foundations; specialized operations and accounting remain separate. This avoids many empty installable addons.

## Domain ownership

- `mg.shipment` owns shipment identity, cargo lines, multimodal stage references, events and document records. Voyage cargo and land orders reference the same shipment; transferring modes does not create a new financial transaction.
- `mg.vessel` owns maritime assets and their management history. Relevant equipment remains `maintenance.equipment`; crew members reference `hr.employee`.
- `mg.voyage` owns voyage scheduling, legs, cargo, events, noon reports, readiness and lifecycle. Approval comes from the shared mixin.
- `mg.transport.order` owns transport demand; `mg.transport.load` allocates quantities across trips. Vehicles remain `fleet.vehicle`; the driver profile references a partner and optionally an employee. Stops and POD records belong to the trip.
- `mg.container` owns container identity and movement history; it reuses shipment references and ISO check digit validation.
- Accounting references operational dimensions from an upper dependency layer. Operations do not depend on the logistics accounting bridge. Actual financial results are derived from standard posted journal items.
- Integration owns a transactional outbox and a mock adapter. No provider connection or completed external integration is claimed.

## Transaction and authorization boundaries

Company-owned logistics records have required `company_id`, global company record rules and company-checked relations. Standard model ACLs remain in force. This is company-level isolation; user-specific vessel/vehicle/shipment access matrices are deferred.

Workflow actions validate state and server-side authorization. Approval state fields reject direct writes and imported values. Explicit policy configuration is required; no default approval thresholds are activated. Approval routes snapshot approvers, quorum, sequencing and expiration. Material changes invalidate approval. Self-approval and beneficiary approval are rejected. Audit events are append-only for operational users; this is not a cryptographically sealed or externally retained audit system.

Scheduling, allocation and approval code uses narrow PostgreSQL row locks together with ORM checks and updates. Locks are used to serialize conflicting transactions; they do not replace access checks or the ORM. Distinguish tests inside a transaction from tests using independent database sessions: only the latter can establish concurrent behavior.

The only permitted elevation in the core audit helper appends event metadata after checking access to the source record. It does not expose a generic sudo interface. See the exact helper documentation and integration attempt recorder for narrowly scoped elevation details.

## User interface and language

Delivered views are native Odoo list/form/search/pivot/graph views and use the standard responsive web client. This release does not include a custom OWL dispatch optimizer, customer portal, driver app or offline client. Odoo supplies the LTR/RTL framework; a complete reviewed Arabic translation catalog and mobile/RTL acceptance sweep remain to be delivered.

## Extension rules

New financial modules should depend on the relevant operational domains rather than introducing reverse dependencies. Provider adapters should extend integration contracts instead of embedding credentials or a single vendor in domain models. New approval users must inherit the versioned approval mixin and enumerate all material fields. Future fuel modules must choose one accounting recognition basis consistent with Odoo 19 inventory valuation, so purchase and consumption cannot both create the same cost.

The requested offline specification ends mid-sentence. Offline capture, encryption, conflict resolution, deferred synchronization and restrictions on approvals/payments are deferred pending the complete requirements. Odoo remains the intended central source of truth.
