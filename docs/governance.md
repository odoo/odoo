# Approval, company boundaries and audit

`mg_logistics_core` consolidates the initial company, master-data, role and audit capabilities. `mg_logistics_approval` is independent of operational domains. Standard country, currency, partner, employee, product, analytic and accounting models remain authoritative.

Policies are configured explicitly for company + model + amount interval. Document amounts are converted using Odoo rates on submission date into policy company currency; a missing or ambiguous match blocks submission. No production limits or named approvers are shipped.

The document snapshots the route, quorum, order, policy and deadline. Sequential routes require all approvers (ascending user ID); parallel routes require the configured quorum. This release does not implement weighted voting, delegation, escalations, emergency routes or risk/department matrices. Policy changes affect new submissions; pending routes retain their submitted snapshot. Reset and resubmit to apply a changed route.

Public ORM writes to state or approval internals are rejected, including imports and JSON-2 calls. Creation explicitly initializes protected fields, overriding untrusted context defaults. Private workflow methods check write access and acquire native Odoo row locks; no context flag grants authority. Independent approvers must be internal logistics users belonging to the company. Creator and beneficiary cannot vote; repeat votes are prohibited. Consuming domain actions require a valid unexpired approval. Material edits increment revision, clear votes and return to draft. Operational models impose additional edit restrictions.

`mg.audit.event` permits append only through private server workflow code. The narrowly scoped `sudo()` creation records source/company, current actor, event, revision and non-sensitive detail; ordinary users cannot append, edit or delete. Policy creation and changes are audited. Database administrators can still modify database contents; this is not an externally anchored tamper-proof audit system. Complete tracking of every standard Odoo role change remains out of scope.

Global record rules intersect group rules for company isolation. The basic shared operations roles do not implement the full enterprise segregation-of-duties matrix, per-vessel/per-vehicle assignments, or crew medical-data workflows. Standard application roles remain independently necessary. Logistics adds no financial-posting authority. Review combined privileges before production rollout.

Regression coverage includes direct-state/context forgery, quorum, self-approval, revocation on material changes, audit immutability and cross-company reads. Review `verification.md` for actual execution results and remaining verification gaps.
