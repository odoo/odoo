# MG-SP04 · Chartering desk and voyage estimation

This document describes the SP04 implementation boundary. Its initial status is
**Implemented — Not Verified** until the corresponding actual Odoo test and
release evidence is recorded in [implementation status](26_IMPLEMENTATION_STATUS.md).
Neither source files nor this design establish Enterprise/Odoo.sh verification
or business-owner acceptance. The [requirements register](requirements.json)
remains the acceptance inventory for the wider maritime platform.

## Native application boundary

The cumulative maritime suite has fourteen custom addons. `mg_chartering`
depends on the retained vessel-management/security/governance foundation and
standard `sale_crm` / `sale_management`. `mg_voyage_estimation` depends on
`mg_chartering`; the installation suite selects the estimation addon. Lower
shared addons never depend back on either commercial domain. The existing
legacy land/container profile remains outside this maritime closure.

Standard CRM owns commercial opportunities. Sales owns customer quotations,
products, units, taxes, prices, order confirmation and invoices. Contacts,
companies, currencies and analytic accounting retain their native identities.
The maritime records add asset/contract scope, independently approved commercial
intent and versioned cost studies. They do not create a second quotation engine,
receivables ledger, inventory balance or accounting engine.

## Charter fixture and native Sales

`mg.charter.fixture` permanently binds one existing draft or sent native
`sale.order`. The source has a company, covered vessels, optional CRM opportunity,
contract version, laycan dates, cargo tonnes and commercial notes. Customer,
currency and total derive from the bound native quotation; callers cannot supply
a separate financial total. One quotation belongs to one fixture, enforced by a
unique key and locked server-side binding. Copying a native quotation clears its
maritime binding; copying the fixture is prohibited.

The fixture's material submission includes native quotation headers and line
terms: customer/invoice/delivery contacts, currency, pricelist, fiscal position,
payment terms, validity, reference and notes; product, unit, quantity, unit price,
discount, taxes and analytic distribution. Tax formula/repartition settings are
captured so a changed master definition cannot silently reuse the old approval.
Native calculated amounts are refreshed from native source inputs. Invoiced and
delivered counters, quotation state and confirmation time are not commercial
terms in this snapshot.

Preparing a fixture does not confirm the Sales order. It follows the shared
independent approval engine. Fixing requires explicit Chartering Manager rights,
a current approved submission and an activated contract version that covers all
fixture vessels and the complete laycan. The contract row is locked during this
check so amendment cutover cannot race the fixing decision. Contract type is not
an implicit payer/cost-allocation policy.

The native `sale.order.action_confirm` path applies the same fixing checks for a
bound quotation. A process-local, cursor/user/record-scoped transition capability
allows the expected native state mutation; serialized RPC context flags do not
supply that authority. Direct state writes/imports cannot manufacture fixing.
Commercial quotation edits touch the locked fixture revision and revoke prior
approval. Fixed and cancelled commercial terms are immutable. Native unbound
quotations retain their ordinary Sales behavior.

Sales remains the sole invoice generator. The guarded native billing path
requires a fixed quotation and a current approved snapshot, serializes fixture
and order access, and refreshes invoice quantities from native invoice relations.
Direct writes to derived invoicing counters or protected bindings are denied on
bound orders/lines. This guard does not grant accounting permission or replace
native invoice posting, taxation, reconciliation or localization checks.

Cancellation requires a chartering manager and records the fixture cancellation
only after native Sales actually cancels the quotation/order. It neither erases
posted invoices nor creates automatic credits nor terminates the underlying
vessel agreement. Cancelled fixtures cannot be reset into new mutable terms.

## Opportunities and commercial authorization

The CRM extension adds a maritime-inquiry marker, covered vessels and a scoped
fixture smart button. A maritime inquiry requires an explicit legal company.
Existing standard opportunities need not be re-created in another model. A bound
quotation and fixture must agree on their opportunity; moving linked commercial
records to another company is prohibited.

New fields are restricted to maritime operators. The Chartering User bundle also
grants the standard Sales user role; the Chartering Manager bundle grants explicit
commercial configuration and standard Sales manager rights. No accounting,
payment-execution or user-administration group is implied. Approvers still need
native access to the quotation whose terms they approve.

Global company rules intersect asset restrictions. A restricted user must be
assigned every vessel in a shared fixture and its applicable related contract.
Archived assets remain in the exclusion query: an inaccessible vessel B cannot
disappear from an A+B commercial scope. Linked CRM/Sales records follow the
complete source scope without recursive record-rule dependencies. Additional
native Sales or operational groups do not remove these global restrictions.
Unrelated native CRM/Sales records continue under their own standard rules.

