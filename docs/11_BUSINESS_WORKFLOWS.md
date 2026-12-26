# Business Workflows

## SP00

Verify root/branch/remote/revision → inventory retained addons/IDs → inspect exact Odoo APIs → confirm Enterprise availability → review primary benchmarks → record architecture/gaps → select feature branch → define gates. Missing Enterprise source blocks its own verification while shared foundation can continue.

## SP01

Authorized manager selects company → configures maritime profile/standard contacts → records ports/taxonomies → extends retained vessel identity → records approved General Cargo particulars/holds/hatches/cranes → validates identifiers/company/finite capacities → reviews masters → uses maritime control-center navigation. No actual entity, currency, fleet or financial policy is auto-provisioned.

## Retained voyage states

Draft→Planned→Pending→Approved→Ready→In Progress→Completed→Financial Review→Closed. Pending can be rejected. Eligible pre-execution states can cancel. In-progress can suspend/resume. A manager can reopen a closed voyage with a recorded reason. Material changes invalidate approval and become restricted during execution. Reservation intervals are half-open; readiness is rechecked before departure.

Closed in the current voyage baseline is administrative review plus notes. The full SP15 financial wizard is still required: inspect recognized revenues/costs/accrual decisions, fuel, agency accounts, claims and analytic completeness without imposing universal receivable collection.

## SP02 policy and approval

Authorized policy administrator configures company/model/effective conditions/
company-currency amount bands and independent route → server validates settings
and records immutable policy version → operator completes material voyage and
children → submission locks source/policy/shared exposure, selects exactly one
applicable policy and records immutable request → eligible principal or scoped
delegate records one independent decision → quorum/sequential/exclusive rule
completes authority → consumers recheck material/policy/expiry and live access.

Changing material source terms invalidates approval and requires a fresh
submission. A policy edit creates a new version and makes the previous request
fail live validity checks. Historical requests/decisions remain unchanged.
Creators, actual submitters and beneficiaries cannot approve, directly or by
proxy. A route principal must have source-write access at submission and vote;
a delegation supplies authority, not source access.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Pending: authorized submit and exact policy
    Pending --> Pending: independent partial quorum
    Pending --> Approved: route requirement met
    Pending --> Rejected: eligible independent rejection
    Pending --> Expired: deadline
    Approved --> Invalidated: material or policy change
    Pending --> Invalidated: material or policy change
    Rejected --> Draft: reset
    Invalidated --> Pending: new authorized revision
```

Request states and operational voyage states remain separate. A legacy ongoing
voyage has no invented SP02 approval: a governance officer requests reapproval
while the voyage retains its operational state/timestamps/history. Rejection
leaves that state intact; safety suspension remains available and a later
approval does not automatically resume it. Financial review/close require
current valid approval. This is not the future complete financial-close wizard.

## SP02 delegation, escalation and vessel access

Officer creates scoped draft grant → different officer, independent of requester
and both parties, activates → delegate can fill one eligible principal seat
within date/cap/source access → officer revokes; changing active terms requires a
new grant. Overlapping duplicate authority and chains/cycles are rejected.

Configured overdue request → native reviewer activities → reviewer follows the
source → existing route decides. Escalation changes no authority. Explicit
emergency requester records a reason → policy-defined alternative route →
independent approval and normal mandatory readiness. Reporting safety events
must not wait for a financial approval.

Administrator assigns approved vessels and explicit restriction role → global
asset/company rules intersect native functional access → revocation clears
cached domains immediately. Private evidence follows its source; existing
public/token delivery paths recheck the original actor. Source/target changes
must not move a hidden record into a visible vessel to gain access.

## Future commercial/supply

Inquiry→scenario estimate→independent approval→fixture→versioned contract→voyage→laytime preparation→claim negotiation→explicit recognition→settlement→close. Original estimates never disappear beneath a forecast update.

Vessel request→technical review→budget→RFQ/bids→approval→PO→partial receipt/quality→invoice matching→payment authorization→execution evidence→standard reconciliation. Reservation→commitment→actual replaces source exposure instead of adding all stages; payment changes cash, not expense twice.

## Future technical/safety

Plan/due trigger→unique maintenance request→spare reservation→work/checklist/material issue→inspection→authorized close. Hull findings link structural location/inspection/repair. Drydock uses Project packages/change orders and finance-approved classification.

Incident/near-miss reporting is immediate and never conditional on financial approval. Controlled procedures/CAPA retain effective revision. Readiness consumes scoped statutory, crew, equipment, maintenance and insurance evidence; no manager waiver overrides a mandatory legal condition.

## Future ship/shore

Encrypted local operational draft with UUID/event time→queue→authenticated sync→assignment/company/schema check→digest/idempotency→version-conflict review→atomic effect/outbox→acknowledgement. Same payload retry has one effect; key reuse with changed payload fails. No offline approval/posting/payment commands.

## SP03 contractual responsibility and amendments

Authorized preparer creates a draft agreement version → chooses company, type,
covered vessels and effective dates → records explicit vessel parties and
cost/payer/revenue/rebill responsibilities → submits under an explicit SP02
policy → independent route approves → separately authorized Agreement Manager
activates while approval is current. Missing explicit coverage, cross-company
links, unauthorized target vessels or forged state/version fields block the
operation. Type alone never selects a party or cost allocation.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Pending: submit immutable material payload
    Pending --> Approved: independent route completes
    Pending --> Rejected: eligible rejection
    Approved --> Active: explicit manager activation
    Active --> Superseded: approved amendment cutover
    Active --> DraftAmendment: wizard creates separate version
    DraftAmendment --> Pending: review new terms and submit
```

