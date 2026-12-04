# Scope and acceptance matrix

Status meanings: **Baseline** = one of the seven supplied native Spreadsheet workbooks, covering only its implemented live sources; **Partial** = related baseline data exists but the requested specialist function is not completed; **Pending** = no completed specialist implementation. None of these statuses imply acceptance testing or production readiness.

| # | Requested dashboard | Status | Boundary / remaining work |
|---|---|---|---|
| 1 | Executive Command Center | Baseline | Available live overview; full 13-strategic-KPI definition, budgets, CCC and historical ratios need approved sources |
| 2 | Sales Performance | Baseline | Confirmed-order/quotation analysis; executive invoiced sales is separate; conversion cohorts, lost sales, PVM, forecasting and targets pending |
| 3 | Collection Performance | Baseline | Posted payment-linked liquidity debits/current debt; bank settlement certification, collection attribution and CEI pending |
| 4 | Accounts Receivable | Partial | Current residuals through collections; historical aging/reconciliation and installment-as-of reconstruction pending |
| 5 | Credit Risk | Pending | Credit exposure policy, limits, promises, default definition and customer risk scoring |
| 6 | Inventory Intelligence | Baseline | Current stock/valuation; advanced movement classifications and stockout-day history pending |
| 7 | Inventory Valuation | Partial | Native current quant valuation; dedicated financial reconciliation, historical snapshots and impairment policy pending |
| 8 | Inventory Aging | Pending | Remaining-receipt aging, configurable buckets and estimation disclosures |
| 9 | Stock Movement | Partial | Native operation/source access; dedicated movement flow cohort and internal-transfer deduplication analysis pending |
| 10 | Stock Availability | Partial | Current quantities by product/unit; quality/expiry eligibility rules and historical availability pending |
| 11 | Warehouse Operations | Baseline | Native operation states and dates; measured productivity, capacity and audited OTIF pending |
| 12 | Procurement | Baseline | Purchasing pipeline/native sources; procurement savings and cash funding scenarios pending |
| 13 | Supplier Performance | Pending | Supplier scorecards, quality observations, promised-date cohorts and measured reliability |
| 14 | Replenishment | Partial | Native orderpoint visibility; approved review workflow and transfer recommendations pending |
| 15 | Demand Forecasting | Pending | Model fitting/backtesting, seasonality, WAPE, bias and scenario planning |
| 16 | Product Performance | Partial | Product groupings in live analyses; complete Product 360 page and integrated lifecycle pending |
| 17 | Inventory Optimization | Pending | ABC–XYZ/FSN classifications, carrying cost, optimization policies and backtests |
| 18 | Customer Intelligence | Partial | Customer sales/debt groupings; lifecycle cohorts, retention and net profitability pending |
| 19 | Profitability | Baseline | Available approved accounting views; realized COGS allocation, contribution and GMROI need reconciliation |
| 20 | Selling Costs | Pending | Direct/allocated cost model, allocation rules and accounting validation |
| 21 | Branch Performance | Partial | Current-company isolation; branch hierarchy and comparable budgets require company-specific setup |
| 22 | Sales Team Performance | Partial | Native supported source groupings only; complete team targets and collection attribution pending |
| 23 | Targets & Budgets | Pending | Approved targets, versioning, ownership and variance policy |
| 24 | Alerts & Exceptions | Partial | Native exception lists; deduplicated activity engine, owners and action history pending |
| 25 | Data Quality & Reconciliation | Pending | Dedicated financial/inventory controls, exception lifecycle and signed reconciliation reports |
| 26 | Dashboard Configuration | Pending | Reviewed code-owned bilingual templates; custom action disables native editing; governed KPI builder/personalization pending |

## Cross-cutting gaps

- Native Spreadsheet is the requested implementation surface, embedded in a small OWL command shell. A complete custom right sidebar, alert engine, Product 360 page and drag-and-drop KPI builder are not claimed.
- No capacity heatmap, industry conversion or stock aging data is invented.
- Live data is retrieved by native Odoo sources under user authorization, with optional 60-second polling. This is distinct from event-driven refresh or a measured latency SLA.
- Scope does not include generating procurement orders automatically.
- Visual identity follows the supplied navy/gold palette. The supplied three references guide the compact presentation; see visual-comparison.md for implemented geometry and remaining data-dependent differences.
- Arabic labels, right alignment/mirrored cards and Odoo's RTL shell are supported; a fully RTL native Spreadsheet grid is not supported by the installed library.
- Financial reconciliation, security testing with production roles, large-data load tests, browser/RTL regression and Odoo.sh installation remain acceptance gates until executed and recorded.
