> Historical MG Logistics scope (2026-12-01). The controlling maritime brief and current delivery are documented in MG_MMS_README.md and numbered docs (2026-12-02).

# Scope and traceability

هذه النسخة تنفيذ تشغيلي أولي قابل للتثبيت والاختبار، وليست تنفيذًا مكتملًا لجميع مواصفات المنتج. يوضح الجدول أدناه كل وحدة طلبها المستخدم؛ لا توجد حزم فارغة لإظهار اكتمال غير حقيقي.

**Partial** means a real subset is implemented in the named addon. **Deferred** means the requested specialized capability has not been implemented. **Implemented** is used only for the installation bundle itself, not for the complete ERP specification. Installation/test outcomes are reported separately from functional coverage.

## Shared foundation

| Requested module | Status / actual addon | Delivered subset and remaining work |
|---|---|---|
| `mg_logistics_core` | Partial — same addon | Company mixin, company-owned locations/classifications, native menus, sequences and audit helper; broader enterprise configuration remains. |
| `mg_logistics_master` | Partial — `mg_logistics_core` | Logistics locations and configurable reference types reuse standard country/partner/product/currency/UoM models; all specialized taxonomies and pricing references are not supplied. |
| `mg_logistics_company` | Partial — `mg_logistics_core` | Standard `res.company`, required company relations and isolation; group governance/branch configuration package remains. No legal entities are silently created. |
| `mg_logistics_security` | Partial — core and domain security files | Operations/manager/auditor plus domain roles, ACLs, company rules; full executive role matrix, asset-specific access and field-level privacy audit remain. |
| `mg_logistics_approval` | Partial — same addon | Explicit company/model/amount policies, currency conversion, quorum/parallel or sequential approvers, expiration, revision invalidation and anti-self-approval; temporary delegation, escalations, emergency/exclusive/risk/department routes remain. |
| `mg_logistics_audit` | Partial — `mg_logistics_core` | Append-only workflow/policy audit events; full sensitive-model coverage, privilege-change interception and external tamper evidence remain. |
| `mg_logistics_workflow` | Partial — core/approval/domain actions | Server-controlled operational transitions and approval mixin; general configurable workflow designer remains. |

## Maritime

| Requested module | Status / actual addon | Delivered subset and remaining work |
|---|---|---|
| `mg_vessel` | Partial — same addon | Vessel master, identifiers, dimensions, ownership/management history, certificates, crew assignments, equipment link and readiness; full asset smart buttons, tanks, contracts and profitability dimensions remain. |
| `mg_chartering` | Deferred | Contract types, opportunities/estimates, hire/freight, laytime, demurrage/despatch, commissions, off-hire and TCE calculations not implemented. |
| `mg_voyage` | Partial — same addon | Planned/approved/ready/running/completed/reviewed/closed lifecycle, suspension/replanning/cancellation, legs/events/cargo/noon reports, scheduling and readiness; separate budget/cost/readiness/close models and comprehensive exception policies remain. |
| `mg_port_agency` | Deferred | Port calls, NOR/SOF, PDA/FDA, agent advances and settlement not implemented; a voyage leg is not a port agency account. |
| `mg_marine_cargo` | Partial — `mg_voyage` / `mg_shipment` | Cargo records reference unified shipments; specialized marine cargo handling and commercial documentation remain. |
| `mg_bunker` | Deferred | ROB/tanks/receipts/transfers/quality/reconciliation and stock valuation integration not implemented. Noon fuel consumption is operational information only. |
| `mg_marine_pms` | Partial — `mg_vessel` + standard Maintenance | Vessel/critical-equipment extension and readiness checks; scheduled-hour/calendar/condition job generation, spare-parts and work-order integration remain. |
| `mg_drydock` | Deferred | Drydock projects/budgets/work breakdown not implemented. |
| `mg_crew` | Partial — `mg_vessel` + standard HR | Dated vessel crew assignments and basic minimum crew readiness; contracts, rotations, agency crews, service/travel/rest/payroll details remain. |
| `mg_crew_settlement` | Deferred | Crew advances, allowances and settlement not implemented. |
| `mg_marine_compliance` | Partial — `mg_vessel` | Certificate types, validity and vessel-type requirements; flag/tonnage/trade-specific SOLAS/MARPOL/ISM/ISPS/MLC/STCW matrices remain. No legal certification claim. |
| `mg_marine_safety` | Deferred | Incident investigations, safety management and corrective actions not implemented. |
| `mg_marine_insurance` | Deferred | Insurance policies and claim lifecycle not implemented. |

