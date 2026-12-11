# Approval and Delegation Matrix

The shared `mg.approval.policy` / `mg.approval.mixin` retain their identities.
MG-SP02 extends them with recorded policy versions, immutable material requests
and decisions. No real personnel, authority bands or approved policy is seeded.
Detailed design and explicit limitations are in [SP02 design](sp02_design.md).

| Attribute | Implemented rule |
|---|---|
| Scope | Company/model/amount plus optional effective dates, department, vessel, voyage, budget reference and risk |
| Currency | Standard Odoo submission-date conversion to company currency; no separate source-currency route designer |
| Selection | Exactly one active applicable band; ambiguous or missing policy blocks |
| Parallel/quorum | Configured distinct independent actors/principals |
| Sequential | Every route principal in retained ascending user-ID order; no arbitrary ordered-stage UI |
| Exclusive | One eligible independent decision completes the route |
| Expiry | Snapshotted deadline and live consumption/vote checks |
| Conflict | Creator, actual submitter and beneficiary excluded, including proxy/delegated seats |
| Snapshot | Immutable transaction/policy JSON, SHA-256 digests, revision, route and decision history |
| Policy change | New immutable policy version; prior authority fails live policy-digest/effective checks |
| Material change | Amount/currency/partner/company/domain terms invalidate approval and require resubmission |
| Delegation | Dated company/model/policy scope, optional cap, independent activation; no chains/cycles or duplicated actor seats |
| Escalation | Native review activities only; no authority or quorum change |
| Emergency | Explicit permission, reason and configured alternative route; no automatic approval or statutory waiver |
| Anti-splitting | Configured company/model/beneficiary pending+approved exposure window, with shared company lock/revision |
| Legacy ongoing record | No fabricated historical snapshot; explicit reapproval preserves operational state |

The budget reference is a routing key, not budget availability. Anti-splitting
sums base normalized request amounts rather than recursively summing prior
aggregates. Source access is required independently of delegated authority.
Public create/write/import cannot inject protected workflow fields or append
history. See [security matrix](12_SECURITY_MATRIX.md).

| Process | Prepare | Independent review | Approve/execute boundary |
|---|---|---|---|
| Current voyage approval | Authorized operator | Configured independent route | Current valid immutable request required |
| Delegation | Governance officer | Different officer from requester/principal/delegate | Explicit activation, dated scope/cap and live grant checks |
| Ongoing voyage reapproval | Governance officer | Configured independent route | Operational state preserved; current evidence replaces authority |
| Fixture/estimate, future slice | Chartering | Commercial/finance under policy | Consumer integration not yet delivered |
| Procurement/payment, future slices | Requester/treasury | Technical/budget/finance | Channel-wide gates and bank execution evidence not yet delivered |
| Emergency report | Authorized reporter | Safety response | Reporting must never wait for a finance approval |

The source includes Odoo TransactionCase, actual authenticated web-RPC and native
JSON-2 bearer endpoint tests
for snapshots, route modes, conflicts, delegation, escalation, splitting,
context/import forgery and expiry. Final executed outcomes and platform limits
are recorded in [implementation status](26_IMPLEMENTATION_STATUS.md); source
presence alone is not verification. User acceptance remains separate.

## MG-SP03 contract activation

Agreement preparation → independent SP02 approval → explicit manager activation
→ controlled draft amendment → fresh independent approval → recorded cutover.
The model uses company/model/normalized-amount and inherited applicable policy
conditions; a single-vessel policy is not silently expanded to multi-vessel
terms. Approval validity is required at activation; its subsequent expiry does
not erase already binding dated terms. Cancelled versions stay terminal history.
Future postings and payments still require their own independent authorization.

## SP04 consumers

Configure company-specific authority for `mg.charter.fixture` (native quote total) and `mg.voyage.estimate` (total voyage plus operating cost). No production limits or TCE policies are seeded. Quotation product/tax/UOM metadata and private uploaded bytes enter immutable snapshots. A manager cannot self-approve a submission. Fixed billing fails closed if authority expires or material master data changes; the financial amendment workflow remains future work.

## MG-SP05 operational authority

The existing voyage approval source captures voyage type, optional fixture/study anchors, planned legs/cargo and port-call terms. A supplied fixture must be fixed and independently approved; a supplied commercial study must be approved and consistent. Empty new optional terms on legacy voyages do not manufacture a new historical approval payload.

Readiness, departure and resumption recheck configured readiness and current execution exclusion. A batch cannot assign one vessel to two simultaneous executions. Typed passage/port actuals and factual report filing use separate operational revision locking and do not alter approved planned terms. Factual reporting remains available on open operational workflows after financial authority expires; parent completion retains its shared live authority checks.

Readiness inspection creates no approval waiver. Legal/statutory blockers cannot be overridden by this administrative evidence. Planning capture requires a manager, explicit reason and live independent source-estimate authority. Administrative close/reopen retains source approval evidence, but is not the SP15 financial-closing authorization.
