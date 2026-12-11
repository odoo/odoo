# Backup and recovery

## Recovery unit

An Odoo recovery point includes the **database, its matching filestore, custom
addon revision, Odoo/Enterprise revision and required runtime configuration**.
Backing up only PostgreSQL can leave attachment records without their binary
objects; copying a filestore from a different recovery point can also break
consistency. Keep credentials separately in the approved secret-management path.

Business owners must approve backup retention, recovery point objective (RPO),
recovery time objective (RTO), encryption, storage location, access and restoration
authority. This release does not invent fixed corporate recovery limits.

## Local infrastructure exercise

`scripts/mms_backup_restore.py` creates unique **owned test databases** with the
`mg_mms_*_test_*` prefix. It initializes standard Odoo 19 `base`, creates one
fixture attachment using the ORM, commits it, and produces a PostgreSQL custom
dump plus matching filestore archive in `.runtime/`. It restores the pair into a
second isolated database and verifies attachment bytes/SHA256 and standard
company/user baseline counts through the ORM. The script never reads an existing
business database and drops only its uniquely generated databases afterward.

Run it from the full checkout while the existing isolated PostgreSQL container is
available:

```bash
.venv/bin/python scripts/mms_backup_restore.py \
  --report .runtime/mms-backup-restore.json
```

The exercise passed on **2026-12-02 at 02:37:09 UTC**: the restored attachment
SHA256 matched, company/user baseline counts were 1/4 in both databases, and both
owned test databases were removed. This local infrastructure result is **Verified**.
The initial script run exposed a transaction-boundary error in database creation;
it was fixed, the exercise rerun successfully, and the initial failed report is
retained locally as `.runtime/mms-backup-restore-initial.json`.

The script needs localhost database access and the managed Docker socket to use
PostgreSQL 16 `pg_dump`/`pg_restore`. Its generated report is the execution evidence;
source presence alone does not mean the exercise passed. Result and timestamps
are recorded in the final implementation status. Test-only dumps and filestore
archives remain local and must not be committed to GitHub or shipped as source.

## What that exercise does not establish

It is a small local infrastructure/filestore check. It does not certify a full
maritime database restore, Enterprise proprietary models, production concurrency,
all document signatures, external provider replay, point-in-time recovery,
regional availability or owner-approved RPO/RTO. Those require authorized staging
rehearsals with the exact production-compatible build and realistic approved data.

## Odoo.sh operational runbook

1. Use the authorized project's supported backup/download process and confirm the
   backup includes the matching filestore.
2. Record database/build version, addon revisions, backup timestamp, encryption
   and owner. Restrict artifact access; never place production dumps in this public
   repository or public CI artifacts.
3. Restore to an isolated staging/development environment first. Neutralize mail,
   financial connectors, scheduled external jobs and webhook effects before tests.
4. Verify registry/module versions, record references, company/vessel permissions,
   attachments, posted accounting documents, audit history and representative
   workflows. Compare baseline counts and targeted checksums, not just startup.
5. Record elapsed time, any lost interval, defects and owner acceptance against
   approved RPO/RTO. Repeat after major schema/platform changes.
6. For an actual production recovery, obtain separate authorization and follow the
   incident/release decision chain. Preserve evidence and consider transactions
   committed after the recovery point before restoring over a live system.

The official [Odoo 19 Odoo.sh administration documentation](https://www.odoo.com/documentation/19.0/administration/odoo_sh.html)
is the platform reference; project-specific controls and contractual guarantees
must be verified in the actual licensed environment. No production backup or
production restore was attempted by this phase.

## MG-SP05 recovery checks

Restore database and matching private filestore together. Verify immutable report content/lineage, stored evidence bytes/checksum, readiness/close/planning snapshots and source authority links in addition to retained vessel/voyage IDs. Do not reconstruct unknown legacy receipt/UUID facts during restore or reset execution states to resolve a recovery discrepancy.

Source-preservation or clean-install evidence does not constitute a production backup/recovery drill. The target Enterprise/Odoo.sh staging drill must prove access rules, counts, pending operational states and native attachments under original users, then record actual recovery time/data loss and owner acceptance. Disable external effects on restored development/staging copies.
