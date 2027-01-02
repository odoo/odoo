# MG-MMS architectural decisions

## ADR-001 — Continue existing identities (2026-12-02)

Keep existing model names, table identities and XML IDs. New maritime modules
extend compatible records. Recreating the same vessel/port/company would split
the source of truth and invalidate historical relations. Old addons and releases
remain preserved; new profile installation does not uninstall old applications.

## ADR-002 — Maritime profile without land coupling

`mg_maritime_suite` installs shared core, approval, vessel, voyage and shipment
via the maritime core, governance and dashboard. It does not install
`mg_land_transport`, `mg_container` or `mg_logistics_accounting`. The latter
currently depends on land models; an independent maritime accounting bridge
belongs to MG-SP15, with migration assessment before any later extraction.

## ADR-003 — Enterprise target, evidence tied to actual runtime

The source currently available is Community 19.0. Common foundation APIs are
verified there. Enterprise installation, proprietary app hooks and Odoo.sh builds
are Blocked until licensed source and access are available. This foundation
does not impersonate Enterprise, and no fake Enterprise package is created to
satisfy dependency checks. Public CI is the common-code compatibility gate;
Enterprise/Odoo.sh staging remains a separate mandatory gate.

## ADR-004 — No invented company policy or production reference data

Kuala Lumpur management and a Turkish legal entity are business context, not
authority to create legal entities, charts, currencies, ships or delegates.
All operating identities and financial thresholds are configured by authorized
owners. General cargo limits are source-referenced master data, not engineering
certification or a substitute for approved stability/stress software.

## ADR-005 — Reuse standard applications and isolate optional bridges

Use standard Odoo accounting, analytic distribution, stock, maintenance, HR,
purchase and sales. Enterprise Assets/Documents/Sign/Payroll extensions are
separate future bridges after actual-source review. Customer freight does not
become company-owned inventory merely by creating cargo records.

## ADR-006 — Foundation controls are not full governance acceptance

Inherited approval states and audit remain protected. Job titles alone grant
no money authority. New role aliases and functional access are explicit.
Full delegation, vessel-specific policy, risk routing, splitting detection and
security penetration acceptance are MG-SP02/SP19 work, not implied here.

## ADR-007 — Real-data native presentation

OWL uses native services and ORM authorization. The scoped maritime design
system uses supplied colors and system fonts without external font dependency.
Overview counts come from enabled companies and accessible records; unsupported
financial metrics are omitted. Complete eight-dashboard BI is MG-SP18.

## ADR-008 — Preserve upstream licensing and use feature review

The verified remote is public fork `yalnajjar2/odoo1`, default branch19.0,
matching the local assessed SHA. Development uses a feature branch; no direct
production/default-branch mutation. Upstream code, LICENSE and requirements are
preserved. New custom addons remain LGPL-3, without proprietary source or data.
Pushing a feature branch is code review preparation, not Odoo.sh deployment.


## ADR-009 — Additive shared approval evidence and live authority

MG-SP02 retains `mg.approval.policy`/mixin and source identities. Append-only
request, decision and policy-version models capture normalized material and
policy digests. Public state/import/context mutation cannot confer authority.
Live consumers recheck material, policy, scope, route eligibility and expiry;
a policy edit invalidates usability without rewriting history. Legacy approved
records are not retrospectively certified; explicit ongoing reapproval preserves
operational state. Sequential principal order remains the existing user-ID order.

## ADR-010 — Static vessel scope intersects accumulated functional access

The explicit Assigned Vessels Only group activates global conditional rules.
A static user/vessel relation and an explicit fleet-wide override avoid deriving
scope from mutable creator or voyage assignment history. Company isolation
always intersects. Governance officers cannot alter their own scope; typed
single-field administration avoids granting native user-administrator rights.
Attachments and binary token delivery recheck original source authorization.

## ADR-011 — Deterministic aggregation and independent delegation

Configured company/model/beneficiary/time-window exposure sums base amounts of
pending/approved requests. A common company lock and protected revision serialize
submissions across policies/vessels. This is deliberately not fuzzy fraud
prediction or a parallel budget ledger. Delegation is dated, optionally capped,
independently activated and non-transitive; distinct actor/principal uniqueness
prevents a delegate from filling multiple quorum seats. Emergency routes and
review activities never waive statutory readiness or grant financial posting.

## ADR-012 — Audit permissions without credential payloads

Extend successful native security mutations after their standard authorization.
Record original actor, permission IDs/bits and rule-domain hashes in the retained
company audit sink. Omit logins, passwords and API-key metadata/secrets. Elevate
only typed technical revisions, history/audit appends, authorized assignment and
minimal permission/source metadata, as listed in `docs/sp02_design.md`.
Database administrators and trusted addon code remain explicit trust boundaries.

