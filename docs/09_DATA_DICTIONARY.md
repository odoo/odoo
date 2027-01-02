# Data Dictionary

The installed runtime registry is authoritative. This document distinguishes inspected records, delivered extension contracts and later planned schemas.

## Standard sources

| Model | Meaning / maritime use |
|---|---|
| res.company | Legal-company identity/base currency; configurable maritime profile, no auto entities |
| res.partner | Customer/vendor/person; maritime service-role attributes |
| res.country / res.currency / uom.uom | Standard geography/currency/measurement identifiers |
| product.template / product.product | Stores/spares/fuel/services; third-party cargo is not owned stock |
| maintenance.equipment / maintenance.request | Existing vessel/criticality extensions; advanced PMS later |
| hr.employee | Employment identity; assignment links, separate sensitive-data controls |
| stock.location / stock.move | Owned vessel stores and movement evidence |
| account.move / account.move.line | Native recognized financial source; SP04 posted analytic projection, no custom balances |
| account.analytic.account / account.analytic.plan | Analysis dimensions and standard distribution |

## Retained maritime/shared models

| Model | Important fields | Integrity / meaning |
|---|---|---|
| mg.company.mixin | company_id, related currency_id | Required company and company-check base |
| mg.location | name,code,kind,country_id,partner_id,active | Unique company/code, port/location anchor |
| mg.reference.type | name,code,kind,active | Unique company/kind/code, not a transaction |
| mg.vessel.type | certificates,minimum_crew,block_critical_maintenance | Configured readiness, not statutory safe-manning certification |
| mg.vessel | code,IMO,MMSI,flag/type/owners/managers,dimensions,analytics,stock,reservation_revision | Unique company/code and IMO checksum; protected revision |
| mg.vessel.history | vessel,actor/time,prior ownership/management/flag/status | Immutable server-created snapshot |
| mg.vessel.certificate | vessel/type/reference,issuer,validity,evidence | Unique vessel/type/reference; ordered dates |
| mg.vessel.crew.assignment | vessel/employee/rank,start/end | Employee overlap guard; full qualification matrix later |
| mg.voyage | vessel/endpoints,planned/actual,state,amount,currency,partner,analytics | Controlled states and reservations; administrative close baseline |
| mg.voyage.leg | voyage and itinerary data | Not a port-agency account |
| mg.voyage.cargo | voyage,shipment_id,weight | Retained allocation anchor; packages/stowage later |
| mg.voyage.noon.report | report time/position/distance/fuel | Operational observation, not ROB reconciliation |
| mg.shipment | identity/customer/shipper/consignee/endpoints/lines/legs/documents/state | Retain shared shipment source |
| mg.approval.policy | company/model/amount range/approvers/quorum/order/expiry | Explicit policy without seeded authority |
| mg.audit.event | company/source/actor/event/detail/create time | Append-only metadata, not external cryptographic evidence |

## SP01 additive field contract

Company adds mg_maritime_enabled and mg_maritime_role. Partner adds mg_is_vessel_owner, mg_is_maritime_operator, mg_is_technical_manager, mg_is_port_agent, mg_is_charterer, mg_is_crew_agency, mg_is_classification_society and mg_is_shipyard. Location adds unlocode, maritime_timezone, parent_port_id, terminal_ids and maritime_restrictions. Reference type adds cargo_package/operation_area classifications, source_reference/source_version and effective_from/effective_until.

Vessel adds beneficial_owner_id, ism_company_id, shipyard_id, delivery_date, bale_capacity_m3, grain_capacity_m3, deck_load_t_m2, technical_reference and technical_condition. New mg.vessel.hold, mg.vessel.hatch and mg.vessel.crane use a vessel parent, code unique per vessel, name, source_reference, derived company and capacity/geometry fields with explicit units. hold_ids/hatch_ids/crane_ids and related counts support native actions. Confirm exact final constraints in source/runtime.

