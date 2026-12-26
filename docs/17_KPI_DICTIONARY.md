# 17 — Maritime KPI dictionary

This dictionary separates the implemented MG-SP01 record indicators from later
time-based, commercial and accounting KPIs. An empty denominator is **N/A**,
never an invented zero percentage. All results use permitted company/vessel
records, a stated period and drilldowns. An indicator must not combine company
currencies without an approved reporting currency and conversion basis.

## Foundation indicators implemented in this release

| ID / indicator | Formula and source | Period / exclusions | Owner / implementation test |
|---|---|---|---|
| MG-KPI-F01 Vessels in view | Count `mg.vessel`, active, enabled companies, record rules. | Current snapshot; archived vessels excluded. | Marine Operations; `test_counts_and_drilldowns_use_same_scoped_sources`. |
| MG-KPI-F02 Recorded available vessels | F01 with `operational_state = available`. | Snapshot; reflects recorded state, not statutory readiness or availability hours. | Marine Operations; same test. |
| MG-KPI-F03 Recorded available share | `F02 / F01 × 100`, one decimal, N/A when F01=0. | Snapshot; not the time-weighted fleet-availability KPI below. | Marine Operations; `test_record_rules_are_applied_to_aggregates`. |
| MG-KPI-F04 Voyages in execution | Count visible-vessel `mg.voyage` in `in_progress` or `suspended`. | Snapshot; planned, approved, completed and closed voyages excluded. | Marine Operations; card/domain reconciliation test. |
| MG-KPI-F05 Certificates due soon | Count `mg.vessel.certificate` with `today ≤ valid_until ≤ today + company.mg_certificate_alert_days`, visible active vessels. | User-local date; each company uses its own horizon; already expired excluded. No legal applicability inference. | Marine Superintendent; `test_alert_horizon_is_company_specific`. |
| MG-KPI-F06 Expired certificates | Count visible active-vessel certificates with `valid_until < today`. | Snapshot; superseded/duplicate certificates require controlled master maintenance; this indicator does not resolve legal applicability. | Marine Superintendent; card/domain reconciliation test. |

`mg.maritime.dashboard.get_snapshot` supplies current scope, timestamp and source
data; `get_drilldown_action` opens the exact domain for the selected indicator.
These are implemented functions. Their Verified status depends on actual phase
test results, recorded in the implementation status rather than inferred here.

## Required full-product KPIs — definitions and acceptance contracts

The following are **Not Implemented** in MG-SP01 unless explicitly identified as
an existing record indicator above. Proposed formulas are design contracts to
confirm during their vertical slice. They are not current financial results.

