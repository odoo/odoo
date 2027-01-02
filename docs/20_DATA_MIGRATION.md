# Data preservation and migration design

## Current strategy: additive foundation

The new maritime foundation extends existing valid native models instead of
renaming or replacing them. `mg.vessel`, `mg.voyage`, `mg.shipment`, `mg.location`,
shared approval and audit IDs remain authoritative. `mg_maritime_suite` selects
the maritime dependency closure; it does not uninstall historical land/container
applications from an existing database or delete their records.

The provided source checkout already contains custom addons from the preceding
logistics work. Source availability does not establish which modules a particular
customer database has installed. Assessment must inspect the target database's
actual `ir.module.module` state on an authorized staging copy before planning its
upgrade. No production data inspection or migration was performed here.

## Migration inventory

| Data family | Authoritative target | Handling |
|---|---|---|
| Legal entities, branches and currencies | `res.company`, standard configuration | Approved legal/accounting setup; do not infer currency from office geography |
| Owners, operators, agents, suppliers, customers | `res.partner` | Match existing partner/external IDs, add roles, avoid duplicate contact registries |
| Countries, UoM, products, taxes | Native Odoo models | Resolve existing codes/external IDs; approved mappings only |
| Ports/terminals | Existing `mg.location` plus additive maritime fields | Preserve IDs; validate country/UNLOCODE and collisions per company |
| Ships, certificates, crews, history | Existing maritime models | Preserve all relational IDs and audit/history; enrich missing profile data from validated sources |
| Cargo and documents | Existing shipment models, future specialized cargo addon | Preserve references; customer cargo is not automatically company-owned stock |
| Financial transactions | Native Odoo accounting | Never recreate a balance ledger or infer accounts/taxes; posted entry changes follow accounting controls |
| Enterprise attachments/signatures/assets/payroll | Licensed target modules | Blocked until real model APIs and supported migration path are verified |

## Rehearsal sequence

1. Obtain authorization for a non-production target copy. Neutralize outbound mail,
   scheduled external jobs and provider credentials through the platform's
   supported staging mechanisms before use.
2. Capture exact Community/Enterprise/custom revisions and installed module list.
   Take an atomic database-plus-filestore backup and verify a restore.
3. Capture fixture or authorized baseline counts, stable external IDs, relations,
   company ownership, posted document references and append-only history.
4. Install/upgrade the additive suite. Do not drop or force-uninstall old modules.
5. Run model/company/security/preservation regressions and compare the baseline.
   Resolve validation collisions explicitly; do not silently rewrite flags,
   ownership, currencies or financial dimensions.
6. Run owner UAT in staging. Record accepted exceptions and the planned release.
7. Promote only after separately approved production release and a fresh backup.

## Rollback boundary

Source rollback alone cannot undo schema/data migrations. Before production,
record the compatible previous build and target-specific restore procedure. If
transactions occurred after deployment, restoring an earlier database loses those
transactions unless an approved recovery/replay plan exists. Keep RPO/RTO and
decision authority as owner-approved configuration, not invented fixed limits.

## Executable preservation rehearsal

`.venv/bin/python scripts/mms_preservation.py` creates its own unique
`mg_mms_preservation_test_*` database, installs the legacy `mg_voyage` dependency
closure, commits vessel/voyage/location/shipment/history fixtures and a stable
external ID, then installs the new suite and upgrades the shared modules. It
compares the persisted IDs and values in a fresh process and requires that the
new technical masters actually exist. The owned fixture database is retained for
review; the report is `.runtime/mms-preservation.json`. It is an isolated fixture
rehearsal, not authorization to import or alter production data.

The exercise passed on **2026-12-02 at 02:39:41 UTC**: committed legacy vessel,
voyage, locations, shipment and immutable history IDs/values plus the external ID
were unchanged after the new suite installation/shared-module upgrade. The new
foundation models were also present. This fixture preservation behavior is
**Verified** locally; production migration and Enterprise acceptance remain separate.

No versioned destructive migration script is shipped for MG-SP01 because valid
technical identifiers are retained and the changes are additive. Future breaking
changes require per-addon versioned upgrade scripts, an explicit mapping,
data-integrity assertions and a rehearsed rollback. See `migration/README.md`.

## SP03 → SP04 additive upgrade

Retain existing technical IDs, activated contract versions, source snapshots/decisions and frozen evidence bytes. New fixture/study records are not manufactured from prior agreements. The preservation harness uses the actual SP03 Git revision, then installs the current suite on that database and compares retained IDs/state/digests. No production migration is authorized by this rehearsal.

## MG-SP05 additive upgrade

Preserve existing voyage/leg/cargo/event/report IDs and native XML IDs. New voyage classifications remain unknown on existing rows; the upgrade does not infer laden/ballast from cargo. New report receipt/UUID fields remain unknown for old reports rather than receiving fabricated historical clocks/identities. Their original creation time remains the factual recorded clock. Existing noon rows retain noon classification and original values.

The report uniqueness definition becomes voyage/type/event-time/revision, while company/UUID and correction-successor constraints apply to new identity/history. Run duplicate/integrity preflight on a restored staging database and resolve approved data issues without deleting source records. An unchanged legacy voyage with absent new optional commercial terms retains its genuine existing material approval payload; new terms require ordinary reapproval.

Run the genuine released-SP04 source preservation harness before staging promotion; verify live approval, activated agreement, fixed fixture/approved study, native private bytes and legacy report facts survive. Runtime evidence is recorded separately. Legal-entity changes are not a migration shortcut: a created voyage's company is permanent. Use a separately reviewed migration for real legal transfers rather than rewriting history.

## MG-SP05 → MG-SP06 additive cargo upgrade

Retain `mg.shipment`, `mg.shipment.line`, `mg.voyage.cargo`, vessel hold/hatch/crane and native product/partner/unit/package-type identities. A maritime opt-in defaults False for existing shipments. Do not derive a new source line/hold/stowage reference, package count, loading tally, survey or technical approval from an old shipment-level allocation. Existing kg and tonne fields retain their units; the upgrade must not multiply persisted weights in place.

Rehearse against the actual released-SP05 source and compare existing executing voyage approvals/requests/decisions, leg/port actuals, filed report clocks and evidence bytes, immutable planning/readiness/close history and stable external IDs. New SP06 tables/fields must appear through native module installation/upgrade while legacy facts stay unchanged. Resolve genuine preflight inconsistencies through a reviewed mapping; do not delete or renumber records to satisfy a new constraint.

A future production conversion to explicit managed cargo requires owner-approved source mapping and real technical data. It is not authorized by this disposable fixture rehearsal. Preserve the database and filestore together for rollback; no new local draft, secret or production file belongs in Git.