## Planned entities

Package/tally/stowage, port PDA/FDA, laytime period/claim, tank/fuel movement, PMS plan/due occurrence, hull inspection, drydock package, crew certificate/rest, QHSE procedure/incident, emission factor/version, budget source/stage and sync message/digest remain phase-specific planned schemas. A dictionary entry does not create a model/API.


The dashboard adds `res.company.mg_certificate_alert_days` as a configurable calendar alert horizon, not a statutory rule. Standard `maintenance.equipment.mg_mms_crane_revision` is a protected shared-row binding revision for incoming crane references and reverse reassignment integrity; it is not a financial or running-hours balance.


## SP02 approval and security fields

| Model | Important fields | Integrity / meaning |
|---|---|---|
| `mg.approval.policy` | `governance_revision`, `current_version_id`, `version_ids`; effective dates; department/vessel/voyage/budget-reference/risk conditions; `approval_mode`; emergency/escalation/anti-split configuration | Company/model/amount baseline retained; each material edit records a new version. No seeded authority policy. |
| `mg.approval.policy.version` | Policy/revision, normalized `snapshot`, `digest`, actor/company and optional vessel/voyage | Unique policy/revision; server append only; no ordinary write/delete. |
| `mg.approval.request` | Source model/ID/vessel ID/revision, requester/beneficiary, policy/revision, material and policy snapshots/digests, route/mode/quorum, amount/effective exposure, deadline/escalation, emergency reason/status | Unique source model/ID/revision. Typed source workflow captures immutable content; status changes use private authorized helpers. `effective_amount` is restricted metadata. |
| `mg.approval.decision` | Request/company, principal, actual actor, decision, delegation ID/snapshot | Unique request/principal and request/actor; immutable evidence, not a second vote counter users may edit. |
| `mg.approval.delegation` | Principal/delegate/company, dates, optional model/policy and cap; requester/activator/revoker and timestamps; state | Independent activation, no overlap chains/cycles, immutable activated terms; source access remains required. |
| `mg.approval.mixin` | Protected current request/snapshot/hash, approval/content revision, route/votes/deadline/validity, `approval_resume_state`, emergency reason | Public create/write/import/defaults cannot manufacture authority. Resume state supports explicit ongoing reapproval without resetting execution. |
| `mg.voyage` via governance | `approval_department_id`, `approval_risk_level`, `approval_budget_reference`, `approval_voyage_id` | Additional material routing fields; budget reference is a key, not a budget balance. Exact itinerary/cargo child fields are included in the material payload. |
| `res.company` | `mg_approval_exposure_revision`, `mg_delegation_revision` | Protected technical lock revisions for stale-snapshot retries; not financial values. |
| `res.users` | `mg_allowed_vessel_ids` | Static assigned-vessel relation; explicit restriction group activates global rules, explicit fleet group overrides asset scope only. |
| `mg.audit.event` via audit hooks | Retained source/actor/company/event/detail fields | Security details contain permission IDs/bits, old/new states and domain hashes; no login/password/API-key secret payload. |
| `ir.attachment` / `ir.binary` extensions | Existing native binding/public/token/content fields and delivery helpers | Source authorization for maritime evidence, no rebinding/publication/token issuance, immutable certificate-bound bytes; original caller rechecked during native delivery. |

Source references in requests use model/ID metadata to preserve shared-module
dependency direction; private helpers resolve a live source and recheck its
permissions before acting. A digest is consistency evidence, not a digital
signature or protection from trusted database administrators.

Policy currency is the company's standard currency. Other document currencies
use Odoo's submission-date rate; no parallel FX table is stored. The relation
and constraints in the actual addon source remain authoritative.

## SP03 vessel agreement and responsibility fields

