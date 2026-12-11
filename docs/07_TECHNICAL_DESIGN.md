# Technical Design

All application changes live in custom_addons. Existing technical names/XML IDs survive. Native Odoo 19 models.Constraint and lock_for_update() were inspected. New views use list rather than deprecated tree/attrs/states patterns.

| Concern | Implementation contract |
|---|---|
| Company domain | Required company, global rule, automatic/explicit relation consistency |
| Vessel children | Required parent; protected derived company; unique vessel/code; guarded reparenting |
| Maritime partners | Attributes on standard res.partner, no parallel party registry |
| Ports | Extend mg.location and retain company/code uniqueness and country link |
| Capacities | Explicit measurement units; reject NaN/Infinity/negative; no safety certification |
| History | Keep prior audit/history IDs; archive used assets |
| Workflow | Deny direct writes/import/context forgery of state/approval internals |
| Finance/stock | Standard account.move.line, analytic_distribution, stock.move; no balances replica |

## Concurrency/idempotency

Search-before-create does not protect allocation races. Voyage reservations lock and bump the shared vessel row so stale repeatable-read snapshots retry. Later budget reservations need one locked bucket and source-unique stage transition. Maintenance scheduling needs a unique plan/due occurrence key, not only a cron search.

Ship/shore events require company-scoped idempotency keys and canonical payload digests. Same key/payload returns the prior result; changed payload fails. Event, capture and receipt times differ. No financial approval/payment command belongs in the offline allowlist.

## Access/audit

ACLs grant model operations, rules scope records, field groups protect sensitive information, and actions recheck state/role/source. Shared audit append uses narrow documented server elevation; operators cannot modify/delete it. Existing shipment attachment-reference existence checks are separately scoped; they do not grant general content access.

## UI

Native forms/list/kanban/calendar are default. OWL composes the control center. Navigation points only to installed permitted actions. Tokens use prescribed maritime colors and logical start/end layout for RTL. Empty datasets show honest empty states, never fabricated financial/operational KPIs.

## Upgrade

Add fields without destructive identifier changes. Populate old records before upgrade and verify IDs/links afterward. Do not provision actual companies, fleets or account values automatically. Optional Enterprise hooks wait for inspected licensed source. See [migration](20_DATA_MIGRATION.md) and [as-built](30_AS_BUILT_ARCHITECTURE.md).

## SP04 fixture and native Sales boundary — Verified for the stated SP04 common-code slice

A unique `mg.charter.fixture.sale_order_id` and protected, non-copying native
`sale.order.mg_charter_fixture_id` binding retain one quotation identity. The
fixture amount/customer/currency are derived from authoritative native Sales
values; public create/write/default context cannot supply alternate totals. The
material snapshot includes quotation parties, pricing/payment/fiscal terms,
commercial notes and line product/UoM/quantity/price/discount/taxes/analytic
allocations. Native state timestamps and invoiced/delivered counters are not
contract terms. Public derived-counter writes are guarded separately from native
computed updates.

Quote and line mutations lock/touch the fixture content revision and revoke prior
authority before fixing. Fixed terms cannot be edited or rebound. Native order
confirmation, cancellation and reset paths recheck the linked fixture and explicit
manager role; a server-only Python capability scopes permitted native state writes
to the current cursor/actor/records. A serializable context flag is never that
capability. Fixing validates the activated agreement version, all vessels and the
complete laycan interval. Cancellation retains existing financial documents and
does not terminate the legal agreement or issue automatic credit notes.

Linked native final invoicing revalidates the live fixture snapshot. Direct counter
forgery cannot manufacture additional invoiceable quantities. The native downpayment
wizard introduces a new order line after fixing; that material mutation is blocked
pending an explicit tested bridge. Ordinary unbound Sales retains native behavior.

## SP04 estimation algorithms and version integrity

Let laden and ballast distances be in nautical miles, speeds in knots and durations
in days. `laden_sea_days = laden_distance_nm / laden_speed_knots / 24` and the same
formula applies to ballast. Positive distance requires positive speed. Port days
are loading + discharging + waiting + other port days; total days add sea days.
For each fuel product, estimated tonnes = laden sea days × laden t/day + ballast
sea days × ballast t/day + port days × port t/day. Its price is in study currency.