## ADR13 · SP03 immutable contract versions (2026-12-03)

Use one `mg.vessel.agreement` record per company/reference/version. Amendments
copy explicit terms to a new draft; independent approval precedes manager activation.
A recorded cutover preserves old declared dates and snapshots. Activation authority
is checked once; later administrative approval expiry does not erase binding terms.
No contract type allocates financial responsibility implicitly. Missing/ambiguous
responsibility, including hidden matches, fails closed. Future postings/payments
must apply their own financial approval and localization gates.

## ADR14 · All-vessel scope and document bytes

Shared contract versions require every covered vessel. Native domain AST `any!` /
`not any!` checks only authorized-scope IDs including archived ships; ordinary
related-record rules must not hide an excluded vessel. Typed agreement links
protect generic approval requests/decisions. Stored binary evidence and checksums
enter material snapshots; submission freezes bytes permanently. URL references
are rejected as immutable evidence. Native attachment delivery remains authorized
as the original user. Metadata-only lookups are described in `docs/sp03_design.md`.

## ADR15 · Vessel360 follows implemented native sources

Extend the existing vessel card and history. Expose actual contracts, voyages,
cargo, equipment, maintenance, crew, stock locations and analytic lines under
native permissions. Analytic drilldown uses Odoo19 `auto_account_id` across plans.
No inferred fuel balance, budget, accounting profit or future-domain button is
installed. Added MMSI uniqueness requires duplicate preflight on existing data.

Cancelled agreement versions remain terminal history. The agreement override
blocks the inherited reset action; replacement amendments receive a new version
number. A regression test covers cancellation followed by another amendment and
an attempted reset/resubmission of the old version.

## ADR16 · Native Sales is the sole fixture billing path

A fixture binds one existing quotation permanently, while an activated agreement may support many fixtures and vessels. Native CRM opportunities, Sales pricing/taxes and native invoices retain their own models. Independent source approval precedes explicit manager confirmation; imported states and public context flags convey no authority. Quote edits invalidate unconsumed authority. Fixed terms and invoice counter inputs are protected. Native billing rechecks source authority and current quotation metadata; expired authority or changed tax/UOM/product policy fails closed. Post-fix downpayment line creation and financial reapproval/amendment are deferred, rather than accepted through a context exemption.

## ADR17 · Estimates preserve separate commercial and accounting bases

Original, forecast and scenario are separate records. The native revision wizard allocates monotonically increasing numbers under a shared original row/revision lock. Captured FX uses real native company rates; no missing-rate fallback is accepted. TCE uses an explicit dated company policy whose formula freezes on approval. Actuals read original-actor-visible posted native analytic distributions in company currency. Their scope is the selected analytic account, not a complete voyage close or inferred recognized commercial profit.

## ADR18 · Whole commercial source scope and immutable uploaded evidence

Global ID-only native any!/not any! scopes intersect company and native Sales/CRM rules, requiring every fixture/contract vessel including archived assets. The finite CRM/fixture expression has no recursive rule expansion. Typed source links protect approval snapshots. Stored binary commercial evidence freezes permanently on submission; native quotation sharing retains native Sales semantics and is not converted into private maritime attachment behavior. No public screenshots are included in GitHub source delivery.

## ADR19 · Voyage control bridge preserves source identities

A higher-level mg_voyage_control depends on commercial estimation without adding reverse dependencies to foundational mg_voyage. It inherits existing operational models and introduces port-call/evidence records only. Cargo allocation remains mg.voyage.cargo. Planned child terms and typed actual facts use separate hooks/revisions; public context flags grant no transition authority.

## ADR20 · Execution and report facts do not manufacture financial completion

Actual vessel exclusivity is checked independently of planned reservations. Executed identity cannot return to draft. Filed reports and bytes are permanent with linked correction revisions and source-authorized UUID replay. Readiness is configured administrative evidence; planning baselines consume approved estimates and administrative close captures review. None creates a financial budget balance, journal entry, technical certification or offline client.

## ADR21 · General cargo remains customer property

The additive mg_general_cargo bridge inherits existing shipment, shipment-line,
voyage-cargo, hold and hatch identities. Native stock.package.type classifies
packages; cargo registration creates no stock ownership, quants or accounting.
Source weights use kilograms, allocations and observations use metric tonnes.
Managed cargo requires explicit technical source limits and stowage references.
Zero package capacity is zero; unclassified legacy records are not backfilled
with fabricated technical plans or actual observations.

## ADR22 · Cargo observations are immutable chronological evidence

Planned allocation quantities remain separate from effective filed tally heads.
Corrections append linked drafts and replace effective facts only when filed.
Every chronological prefix must have a nonnegative on-board balance; events at
the same stated timestamp aggregate without inventing order from database IDs.
Known tally facts guard operational completion even on an unclassified legacy
allocation. This does not mark the shipment delivered or create financial close.