| Model | Important fields | Integrity / meaning |
|---|---|---|
| `mg.vessel.agreement` | Stable company/reference, `version_number`, `previous_version_id`, type, covered `vessel_ids`, effective dates, amount/currency/partner, `party_ids`, `responsibility_ids`, amendment reason | Each row is a contract version; unique company/reference/version; source material/children included in SP02 snapshots. No type-derived financial party defaults. |
| `mg.vessel.agreement` lifecycle | `activated_by_id`, `activated_at`, `superseded_on`, protected series revision and existing authority fields | Independent approval precedes explicit manager activation; terms frozen after approval; a new amendment preserves original dates/snapshot. Native lock/revision guards series races. |
| `mg.vessel.agreement.party` | Agreement, vessel, role, `partner_id`, company | Vessel must be covered; one role assignment per agreement/vessel/role; ordinary line reparenting is denied. |
| `mg.vessel.responsibility` | Agreement/vessel/cost category, responsible party, cost bearer, payer, revenue beneficiary, rebill flag/party | Cost category is standard configurable `mg.reference.type` kind `cost`; company checks, explicit rebill validation and scoped uniqueness. Resolver requires one applicable authorized result. |
| `mg.vessel.agreement.amendment` | Agreement, new effective dates and reason | Transient wizard creates a new draft version, never a silent overwrite of an activated version. |
| `mg.approval.request` domain bridge | `mg_vessel_agreement_id` | Typed relationship captured by the agreement workflow, allowing multi-vessel rules to constrain shared authority history. |
| `mg.vessel` SP03 extension | Real model counts and native smart actions | `agreement_ids`, agreement/voyage/cargo/equipment/maintenance/current-crew/store counts, per-register read flags and native actions. Existing IDs retained; destination rights apply, no unrestricted counts or invented financial totals. |

The applicability end is inclusive; a superseding version takes effect from its
new start, with the predecessor applicable before that cutover. An activation
approval deadline is not a legal automatic expiry of an activated contract.
The resolver creates no account move, invoice, payment or parallel balance.

SP03 also extends retained vessel history with beneficial owner, ISM company,
classification society, registry port and technical condition/reference snapshots.
`mg.vessel.mmsi` gains a global uniqueness constraint; assess existing duplicated
identities before upgrade, without silently merging or deleting operational rows.
Native analytic drilldown uses Odoo19 `account.analytic.line.auto_account_id`,
covering native plan columns rather than assuming one fixed primary plan.

## SP04 commercial and estimation fields — Verified for the stated SP04 common-code slice