Revenue sums revenue assumptions; voyage expenses sum voyage-cost assumptions plus
bunkers; total expenses add operating-cost assumptions. Contribution is revenue
minus voyage expenses, and operating result subtracts operating expenses as well.
Cost/tonne and cost/nm divide total expenses by their explicit denominator.
Break-even freight is (total expenses − non-freight revenue) / cargo tonnes.
Margin is operating result / revenue × 100. Undefined denominators produce explicit
`can_compute_* = False`, rather than treating a zero display as a valid metric.
TCE subtracts only policy-selected cost categories and optional bunker cost from
revenue, divided by explicitly selected sea or total days. It is not accounting
net profit. No TCE methodology or monetary approval limit is seeded.

Commercial lines support fixed quantity, cargo tonnes, voyage days or nautical
miles, multiplied by an explicit quantity and unit price. Source currency converts
through native `res.currency._convert(..., round=False)` at `estimate_date`; both
foreign currencies require applicable standard rates instead of silent 1:1
fallback. Captured rate/date and rounded amounts are protected inputs to history.
Later rate changes do not rewrite an approved estimate. Draft date/currency changes
refresh rates through a private typed path. Quantities/prices/factors and computed
results must remain finite; operational and cost assumptions are nonnegative.

Approved originals, forecasts and scenarios are immutable. Submitted studies must
use `action_revise_draft` before editing, preserving the invalidated request. A
forecast requires a currently approved original; a scenario may branch from an
editable draft or approved source. The root row's protected `series_revision`,
native lock and `(original_id, revision_number)` uniqueness serialize numbering,
including cancelled or archived revisions. Root/predecessor lineage and company,
fixture and vessel identity remain consistent. Sensitivity factors change fuel
price, duration, distance, cargo quantity and freight price in a new draft only.

All submission paths, including emergency routing and ongoing reapproval, validate
and lock the effective TCE policy. Completed independent approval irreversibly
locks its formula; archiving does not rewrite prior results. Methodology usage
counters use narrowly scoped elevation after original source write/policy read
checks, never a general policy-edit permission for approvers.

## SP04 authorization and accounting reads

Complete fixture scope includes every covered vessel, archived vessels and the
referenced agreement/opportunity scope. Native `any!`/`not any!` is used only for
fixed relationship-existence predicates so a hidden vessel cannot disappear from
an A+B agreement/fixture. Rules for shared approval requests/decisions use typed
fixture/estimate pointers. Child lines and transient revision wizards inherit
complete estimate/fixture scope; company consistency also applies server-side.

Actuals read only actor-visible native `account.analytic.line` rows whose
`auto_account_id` matches the configured analytic account and whose linked native
journal item is posted, belongs to the study company and uses an income/expense
account type. Journal-item rules constrain the subquery independently from
analytic visibility. No financial `sudo()` is used. The four UI states distinguish
unconfigured scope, missing access, no accessible posted items and available data.
The native drilldown applies destination permissions again. See
[accounting integration](14_ACCOUNTING_INTEGRATION.md) for signed amounts, currency
and scope limitations. Final runtime outcomes are maintained in
[status](26_IMPLEMENTATION_STATUS.md), not inferred from this implementation contract.

## MG-SP05 implementation boundaries

`mg_voyage_control` inherits the retained voyage, leg, event and noon-report models. Its port-call and evidence models inherit the retained company boundary. A child hook separates planned configuration from typed actual facts: lower-level consumers retain their prior all-fields behavior unless they explicitly provide a configuration-field set. Public context values cannot select an internal authorization path.

`mg_operations_revision` is server controlled and touched under a native parent row lock. Planned half-open reservations and actual in-progress/suspended exclusivity use the vessel reservation lock/revision; a batch cannot start/resume two voyages on one vessel. Fixed-scope, metadata-only conflict searches see hidden competing reservations without returning their contents.

Reports canonicalize finite allowlisted quantities, UTC clocks, Boolean position presence, same-parent operation links and UUID/digest. SQL uniqueness covers company/UUID, voyage/type/event-time/revision, and one successor per report revision. Filing freezes content; a correction preserves original type/time and linked lineage. The native private binary source/checksum binding is captured when filed; files cannot be edited after filing or financial handover.

Immutable planning evidence retains the approved source-estimate and its request, explicit reason, version and prior record. Record scope includes that original source even after draft voyage anchors change. Existing records with no new optional commercial terms retain their old approval payload; no historical report receipt/UUID is manufactured. See the upgrade-preservation proof and current status for execution evidence.