## ADR23 · Whole cargo scope follows current and captured authority

Shipment confidentiality covers every participating vessel and contractual
source. The finite domain uses pre-cargo voyage rules to prevent recursion.
Approval and readiness history capture their vessel scope when created, so
later detachment cannot expose historical multi-vessel terms. Existing history
is not assigned invented captured scope. Archived assigned assets stay in the
authorization set. Source rebinding locks and revises both old and new shipment
rows; independent PostgreSQL races must verify repeatable-read protection.
Native system callers retain their existing ORM authority, while ordinary users
retain operational role and company/vessel checks. Unrelated native attachments
retain their standard behavior.

## ADR24 · Verification binds actual source boundaries

Released-source preservation extracts and hashes the exact reviewed SP05 Git
blobs before installing that isolated baseline. It binds the current target
fingerprint immediately before loading target addons and checks the same bytes
through upgrade and verification. X2many IDs compare as membership sets to
avoid native cache insertion order being mistaken for a migration change;
scalar values, clocks, approval JSON/hashes and file bytes remain exact.
CI fetches the current tree and the one exact released baseline commit, rather
than the complete upstream Odoo history. The baseline commit/tree/blob guards
remain mandatory. Browser scripts use the actual Odoo19 OWL SelectMenu and
exercise native new-form saves rather than silently substituting API creation.

## ADR25 · Port agency references remain distinct from the native ledger

Reuse mg.voyage.port.call, mg.location and mg.voyage.event. New agency
appointment/PDA/FDA models are versioned approval sources, with shared parent
revisions and complete source/captured-vessel scope. Estimate/claim amounts and
registered-payment references never create a second expense, bank confirmation
or available-budget balance. Independent accounting review captures accessible
posted native bills and registered native payments, and detects subsequent
changes before case close. Whole-invoice/payment association has a database
unique constraint; partial allocation and global treasury control are later
financial slices. Operational port facts can be reported without financial
approval, retain actual and native recording clocks, and cannot be overwritten.

## ADR26 · Controlled maritime versions preserve one original PDF artifact

A specialized controlled document is necessary for vessel/voyage/port/shipment
sources and configured issuing-authority versions. Retain mg.shipment.document
as an immutable projection to the same attachment when a shipment applies;
legacy uploaded documents keep their original validation. Never duplicate bytes
to bypass an attachment constraint. A configured issuer differs from the maker;
approval freezes content. Native QWeb/wkhtmltopdf creates the real PDF once,
using captured approved data and a self-contained report layout. Exact report
identity selects that layout; public context cannot grant issuance or rendering.
Downloads return stored bytes, and revisions/cancellation retain predecessor
files. A PDF supplies no negotiable eBL or digital-signature claim.

The native renderer is a pinned, checksum-verified public wkhtmltopdf package in
the disposable development runtime. No binary, vendor patch or system install
is committed. Enterprise/Odoo.sh verify their provided runtime separately.


## ADR27: SP07 frozen source and delivery gates

Application6b673901 retains the18-addon native closure. Clean/upgrade393/393,
compatibility424/424, four physical races, actual SP06 preservation, bilingual
native PDF workflows and seven GitHub workflows passed on identical bytes.
See [verification](docs/sp07_verification.md). No Enterprise/Odoo.sh, owner UAT or production release is implied.


## ADR28 — Permanent laytime source anchors and explicit recognition boundary

Reviewed contractual calculations retain actual fixed fixtures and filed port facts.
First source bindings touch shared voyage/port integrity rows; original authorized
source writes cannot bypass historical statements, including archives. Exact
interval snapshots are independently sealed and revised without overwriting.
Native420/420 maritime and451/451 mixed clean/upgrade methods, five physical
races, released-SP07 PDF preservation and four bilingual browser workflows passed.
No calculation recognizes income or creates Accounting/Stock transactions.
Full claim dispute/agreement/recognition/settlement remains pending.
See docs/sp08_verification.md for source hashes and evidence.

## SP08 recovery checkpoint

Reconstruct on `feature/mg-mms19-sp08-claim-lifecycle-recovery` from released `0fa37e3209d2564047fc7572c7ce22a6cde746bd`; preserve native model/XML IDs and existing calculation source. Use a draft PR and GitHub Actions for actual Odoo19 common-code verification while Cloud execution is unavailable. Claim recognition associates one existing positive whole posted invoice/bill; it does not post accounting or certify bank execution. Original invoice identity and review history survive correction. Child ledger mutations publish a physical parent revision to force retry of stale concurrent review snapshots. No production policy/threshold, account code, company or time-bar period is seeded.
