# MG-SP05 acceptance and report versioning

## Verified Community evidence

- The e4bd6680760da07fddbcdc2c700867ffef500d3d baseline passed [cumulative CI](https://github.com/yalnajjar2/odoo1/actions/runs/48118555101) and [foundation CI](https://github.com/yalnajjar2/odoo1/actions/runs/48118555129): 279 clean-install and 279 upgrade methods, zero failures or errors.
- The release candidate `19.0.5.0.1`, source commit `5730179a10c15d37a5efc395782d6d51da9e5693`, passed [foundation CI](https://github.com/yalnajjar2/odoo1/actions/runs/48123000860) and [cumulative CI](https://github.com/yalnajjar2/odoo1/actions/runs/48123001036): 282 clean-install and 282 upgrade methods, zero failures or errors. Both independent database concurrency steps and the exact SP04 source upgrade rehearsal passed. See [the upgrade record](sp05_prior_upgrade.md).
- Controlled corrections preserve the report ID and capture the original and revised payload, reason, actor, server time and revision. A pre-existing controlled report gets a baseline at first correction. Uncontrolled reports retain their prior behavior. Corrections must not change approved plans, accounting entries or stock records.

## Pending target-environment acceptance

Use an isolated, neutralized Odoo.sh Enterprise staging database. Record the staging build URL, source SHA, database, company, addon versions and role used; use synthetic data. If the build fails, record the first actionable error and stop. Do not rebuild, migrate or promote production.

| Check | Pass evidence |
| --- | --- |
| Voyage from approval to re-open | Reproduce port/leg timestamps and operational completion; show that draft accounting entries cannot satisfy the closure gate, that approved posted evidence permits closure, and that reopen retains the close event with a newer audit revision and correct actor. |
| Report revision, Arabic and English | Approved operations manager enters a correction with reason. Capture before and after payloads, unchanged report ID, actor, server time and revision. Review form, list and history in both languages for untranslated text or RTL clipping. |
| Roles and company isolation | An ordinary operator cannot perform the controlled correction or see another company's voyage, attachments or history. Verify the authorized manager can perform the permitted action in the correct company. |
| Upgrade and continuity | Check a representative migrated SP04 trip, its original report and approval. Record stable identifiers, preserved history, and procedure for restoring the staging snapshot if acceptance fails. |
| Owner sign-off | Operations and finance reviewers record outcomes and any open budget or accounting-control exceptions. No Enterprise or business acceptance is implied by Community CI. |

Production deployment, branch merge and final business sign-off are not part of this verification.