| Model | Important fields | Integrity / meaning |
|---|---|---|
| `mg.charter.fixture` | Existing native `sale_order_id`, optional `lead_id`, `agreement_id`, covered `vessel_ids`, laycan interval, cargo description/tonnes, commercial notes | Unique quotation binding. Agreement required for fixing; activated version must cover all vessels and full interval. No duplicated ship/customer/invoice registry. |
| `mg.charter.fixture` authority | Native-derived `amount`, `partner_id`, `currency_id`; protected `fixed_at`, `fixed_by_id`; shared request/snapshot/revision fields | Fixture exposure equals native quotation total; independent approval then explicit chartering-manager fixing. `fixed` and `cancelled` protect terms. |
| `sale.order` extension | `mg_charter_fixture_id`, native opportunity/customer/price/tax/payment/order/line fields | Protected permanent non-copying bridge; unbound orders remain ordinary Sales. Linked confirmation/cancellation/invoicing recheck source authority. |
| `crm.lead` extension | `mg_maritime_inquiry`, `mg_vessel_ids`, `mg_charter_fixture_ids`, `fixture_count` | Native opportunity identity; explicit company and company-consistent vessels for maritime scope. Fixture relation is maintained through chartering. |
| `mg.voyage.estimate` identity | `fixture_id`, `vessel_id`, `estimate_date`, currency, optional `analytic_account_id`, `tce_policy_id` | Required fixture-covered vessel and company consistency; complete fixture access remains required even for a singular study vessel. |
| `mg.voyage.estimate` versions | `estimate_kind`, `revision_number`, `original_id`, `previous_estimate_id`, `revision_reason`, `series_revision`, `active` | Original/forecast/scenario are distinct rows. Protected root lineage, unique revision, native row serialization; approved history immutable. |
| `mg.voyage.estimate` operations | Laden/ballast distance/speed, loading/discharging/waiting/other port days, cargo tonnes; computed sea/port/total days and distance | Explicit nm/knots/days/tonnes, finite nonnegative inputs and positive speed for positive distance. |
| `mg.voyage.estimate` results | `voyage_revenue`, `bunker_cost`, `voyage_expenses`, `operating_expenses`, `total_expenses`, `voyage_contribution`, `operating_result`, cost/tonne, cost/nm, break-even freight, margin, TCE and `can_compute_*` | Stored commercial calculations, not ledger balances. Shared approval `amount` equals total estimated cost. Formula definitions are in [technical design](07_TECHNICAL_DESIGN.md). |
| `mg.voyage.estimate.line` | Parent, description, line/revenue kind or cost category, quantity basis/multiplier, unit price, source currency, protected `fx_rate`/`fx_date`, effective quantity, source and study amounts | Revenue and cost classifications are mutually checked; cost categories belong to the same company. Captured native FX, immutable approved child terms; no reparenting. |
| `mg.voyage.estimate.bunker` | Parent, standard `product.product`, laden/ballast/port t/day, price in study currency, computed tonnes/amount | Estimation only: no tank ROB, stock receipt/consumption or accounting entry. Parent-serialized editable draft assumptions. |
| `mg.voyage.tce.policy` | Company/name/definition, explicit `denominator`, `include_bunker`, selected cost categories, effective dates, `active`, protected `locked`/`use_revision` | No default financial methodology. Formula immutable after completed independent approval; archive permitted without rewriting history. |
| `mg.voyage.estimate.revision` | Source, derived company, revision kind/date/reason and five positive finite sensitivity factors | Transient typed input to create a new draft forecast/scenario; no overwrite of the original. |
| `mg.approval.request` bridges | `mg_charter_fixture_id`, `mg_voyage_estimate_id` | Source factory fixes the exact domain binding; whole-source scope also protects request and decision history. |
| `mg.voyage.estimate` actual projection | `actual_state`, `actual_currency_id`, `actual_revenue`, `actual_cost`, `actual_result`, `actual_line_count`, native drilldown | Nonstored actor-authorized posted analytic projection in company currency. Not configured/restricted/no data/available states; no financial elevation or writable result inputs. |

Native `sale.order.line.product_uom_id`, `tax_ids`, invoice relations/counters,
`account.analytic.line.auto_account_id` and `move_line_id` were checked against this
Odoo19 checkout. Master definitions and standard accounting remain native; study
versions do not create a parallel price list, exchange-rate table or ledger.

## MG-SP05 additive operational schema

