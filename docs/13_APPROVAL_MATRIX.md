# Approval and Delegation Matrix

The retained mg.approval.policy/mg.approval.mixin provide explicit company+model+amount policies. Submission converts amount into company currency using Odoo's submission-date rate. Exactly one match is required. No actual personnel, thresholds or approved policy is seeded.

| Attribute | Current implementation |
|---|---|
| Scope | Company/model/min/max; empty or zero max is unbounded |
| Route | Named internal users with company logistics access |
| Parallel/quorum | Configured independent distinct votes |
| Sequential | Every selected approver, ascending user-ID order |
| Expiry | Configured duration snapshotted to deadline |
| Conflict | Creator and beneficiary cannot vote |
| Material change | Amount/currency/partner/company and domain terms invalidate/revise |
| Snapshot | Route/quorum/order/deadline/revision; not yet full immutable transaction snapshot |
| Audit | Submission/decision/invalidation/policy-change metadata |

User-ID sequence is the retained implementation, not an ordered-stage designer. Pending routes retain their snapshot; reset/resubmit applies policy changes. Direct state/default forgery fails. Consumers recheck validity.

## Later enterprise matrix

Add versioned effective policies scoped by department/vessel/voyage/budget/currency/risk, configurable stage order, exclusive approvers, temporary delegation, escalation, documented emergency exceptions, aggregate anti-splitting checks and immutable material snapshots. A delegate cannot exceed source authority or bypass self/beneficiary restrictions.

| Process | Prepare | Independent review | Approve/execute |
|---|---|---|---|
| Fixture/estimate | Chartering | Commercial/finance under policy | Configured approver, commercial operator |
| Readiness | Operations | Technical/crew/QHSE evidence | Authorized role; master retains authority |
| Procurement | Requester | Technical/budget | Independent approver, separate purchase/receipt |
| Payment | Treasury | Finance | Authorized approver/executor with bank evidence |
| Budget revision | Owner | Finance | Configured approver, server stage transition |
| Emergency report | Any authorized reporter | Safety response | Reporting never waits for approval |

No amount bands are invented. Financial authority is distinct from role labels, and emergency admin exceptions cannot override mandatory legal readiness.

Existing tests cover direct-state/context forgery, quorum, creator rejection and material invalidation. New suite execution is required; prior transport governance tests are historical evidence only. Delegation, splitting and full snapshot cases remain Not Implemented until their phase.
