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
