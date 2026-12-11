# MG-SP03 · Vessel 360° and contractual responsibility

This document describes the current common-code slice. Actual installation,
upgrade, security, browser and concurrency outcomes belong in
[implementation status](26_IMPLEMENTATION_STATUS.md). Source presence does not
establish Verified, Enterprise/Odoo.sh verification or business-owner acceptance.

## Physical boundary

`mg_vessel_management` extends retained vessel/approval models and depends on the
maritime governance/security foundation. The suite installs it as its twelfth
custom addon. Shared anchors never depend back on this domain package. Standard
Contacts, Companies, Maintenance, Employees, Stock and Analytic Accounting remain
the sources for their existing functions. No parallel vessel, ledger or inventory
record is introduced.

## Versioned agreement

Each `mg.vessel.agreement` is one contract version, identified by company,
reference and version number. It carries the agreement type, covered vessels,
effective dates, commercial amount/currency/counterparty, explicit parties and
cost responsibility lines. Multiple vessels may belong to a version. Separate
agreements may govern the same vessel; no one-contract/one-voyage assumption is
introduced. Future chartering and voyage allocation consumers remain later work.

Supported agreement categories distinguish ownership, time/voyage charter in/out,
bareboat, management, commercial/technical management and affreightment. Type is
classification, never an automatic allocation of bunkers, ports, crew, maintenance,
insurance, cost bearing, payment or revenue. No live agreement, authority band,
legal entity, ship, functional currency or named person is seeded.

Draft/rejected terms can be prepared under native company/asset rights. Submission
uses the existing SP02 independent approval policy and records material child
payloads. Approved/activated terms are frozen. The explicit Agreement Manager
permission activates an approved version after a current approval check and
minimum explicit party/cost coverage for each covered vessel. This is internal
contract administration, not a substitute for legal execution or statutory review.

## Approval policy scope

Agreement submission uses an explicit company/model policy, normalized company-
currency amount band, current policy effective date and the inherited applicable
department/risk/budget-reference conditions. This multi-vessel source has no
single `vessel_id`: a policy scoped to a single vessel does not match it. This
is a deliberate fail-closed boundary, not implicit expansion of one vessel's
approval route to a shared contract. Configure an explicit policy for the
agreement model and covered business conditions; all-vessel record authorization
continues independently. Contract as-of applicability dates are separate from
policy/activation authority validity.

## Amendment and effective date

The amendment wizard requires the selected agreement, new effective dates and a
reason. It copies explicit business terms to a new draft version and records the
predecessor; it does not rewrite an approved original. A series-row lock and
protected revision serialize version generation, supported by a unique
company/reference/version key. Native transactions must retry stale snapshots. Cancelled versions are terminal
history: the inherited reset action cannot reopen them, and their sequence
numbers are not reused.

Activation of an amendment records the predecessor cutover. Original effective
terms, immutable approval payload and actual activation evidence remain intact.
Historical resolution selects the predecessor before the cutover and the new
version from its effective start. Dates are calendar dates and the configured
end is inclusive. Review the source constraints before configuring successive
versions; no undocumented priority overrides conflicting contracts.

An approval deadline controls authority to activate. Once validly activated,
contractual applicability follows the effective contract version: expiry or later
change of the administrative approval policy does not silently rewrite already
activated legal terms. A new approved amendment is the mechanism for a material
change. This distinction does not permit future payment or posting consumers to
skip their separate financial approvals.

## Explicit responsibility matrix

`mg.vessel.agreement.party` records a covered vessel, semantic role and standard
partner. `mg.vessel.responsibility` records a covered vessel and configured cost
classification (`mg.reference.type`, kind `cost`), the responsible party, cost
bearer, payer, revenue beneficiary and explicit rebilling decision/party. The
company, parent and target vessel must agree; an ordinary old-row write rule
cannot authorize moving a line to another parent or vessel.

The resolver receives the vessel, category and date, optionally an agreement
series. It validates source-company/category rights and requires exactly one
applicable result. Missing or ambiguous responsibility blocks selection. Hidden
matches must not disappear because a caller can see only one candidate: the
narrow metadata lookup uses fixed authorized company/vessel/category/date inputs,
then the returned records pass the original caller's read rights. It returns
record identifiers, not invoices, balances, accounting entries or bank execution.

## Security and evidence

Global company boundaries intersect the existing explicit assigned-vessel role.
A multi-vessel version requires access to all covered vessels; partial access
must not expose shared contractual terms. Own unbound drafts can be prepared,
but target vessels must be authorized before linking them. Approval requests and
decisions retain a typed agreement bridge so the generic single-vessel metadata
cannot accidentally expose multi-vessel authority history.

The attachment layer adds an overridable maritime-model classification hook; the
new domain extends the protected model set without a reverse dependency from the
shared security addon. Private binding/token/native-binary controls continue to
use original source authorization. Agreement evidence IDs/checksums/bindings are part of the immutable submission
payload. A server-controlled freeze marker prevents bytes being replaced or
deleted after submission, including after a rejected/reset document. Only stored,
nonempty binary evidence matching its checksum is approved; external URL content
cannot be frozen and is rejected. Upload
separate evidence in a new draft amendment instead.

Ordinary users cannot write workflow/version/activation/cutover/concurrency
internals, manufacture state through defaults/import/API, or delete established
history. Private helpers remain unavailable to remote invocation. Any elevated
lookup is metadata-only and follows authorization of its fixed parent inputs;
it does not confer general business-read or write authority.

## Vessel 360°

The retained vessel form gains real links and scoped counts for implemented
agreements and existing voyages, cargo allocations, equipment/maintenance,
crew, certificates and native inventory/analytic references. Actions check the
vessel and destination model's permissions and use native Odoo views. Counts do
not use fabricated totals or elevated unrestricted business reads.

The native amendment wizard loses access when vessel scope is revoked, as do the
source and its approval history.

An analytic link is a standard drilldown, not a complete Vessel P&L. Fuel tanks,
ROB costing, advanced PMS, full crew/compliance/insurance, chartering estimates and
all future financial sources are not claimed merely by appearing in the product
roadmap. Existing card contacts are retained; this slice does not silently replace
historical owner/operator data when a contract is activated.

## Reviewed metadata elevation

The series lock searches fixed company/reference identifiers under elevation so
hidden versions cannot create competing sequence roots; the selected series is
then checked under the initiating user's write rights. Responsibility resolution
uses a fixed authorized company/vessel/category/date query to identify competing
candidates, followed by original-user read checks. Native rule `any!`/`not any!`
subqueries inspect covered-vessel IDs, including archived vessels, so a hidden B
cannot disappear from an A+B scope exclusion. None returns hidden contract terms.
Evidence binding/freeze/deletion guards use fixed source/attachment identifiers
and do not elevate evidence delivery or grant source deletion. Vessel deletion
checks only existence of references, retaining restricted agreement history.
These purposes supplement the shared SP02 typed append/audit/technical revisions;
they are not general financial or administrative elevation APIs.

## Release and remaining gates

`scripts/sp03_validate.sh` derives the actual suite closure, refuses a reused
database in clean mode, runs actual Odoo install/tests/upgrade and records source
fingerprints. `sp03_package.py --evidence` checks those fingerprints and bundles
allowlisted reports. All critical positive/negative role, amendment, date,
ambiguity, target-parent, history, attachment and native integration tests must
run before their requirement is Verified. Enterprise/Odoo.sh, legal policies,
owner UAT and production deployment remain independent acceptance gates.
