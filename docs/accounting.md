# Logistics accounting integration

This release extends standard Odoo 19 Accounting, Sales and Purchase. It does not create a general ledger, balances table, payment execution service or separate costing ledger.

## Recorded dimensions

`account.move`, `account.move.line`, `sale.order` and `purchase.order` receive `mg_shipment_id`, `mg_voyage_id` and `mg_trip_id`. The relations are company checked and use `ondelete='restrict'`. Assigning a dimension also requires read access to its operational record. Standard accounting ACLs and record rules remain authoritative: an Operations User does not gain accounting access by installing this addon.

The journal item is the reporting source. Invoice header dimensions supply missing values on income and expense journal items during `_post`; explicit line allocations are preserved. Receivable, payable, tax and other balance sheet lines do not receive defaults. Header and line dimensions cannot be changed while an entry is posted. Standard authorized reset-to-draft controls still apply. Row locks serialize logistics dimension edits against posting. Derived report measures cannot be set through `create` or `write`.

## Standard invoicing paths

- Sales uses Odoo's `_prepare_invoice`, `_get_invoice_grouping_keys` and `sale.order.line._prepare_invoice_line`. Logistics dimensions are copied to the header and lines. Orders with different dimensions are kept in different invoice groups.
- Purchases uses `purchase.order.line._prepare_account_move_line`. Odoo 19 consolidates purchase invoices by company, vendor and currency inside `action_create_invoice`. Therefore this addon intentionally copies dimensions to each bill line rather than assigning the first PO's dimensions to a consolidated bill header.
- Standard sale/purchase line links and invoiceable quantities govern sequential repeat invoicing. There is no additional chartering or shipment invoice generator. This is not an exactly-once guarantee for arbitrary concurrent custom calls or independently created manual invoices.
- Standard `analytic_distribution` on journal items and order lines is preserved. This release does not automatically synthesize analytic plans or distributions from logistics metadata.

## Posted profitability

Open **MG Logistics → Posted Profitability**, select one enabled company and optional dates/operation, then open the pivot, journal item list or graph. Standard **Accounting: Read-only** access is required in addition to the relevant operational access.

Only posted income and expense journal items carrying at least one logistics dimension are included. The measures are derived from Odoo's `account.move.line.balance`:

```text
Revenue = -balance for income and income_other accounts
Cost    =  balance for expense, expense_other, expense_depreciation,
                   and expense_direct_cost accounts
Margin  = Revenue - Cost
```

Credits to expense accounts and customer refunds therefore reduce cost/revenue naturally. The report uses the company's accounting currency, as recorded by Odoo using the entry's accounting date and exchange-rate rules. It does not revalue historical amounts using today's exchange rate. The company filter prevents summing different company currencies in the delivered report. This is a contribution report for tagged posted entries, not a claim that all operating costs have been accrued or allocated. Untagged expenses and balance sheet advances are excluded. The same journal item may describe shipment, voyage and land trip dimensions; do not add the totals of those separate views together.

## Financial closure gates

- Voyage closure requires standard accounting read access, at least one linked posted income/expense item, no linked draft journal entry and the operational module's documented reviewer/closure notes and valid workflow state.
- Land trip closure requires a posted settlement entry of the same company, settlement metadata referring to the trip, and each allocated order's posted customer invoice referring to its shipment or this trip. Linked draft entries block closure. The land module checks customer, invoice type, POD and delivery workflow requirements.
- These gates provide recorded evidence and a review checkpoint. They cannot prove that no unrecorded liability exists, and they do not implement a full settlement subledger, bank confirmation or automated accruals.

## Explicitly outside this release

Budget reservations and concurrent commitment control; purchase/payment approval enforcement; treasury; bank execution and confirmation; intercompany accounting; localization-specific accruals and prepayments; shared-cost allocation; voyage estimates; TCE; fuel inventory valuation/consumption costing; truck/vessel/route/contract profitability; matching and reconciliation automation.

No automatic accounting entry, account code, tax, chart of accounts or monetary delegation policy is supplied. Configure and validate the company's accounting localization before using actual financial documents. The Odoo 19 fuel valuation changes require a separate source review and acceptance test before the deferred bunker modules are implemented.

## Verification

`mg_logistics_accounting/tests/test_accounting.py` covers posted-only P&L reporting, explicit allocation preservation, immutable posted dimensions, measure forgery, operational role isolation, company mismatch and the standard sales/purchase preparation hooks. Test execution results belong in the generated validation report; the presence of these tests alone is not evidence they passed.