## Land transport

| Requested module | Status / actual addon | Delivered subset and remaining work |
|---|---|---|
| `mg_land_transport` | Partial — same addon | Native TMS orders/trips/routes/loads/drivers/POD with standard Fleet; complete international/contract-carrier operations remain. |
| `mg_transport_order` | Partial — `mg_land_transport` | Orders/lines linked to shipment, service types and shared approval; complete quotation/Sales conversion and order billing orchestration remain. |
| `mg_transport_dispatch` | Partial — `mg_land_transport` | Manual trip allocation, asset/readiness/license/capacity/overlap checks and native views; dedicated dispatch center and recommendation/optimization algorithm remain. |
| `mg_transport_trip` | Partial — `mg_land_transport` | Trip lifecycle, multiple stops, split/consolidated loads and financial evidence gates; comprehensive delay/exception/expense lifecycle remains. |
| `mg_transport_route` | Partial — `mg_land_transport` | Origin/destination, distance, required license category and trip stops; border scheduling, tolls and route optimization remain. |
| `mg_transport_fleet` | Partial — `mg_land_transport` | Extends `fleet.vehicle` with payload/volume/axles/trailer/readiness/permit/analytic fields; detailed technical/ownership and permanent assignment history remain. |
| `mg_transport_driver` | Partial — `mg_land_transport` | Partner/employee reference, availability, license expiry/categories; country-specific work/rest schedules, advances and performance remain. |
| `mg_transport_fuel` | Deferred | Fuel cards/stations/refills and km/consumption variance indicators not implemented. |
| `mg_transport_maintenance` | Deferred | Specialized odometer/hour-based truck work scheduling and stock/cost integration not implemented; standard Fleet is reused. |
| `mg_transport_tires` | Deferred | Serial tire lifecycle, rotation, repairs and operational depreciation not implemented. |
| `mg_transport_tracking` | Deferred | No live GPS/telematics feed, location history or map provider connection. |
| `mg_transport_pod` | Partial — `mg_land_transport` | Delivered/damaged quantities, recipient/time, signature/evidence and trip/load linkage; full returns, rejection, geo-consent and offline capture remain. |
| `mg_transport_compliance` | Partial — `mg_land_transport` | Driver license/category and vehicle permit readiness; full country/activity-specific permit and regulatory rules remain. |
| `mg_transport_settlement` | Partial — land/accounting | Manual linkage to posted settlement journal entry, matched posted customer invoice and closure gates; driver advances/allowances/expense settlement engine remains. |

## Freight and multimodal logistics

| Requested module | Status / actual addon | Delivered subset and remaining work |
|---|---|---|
| `mg_freight_forwarding` | Deferred | Inquiry/quote/carrier selection/consolidation service workflow not implemented; shared shipment is available. |
| `mg_shipment` | Partial — same addon | Unified identity, cargo lines, legs/events/documents, totals and controlled delivery lifecycle; complete booking/exception/cost/revenue models remain. |
| `mg_multimodal` | Partial — `mg_shipment` + voyage/land | One shipment can span multiple legs, voyage cargo and land orders; automated transshipment coordination and complete split/consolidation reconciliation remain. |
| `mg_container` | Partial — same addon | Container identity/type, ISO 6346 validation and company-bound movement history; tariff-based demurrage/detention/storage and complete interchange lifecycle remain. |
| `mg_logistics_booking` | Deferred | Booking/capacity confirmation not implemented. |
| `mg_logistics_tariff` | Deferred | Logistics pricing engine, slabs/minimum/volumetric/contract surcharges not implemented; standard Sales/Pricelists are not replaced. |
| `mg_logistics_documents` | Partial — `mg_shipment` | Shipment document/evidence metadata; authorized legal issuance, immutable versions, Sign integration and QWeb BL/CMR/manifest templates remain. |
| `mg_customs_coordination` | Deferred | Customs coordination case/status/cost workflow and official integrations not implemented. |
| `mg_logistics_warehouse` | Deferred | Specialized storage/handling services and rates not implemented; standard Stock remains authoritative. |
| `mg_carrier_management` | Deferred | Carrier agreements, SLA, insurance/permit validation and performance scoring not implemented. |
| `mg_logistics_claims` | Deferred | Claims/reserves/settlement workflow not implemented. |