| Model / field group | Meaning and integrity contract |
|---|---|
| `mg.voyage`: `voyage_type`, `fixture_id`, `estimate_id` | Explicit operational classification and optional existing commercial anchors; matching company/vessel/fixture; legal entity/reference permanent. Unknown legacy type remains unknown. |
| `mg.voyage`: `mg_operations_revision` | Private server revision for serialized operational writes; independent of material approval revision. |
| `mg.voyage.leg`: `state`, `actual_start`, `actual_end` | Planned/sailing/completed/cancelled; guarded actual clocks. Existing planned endpoints/distance remain source terms. |
| `mg.voyage.port.call` | Voyage/company/port, sequence, terminal and optional agent; planned ETA/ETD, guarded ATA/ATD; planned/arrived/departed/cancelled. |
| `mg.voyage.event`: `leg_id`, `port_call_id` | Optional authorized same-voyage operation references. |
| `mg.voyage.noon.report`: type/clocks | Ten `report_type` values; event `reported_at`, client `issued_at`, server `received_at`, native creation `recorded_at`. Legacy unknown receipt is not backdated. |
| Report facts | Explicit `position_reported`, coordinates, distance/hours/speed, reported fuel/ROB, weather/equipment status, updated ETA; reported ROB is not stock valuation. |
| Report identity/history | Server `source_uuid`, `payload_digest`, draft/filed, filing actor/time/evidence, revision/predecessor/correction reason. Company/UUID unique; a revision has at most one successor. |
| `mg.voyage.readiness` | Immutable stage/result plus actor/time/company/vessel and configured-check facts/JSON/hash. |
| `mg.voyage.close` | Immutable administrative close/reopen notes, reviewer/source authority and snapshot; no GL closing certification. |
| `mg.voyage.budget`, `.forecast` | Immutable approved-estimate planning values, currency, source request, reason, version and predecessor; no reserved/available money balance. |
| `mg.approval.request.mg_control_voyage_id` | Server-captured typed link for new voyage requests. Legacy requests retain source-model/source-ID protection. |
| Report correction / planning capture wizards | Transient source-authorized dialogs, not persistent transaction substitutes. |

All new operation/evidence links use native company consistency and restricted deletion. `mg.voyage.cargo` remains canonical; no `mg.voyage.cargo.allocation` shadow table is introduced.

## MG-SP06 General Cargo source schema — In Progress

| Model / fields | Source and integrity contract |
|---|---|
| `mg.shipment`: `maritime_cargo` | Explicit General Cargo/Breakbulk opt-in, False for retained records; does not invent loading or ownership. |
| Shipment parties/terms | Existing customer/shipper/consignee plus `notify_party_id`, optional `fixture_id`, `freight_basis`, `freight_terms`, `customs_reference`, `stowage_plan_reference`; no parallel contacts or commercial invoice generator. |
| Shipment cargo links | `cargo_allocation_ids`, `maritime_allocation_count`, `maritime_planning_locked`; retained `mg.voyage.cargo` source identity and commitment-aware planned-term lock. |
| `mg.shipment.line` | Existing `product_id`, `quantity`, `uom_id`, `gross_weight` in kg, `volume` in m³ and hazardous/UN fields; additive `net_weight_kg`, native `package_type_id`, `package_count`, metre dimensions, `stowage_factor`, `handling_instructions`, `dg_class`, `condition_notes`, `package_ids`. |
| `mg.cargo.package` | Required source line, derived shipment/company, line-unique `reference`, positive `piece_count`, gross/netkg, volumem³, metre dimensions and marks. Private carried-cargo detail; no native stock ownership/valuation operation. |
| `mg.voyage.cargo` | Existing planned `weight_tonnes`/`volume_m3`; additive `shipment_line_id`, same-vessel `hold_id`/`hatch_id`, `planned_package_count` and `stowage_reference`. Source-line and hold limits aggregate within one voyage. |
| Allocation operational projection | `has_filed_tally`, loaded/discharged/onboard weight tonnes and package counts from actor-accessible effective filed tally heads. These are nonstored cargo observations, not financial or inventory balances. |
| `mg.cargo.tally` | Retained allocation source; event_type loading/discharging, `occurred_at`, positive finite `weight_tonnes`, nonnegative integral `package_count`, remarks, draft/filed and immutable revision/predecessor/reason. |
| `mg.cargo.survey` | Allocation-bound condition/damage/shortage/securing; reference, required findings description, optional native surveyor, nonnegative affected tonnes/packages; same protected filing/correction evidence boundary. |
| Observation clocks/evidence | Source-derived company/vessel/voyage/shipment; server name/receipt/filing actor/time; factual creation `recorded_at`; `filed_evidence`, JSON snapshot and SHA256. No client-supplied state/authority/lineage. |
| Tally/survey correction wizards | Transient source-specific dialog with required reason. Typed action creates a new draft; old filed facts/bytes remain permanent. |

