# MG-SP05 — Voyage control and daily reporting

Status: Verified for the stated local Community19 operational slice. Actual install/upgrade/security/concurrency/preservation/UI results and remote CI gates are recorded in document26; Enterprise/Odoo.sh and owner UAT remain separate.

## Module and identity

`mg_voyage_control` depends on `mg_voyage_estimation` and extends retained `mg.voyage`, `mg.voyage.leg`, `mg.voyage.event`, `mg.voyage.cargo` and `mg.voyage.noon.report`. The 15-addon maritime suite remains independent of legacy land/accounting. `mg.voyage.cargo` is the retained canonical cargo allocation record; no parallel alias/table is introduced. The new `mg.voyage.port.call` belongs to operations; later agency accounting extends it.

## Workflow and authority

Voyage types support laden, ballast, multiport, positioning, commercial, technical and internal cargo. Existing ongoing records retain unknown type rather than an invented classification. New records default to laden, configurable before approval. Optional fixture/study fields are commercial anchors, not the entire future contractual commitment engine. Supplied anchors must match company/vessel; operational approval/start consumes fixed fixture and independently approved study authority.

The original state keys remain, including `completed`. Planning terms and parent/child configuration remain immutable after commitment. A started voyage cannot reset/replan into draft or change physical identity. The generated operational reference and created legal entity are permanent. Planned reservations are half-open; fixed company/vessel/interval existence queries see hidden competing reservations without exposing their terms. Native vessel-row revision locking prevents stale concurrent plans. A separate execution check prevents adjacent planned voyages from operating simultaneously on one vessel. Suspension preserves actual departure; resumption rechecks readiness and execution availability.

Leg sailing/completion and port arrival/departure are independent typed facts with server clocks. Active sailing/arrived children block parent operational completion. Unstarted legacy steps are never assigned invented actual times; their planned states remain visible for administrative review. Planned configuration and operational updates are distinguished by a shared child hook, with a separate `mg_operations_revision` for operational races.

## Reporting

The existing noon-report model captures ten report types, source event time, client issue time, factual native creation time and server receipt time. Unknown legacy receipt/UUID remain unknown. Position presence is explicit; default numeric 0/0 does not assert a measured position. Consumption and ROB are reported quantities, not stock valuation or bunker reconciliation.

Public native forms create drafts. Save a draft before adding native uploaded binary evidence. Filing makes content and bound stored binary files permanent; corrections create a linked higher revision with reason. Typed `ingest(voyage_id,message_uuid,payload)` normalizes a whitelist and canonical digest, checks original source rights before replay, then returns the same ID for an exact retry. A UUID already bound to an identical manual draft returns that identity without changing draft state. Conflicting UUID/content/source is rejected. Different report types may share event time; corrections retain type/time and preserve original bytes. Reports do not require current financial approval for factual filing in an open operational workflow. New ingestion and draft-file changes into financially reviewed/closed voyages are blocked; authorized exact replay remains possible. No encrypted offline client, provider adapter or closed-voyage correction gateway is claimed.

## Evidence and financial boundary

`mg.voyage.readiness` appends actor/time/company/vessel and configured-check snapshot/hash for check/ready/start/resume. It is not statutory certification, a replacement for the master or a complete regulatory applicability matrix.

`mg.voyage.budget` and `mg.voyage.forecast` retain approved SP04 estimate versions as immutable planning snapshots. They create no budget reservation, commitment, cash balance, journal entry or second costing engine. Full financial budget control belongs to SP16. `mg.voyage.close` records administrative close/reopen evidence and original authority; full GL completeness/revenue recognition/financial closing remains SP15. Existing native legacy accounting guards still apply when that separate profile is installed.

## Security

Global original-actor company and complete-source vessel rules cover voyage children and immutable evidence, including stored historical vessel scope. Planning snapshots additionally retain the full source-estimate scope after current draft anchors change. Approval request source-ID subqueries also protect pre-SP05 history; typed links are added for new captures. Metadata-only elevation is limited to fixed parent/company/vessel existence checks used for reservation conflicts or immutable version allocation. Financial records are never read under elevation. Standard-model JSON-2 keyword signatures remain native.

## Acceptance

Run actual clean/upgrade and mixed regression, independent PostgreSQL reservation/replay races, genuine released-SP04 source preservation, native JSON-2/import/download tests, bilingual responsive forms and real operations/report correction workflow. Source hashes must remain unchanged across final validation. Enterprise/Odoo.sh and owner UAT remain separate gates.