The amendment wizard requires dates and a reason; it copies explicit terms to a
new draft, then follows the same approval/activation path. It does not turn the
old contract row back into draft. Series locking/revision and a unique version
key prevent concurrent conflicting numbering. Old dates and snapshots remain;
applicability switches at the recorded cutover, with inclusive configured ends.

An authorized caller resolves a vessel/cost category/date, optionally within one
agreement series. Exactly one applicable result is required. Missing or multiple
matches fail closed, including hidden competing contracts; a visible candidate
is not assumed to be authoritative because another record is outside scope.
Resolution returns source identifiers only and never posts or pays automatically.
Later administrative policy expiry does not silently invalidate already activated
contract terms; payment/posting consumers still require their own approvals.

Vessel360 opens real native registers under current source/destination rights.
The card's operational contacts/history remain independent preserved records;
activation does not silently rewrite prior ownership/operator history.

## SP04 workflows

- Fixture: draft → pending → approved → fixed, with explicit rejection/reset before fixing and terminal manager cancellation. Native Sales confirm consumes the same checks. Material quotation changes before fixing invalidate the request and return the source to draft.
- Study: draft → pending → approved; rejected/pending sources require an explicit return to draft before edits. Approved originals cannot be reopened as mutable drafts. Forecast/scenario wizard creates a new numbered draft and preserves its source.
- Evidence: uploaded stored binary → material snapshot → permanent submission freeze. A later source reset does not unfreeze historical bytes.

Native final service invoices remain standard Sales documents. Downpayment line creation after fixing is blocked until a typed financial amendment bridge exists.

## MG-SP05 execution, reporting and planning

Voyage keeps the existing server keys: draft → planned → pending → approved → ready → in_progress → completed → financial_review → closed. Manager-authorized suspension/resumption and review/reopen remain guarded. Once departed, replan/reset cannot erase departure or move physical identity. Adjacent planned periods are allowed, but simultaneous physical operation on the same vessel is blocked independently of planned end dates.

A leg follows planned → sailing → completed; a port call follows planned → arrived → departed. Cancellation applies to unexecuted children only. Source plans remain frozen after commitment while typed actual facts are recorded independently. Complete active children before parent completion. No actual time is invented for an unstarted legacy leg or call.

Report draft → filed is permanent. Save the draft before uploading native binary evidence; then file during execution, suspension or operational completion. Correction from a filed report opens a new draft with a reason and next revision; continue from the latest filed revision. New report/file changes stop at financial handover; an authorized identical UUID replay can still return the existing identity. Factual reporting does not consume renewed financial approval merely because prior financial authority expired.

A manager can capture a budget basis or forecast from an independently approved matching commercial study. A new capture appends a version; it does not overwrite the old planning snapshot or move a financial budget balance. Administrative close/reopen appends evidence; complete voyage financial closing remains SP15.

## MG-SP06 planned cargo and factual observation workflow

Shipment/line/package preparation uses the retained draft shipment and native routing prerequisites. Detailed maritime allocation selects source line, hold/hatch, planned tonnes/m³/packages and technical stowage reference. Planned source edits lock voyage first, then shipment and vessel sources, touch the shared revisions and invalidate pending material approval as required. Source/package changes are refused once a connected voyage commits those terms. Readiness consumes explicit managed-cargo technical facts rather than inferring legacy stowage.

During in-progress/suspended/operationally-completed voyages, an authorized actor may file a factual loading/discharging observation without obtaining a new financial approval for the observation. Draft → filed captures actor/time/content/hash and private binary bindings. A correction is a new reasoned draft linked to the latest filed predecessor; the previous head stays effective until replacement filing. Filing validates the complete projected effective tally set, including batch candidates: loaded≤planned and discharged≤loaded for tonnes and pieces, plus applicable configured hold weight.

Condition/damage/shortage/securing surveys preserve findings through the same filing/correction boundary without settling claims or certifying technical readiness. Financial handover/closure/cancellation blocks new observations/file changes. Filed facts and bound bytes never reset into editable drafts. These are source workflow contracts; actual acceptance is recorded in document26.

## SP08 claim lifecycle reconstruction — In Progress

Estimated → independent preparation approval → Prepared → recorded external submission → Submitted → optional Disputed → independently approved Agreement Version → Agreed → independent existing posted invoice/bill review → Accounting Recognition → native reconciliation → Accounting Settled → Closed.

Submission records a filing reference and sends nothing. Agreement approval is separate from original preparation; a zero settlement still requires authority over the original exposure and explicit finance waiver close. Financial review creates no entry/invoice/payment. The whole native invoice must match legal entity, commercial party, currency, direction and agreed gross. Native residuals are recomputed from reconciliation rather than trusted imported caches. Finality guards cover invoice/line mutation and partial/full reconciliation changes. Correcting recognized accounting requires a reasoned reopen, preserving original invoice identity and all reviews. Re-preparing before recognition retains superseded agreements and requires approval over revised facts.

Deadline activities use a configured explicit contractual deadline, clause, responsible user and alert lead. No legal period is inferred. The scheduler is inactive until a correctly scoped service user is configured. Full voyage financial closing is a later capability.