| ID / KPI | Proposed auditable formula and authoritative source | Period, exclusions and policy dependency | Accountable role / acceptance |
|---|---|---|---|
| MG-KPI-01 Fleet Availability | Available vessel-hours / applicable fleet-hours ×100, from effective operating-state history. | Reporting period clipped to ownership/management applicability; policy defines maintenance/lay-up treatment; missing intervals flagged. | Marine Operations Manager; reconstruct every interval from history; no use of snapshot F03 as substitute. |
| MG-KPI-02 Vessel Utilization | Commercial-service vessel-hours / available vessel-hours ×100, voyage legs and effective asset availability. | Period overlap clipping; ballast/positioning classification policy explicit; no double-counting overlapping legs. | Commercial Director; fixture/voyage drilldown reconciles time totals. |
| MG-KPI-03 Voyage TCE | Policy-selected eligible voyage revenue less policy-selected voyage costs, divided by eligible voyage days. | Contract/operating-model formula version; forecast and actual basis separate; N/A for zero days; not net accounting profit. | Commercial Director/CFO; approved sample reconciles selected cost categories and days. |
| MG-KPI-04 Voyage Contribution | Eligible voyage revenue minus eligible voyage-variable costs. | Estimate, revised forecast and posted accounting views separate; recognition and shared-cost policy version shown. | CFO; posted basis drills to `account.move.line.balance` and reconciles the GL. |
| MG-KPI-05 Vessel Operating Profit | Posted vessel operating revenue minus posted allocated operating expenses. | One accounting company/currency or approved management conversion; excludes financing/tax per policy; unallocated costs visible. | CFO; ledger and analytic-distribution reconciliation. |
| MG-KPI-06 Daily OPEX | Posted eligible vessel OPEX / applicable vessel-days. | Policy-defined VOYEX/CAPEX/crew exclusions; source entry date; zero-day N/A. | CFO/Technical Manager; expense-category and day drilldowns. |
| MG-KPI-07 Revenue per Vessel Day | Recognized eligible vessel revenue / applicable vessel-days. | Reporting period and recognition basis explicit; refunds reduce revenue. | CFO; reconcilable posted entries and fleet-day denominator. |
| MG-KPI-08 Fuel Consumption per Day | Verified consumption tonnes / elapsed reporting days, bunker consumption records and vessel reports. | Sea/port/laden/ballast breakdown; missing or unverified reports labelled; receipts are not consumption. | Chief Engineer; ROB identity reconciles without double costs. |
| MG-KPI-09 Fuel Consumption per Nautical Mile | Verified at-sea consumption tonnes / verified nautical miles. | Exclude port fuel by explicit rule; zero-distance N/A; distance-source provenance. | Technical Manager; consumption/distance report drilldown. |
| MG-KPI-10 Cost per Metric Ton | Eligible voyage/cargo cost / delivered or carried metric tonnes, basis declared. | Cargo allocation and partial delivery basis; never mix gross/net or estimated/actual quantities. | Commercial Director/CFO; tonne allocation sums to source cargo. |
| MG-KPI-11 Maintenance Compliance | Due tasks completed by their required deadline / due tasks ×100. | Calendar/hour/condition schedule and approved deferrals versioned; cancelled duplicate tasks excluded transparently. | Technical Superintendent; due-task and completion evidence reproducible. |
| MG-KPI-12 Equipment Downtime | Sum non-overlapping unavailable equipment intervals. | Per equipment/vessel/period; overlap union and planned/unplanned classification shown. | Technical Manager; reconstruct intervals from defects/work orders. |
| MG-KPI-13 Crew Compliance | Compliant required assignments / applicable required assignments ×100. | Rank, vessel, flag, trade and effective requirement matrix; missing medical details remain protected. | Crew Manager; expiry/qualification drilldown within authorized personal-data access. |
| MG-KPI-14 Certificate Compliance | Satisfied applicable requirements / applicable mandatory requirements ×100. | Effective applicability matrix and full voyage validity; optional certificates do not inflate denominator; legal blockers separately visible. | Marine Superintendent/DPA; applicable requirement audit trail. |
| MG-KPI-15 Cargo Delivery Performance | Cargo deliveries on/before contractual delivery target / cargo deliveries due ×100. | Contractual target and approved changes versioned; exclusions/disputed timing reported. | Marine Operations Manager; cargo/tally and target-event evidence. |
| MG-KPI-16 Port Turnaround Time | Actual departure minus actual arrival per port call. | UTC interval with local display; missing ATA/ATD incomplete; anchorage/berth breakdown distinct. | Port Operations; reconcile SOF/port-call events. |
| MG-KPI-17 Procurement Lead Time | Accepted vessel receipt timestamp minus approved requisition timestamp. | Partial deliveries separately measured; median and distribution preferable to unexplained average; technical-review delays separate. | Procurement Manager; requisition→PO→receipt drilldown. |
| MG-KPI-18 Approval Turnaround Time | Final decision time minus submission time per approval revision. | Business/calendar-hour policy shown; pending ageing separate; resets do not overwrite previous revisions. | Internal Auditor; immutable audit-event reconstruction. |
| MG-KPI-19 Voyage Closing Time | Financial close timestamp minus operational completion timestamp. | Reopened/closed cycles separately identifiable; no requirement that recognized receivables be collected first. | CFO; close-wizard evidence and cycle history. |
| MG-KPI-20 Budget Variance | Approved effective budget minus actual and outstanding obligation coverage, with stage labels. | Reservation→commitment→actual stages avoid duplicates; partial invoices and revisions reconciled; expense and cash budgets separate. | Budget Controller/CFO; concurrent commitment test and ledger reconciliation. |
| MG-KPI-21 DSO | Period-end eligible trade receivables / eligible credit sales × period days. | Approved ageing/averaging/tax/FX methodology; refunds, disputes and intercompany treatment disclosed; N/A for zero sales. | CFO; standard accounting residuals and posted sales reconciliation. |
| MG-KPI-22 Cash Flow Forecast Accuracy | Compare frozen forecast cash flows with reconciled actual bank flows using approved error metric. | Forecast version, period bucket and matched cash-flow population explicit; Odoo payment registration alone is not bank execution. | Treasury Officer/CFO; forecast snapshot plus bank/reconciliation evidence. |

