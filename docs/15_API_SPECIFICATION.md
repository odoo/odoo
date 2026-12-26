# API and Integration Contracts

## Current interfaces

Native Odoo 19 JSON-2 is the target external API; use its actual deployed authentication, ACLs and method semantics. SP01 adds no custom public endpoint, actual provider connection or production credential. Public ORM methods remain subject to record/field access and server validation.

| Resource | Current contract |
|---|---|
| Company/partner/port | Native master operations by authorized users |
| Vessel/cargo masters | Stable IDs plus additive fields/children; company-consistent links |
| Voyage actions | Documented server state actions; direct/default forgery denied |
| Control center | Access-filtered actual counts/navigation; no elevated hidden aggregation |

Clients discover fields from the installed version rather than assume planned schemas. Date/time storage is UTC, separate from localized display.

## Planned SP17 envelope

A future event includes api_version, UUID message_id, correlation_id, company_id, vessel_id, an allowlisted operation, source_revision, event_at, captured_at and payload. This is design only, not an implemented endpoint.

The server revalidates company/assignment; IDs are not authority. A canonical digest and company/source idempotency key distinguish retries from conflicting key reuse. Receipt time is separate. Stale material versions require explicit conflict handling, not silent last-write-wins. Late event times remain intact. Attachments require source authorization and private size/type/content controls.

## Adapters/outbox

The retained integration addon contains a mock transactional outbox with idempotency/correlation/retry/dead-letter behavior. That does not prove AIS, bank, port, customs or ship/shore connection. SP17 must implement replaceable authenticated adapters, versioned schemas, signature/replay controls, bounded rate policy, reconciliation and monitoring.

Effect and outbox commit together. Workers lock bounded batches and retain attempts. Retry cannot repeat a business effect; exhausted items enter monitored controlled replay. Logs exclude credential and sensitive payload values.

## Acceptance

Test authentication, assigned vessel/company, forged IDs, same/different-payload retries, rollback, delayed delivery and stale revisions. Financial approval/posting/payment or sensitive personnel export is absent from offline commands. Real providers become Verified only after securely supplied credentials and authorized connection evidence. Offline remains Not Implemented until encrypted local capture, persistence, conflict resolution and authorization are actually built/tested.

## SP04 native ORM / JSON-2 boundary

Public model operations use native authentication and original-actor ACL/rules. Tested clients must not write source state, fixture bindings, captured FX, derived totals, invoice counters, revision lineage or evidence freeze markers. Public context flags cannot authorize these writes. `action_fix`, `action_create_revision` and the revision wizard are typed operations; underscore methods are private and unavailable over RPC. No external maritime provider adapter or offline sync is introduced by this phase.

## MG-SP05 connected report contract

Use authenticated native JSON-2 `POST /json/2/mg.voyage.noon.report/ingest` with named arguments `voyage_id` (positive native ID), `message_uuid` (UUID string) and `payload` (object). The return value is the existing/new integer report ID, not a banking, delivery or offline-sync acknowledgement. A newly accepted message creates and files one report atomically. An exact retry returns the same ID without a new report or operation revision; if the UUID already refers to a manual draft it returns that existing identity without changing its state. Read the permitted record state when required.

Payload fields are allowlisted: `reported_at` required; optional `report_type`, `issued_at`, `updated_eta`, `position_reported`, `latitude`, `longitude`, `distance_nm`, `sailing_hours`, `average_speed`, `running_hours`, `fuel_consumed_tonnes`, `remaining_on_board_tonnes`, `weather`, `equipment_status`, `remarks`, `leg_id`, `port_call_id`. Types are noon/departure/arrival/in_port/loading/discharging/bunker/delay/end_sea/technical. Supply explicit Boolean position presence; true requires both numeric coordinates. UTC ISO timestamps are normalized; future event/issue clocks beyond server receipt are rejected. Unknown keys, nonfinite/negative quantities, invalid coordinates or cross-voyage relations fail.

The server controls UUID canonicalization, receipt/creation clocks, digest, state, filing metadata and correction lineage. Same company/UUID with different normalized content or voyage fails. Voyage write authorization precedes every replay lookup. New reports are rejected after financial handover/closure; authorized exact replay remains possible. Transaction serialization conflicts must retry the complete request with the same UUID and normalized payload; do not replace the UUID to force another effect.

Native form drafts use `action_file`; `action_create_correction(reason)` returns a new draft action and preserves the filed predecessor. Upload binary evidence separately through native authorized attachment operations after saving a draft. No custom provider adapter, offline local store, deferred queue or financial command is introduced here.

## MG-SP06 native cargo observation contract

Use authenticated native ORM/JSON-2 on the installed shipment/line/allocation, package, tally and survey models. Create/edit planned source details only in their permitted draft planning state. Observation create accepts its existing `cargo_id` and allowlisted business facts; the server resolves company/vessel/voyage/shipment and controls state, clocks, name, revision, lineage, filing actor and snapshots. No custom public controller, provider adapter or offline queue is supplied by this slice.

Tally business fields are `occurred_at`, `event_type` (loading/discharging), finite positive `weight_tonnes`, nonnegative integral `package_count` and optional remarks. Survey business fields are `occurred_at`, `survey_type` (condition/damage/shortage/securing), findings `description`, optional reference/native `surveyor_id`, affected weight/package quantities. UTC-aware event input is normalized; an event after known receipt fails.

Public `action_file()` performs source-authorized filing in an open operational lifecycle. `action_create_correction(reason)` returns a native form action for a new draft; `action_correction()` opens the reason dialog. Clients cannot set previous_id or revision themselves. Corrections keep allocation/kind/event time and replace only the effective filed head upon filing. Unlike the SP05 report ingest endpoint, no cargo-tally UUID retry or offline-delivery acknowledgement is claimed. Read permitted state and handle failed/contested transactions explicitly rather than manufacturing another effect. Stored attachments require a saved draft and the original private source authority.

Both cargo observation types optionally accept same-voyage/company port_call_id provenance. Native web_save may send attachment_ids=[] on a new form; this exact no-op is accepted. Nonempty attachment creation commands remain rejected until the source has a saved, authorized identity.

## SP07 native public actions

All actions run under the authenticated Odoo actor's ACL, company and full
source/vessel rules. Appointment action_submit/action_approve/action_activate,
PDA/FDA approvals, FDA action_record_accounting_review/action_close and document
action_issue/action_new_revision/action_cancel/action_download are typed ORM
methods. Raw state, policy-routing voyage, authority snapshots, file bindings,
issue clocks and creator writes cannot substitute for these methods.

The configured Odoo19 JSON-2 gateway is the future external transport; native
web-client /web/dataset calls in browser tests are ordinary Odoo UI traffic,
not a separately implemented provider API. There is no new external controller,
provider credential or claimed bank/eBL integration in this slice. Private
underscore helpers are internal and must never become RPC authorization flags.


## MG-SP08 typed calculation API

On mg.laytime.case, action_calculate() requires original write authorization and an unsealed draft/rejected source with explicit confirmed contractual inputs. It returns the immutable result form action. Standard action_submit/action_approve/action_reject use the existing shared versioned authority engine. action_new_revision(reason) requires an authorized manager and sealed source. Public raw state/result/source/audit writes are rejected; underscore factories are private. No recognition, invoice or settlement API is delivered by this subset.
