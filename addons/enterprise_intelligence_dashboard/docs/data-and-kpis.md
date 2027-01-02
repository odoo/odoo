# Data architecture and calculation policy

## Architecture

```mermaid
flowchart LR
    SO[Sales / invoices] --> ORM[Native Odoo ORM and record rules]
    AR[Receivable installments / payments] --> ORM
    ST[Quants / stock operations] --> ORM
    PO[Purchase orders / orderpoints] --> ORM
    ORM --> DS[Company-scoped Spreadsheet pivots and lists]
    DS --> EX[Executive workbook]
    DS --> SP[Six specialized workbooks]
```

Native models remain the operational source of truth. The addon stores workbook definitions and governance metadata, not a parallel copy of business transactions. Native pivot/list identifiers are workbook-local. Do not join invoice lines to payments, quants or stock moves in a way that multiplies amounts.

## Source mapping and grain

| Source model | Grain | Date basis | Valid use / caution |
|---|---|---|---|
| `sale.report` | Sales order line analytical grain | `date` | Confirmed-order untaxed value and discount; this is not invoiced revenue |
| `sale.order` | Sales order / quotation | `date_order` | Header counts without counting order lines as orders |
| `account.invoice.report` | Invoice product line | `invoice_date` | Verified alternative native analysis source; baseline executive instead uses signed journal-item balance |
| `account.move` | Invoice / journal entry | Invoice/accounting date per definition | Invoice count; do not count line-report rows as invoices |
| `account.move.line` | Journal item / receivable installment | `date`, `date_maturity` | Baseline net invoiced sales = negative posted invoice/refund product-line balance; liquidity receipts = eligible cash-account debits; AR residual is current, not historical |
| `account.payment` | Registered payment | `date` | Payment relationship qualifies liquidity lines; direct payment-state metrics remain a future extension |
| `account.partial.reconcile` | Reconciliation event | Approved reconciliation date policy | Needed for historic AR and cash application; a reconciliation may involve credit notes/write-offs rather than cash |
| `stock.quant` | Product/location/lot/package/owner current balance | Current read time | `quantity`, `reserved_quantity`, `available_quantity` and native `value` |
| `stock.move` | Stock move | Completion `date` | Native valued movement indicators and `value`; exclude canceled moves and avoid double-counting internal transfers |
| `stock.picking` | Warehouse operation | `scheduled_date`, `date_done` | Counts/open backlog/late operations; these are not audited picking accuracy or OTIF |
| `purchase.order` | Purchase order | Order/approval date per definition | Header values are in order currency; do not sum mixed currencies |
| `purchase.report` | Native aggregated purchase order line grain | `date_order` | Baseline uses native converted `untaxed_total`; native report converts order currency and then applies the company/report currency table |
| `purchase.order.line` | Purchase order line | `date_planned` | Product quantity, received quantity and open lines; money remains in order currency unless converted |
| `stock.warehouse.orderpoint` | Product/location replenishment rule | Current native forecast context | Native `qty_to_order`, not an alternative procurement engine |

The generated JSON determines which of these sources are used in each baseline workbook. Rows in this matrix that are required for pending functions are integration requirements, not a claim that those functions already exist.

## Verified Odoo 19 valuation

The inspected source is the current repository, not an earlier Odoo implementation:

- `addons/stock_account/models/stock_quant.py` defines `value` and implements native aggregation of `value:sum` / `value:sum_currency`, even though value is computed. It calls product/lot native valuation and excludes third-party owned quants.
- `addons/stock/models/stock_quant.py` supports aggregation of computed `available_quantity` as quantity minus reserved quantity.
- `addons/stock_account/models/stock_move.py` defines stored monetary `value`, stored `is_in`/`is_out`, and calculated remaining quantity/value.
- `addons/stock_account/models/product.py` computes `total_value`/`avg_cost` under the native costing method and supports historical `to_date` context.
- `product.value` records native valuation adjustments. Do not introduce or depend on a legacy `stock.valuation.layer` model.

A current quant pivot with an arbitrary date filter is **not historical inventory**. Warehouse/location valuation must retain native semantics. The current quant value allocation is not a claim of lot-specific purchase cost where Odoo does not provide one.

## KPI dictionary: approved baseline meanings

