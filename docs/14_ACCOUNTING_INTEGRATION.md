# Maritime Accounting Integration

## Single source

Standard Odoo Accounting is the only ledger, receivables/payables and reconciliation engine. Maritime sources/dimensions do not maintain independent balances. Company/currency/accounts/journals/taxes/localization are configuration; no Majestic Global financial policy is hardcoded.

## Current versus target

Vessel/voyage/shipment link to standard analytics. The prior mg_logistics_accounting adds shipment/voyage/trip dimensions through standard sale/purchase/invoice paths and posted P&L. It is excluded from the maritime suite because it depends on land. Its historical tests do not fulfill the revised maritime financial scope.

Planned M21 is a separate bridge for legal entity, vessel, voyage, charter, cargo, port call, department, technical project, cost category and standard analytic_distribution. It preserves explicit line allocations on consolidated bills and prevents changing posted classifications outside standard authorized reversal/reset.

| Layer | Source / interpretation |
|---|---|
| Original estimate | Immutable approved commercial version |
| Forecast | Revised scenario, not overwrite |
| Budget | Approved envelope/revisions/transfers |
| Reservation | Temporary source-specific exposure |
| Commitment | Authorized outstanding PO/contract |
| Accrual | Standard posted accrual with explicit settlement/reversal |
| Actual | Posted standard income/expense lines |
| Paid | Matched standard payments, not a repeated expense |
| Execution | Bank/cash evidence distinct from payment registration |

Partial receipts/bills transition exposure without double counting. Fuel purchase/consumption cannot duplicate cost. Actual reporting uses recorded historic company-currency balances, not current-rate revaluation. Multi-company reporting cannot add incomparable currencies without approved consolidation rules.

## Responsibility/recognition

Dated contract versions determine cost bearer/payer/revenue party; charter type cannot decide these automatically. Calculation/submission of claims is not recognition. CAPEX/OPEX and drydock/asset treatment require approved finance policy and verified Enterprise Assets integration. Fuel consumption accounting waits for actual Odoo 19 valuation review.

## Financial close

The future wizard checks revenues, draft/unbilled documents, cost/accrual decisions, bunker reconciliation, agency accounts/advances, claims and analytics with reviewer evidence. Outstanding recognized receivables can remain under approved policy. Every result drills to source move line/invoice/operation. Current administrative close does not establish this capability.

Enterprise/localization/Assets/Payroll/bank integration and complete financial anti-bypass remain separate Blocked or Not Implemented gates in the status register.