Typed fixture/estimate pointers bind immutable approval requests to their actual
sources. Request/decision reads therefore cannot expose a multi-vessel snapshot
through an empty generic single-vessel pointer. Source and target-parent checks
apply on server create/write/actions, not just menus or onchange behavior.

## Versioned voyage study

`mg.voyage.estimate` belongs to one fixture and a vessel covered by that fixture.
It records its estimate date/currency, optional native analytic account, explicit
TCE methodology and operational assumptions. Revenue/cost assumption lines and
fuel-consumption assumptions are independent child records. Child mutations lock
and revise the parent so an approval cannot capture a stale child-only write.
All operational quantities, rates and factors must be finite and nonnegative;
a positive distance requires a positive speed.

Commercial studies distinguish:

1. Original Estimate: prepared and independently approved without overwriting its
   historical terms.
2. Revised Forecast: a new draft derived from an independently approved original.
3. Scenario: a new draft derived from a draft or approved source study.

An approved or submitted study cannot be edited in place. A pending/rejected
study must use its explicit return-to-draft path before revision. An approved
original cannot be reset into an editable original. The revision wizard records
the source, original, reason and next revision number. A locked original row,
protected series revision and unique original/revision key serialize competing
requests; cancelled numbers remain historical and are not reused. Forecasts and
scenarios require their own subsequent independent approvals.

## Calculation contract

Distances use nautical miles, speeds knots, time days and cargo metric tonnes.
They are planning assumptions, not navigation or loading approvals.

| Result | Formula |
|---|---|
| Laden sea days | Laden distance / laden speed / 24 |
| Ballast sea days | Ballast distance / ballast speed / 24 |
| Port days | Loading + discharging + waiting + other port days |
| Total voyage days | Laden sea days + ballast sea days + port days |
| Fuel quantity per product | Laden sea days × laden daily rate + ballast sea days × ballast daily rate + port days × port daily rate |
| Fuel cost | Sum of fuel quantities × estimated unit prices |
| Voyage revenue | Sum of revenue assumptions |
| Voyage expenses | Voyage-cost assumptions + estimated fuel cost |
| Voyage contribution | Voyage revenue − voyage expenses |
| Estimated operating result | Voyage contribution − operating-cost assumptions |
| Total expenses | Voyage expenses + operating-cost assumptions |
| Cost per tonne / nautical mile | Total expenses / cargo tonnes or total distance |
| Break-even freight rate | (Total expenses − non-freight revenue) / cargo tonnes |
| Profitability margin | Estimated operating result / voyage revenue × 100 |

A cost/revenue line has a quantity multiplier and one basis: fixed, cargo tonnes,
total days or nautical miles. Its source-currency amount converts at a captured
native Odoo rate for the company and estimate date. A foreign currency requires
an actual applicable native currency-rate record; missing rates do not silently
become 1. Conversion evidence is server-controlled. Editable date/currency changes
refresh rates through the controlled draft path. Later exchange-rate updates do
not overwrite the approved original's captured line values.

Undefined denominators have separate `can_compute_*` flags. A numerical zero is
not presented as a valid cost/rate/TCE when its basis is undefined.

For example, the automated synthetic calculation case uses laden240nm at10kn,
ballast120nm at10kn and3.5 port days: sea days1.5, total days5. Fuel rates12/10/2
produce24tonnes, costing12000 at500 per tonne. Revenue51000, other voyage
costs4000 and operating cost5000 produce total expenses21000, contribution35000
and estimated operating result30000. These are isolated test assumptions;
production data contains no such seeded price, currency or authority policy.

## Explicit TCE methodology

`mg.voyage.tce.policy` records the company, explanation, effective dates,
explicit denominator (`total_days` or `sea_days`), deducted cost categories and
whether to deduct fuel. There is no seeded live financial methodology or default
choice of denominator.

TCE equals revenue less the selected voyage/operating cost-category amounts and,
when configured, estimated fuel, divided by the explicit positive denominator.
It is a contractual/commercial performance measure, not accounting net profit.
The calculation and approval payload retain the selected methodology. Its
formula/effective terms become immutable when first used by a completed
independent approval. Archiving it does not rewrite existing results. A new
methodology is needed for changed financial interpretation.

The sensitivity wizard applies explicit positive fuel-price, duration, distance,
cargo and freight factors to copied inputs. Duration scales port-day buckets and
inversely scales speeds; distance scales distances; freight scales freight
revenue prices. The resulting study recomputes from those assumptions. This is a
reviewable scenario, not an automatic market forecast, optimization algorithm or
exhaustive sensitivity grid.

