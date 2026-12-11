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

## MG-SP04 commercial slice — Verified for the stated SP04 common-code slice

`mg_chartering` is a higher-level domain over the retained agreement, governance
and vessel-security services. It binds a maritime fixture to one existing native
Sales quotation. `sale_crm` supplies the standard opportunity/order relation;
`mg_voyage_estimation` consumes that fixture and supplies independent commercial
studies. Neither new module is imported by a lower shared domain. The suite adds
these two modules to its former twelve-addon closure.

The commercial source, quotation and estimate remain different records. Fixture
approval authorizes the captured quotation and maritime terms, while estimate
approval authorizes the total estimated cost under an explicit TCE methodology.
Only an explicit chartering manager fixes the fixture and confirms the existing
Sales order. Sales remains the sole invoice-generation path. Native service/final
invoicing rechecks unchanged approved fixture terms; expired approval or changed
master tax/quotation terms fails closed. Post-fix downpayment creation is blocked
until a separately tested typed native-wizard bridge is provided.

Original estimates, revised forecasts and scenarios are separate source rows with
retained predecessor/root identities. Posted actuals are a read-only projection of
native analytic entries linked to posted journal items, in company currency. They
do not replace the original study, recognize revenue, create a journal or assert
complete voyage P&L. Access to the estimate never grants native accounting access.

Global company and complete-vessel rules intersect native CRM/Sales roles and
protect fixture/estimate approval history through typed source links. Native
customer quotation sharing retains its standard Sales semantics; private internal
fixture/study evidence is a separate maritime security boundary. Documents, Sign,
Assets and other licensed Enterprise bridges remain Blocked by absent source and
runtime. See [technical design](07_TECHNICAL_DESIGN.md), [financial source
semantics](14_ACCOUNTING_INTEGRATION.md) and [implementation
status](26_IMPLEMENTATION_STATUS.md) for the executed verification gates.

## MG-SP05 operational bridge

`mg_voyage_control → mg_voyage_estimation → mg_chartering` adds the voyage/control presentation and behavior above retained domain anchors. The actual suite now composes 15 custom addons without a reverse dependency into shared governance or voyage. `mg.voyage.cargo` remains the cargo allocation identity; no duplicate cargo model is created.

Planned terms participate in shared approval material; typed execution/report facts serialize through a separate protected voyage revision. Vessel-row locking serializes planned reservation and actual-execution exclusion. Immutable readiness, administrative-close and commercial-planning records retain actor/time/source/hash. Native Odoo ACLs/rules and private filestore delivery apply across these records. This bridge creates neither a financial ledger nor an inventory movement.
