# MG-MMS19 Laytime and Commercial Claims

MG-SP08 In Progress. Native reviewed contractual laytime statements reuse actual
fixed charter fixtures, voyages and immutable filed NOR/SOF/handling events.
Explicit calendar, notice, allowances, reversible pools, exception priorities,
phase-specific counting and currency rates produce append-only input/output
snapshots. Independent approval preserves reviewed versions; a revision never
rewrites its predecessor. No financial recognition, ledger, invoice or payment
is created by calculation or approval.

The pure engine retains exact rational intervals and counting factors, IANA
local calendars/DST choices, demurrage and despatch separately. All-time-saved
requires an explicit notional-expiry horizon and retains future counting atoms.
No regulatory calendar, financial rate or authority policy is seeded.

Not Implemented: complete estimated/prepared/submitted/disputed/agreed/
recognized/settled/closed claims workflow; time-bar escalation; deadfreight,
off-hire, cargo/bunker/insurance dispute subtypes; native invoice recognition
bridge; complete legal holiday and contractual notice interpretation catalog.
Actual clauses must be entered and independently checked by qualified users.
Current operations cover one loading and one discharging interval per port;
additional shifts/inter-port gaps must not be assumed counted automatically.

Native install/security/workflow results are tracked in docs/sp08_design.md.
Enterprise/Odoo.sh and owner UAT are separate gates. Do not claim full SP08
completion from the standalone engine or the presence of this addon.


## Claim lifecycle reconstruction (19.0.8.1.0)

Status: Implemented — Not Verified. Native CI results must be linked before
upgrading this status; old laytime-subset evidence does not verify these bytes.

- Claim preparation and versioned settlement agreements require independent
  policy approval. Review exposure is the greater of original and agreed gross.
- Recording an external submission records a reference only. It sends nothing.
- Financial reviewers associate an existing matching posted whole invoice/bill;
  this add-on does not create entries, invoices, payments or a parallel ledger.
- Accounting settlement and close require native reconciliation. Neither
  action certifies bank execution. Zero agreements use an explicit waiver path.
- Accounting source corrections require an audited reopen and a new immutable
  review of the original invoice identity. Credit/replacement allocation and
  partial recognition across multiple claims are not implemented.
- Original company, voyage and all captured vessels scope records and history,
  including archived sources. Raw state/provenance writes are rejected.
- Deadline activities require an explicit contractual time, clause and owner.
  The cron is inactive until an administrator assigns a correctly scoped service
  user and enables it. No contractual time-bar period is supplied by the app.

The isolated test suite uses synthetic NONBANK ledger offsets to exercise
native reconciliation. They are test fixtures, never production transactions.
