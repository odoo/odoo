# Solution Architecture

## Decision

MG-MMS 19 is a native Odoo modular monolith: maritime domains and standard ERP share one database and transaction boundary. No Odoo Core fork, external ERP facade or shadow financial ledger is introduced. Existing domain identifiers survive the product-boundary change.

Presentation uses Odoo Web Client, native views, a composed OWL workspace and SCSS tokens. Maritime applications cover commercial, vessel/voyage/cargo, technical, crew and QHSE domains. Shared services cover approval, readiness, responsibility, estimate, laytime and budget rules. Standard CRM/Sales/Purchase/Stock/Maintenance/HR/Accounting remain authoritative. JSON-2, versioned adapters and transactional outbox form the integration layer. PostgreSQL, analytic records and secured filestore form the data layer.

## Bootstrap boundaries

mg_logistics_core remains the company/location/reference/audit base; mg_logistics_approval remains approval; mg_vessel, mg_voyage and mg_shipment remain domain anchors. mg_maritime_core extends these for General Cargo. The wrapper depends on existing domains to preserve already-used IDs; never introduce reverse dependencies from those domains back into the wrapper.

mg_maritime_governance provides the maritime security/role surface. mg_maritime_dashboard provides the foundation control center. mg_maritime_suite composes implemented maritime capabilities only. Old mg_logistics_accounting is excluded because it pulls land transport. M21 requires a separate maritime accounting bridge reusing standard account models.

## Financial layering

Operational models link sources and analytics. Accounting bridges depend on operations and extend standard move/line/payment models; operations do not depend back on reporting bridges. Shared approval/budget services sit below domain bridges. Split broad finance capabilities physically when necessary to avoid supply→finance→supply cycles.

Original estimate, forecast, approved budget, reservation, commitment, accrual, actual and payment remain distinct. Actual reports read posted journal items. Outbox processing uses source idempotency and explicit retry/dead-letter states. Providers remain independently replaceable, with verification only after real connection tests.

## Enterprise boundary

Optional later bridges add Assets, Documents, Sign, Payroll, Spreadsheet and Gantt after exact v19 source review. Common foundation never imports unknown Enterprise models or simulates those products. Missing licensed source is a Blocked acceptance gate.

## Trust/deployment

Company rules intersect role restrictions. Vessel-specific authorization needs explicit assignment semantics and tests; labels are not enforcement. Controllers distrust client IDs/company/offline roles. Odoo.sh feature→development→staging→UAT→production preserves database+filestore backups. Production is outside this slice. See [technical design](07_TECHNICAL_DESIGN.md), [dependencies](08_MODULE_DEPENDENCIES.md) and [deployment](21_DEPLOYMENT_GUIDE.md).
