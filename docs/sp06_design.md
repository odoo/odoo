# MG-SP06 — General Cargo operations

Status: **In Progress**. The current implementation contract is being built on
the verified SP05 common-code baseline. Native installation, upgrade, security,
concurrency, preservation and bilingual interface evidence must be recorded by
the root coordinator before any requirement becomes Verified. Enterprise/Odoo.sh
and owner UAT remain separate gates.

## Identity and standard-model reuse

`mg_general_cargo` is the higher-level cargo bridge. It extends the retained
`mg.shipment`, `mg.shipment.line` and `mg.voyage.cargo` identities and the existing
`mg.vessel.hold`, `mg.vessel.hatch` and `mg.vessel.crane` technical masters. It
must not introduce a second shipment record or an allocation alias/table.
Partners, products, units, companies and package types remain native Odoo
records. Native Odoo19 `stock.package.type` has a company field in the supplied
source; the bridge uses that model rather than a parallel package-type master.

The shipment-level `maritime_cargo` opt-in defaults to False for retained data.
Legacy allocations do not acquire invented line/hold references, package
observations, loading times or technical approval. A new physical-package detail
belongs to an existing shipment line. These carried goods are not declared to be
company-owned inventory by creating cargo records.

## Quantity and technical contract

Source shipment-line and physical-package gross/net weights are kilograms.
Voyage planned allocation and tally weights are metric tonnes; explicit
conversion is `kg / 1000`. Volumes are cubic metres, dimensions metres and package
counts integral pieces. Finite/nonnegative checks and net ≤ gross apply on the
server. A package count is not a stock unit conversion or a financial quantity.

Allocation bounds apply to one voyage and one source line, allowing the same
consignment to appear on later sequential voyages without adding those stages
as if they were simultaneous cargo quantities. All allocations in one voyage
and one hold contribute to its planned weight/volume limits. Capacity0 means
unconfigured, not certified unlimited capacity. New managed cargo needs explicit
source/hold/stowage evidence at readiness; existing legacy records remain
factually unchanged.

Vessel deadweight, hold capacities and applicable hatch/technical references are
administrative checks against configured technical facts. They do not implement
approved stability, longitudinal-strength, lashing or heavy-lift calculations and
do not replace the master or competent technical authority.

## Tally and correction contract

Loading/discharging tallies are draft observations until a typed filing action
records the actor, server time, content and stored-document evidence. A filed
observation and its bound bytes are permanent. A correction appends a new draft
with a reason and predecessor; it never resets or overwrites the old version.