## Reporting controls

Every later report must display measurement period, timezone/date basis,
company, currency where applicable, calculation/policy version, data freshness,
and excluded/missing records. Estimate, forecast and posted actual are separate
columns, not interchangeable filters with the same title. PDF/Excel exports
must run under the same permissions as the interactive report. Cross-company
management consolidation must retain each entity's legal books.

Eight specialized dashboards in the brief remain planned for MG-SP18. Their
tiles must use these definitions and source evidence when implemented; this
dictionary does not claim those dashboards, accounting policies or regulatory
calculations are already implemented or accepted.

## SP04 implemented commercial measures

These measures belong to one study/version and its stated currency, not the eight future executive dashboards.

| Measure | Formula / source | Exclusions / owner |
|---|---|---|
| Sea days | Laden nm / laden knots /24 + ballast nm / ballast knots /24 | Positive distance requires positive speed; Commercial desk |
| Estimated fuel | Laden days × laden t/day + ballast days × ballast t/day + port days × port t/day | Each fuel row separately; no stock receipt or actual consumption; Commercial desk |
| Voyage contribution | Commercial revenue − voyage cost including bunker | Operating costs excluded here; Commercial director |
| Estimated operating result | Contribution − estimated operating costs | Commercial forecast, not recognized GL profit; Commercial director |
| Commercial TCE | (Revenue − selected voyage cost categories − bunker if policy selects) / selected sea or total days | Explicit dated immutable-on-use company methodology; undefined when denominator0; CFO/Commercial director |
| Cost/tonne and cost/nm | Total estimated expense / cargo tonnes or distance | Undefined when denominator0; study currency; Commercial desk |
| Break-even freight | (Total expense − nonfreight revenue) / cargo tonnes | Explicit cargo basis; undefined at0 tonnes; Commercial desk |
| Margin | Estimated operating result / commercial revenue ×100 | Undefined at0 revenue; Commercial desk |
| Accessible posted analytic result | Signed native income analytic amounts − negative-signed native expense analytic amounts | Exact configured analytic scope/company, posted linked entries only, native ACL/rules; company currency; Accountant |

Actuals can be restricted or unconfigured. Accessible results are not a claim that excluded/unallocated ledger entries are complete or that a voyage is financially closed. Scenario records expose controlled factor changes with their reason and parent version.

## MG-SP05 operational measurement inputs

SP05 adds auditable inputs rather than the eight SP18 dashboards. A port call's observed turnaround is `actual_departure − actual_arrival`; incomplete calls have no completed duration. Passage elapsed time uses its actual endpoints. Reports expose observed fuel, distance and ROB with source clocks and explicit position presence. A report observation is not verified bunker consumption or a reconciled stock balance.

No fleet-day utilization, standardized fuel-efficiency, accounting closing-time or budget-variance KPI is declared implemented merely because these fields exist. Corrections must use the latest filed lineage while preserving prior versions; aggregating every filed revision would double count the same observation. Financial close time must not use administrative close history as a substitute. Future KPI implementations must state verified source selection, version, period and missing-data policy and receive their own tests.

## MG-SP06 cargo operational projections

These are per-allocation operational quantity projections, not the full cargo-profitability or delivery-performance dashboards. Status remains subject to final native proof in document26.

| Measure | Formula/source | Period, exclusions and owner |
|---|---|---|
| Recorded loaded tonnes/packages | Sum loading observations among effective filed heads | All accessible filed events for one allocation; draft/superseded revisions excluded; Cargo operations |
| Recorded discharged tonnes/packages | Sum discharging observations among effective filed heads | Same source scope; cannot exceed effective loading; Cargo operations |
| Recorded onboard tonnes/packages | Effective loaded − effective discharged | Operational observations only, not stock ownership/valuation or certified ROB; Cargo operations |
| Filed-fact availability | Whether any effective filed tally exists | Distinguishes absence of filed observations from a positive operational quantity; Cargo operations |

A draft correction does not change any projection. On replacement filing, subtract the old effective head and add the new one exactly once. Do not sum line kg, allocation tonnes and repeated sequential-voyage quantities as one fleet quantity. Shipping performance, shortage/claim economics, financial cargo profitability and aggregated throughput require separately specified period/denominator/source rules in later reporting phases.
