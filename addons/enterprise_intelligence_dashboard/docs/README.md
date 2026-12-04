# Enterprise Intelligence Command Center — Odoo Spreadsheet

مركز القيادة الذكية للأعمال، مبني على **Odoo Spreadsheet الأصلي** داخل تطبيق Dashboards. هذه حزمة تأسيسية تضم سبع لوحات متصلة ببيانات أودو؛ لا تمثل اكتمال النطاق المؤسسي المكون من 26 لوحة وجميع مؤشراته.

The implementation uses native Odoo Spreadsheet dashboards, pivots, lists, charts and drill-through. It does not create a separate reporting database or replace Odoo core code. Arabic and English workbook definitions share the same source policies.

## ما يمكن استخدامه / What is provided

- Executive overview: the approved baseline metrics available from the installed native sources.
- Sales: confirmed sales orders, order discounts and quotations from sales sources. The executive workbook's net invoiced sales is a separate accounting measure.
- Collections and receivables: posted payment-linked liquidity debits, current outstanding debt and due-date exceptions, with their different meanings stated.
- Inventory: current on-hand, reservations, free quantities and native Odoo 19 valuation; quantities stay grouped by product/unit.
- Warehouse: operation states, completed operations and overdue open operations.
- Procurement: purchasing pipeline and native replenishment requirements for review.
- Profitability: accounting-source analysis only where the source and measurement policy support it; unimplemented realized-cost ratios are not silently estimated.

The final source list and cells are the generated workbook JSON, not a promise to calculate every KPI in the original brief. Missing data or unsupported measurements must remain unavailable, not become fabricated facts. An empty native query may return a real zero, whereas access failures remain errors.

## التشغيل / Use

1. Select one active Odoo company before opening a dashboard. EID data sources are scoped to that current company on the server.
2. Open the Enterprise Intelligence dashboard group and select a specialized workbook.
3. Apply the supported period/product/customer/category filters. A period filter applies to flows, not to current inventory or current residual balances.
4. Open native chart/pivot details to inspect original records. Native access rights still apply.
5. Refresh native Spreadsheet data after operational changes, or use the optional 60-second polling refresh. A refresh request time is not a verified successful-refresh timestamp. Event-driven invalidation and the requested 3–10 second SLA are not established by this baseline.

The source workbooks contain no operational sample-data fallback. EID roles intentionally imply native accounting-read or sales/stock/purchase manager roles as listed in the security configuration. Assign them with care; they are not all read-only business roles. Native business-model record rules and protected fields still apply.

Templates are code-owned: the custom action disables native edit/builder controls and serializes the reviewed language-specific files. Personal dashboard editing is not implemented. Arabic labels, mirrored card placement and the Odoo RTL shell are provided; the installed native Spreadsheet grid does not support a fully RTL canvas. Exact Arabic grid behavior requires browser acceptance.

## Documentation

- [Scope and acceptance matrix](scope.md): all 26 requested areas, baseline coverage and pending work.
- [Data architecture and KPI policy](data-and-kpis.md): grains, currency, units, receivables and Odoo 19 valuation.
- [Security](security.md): authorization boundaries and export/sharing risks.
- [Odoo.sh installation](installation.md): staging installation, verification and rollback.
- [Validation report and test plan](validation.md): implemented automated checks and unexecuted acceptance work.

The three reference images were supplied in the follow-up and now guide the compact default presentations. A representative operational company dataset is still needed for populated-chart acceptance, full accounting reconciliation, load benchmarks and production approval. Current screenshots use the actual empty local test database.
