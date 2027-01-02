# MG-SP02 · Governance, security and approvals

This is the implemented common-code design on the retained Odoo19 model
identities. Final install, upgrade, concurrency and UI outcomes belong to
[implementation status](26_IMPLEMENTATION_STATUS.md); this design alone is not
test evidence. Enterprise/Odoo.sh and owner acceptance remain separate gates.

## Module ownership and dependency direction

`mg_logistics_approval` owns the shared `mg.approval.mixin`, policy baseline,
immutable request/decision history and the company exposure lock. It depends
on shared core, never on a maritime wrapper. `mg_maritime_governance` extends
policies and voyage material fields, adds policy versions and scoped temporary
delegation. `mg_maritime_security` and `mg_maritime_audit` depend on governance
and are installed by `mg_maritime_suite`. The actual maritime closure has eleven
custom addons; it does not pull in legacy land, container or accounting addons.

Native groups, ACLs, global record rules, ORM actions and XML views are the
control points. No parallel identity, ledger, workflow database or provider
connection is introduced.

## Policy selection and recorded authority

The engine converts the document amount into company currency at Odoo's
server submission date. Active policies are filtered by company and source
model, effective dates, configured department, vessel, voyage, budget reference
and risk. An empty optional condition means unrestricted for that condition.
Exactly one matching amount band must remain; absence or ambiguity blocks
submission. Currency conversion uses standard `res.currency`; this slice does
not implement a separate source-currency route designer or budget balances.

Each policy edit records a new immutable `mg.approval.policy.version`. A
pre-SP02 policy obtains its retained baseline before its first material edit,
not as a side effect of a read. Each submission creates a unique source/model/
revision `mg.approval.request` with normalized material JSON and SHA-256 digest,
policy JSON/digest, route, quorum, mode, deadline, normalized amount and actor.
Voyage snapshots explicitly include material itinerary and cargo child fields.
Immutable `mg.approval.decision` rows record both authorized principal and
actual actor, with a delegation reference/snapshot when used.

Consumers recheck the current revision, material digest, policy digest,
effective dates and deadline. A later policy change revokes the usefulness of
an earlier authorization without rewriting historical evidence. Material
source changes invalidate it and require a new submission. Protected authority,
state and revision fields cannot be supplied through normal create/write,
context defaults or native imports. Private workflow helpers are not RPC APIs.

## Routes, conflicts and delegation

Parallel quorum requires independent distinct actors. Sequential mode follows
the retained ascending principal user-ID order and requires every principal;
there is no arbitrary stage-order designer. Exclusive mode closes after one
eligible independent decision. The creator, actual submitter and beneficiary
cannot approve, including through a delegated principal. One actual actor
cannot fill two seats. Route users must remain active, internal and authorized
for the company, operations and source-record write access when they decide.

A delegation specifies company, principal, delegate, dates, optional model/
policy and optional cap in company currency. An independent governance officer
activates it; requester, principal and delegate cannot activate their own grant.
Active terms are immutable: revoke and replace. Overlapping duplicate grants,
chains and cycles are rejected. A grant supplies authority for one route seat;
it never grants source-record access. Validity and limits are checked at vote
time, not only during setup.

Emergency submission requires its own explicit group, a recorded reason and a
policy-defined alternative route. It does not auto-approve, grant payment
rights, or override mandatory vessel readiness. Escalation creates native
activities for configured reviewers, once per request; it changes no route or
quorum. Scheduled expiration does not remove the requirement for live checks.

## Anti-splitting and concurrency

When configured, exposure is this request's normalized amount plus pending or
approved requests for the same company, source model and beneficiary within
the configured lookback; the same source is excluded. Only base request amounts
are summed, avoiding recursive double counting. The maximum applicable scoped
policy window is used. A beneficiary is required when aggregation is enabled.

