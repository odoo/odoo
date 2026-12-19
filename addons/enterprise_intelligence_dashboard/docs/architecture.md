# Technical and data architecture

The module extends native `spreadsheet.dashboard` metadata and authenticated serialization. It registers its own client action and reuses the native Spreadsheet dashboard action/components. It owns no operational transaction tables and no parallel aggregate database. The current checkout reports Odoo 19.0; Enterprise-only addon behavior and Odoo.sh deployment remain separate acceptance steps.

```mermaid
flowchart TB
  Generator[Reviewed Python KPI/source registry] --> Templates[14 native Spreadsheet JSON templates]
  Templates --> Serializer[Language selection + role gate + current-company scope]
  Serializer --> Native[Native Spreadsheet model and Odoo data provider]
  Native --> ORM[User ORM ACLs, field security and record rules]
  ORM --> Sales[sale.report / sale.order]
  ORM --> Ledger[account.move.line]
  ORM --> Stock[stock.quant / stock.picking / orderpoints]
  ORM --> Procurement[purchase.report / purchase.order]
  Native --> Drill[Filtered native list/form actions]
```

Each source queries its own grain; no join combines invoice lines, payment lines, quant balances or purchase lines. Grouped monetary values use documented company-currency sources. Period filters map only to appropriate dated flows. Stock and residual receivables remain current balances. The native data provider owns batching, source caches, loading and error states; the custom action refreshes the active workbook on demand or every 60 seconds while visible.

## Native relational context

This is the logical subset used by the module, not a replacement schema or a complete Odoo ERD.

```mermaid
erDiagram
  RES_COMPANY ||--o{ SALE_ORDER : company
  SALE_ORDER ||--o{ SALE_ORDER_LINE : lines
  RES_COMPANY ||--o{ ACCOUNT_MOVE : company
  ACCOUNT_MOVE ||--o{ ACCOUNT_MOVE_LINE : journal_items
  RES_PARTNER ||--o{ ACCOUNT_MOVE_LINE : partner
  PRODUCT_PRODUCT ||--o{ STOCK_QUANT : stock
  STOCK_LOCATION ||--o{ STOCK_QUANT : location
  STOCK_PICKING ||--o{ STOCK_MOVE : operations
  PRODUCT_PRODUCT ||--o{ STOCK_WAREHOUSE_ORDERPOINT : replenishment
  PURCHASE_ORDER ||--o{ PURCHASE_ORDER_LINE : lines
  SPREADSHEET_DASHBOARD_GROUP ||--o{ SPREADSHEET_DASHBOARD : dashboards
  SPREADSHEET_DASHBOARD }o--o{ RES_GROUPS : visibility
```

`sale.report` and `purchase.report` are native reporting views. Current stock value uses verified Odoo 19 `stock.quant.value` aggregation; historical valuation needs a separate approved native context/snapshot strategy. Accounting result uses classified ledger balances and does not infer realized product margin from current standard cost.

## Extension points

- Add a reviewed source/metric to `tools/build_dashboards.py`, preserving grain, date, unit, currency and improvement direction; regenerate both languages.
- Add a dashboard key to the fixed server role mapping, generated templates and XML records together. Sources must expose a company dimension or serialization rejects them.
- Use only native pivots/charts/lists and approved formulas; no user-supplied Python or SQL is executed.
- Keep code-owned dashboard keys on duplicates and restrict governance changes to system administrators.
- Add configured data models only when native Odoo lacks the required measurement, with explicit ACLs, ownership and reconciliation tests.

Review exports separately from public sharing. Public frozen shares are denied for EID at create, write and serving boundaries; native exports remain governed by Odoo policy. Production acceptance must include actual user roles, company/warehouse restrictions, financial/stock reconciliation and representative load tests.