Only filed chain heads contribute to effective quantities. A draft correction
leaves its filed predecessor effective. Filing a correction substitutes that
head's quantity in the aggregate, so `new aggregate = old aggregate − old head
+ replacement`. A correction must retain its allocation, event type and actual
event time. One filed predecessor cannot acquire competing successor branches.

Effective loaded quantity cannot exceed the planned allocation and effective
discharged quantity cannot exceed effective loading. Weight and package counts
are checked separately. The first filing and correction filing must perform the
same bounds checks under a shared voyage-row revision/lock, including batch and
separate-transaction calls. These are cargo-operation totals, not stock quants,
financial balances or a second ledger.

Condition/damage/shortage/securing survey evidence is source-bound and versioned
through the same factual filing boundary. Recording a survey does not approve a
technical certificate, settle a claim or recognize accounting revenue/expense.

## Source authority and lifecycle

Enabled-company rules, assigned-vessel rules and complete linked commercial
source scope intersect globally. A shipment allocated to vessels A and B is a
complete source: an actor authorized only for A cannot read its combined terms,
packages, tallies, surveys or bound private files. Clearing a current optional
anchor must not disclose retained historical evidence from a wider source.
Original-actor source checks apply to native binary delivery, imports and JSON-2.

Planned cargo terms remain part of the existing voyage approval contract.
Committed planning terms cannot be changed through a child-only write or public
context flag. Typed factual cargo updates use the SP05 operational revision and
must not manufacture fresh financial authority. Filing is limited by the actual
voyage lifecycle; financial handover/closure freezes new observations and file
changes. Live financial-approval expiry does not suppress permitted factual
reporting during open operations.

## Acceptance work

The slice requires actual native tests for source/hold/company consistency,
finite units, package limits, per-voyage allocation bounds, loading/discharging
and correction mathematics, immutable facts/files, scope revocation, shared
shipments, approval bypass, direct-state/import/JSON-2 forgery and private binary
delivery. Physical database connections must prove contested allocation/loading
and correction serialization. A genuine released-SP05 upgrade must preserve
executing source IDs, live authority, actual clocks, filed report bytes and
historical evidence without invented SP06 facts.

The final dependency graph is derived only after the real manifests exist.
Native EN/AR desktop/mobile views must execute their guarded actions against
synthetic fixture records; screenshots or source files alone are not acceptance.

## Remaining phase continuation contracts

These rows are a continuation plan, not installed placeholder addons or a claim
of delivery. Their current requirement statuses remain Not Implemented or
Blocked until decomposed vertical slices are implemented and tested.

| Phase | Retained/native anchors | Main boundary before verification |
|---|---|---|
| MG-SP07 · Ports/documents | `mg.voyage.port.call`, `mg.location`, `mg.shipment.document`, `ir.attachment`, Purchase/Accounting | Extend the existing port identity; version agency PDA/FDA and controlled document issuance; calculation/payment registration is not bank execution or legal eBL. Optional Documents/Sign require licensed source inspection. |
| MG-SP08 · Laytime/claims | Approved agreement/fixture versions and factual port events | Explain contractual counting periods, exclusions, rates and time bars; immutable calculation basis; agreed recognition links to native accounting rather than posting merely on preparation/submission. |
| MG-SP09 · Bunkers | Products, vessel stores/tanks, native stock moves and purchase documents; SP05 report observations | Reconcile ROB without turning report observations into a second stock balance. Inspect actual Odoo19 valuation before any consumption posting and avoid purchase/consumption cost duplication. |
| MG-SP10 · PMS/hull/drydock | `maintenance.equipment`, `maintenance.request`, vessel equipment links, Project/tasks | Idempotent calendar/hour/condition triggers, completion evidence and parts issue; structural findings remain technical evidence, not engineering certification; CAPEX/OPEX requires policy. |
| MG-SP11 · Marine supply | Purchase, stock locations/pickings/moves, Accounting and existing approval sources | Every native confirmation/posting/payment path consumes valid authority. Real budget control belongs in a lower shared service so supply and later treasury cannot form a dependency cycle. |
| MG-SP12 · Crew | `hr.employee`, `res.partner`, existing dated vessel-crew assignment | Preserve one legal person identity for direct/agency engagement, qualification conflicts and safe manning; isolate medical/pay/private data; payroll is localization/licence dependent. |
| MG-SP13 · QHSE/certificates/insurance | Existing vessel certificate/type/readiness anchors, partners and incidents | Effective applicability by actual flag/type/tonnage/area; no administrative waiver of mandatory law; emergency reporting stays available independently of financial approval. Insurance settlement/recognition remains explicit. |
| MG-SP14 · Environment | Verified fuel facts, versioned factors, vessel attributes and jurisdiction | Record the method/version/unit/applicability and distinguish estimated, submitted and verified data. Do not seed one CII/MRV/ETS/FuelEU policy for every vessel. |
| MG-SP15 · Maritime finance | `account.move`, `account.move.line`, `account.payment`, analytic plans/accounts/distribution | One native ledger; distinct estimate/commitment/accrual/actual/paid/executed stages; posted drilldown and financial close checks without requiring every recognized receivable to be collected. |
| MG-SP16 · Budget/treasury/intercompany | Shared source-key budget control, native payments/invoices and explicit company agreements | Serialize availability and move exposure between stages exactly once; snapshot beneficiary/amount/currency; separate preparation/approval/execution/reconciliation and legal-company books. |
| MG-SP17 · Gateway/ship-to-shore | Existing `mg.integration.connector`, `.message`, `.attempt` from the core-only legacy integration addon; native JSON-2 and filed reports | Reuse compatible technical IDs after security review. Existing adapter is mock. Build and test encrypted offline drafts/queue/conflicts, authentication, schemas, outbox, retries, monitoring and reconciliation; no offline financial approvals. |
| MG-SP18 · BI/workspaces | Existing native `mg_maritime_dashboard` and verified domain/posted-accounting sources | Eight real-data scoped dashboards, dictionary formulas, comparable periods/currencies and authorized drilldowns/exports; no seeded production indicators. |
| MG-SP19 · Assurance/migration | Native test framework, source/filestore backups, additive migrations and retained IDs | Prove actual restore/rollback, upgrade, accumulated role scope and API/file/report access. Licensed Enterprise integration and target-platform assurance remain blocked until the real environment is supplied. |
| MG-SP20 · Release | Feature PRs, actual Odoo.sh development/staging, release artefacts and rollback evidence | Owner UAT and independently approved production change are final gates. Never use development fixture access as authority to connect to production. |

The existing `mg_logistics_integration` manifest depends only on
`mg_logistics_core`, so it can be evaluated for a future maritime adapter bridge
without importing land transport. It remains outside the current maritime suite
and its simulated adapter is not evidence of provider connectivity or offline
synchronization.

## Native compatibility corrections under verification

Observation recorded_at is the native concrete model create_date; abstract
mixins do not manufacture an inherited creation clock. Survey payloads normalize
relational IDs through the shared serializer before immutable JSON capture.
Whole-shipment scope intentionally hides a source shared with a restricted
voyage, so reservation-only regression fixtures use independent shipments.
System-mode integrity locking preserves existing native authority and acquires
the same shared row revision without requiring a human operational group.
The native Arabic export produced331 distinct translated sources; browser
import/rendering still requires actual bilingual workflow verification.

New observation forms defer required generated name/receipt values to the server factory. Native web_save may submit an exact empty attachment_ids collection; this no-op is accepted, while any attachment command remains outside the create allowlist. Files must be attached after the original-actor-authorized source has a persisted identity.