A native company row lock and protected revision serialize related submissions
across different documents, vessels and policies. The revision write makes
stale PostgreSQL repeatable-read transactions retry before relying on their
exposure snapshot. Source and policy locks protect snapshot/vote transitions;
database uniqueness rejects duplicate source revisions and actor/principal
seats. This deterministic aggregation is not fuzzy collusion detection or a
claim to identify transactions outside the Odoo request set.

## Vessel scope and evidence

`res.users.mg_allowed_vessel_ids` is a static assignment. The explicit Assigned
Vessels Only group activates global conditional rules for vessels, master
children, voyages, voyage children, maritime equipment/maintenance, scoped
policies and versions, requests and decisions. The Explicit Fleet-Wide Access
group bypasses this asset restriction only; native company and application
permissions continue to intersect. Job titles do not automatically assign
either scope. Accumulating operations manager, HR or maintenance roles does not
widen the global vessel restriction.

Settings administrators manage scope; governance officers may administer other
internal users within their enabled companies using the typed vessel-assignment
action. Officers cannot change their own scope. Implication/membership changes
and context defaults are guarded, and assignment changes clear rule caches.
Superuser/settings administration remains an explicit trust boundary. Destination-parent
authorization precedes relation changes on certificates, crew, cargo masters,
voyage sources/children, policies and maritime maintenance. Native non-maritime
maintenance requests retain their normal equipment-read requirements.

Maritime attachments require access to the source record. New evidence is
private and tokenless; its source cannot be rebound. Native binary delivery
reapplies the original caller's source authorization even when an old public
attachment or issued token causes the standard helper to return a sudo record.
Certificate evidence must bind to its own certificate/vessel and company;
referenced bytes cannot be edited or deleted. Replacement requires a new
attachment. This is access/version evidence, not a legal electronic bill of
lading or a general document-signature platform.

## Audit and limited elevation

The retained `mg.audit.event` is append-only for ordinary users. The new audit
addon records successful native user, group, ACL, rule and API-key changes with
original actor and permission identifiers; rule domains are hashed. Passwords,
logins, API-key names/values/hashes and arbitrary business payloads are omitted.
Events for user membership changes are emitted to affected companies. See
[the audit design](sp02_audit.md). PostgreSQL administrators and trusted addon
code remain outside the ordinary-user immutability guarantee.

Reviewed narrow elevations are limited to these purposes:

| Elevation | Reason and boundary |
|---|---|
| Typed request, decision and policy-version append; private request status update | Parent workflow checks source authorization first; callers cannot supply arbitrary public history mutations. |
| Exposure aggregate | Fixed company/model/beneficiary/time/status metadata prevents vessel restrictions hiding related exposure; aggregate field is restricted and no hidden transaction details are returned. |
| Company synchronization revision | Changes a protected technical integer under native lock; does not grant general company configuration or financial authority. |
| Vessel assignment action and permission metadata reads | Fixed single assignment field after actor/target/company/source checks; relationship IDs only for validation/group implications. |
| Attachment source/existence metadata | Reads only bindings or certificate-reference existence before checking original actor source access; does not elevate content delivery. |
| Audit sink and assignment-ID audit snapshot | Appends permission metadata after an authorized native operation; native user administrators need no vessel business-record ACL to record relationship IDs. |

No context key disables audit or confers these server-private capabilities.

## Upgrade and remaining boundaries

Existing model/XML IDs and operational states are retained. Legacy approved
records lack the new immutable submission evidence and fail closed when that
authority is consumed; no retrospective approval is invented. An explicit
governance reapproval action captures a new request while preserving an ongoing
voyage's operational state, actual timestamps and history. Safety suspension
remains available while reapproval is pending; completing that approval does not
automatically resume a suspended voyage. Financial review and close require
current approval. The final data-preservation/reapproval results must
be read in the release evidence before rollout.

This slice does not finish procurement/payment gates, budget concurrency,
statutory applicability, medical/privacy review, JSON-2 provider integration,
formal penetration assurance or certified reports. Those consumers must adopt
the approval validity contract in their own vertical slices. No financial
policy is seeded and no production connection is made.
