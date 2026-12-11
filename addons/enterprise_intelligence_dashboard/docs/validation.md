# Validation report and acceptance plan

## Current evidence boundary

This document records the checks executed below and defines the remaining acceptance plan. Full financial/stock acceptance and load benchmarks remain **not executed**. The three supplied visual references were reviewed manually and translated into compact live presentations; automated geometry checks exercise 1280×720.

| Executed check | Result | Evidence / boundary |
|---|---|---|
| Local Odoo 19 installation and addon upgrade | Succeeded in the current development environment | Parent installation log `/workspace/eid-install.log`; follow-up upgrade/test log `/workspace/eid-test2.log`; this is not Odoo.sh or production deployment |
| Odoo integration tests, 2026-12-04 | 20 methods; 0 failures, 0 errors | Latest run in `evidence/odoo-tests.log`; native queries and security serialization on the local test database, including share-reassignment, legacy-share serving, governance-metadata and explicit-copy-default regressions; not representative financial reconciliation |
| Nonzero confirmed-sales reconciliation | Passed for two companies | Transactional test fixtures create confirmed service orders of 270 (after a 10% discount) and 1,100 untaxed; each serialized native sales source returns exactly its own company's subtotal and excludes the other company; fixture data rolls back |
| Standalone generated-JSON and format checks | 7 passed | `evidence/workbook-tests.log` |
| HOOT scorecard component tests | 5 passed | Actual runner result in `evidence/hoot-tests.png` |
| Actual browser smoke | Passed, no JavaScript errors | 7 English dashboards, 3 Arabic dashboards, right-side Arabic navigation, mobile, refresh and native KPI drill; `evidence/browser-results.json` |

## Automated checks included

`tests/test_dashboard.py` contains Odoo TransactionCase checks for EID source company scope, dynamic date replacement, unauthorized access, Arabic selection, preserving core dashboard behavior, blocked public snapshot sharing and absence of operational sample fallback. It also executes every declared pivot and ORM chart aggregation under a non-superuser executive role, checks native global-filter field chains and reconciles nonzero confirmed service sales in two companies through the actual serialized source. These checks passed in the local installed Odoo test database. Test fixtures are not dashboard operational sample data.

`tests/validate_workbooks.py` can run with Python's standard library against generated JSON. It checks the seven bilingual workbook pairs, native live-source structure, no embedded operational demo records, formula/source contracts and dictionary-independent schema invariants. Static checks do not execute Odoo formulas, RPCs, ACLs or browser rendering.

```sh
python addons/enterprise_intelligence_dashboard/tests/validate_workbooks.py
```

## Functional and language acceptance

For every workbook: open as an authorized reader, select the current company, filter dated flows, inspect a KPI source, click a chart/list to native records, refresh, and confirm language-specific labels. Test Arabic RTL and English LTR at desktop/tablet/mobile widths with actual screenshots. Check long product/customer names, negative values, empty data, permission errors and chart tooltips. Verify native Spreadsheet formula evaluation and JavaScript console errors in an actual browser.

## Financial reconciliation protocol — not yet a signed report

| Check | Procedure | Acceptance |
|---|---|---|
| Net invoiced sales | Compare identical posted invoice/credit-note product-line scope, company, currency and accounting-date period with native journal/invoice analysis | Match within documented currency rounding; invoice dates may differ from accounting dates |
| Trade AR | Compare current signed posted receivable residual against native accounting with same account/partner/company scope | Explain unapplied credits, rounding and timing |
| Overdue AR | Reconcile positive residual installments using identical due-date cutoff | Multi-installment invoices and null due dates reviewed |
| Posted liquidity receipts | Compare posted positive cash/bank asset debits linked to customer inbound payments; exclude paired internal transfers | Distinguish from outstanding receipts, bank evidence, reversals and invoice allocation |
| Cash confirmation | Trace eligible receipts to approved cash/bank matching evidence | Credit notes, write-offs and reversed/rejected payments excluded |
| Currencies | Test company-currency source amounts and original-currency records separately | No unsupported mixed-currency sum |

Exercise partial payments, one payment for many invoices, prepayments, unapplied credits, write-offs, rejected payments, exchange differences and previous-date queries. Historical AR remains unavailable until a dated-reconciliation implementation is validated.

## Inventory reconciliation protocol — not yet a signed report

| Check | Procedure | Acceptance |
|---|---|---|
| Quantity | Match native quant report with same internal locations/product/unit/company/owner scope | Product-unit quantities reconcile |
| Reservations/free stock | Reserve and unreserve a transfer, refresh both reports | Free = on-hand minus native reservations |
| Current valuation | Compare native `stock.quant.value` and native stock valuation with matching scope/costing policy | Differences explained, not silently adjusted |
| Ownership | Receive third-party consignment and compare physical vs owned value | Third-party stock does not inflate owned inventory |
| Internal transfer | Move between warehouses and reconcile company stock totals | No duplicated company inventory value |
| Movement scenarios | Partial receipt/delivery, returns, scrap, count adjustment and negative stock | Correct native quantities and source traceability |
| Historical valuation | Compare native product valuation with approved historical context | Current quant date filtering is not accepted as historic valuation |

Repeat for FIFO, AVCO, standard cost, lot valuation, landed costs and product-unit conversions where installed/configured. Quality/expiry eligibility requires its own installed modules and explicit policy.

## Security and load benchmark — not executed

Use the role/company matrix in [security](security.md). Inspect native source RPC requests, data returned, original-record actions, downloads and sharing endpoints. Confirm an unauthorized user cannot serialize an EID workbook and native source ACLs still reject confidential fields.

Measure cold/warm opening, common filter refresh, detail opening and concurrency on representative data. Record Odoo workers, PostgreSQL version, record counts, users, browser, hardware and percentile timings. The brief's 3-second/2-second targets are acceptance goals, not measured results. Investigate quant value aggregation cost at scale and chart/list cardinality before production.

The reference-specific visual smoke also passed for all three screens at 1280×720: right navigation, left exception rail, six analytic panels, expected KPI strips, no horizontal/vertical overflow in the reference viewport, native worksheet toggle and Odoo app menu. See `evidence/reference-results.json`. Native available/reserved current-cost allocations reconcile 250 = 150 + 100 with protected direct-read/aggregate access in three additional transaction tests.
