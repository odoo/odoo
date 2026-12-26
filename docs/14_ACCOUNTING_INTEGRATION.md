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

## SP04 implemented commercial and actual-result boundary

Status: **Verified for the stated SP04 common-code slice**, with actual native Odoo
and release evidence recorded in document26. No new posting, payment or reconciliation engine is added.

A fixture binds one native Sales quotation and derives its total, customer and
currency. Fixing confirms that same order after independent approval and manager
checks. Native Sales is the sole invoice path. Linked final/service invoicing
revalidates the live captured terms and approval; expiry, changed tax definitions
or changed material quotation terms fail closed. There is no second fixture
invoice button/generator. Native invoice counters are authoritative and protected
against direct API forgery. Post-fix downpayment creation is blocked pending a
typed, tested bridge because the native wizard adds a new material Sales line.
No automatic credits or posted-invoice cancellation arise from cancelling a fixture.

The estimate has separate commercial revenue/cost assumptions and captured native
FX at its date. Its approval exposure is total estimated expense; its TCE follows
an explicitly configured dated methodology. These assumptions are neither actual
recognition nor budget/commitment/accrual balances. Forecast/scenario revisions
preserve the approved original. The financial source is never the study line.

### Accessible posted analytic projection

An optional study `analytic_account_id` configures the scope. The read path selects
native `account.analytic.line` rows in the study company where `auto_account_id`
includes that account across native analytic plans. A subquery of actor-visible
`account.move.line` requires `move_id.state = posted` and a permitted income or
expense account type. Both analytic and journal-item read rights are required;
record rules apply independently to the source journal items. No financial
records are read with `sudo()` and no custom group grants Accounting rights.

| Result | Native signed calculation |
|---|---|
| Revenue | Sum analytic `amount` for journal-item types `income`, `income_other` |
| Cost | Negative sum analytic `amount` for `expense`, `expense_direct_cost`, `expense_depreciation` |
| Result | Revenue − cost |
| Currency | Company currency from the recorded analytic source, independent of study currency |
| Count | Number of accessible qualifying analytic allocations, not invoice count |

Refunds/reversals retain their native signs. Draft journal items, manual analytic
entries without a qualifying posted journal source, foreign-company entries and
non-income/expense account types are excluded. Payments are not added as expenses.
An analytic allocation is summed once; its source journal item's entire balance
is not added again. A native analytic drilldown applies destination permissions
again and links through `move_line_id` to the journal source.

The UI distinguishes **not configured**, **restricted**, **no accessible posted
data**, and **available**. An available result describes only the authorized
configured scope. Reusing an analytic account across studies can intentionally
show the same scope in several studies; those projections must not be added as
independent voyage profits. The module does not enforce a one-account-per-voyage
policy, assess completeness of analytic allocation or supply consolidated fleet
P&L. Full M21 recognition/dimension controls, voyage financial close, accruals,
budget transitions, bunker valuation and localization/Enterprise verification
remain separate requirements. See [dictionary](09_DATA_DICTIONARY.md),
[technical design](07_TECHNICAL_DESIGN.md) and [status](26_IMPLEMENTATION_STATUS.md).

## MG-SP05 financial separation

Daily fuel/ROB figures are reported observations: they create no `stock.move`, valued inventory entry or fuel expense. `mg.voyage.budget` and `mg.voyage.forecast` capture approved SP04 commercial study values with original currency/authority; neither maintains a reservation, commitment, available-budget balance or accounting actual. Shared planning and execution revisions are transaction-control counters, not financial postings.

`mg.voyage.close` is immutable administrative review evidence. The maritime-only suite does not claim invoice/accrual/agent advance/bunker/claim completeness or recognized Voyage P&L. When separately installed, the retained legacy accounting bridge keeps its own existing close guards. Native Accounting/Analytic remains authoritative; full maritime dimensions and financial close are SP15, budget/treasury lifecycle SP16.

## MG-SP06 carried-cargo accounting boundary

General Cargo quantities describe goods carried for a customer. Creating a shipment line, physical-package record, allocation, loading/discharging tally or survey does not create company-owned stock, a stock valuation layer, a customer receivable or a journal entry. Native company inventory for fuel, spare parts and stores remains separate. Cargo damage/shortage evidence does not recognize or settle a commercial/insurance claim.

Source weights in kilograms are converted explicitly to allocation/tally metric tonnes for operational checks. This conversion is not a financial unit-price, tax or currency conversion. Effective loading less discharge is an operational cargo quantity; it is not the general ledger or an independent inventory-valuation balance. Future invoice/cost/claim recognition must link these source identities to standard Accounting without adding operational quantities as expenses or revenues again.

The commercial fixture and native Sales order remain the sole delivered billing path. Cargo filing/correction must not manufacture financial approval, alter an approved original study or recalculate posted accounting. Full cargo profitability and approved damage-claim recognition remain later financial/claims phases.

## MG-SP07 boundary — In Progress

PDA is an approved quote and FDA an approved gross claim. Neither posts a journal
entry. Whole posted positive supplier bills must match company, agent commercial
entity and currency; their gross total must equal the approved claim for review.
Registered outbound supplier payments retain their native states and explicit
bank_execution_certified=false. A changed invoice/payment fact requires another
immutable review before case close. Outstanding payables need not be paid to
close a reviewed case. Native accounting remains the only ledger.

These controls do not implement global purchase/payment approval, invoice-line
allocation, budget reservation, recognized voyage P&L or bank execution. Those
remain later slices and are not inferred from an association or operational
review. Foreign-currency financial approval requires an actual dated native FX
rate; implicit fallback1:1 is rejected and the conversion input is captured.


## MG-SP08 calculation boundary

Laytime calculation and independent review never create or post native accounting, inventory or payment records. Gross authority exposure is calculated demurrage+despatch; it is neither net claim nor ledger. Full agreed-claim recognition and settlement bridge is Not Implemented.
