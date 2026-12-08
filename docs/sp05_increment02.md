# MG-SP05 · Increment 02 — Port calls

Baseline `39daf93b06e92c99b77fc1bd1a2115bd09ab7c83` passed both Community19 CI jobs on 2026-12-08:
- [Foundation validation](https://github.com/yalnajjar2/odoo1/actions/runs/48072230652)
- [Cumulative SP05 validation](https://github.com/yalnajjar2/odoo1/actions/runs/48072230620)

## Implementation (not verified until new CI completes)
MG-REQ-12-002: additive port-call records on the existing voyage; positive, unique itinerary sequence; planned ETA/ETD inside voyage bounds and non-overlapping by sequence; material approval snapshots include only planning fields. Empty port-call lists are omitted to preserve the immediately preceding approval payload. No migration fabricates historical calls or timestamps. Actual arrival/departure are server-clock actions on an approved in-progress voyage, attributed to the actor, with chronological order and direct-write protection. Global company and assigned-vessel rules intersect; attachments use the existing private maritime policy.

Four voyage regression methods and one assigned-vessel security method are added; existing CI re-executes the cumulative suite. The clock unit test isolates its target from readiness fixtures via a private transition; it is not end-to-end lifecycle acceptance. No claim of concurrency verification for these new clocks yet.

## Remaining
Leg-level clocks and forecast revisions, controlled corrections/backdated events, independent operational exception/readiness evidence, complete voyage budget/close, cross-user and concurrent-port-clock assurance, bilingual UI acceptance, Enterprise/Odoo.sh and owner UAT. No production deployment.