| KPI | Definition / formula | Direction | Guard |
|---|---|---|---|
| Confirmed-order sales | Native `sale.report.price_subtotal`, confirmed-order scope | Higher, subject to margin policy | Distinct from invoices and cash |
| Net invoiced sales | Negative posted invoice/refund product-line `balance`, tax-exclusive | Higher, subject to margin policy | Accounting `date`; refund sign comes from native source; do not deduct twice |
| Posted liquidity receipts | Posted `asset_cash` debit lines linked to inbound customer payments; paired internal transfers excluded | Higher | Not bank-settlement certification; outstanding receipt accounts excluded; reversals/refunds remain a separate accounting-policy check |
| Current net trade AR | Sum signed current residual on posted trade receivable lines | Policy-dependent | Includes unapplied credits; not total historic invoice value |
| Current overdue debt | Positive current receivable residual with due date before today | Lower | Null due dates need review; not historic as-of aging |
| On-hand quantity | Sum quant quantity within one compatible product/unit scope | Policy-dependent | Never show a grand total across incompatible units |
| Reserved quantity | Sum native quant reservations in the same scope | Policy-dependent | Reservations overlap on-hand; not an additional stock bucket |
| Free quantity | On-hand minus reservations in the eligible scope | Policy-dependent | Availability for sale may additionally require expiry/quality rules |
| Inventory value | Sum native current owned stock value under native cost method | Policy-dependent | Company/currency and stock-manager permission required |
| Open operations | Eligible operations whose state is neither done nor canceled | Lower backlog | Operational definition must state draft treatment |
| Overdue operations | Eligible open operations scheduled before the current-date cutoff | Lower | Daily cutoff is resolved at dashboard opening; current-day intraday delays are excluded. Reopen after the user date changes; this does not prove supplier/customer commitment breach |
| Reorder requirement | Native orderpoint suggested quantity | Policy-dependent | Review only; no automatic purchase execution |
| Ledger gross result | Negative income account balance minus direct-cost expense balance | Higher | Account-type mapping and period closing/timing govern the result; not product-level realized margin |
| Ledger gross margin | Ledger gross result ÷ ledger income | Higher | N/A when income denominator is zero |

## Financial safeguards

`account.invoice.report.price_margin` and `inventory_value` use **current** `product.standard_price` in the inspected SQL. They are not approved realized gross profit/COGS and are not used for baseline realized-profit claims. The profitability workbook instead shows posted ledger income, direct-cost expense and operating expense by native account types. Its gross result requires company-specific account mapping and closing/timing review; it is not product/customer contribution margin. Realized product gross profit, contribution margin, inventory turnover, DIO, GMROI and CCC need a reconciled accounting COGS mapping and valid opening/closing averages.

Historical receivables require original line balance and dated partial reconciliation events, including currency, credits and write-offs. Filtering current residual by original invoice date is insufficient. Cash collection attribution requires cash-qualified reconciliation events; credit notes and write-offs never become cash.

## Company, currency, units and missing data

- EID serialization enforces the current company on every native pivot/list/ORM chart. Broad allowed-company contexts are narrowed for these sources. Existing unrelated Odoo dashboards retain native behavior.
- Financial amounts use their explicitly documented native/report currency. A single-company scope prevents cross-company currency sums but does not authorize summing purchase/order currencies without conversion.
- Quantity views group by product/unit and disable grand totals. The current quant baseline explicitly selects `owner_id=False`; native valuation also understands explicit company-partner ownership, which is outside that narrower default selection. Stock/current/future flows overlap and are not slices of one donut.
- Zero denominators produce N/A. Unsupported measurements remain unavailable. Access errors are not suppressed into zero or demo values.
- Global period filters apply to dated flows. Current stock and current receivables must be labeled current, regardless of the selected sales period.
- KPI goals, budgets, capacity, quality observations, promises and industry conversions require approved configured data. None are inferred from absent inputs.

## Allocated available / reserved current value

`stock.quant.eid_reserved_value` allocates native `value` in proportion to `reserved_quantity / quantity`; `eid_available_value` is the remainder. Both use native product/lot valuation, preserve negative balances and zero-quantity native-value policy, and expose native computed aggregation under stock-manager field permissions. They are current cost allocations, not separate reservation-specific costs or historical valuation. Transaction tests reconcile 250 = 150 available + 100 reserved and reject unauthorized direct reads and aggregations.