## Finance and supply

| Requested module | Status / actual addon | Delivered subset and remaining work |
|---|---|---|
| `mg_logistics_procurement` | Deferred | Standard Purchase is installed; requisition/technical/budget/vendor/approval/three-way/payment enforcement extensions are not implemented. |
| `mg_logistics_inventory` | Deferred | Standard Inventory is installed; logistics-specific spare-part/stock-move dimensions and fuel reconciliation remain. |
| `mg_logistics_accounting` | Partial — same addon | Standard move/line/Sales/PO logistics dimensions, standard analytic distribution, company checks, posting defaults and posted reporting; full dimension matrix and policy-specific accounting remain. |
| `mg_voyage_accounting` | Partial — `mg_logistics_accounting` | Posted voyage P&L and financial closure evidence; accruals/unbilled revenue/estimates/TCE/off-hire remain. |
| `mg_transport_accounting` | Partial — `mg_logistics_accounting` | Posted trip P&L and invoice/settlement linkage; per-km/empty mileage/driver settlement costing remain. |
| `mg_shipment_costing` | Partial — `mg_logistics_accounting` | Actual tagged posted income/expense reporting; estimates, shared allocations, commitments and accruals remain. |
| `mg_logistics_budget` | Deferred | No reservation/commitment/actual budget ledger or concurrency-enforced budget gate is claimed. |
| `mg_logistics_treasury` | Deferred | No payment request/advance/cashflow/bank-confirmation engine; Odoo payment registration is not represented as bank execution evidence. |
| `mg_logistics_intercompany` | Deferred | No automatic intercompany invoices, balancing or reconciliation. Standard multi-company segregation is available. |
| `mg_logistics_profitability` | Partial — `mg_logistics_accounting` | Posted tagged shipment/voyage/trip P&L for one company/currency; vessel/truck/customer/contract/route/OPEX/TCE/unit-economics reports remain. |

## Integration and user experience

| Requested module | Status / actual addon | Delivered subset and remaining work |
|---|---|---|
| `mg_logistics_integration` | Partial — same addon | Company-scoped connectors/outbox, idempotency and payload digest, correlation IDs, retries/dead letters and mock adapter; actual providers, inbound webhook signatures/rate limits and reconciliation adapters remain. |
| `mg_logistics_portal` | Deferred | Customer portal not implemented. |
| `mg_driver_portal` | Deferred | Driver portal/mobile/offline app not implemented. |
| `mg_ship_portal` | Deferred | Captain/chief engineer portal/mobile/offline app not implemented. |
| `mg_logistics_dashboard` | Deferred | No executive cross-domain dashboard or custom dispatch UI; native operational lists and financial pivots are delivered. |
| `mg_logistics_reports` | Partial — domain views/accounting | Native operational views and posted P&L list/pivot/graph; full operational/financial report catalog and legal QWeb documents remain. |
| `mg_logistics_suite` | Implemented — same addon | Installation metapackage for the ten actual addons. This status does not mean the larger specification is complete. |

## Cross-cutting work still required

Full permission accumulation review across all executive/operational roles; user-specific asset access; complete field/method/attachment/medical privacy assessment; verified Arabic translations and RTL/mobile UI acceptance; full upgrade/backup/restore/load/security deployment certification; authenticated provider connections; offline encryption/conflict handling; budget race tests and policy-specific procurement/payment gates.

The supplied master prompt ends midway through its offline requirement. No missing remainder has been invented. No actual credentials, company accounting thresholds, legal entity setup, account numbers or employee assignments are embedded as production policy.
