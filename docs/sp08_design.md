# MG-SP08 — Contractual laytime first vertical slice

Status: In Progress. Retains owner-merged PR10 from19.0,
mergea601dc7cc53c9413161aab9c1cb1a0c2eb089abf. The preceding SP07
proof/document commit9e785d10 is retained as a forward documentation change.
No production or default branch writes are part of this development.

## Actual boundary

M11 mg_laytime_claims depends on delivered M10 mg_maritime_documents, which
brings ports, cargo and chartering. No reverse edge or external dependency.
The suite now composes19 maritime addons. Frozen whole-suite clean/upgrade420/420 and mixed451/451 gates passed.
Existing mg.voyage, mg.charter.fixture and mg.voyage.event remain authoritative.

| Native model | Meaning |
|---|---|
| mg.laytime.case | Generated stable reference and immutable reviewed versions, actual fixed-fixture/voyage/company/currency, captured full vessel scope |
| mg.laytime.operation | One loading/discharging interval per port; actual immutable NOR, start and completion source facts; explicit acceptance, allowance and expiry horizon |
| mg.laytime.calendar.window | Explicit local weekday/minute windows, IANA timezone and DST ambiguity choice |
| mg.laytime.exception | Referenced actual exclusion/fraction interval, phase applicability and explicit priority |
| mg.laytime.result | Append-only input/output JSON hashes, actor/time, rational counting intervals and distinct rounded demurrage/despatch amounts |

Fields are constrained server-side. Original actor authorizes input targets
before ORM computations; company rules intersect actual voyage/fixture and
captured assets globally. Child records, results, approval history and source
metadata audit intersect the same source. No new source-bound upload is accepted
as immutable contractual evidence. Source port facts remain in retained models.

## Counting contract

There are no seeded rates, authority thresholds, legal calendars or statutory
clauses. A qualified user confirms the actual clause reference and enters notice
basis, calendar, exception precedence, phase rules, reversible pools and agreed
rates per24h. NOR plus notice uses explicitly elapsed hours; other contractual
notice interpretations are not implied. Calculation must precede independent
review; stale inputs cannot submit. Reviewed versions cannot reset or mutate;
a reasoned successor preserves original calculations and approval snapshots.

Continuous/local-calendar counting is split at calendar/exception boundaries;
Fraction arithmetic retains exact counted seconds and partial-rate expiry.
Demurrage may explicitly continue calendar counting or run continuously.
Laytime-only exceptions do not silently continue onto demurrage. Equal-priority
conflicting rules fail closed; lower-priority rules remain visible in output.

Working-time-saved and all-time-saved despatch differ. The latter requires an
explicit future horizon, finds notional expiry through the actual contract
calendar/exceptions and preserves each future interval. Missing/incomplete
horizons fail. DST nonexistent boundaries fail; ambiguous boundaries require
an explicit earlier/later choice. Money is rounded by native currency only at
the result boundary; demurrage and despatch are never silently offset.

## Workflow and accounting

Draft/rejected → calculate → pending independent review → approved/sealed.
A new linked draft revision independently recalculates/reapproves actual terms.
The standard approval engine supplies policy versions, routing, delegation,
expiry and immutable requests/decisions. Actual/represented reviewers require
the claims manager role and cannot be the maker or beneficiary commercial root.
Gross review exposure is demurrage+despatch, not a ledger or a net receivable.
A statement cannot choose an alternate voyage for approval policy routing.

Calculation and approval create no account.move, invoice, payment or stock move.
Full Estimated→Prepared→Submitted→Disputed→Agreed→Accounting Recognition→
Settled→Closed claim case and recognition bridge are Not Implemented in this
first subset. Off-hire, deadfreight, time-bar escalation and cargo/bunker disputes
remain pending. Never present reviewed calculation as a recognized receivable.

## Verification in progress

The deterministic engine has13 independent standalone examples, including phase
exceptions, fractional expiry, reversible/non-reversible allowance, weekend
all-time-saved, DST and invalid rates/clocks. A targeted native run passed27 methods (13 arithmetic and14 ORM), including a real activated agreement/fixed fixture, independent review, native new Form, source guards, immutable revisions and no accounting/stock writes. Translation and suite composition were subsequently added; complete frozen-source clean/upgrade420/420 and mixed451/451 runs subsequently passed.
Five physical races, genuine released-SP07 upgrade and four bilingual native browser scenarios also passed on identical addon bytes. Dedicated JSON-2/import coverage beyond inherited controls and full Enterprise/Odoo.sh/owner UAT remain separate gates; full SP08 is not Verified. See [verification](sp08_verification.md).


## Source-anchor hardening

Creating the first statement touches the voyage integrity revision, and binding
the first operation touches voyage then port integrity rows. Voyage contract/
vessel and port/voyage identities cannot rebind around any historical statement,
including archives. Two narrow existence-only elevated queries inspect dependency
metadata after original source authorization; no hidden terms/IDs are returned.
The lock order is voyage before port. Native regressions cover both source paths.
Arabic PO output preserves original Odoo model/XML references and explicit code
line numbers; generic Babel serialization discarded those references and was
rejected by actual native loading/browser checks. Corrected source is frozen
for fresh complete-profile runs; earlier interrupted profiles are not evidence.
