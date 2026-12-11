# MG-SP05 · PR6 conflict resolution

Status: Verified for local source reconciliation and native Community19 installation/upgrade. GitHub mergeability and CI checks are read live from PR6 before reporting the repair ready.

## Actual conflict

PR6 head: `9cdd9a344344c61b36aeceae91973976bab07730`, branch `feature/mg-mms19-sp05-voyage-operations`. Target: `19.0` at `52d73ea5c9532529ca629e1a073db3ac3f8abf75`. A real merge produced55 unmerged paths.

The target already contains the completed `mg_voyage_control` implementation from PR8/PR4. Its custom addons, engineering scripts and workflows match tested commit `35f2b23188355747dbb73a0d744f43df86b1f06b`. PR6 contains an older parallel implementation in foundational `mg_voyage`; combining the two would register incompatible port fields and report semantics.

## Resolution

- Merge the current target into the existing PR6 feature branch without rewriting its history or changing19.0.
- Keep the target's canonical15-addon maritime suite, the higher-level voyage-control bridge and retained voyage/report/cargo identities.
- Preserve planned-versus-actual configuration hooks and complete source/vessel/company scope.
- Remove obsolete unmerged parallel runtime imports, port views and aggregate-operation record definitions from the active candidate. Their original source remains in Git history at the prior PR6 head.
- Forward-port the useful PR6 posted-GL closing regression to canonical leg actions and immutable close/reopen records.
- Carry the final existing SP05 CI/verification evidence and record fresh mixed-profile validation of the repaired tree.
- Preserve unrelated target additions, including its existing dashboard addon and deployment changes. No Odoo core or standard application implementation is changed by this resolution.

## Data and acceptance boundary

The supported tested upgrade remains the released SP04 source to canonical SP05, preserving IDs, authority, clocks and stored bytes. A database that previously installed PR6's unmerged experimental schema (`planned_arrival`, `multiport`, mutable report revisions and `mg.voyage.operation.record`) requires its own backed-up and tested migration. It must not be silently upgraded by loading both implementations or mapping unknown historical facts. No production database is accessed or migrated here.

Community19 tests do not establish Enterprise/Odoo.sh or owner UAT acceptance. Production merge/deployment remains a separate action. MG-SP06 work is preserved on its separate local feature branch and is excluded from this repaired SP05 pull request.

## Fresh native validation

The repaired tree passed312 methods on clean installation and312 on module upgrade, with0 failures/0 errors. Both actual suite closures (20 custom addons,18 test-bearing modules) executed, including the adapted posted-GL close/reopen regression. The canonical15-addon implementation SHA256 remains3e6dc54ad553cf074f8264a1b450f50ac95fbcf6ee95d583c596a1c9df1eda1b.

[Validation](evidence/sp05-pr6-validation.json) records native phase totals and source fingerprint; [resolution evidence](evidence/sp05-pr6-resolution.json) records all55 conflict paths and zero remaining unmerged entries. Current GitHub checks and mergeability: [PR6](https://github.com/yalnajjar2/odoo1/pull/6).