## Native actual accounting comparison

An optional analytic account lets a user compare the commercial study with
accessible posted native accounting activity. `account.analytic.line` is searched
through `auto_account_id`, so an account in any native analytic plan is supported.
The scope is the exact analytic account and legal company; only analytic lines
linked to posted journal items with recognized income/expense account types
contribute. Native signed income amounts form revenue; expense amounts are
negated for cost, so reversal entries reverse the result naturally.

The actual currency is the legal company's currency, shown separately from the
estimate currency. Access is evaluated for the initiating user on both analytic
and journal-item models, with no elevated financial read. The state distinguishes
not configured, restricted, no data and available. A native drilldown exposes the
same filtered source lines under the same authorization.

These accessible posted analytic-scope figures are separate from immutable
commercial estimates and approval exposure. They are not a complete Voyage P&L,
automatic allocation of all source costs, revenue-recognition policy or voyage
financial closing. No invoice or journal entry is created by calculating a study.

## Documents and reviewed elevation

Private maritime study/fixture attachments inherit the source authorization and
binary/token protections from the security foundation. Native customer quotation
sharing remains a standard Sales concern; private internal cost studies are not
made customer documents. Frozen commercial evidence is only claimed when its
source guards and actual tests are recorded in the release evidence. No Documents
or Sign Enterprise bridge, electronic bill of lading or legal signature is
implied by file attachment support.

Metadata-only classification of protected native bindings, complete asset sets
and revision-series identity does not expose hidden commercial terms. Technical
revision/policy-usage writes are typed private operations after original source
authorization. There is no general `sudo()` financial endpoint or caller context
flag that confers approval, binding, revision or posting authority.

## Interfaces and acceptance limits

The slice uses native forms, lists, search filters, smart buttons, kanban/pivot/
graph facilities where provided, and the retained maritime visual tokens. Arabic
translations and RTL/LTR render checks belong to actual browser evidence. Empty
datasets are not populated with fake executive KPIs. It introduces no mocked
external connection, offline operation, map license or automatic route optimizer.

The following broader functions remain **Not Implemented** or **Blocked** as
specified in the active requirement register: freight/hire installment schedules,
brokerage settlements, a typed post-fix Sales downpayment bridge, fixed-fixture
commercial amendment/credit replacement, laytime/claims, full voyage accounting
and closing, actual bunker inventory costing, commercial risk analytics and the
future phases. A native downpayment wizard that changes frozen quotation lines
fails closed; ordinary supported service/final invoice paths remain native.
Material master-data changes after fixing can halt fresh invoicing rather than
silently reprice an approved fixture; resolving those changes requires a reviewed
commercial/legal correction process, not a bypass flag.

Licensed Enterprise sources and a configured Odoo.sh project are absent from this
checkout. Optional Documents/Sign/Payroll/Assets bridges, Enterprise installation,
Odoo.sh staging, owner UAT and production release remain separate gates.

## Repeatable delivery checks

`scripts/sp04_validate.sh` derives the actual14-addon closure, refuses existing
databases in clean mode, and runs Odoo installation/tests/upgrade over every
selected test-bearing module. Optional mixed mode includes the retained legacy
suite and updates all selected modules together. It records exact source
fingerprints before and after the run. `sp04_concurrency.py` exercises independent
PostgreSQL connections and committed competing scenario wizards.

`sp04_package.py --evidence` requires successful clean-install/upgrade,
concurrency, genuine prior-source preservation, mixed regression and native UI
reports for the final source bytes. It bundles all30 numbered documents, the
current dependency closure, prior/current evidence and allowlisted release
scripts. It validates documentation-index targets, reopens the ZIP and verifies
entry SHA256 hashes plus a content-tree manifest. Runtime user credentials,
production data, database/filestore backups and proprietary Enterprise source
are excluded. Local browser images may accompany the archive; public review
uses text evidence and does not require publishing screenshots.

## Multi-company numbering and local RTL runtime

The installable fixture/study sequences are explicitly global (`company_id=False`) so newly added legal entities receive native sequence references. A missing configured sequence fails closed instead of silently assigning `New`. Original studies default their customer from the native fixture quotation; draft edits remain subject to material approval.

Arabic CSS conversion uses the standard Odoo rtlcss dependency. The local browser rehearsal requires rtlcss on the Odoo process PATH and regeneration of stale disposable-test RTL asset bundles. It does not change Odoo core or private evidence attachments. Standalone UI servers bind to localhost.