One tonne equals 1000 kg. Package records carry total mass/volume for that detail, not a price or implicit stock-unit conversion. File/model presence is not verification: document26 records final native acceptance and the installed field registry is authoritative.

### SP06 captured scope and native observation creation

`mg.approval.request.mg_cargo_scope_vessel_ids` and the voyage evidence mixin's
same-named M2M store the vessel scope captured by their private typed factories.
They remain immutable when a current shipment/fixture is detached. Empty rows
from before SP06 stay unknown; no retrospective vessel scope is invented.
Tally/survey optional `port_call_id` binds only a same-voyage/company call and
preserves stated provenance in correction snapshots. Native creation
`recorded_at` is the concrete model's `create_date`; server `received_at` and
name remain required in the ORM, while form validation defers generation to
that protected factory. An exact empty `attachment_ids` list is a native UI
no-op; nonempty creation commands are rejected until the source is saved.

## MG-SP07 models — In Progress

| Model | Source / invariant |
|---|---|
| mg.port.agency.appointment | Existing port call, agent, explicit contract and dates; independent approval and activated identity |
| mg.port.pda / mg.port.pda.line | Active appointment, all-inclusive quoted charges and captured native FX inputs |
| mg.port.fda / mg.port.fda.line | Original approved PDA/currency, claimed charges, explained variance |
| mg.port.agent.advance | One immutable association to an accessible native outbound supplier payment |
| mg.port.invoice.reference | One whole native posted supplier bill per agency claim |
| mg.port.accounting.review | Append-only original-actor snapshot/hash of accessible native financial references |
| mg.maritime.document.type | Dated company authority version and explicitly configured internal issuers |
| mg.maritime.document | Native shared approval, permanent source IDs/captured vessels, numbered lineage, immutable issued file/checksum |
| mg.shipment.document (inherit) | Optional controlled-document projection to the same canonical attachment; legacy records preserved |
| mg.voyage.event (inherit) | Optional filed port kind, actual service end and source reference; new facts immutable, legacy behavior retained |

No model is an alternative invoice, payment balance or general ledger. Native
create_uid/create_date record authorship and recording clocks. Document issue
and accounting-review clocks are generated by typed server actions.


## MG-SP08 native counting subset

Case retains actual fixed-fixture/voyage identity and captured vessel scope. Operation binds filed NOR/start/completion events and explicit allowance. Calendar windows use local minutes/IANA timezone; exception intervals carry clause references, factors and priority. Result retains immutable input/output JSON SHA256, actor/time, exact rational intervals and native-currency rounded demurrage/despatch separately.

## MG-SP08 commercial claim lifecycle — In Progress

| Model | Source and server invariants |
|---|---|
| `mg.maritime.claim` | Permanent generated identity, original voyage/company/captured vessels, kind/direction/counterparty/currency/original gross, explicit contractual basis and optional deadline/owner. Preparation authority and commercial stage are separate. No balance ledger. |
| `mg.maritime.claim.agreement` | Serialized immutable approved agreement versions; review exposure is max(original claim, agreed gross). Snapshot binds the preparation hash and policy department/risk/budget context. |
| `mg.maritime.claim.event` | Append-only typed milestones, actual actor, recording time, reason/reference and payload. Public create/write/delete denied. |
| `mg.maritime.claim.review` | Append-only original invoice identity, complete native header/line financial snapshot/hash, reviewer and time. Requires native invoice access as well as claim scope. |
| `account.move` (inherit) | Private shared physical revision for stale child-edit/review races; no parallel posting. Reviewed source edits and settled reconciliation changes require audited claim reopen. |

Native Accounting retains invoices, receivables/payables, residuals, partial/full reconciliation, currency and analytics. A claim review associates one whole positive posted invoice/bill. Credit/replacement and partial multi-claim allocation are not delivered. Settlement is an accounting statement and never bank-execution certification.
