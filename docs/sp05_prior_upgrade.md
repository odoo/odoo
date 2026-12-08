# Exact SP04 to SP05 upgrade rehearsal

The CI rehearsal installs custom addons extracted from commit `45858a60661af9eb77f5919a00ddfddc344c3e30` on a newly created disposable database, using the unchanged Odoo core. It commits synthetic SP04 voyage, report and approved request records, updates the changed SP05 modules and checks stable IDs, original content, prior snapshot and fail-closed approval validation.

The rehearsal passed on Odoo 19 Community at SP05 candidate commit `5730179a10c15d37a5efc395782d6d51da9e5693`. See [GitHub Actions run 48123001036](https://github.com/yalnajjar2/odoo1/actions/runs/48123001036), step **Exact SP04 source to SP05 upgrade rehearsal**, and the uploaded JSON and logs. The log confirms stable voyage/report/approval IDs, preservation of the previous snapshot, and rejection of a modified approval payload. This is not a production migration, Enterprise validation or owner acceptance.
