# Exact SP04 to SP05 upgrade rehearsal

The CI rehearsal installs custom addons extracted from commit `45858a60661af9eb77f5919a00ddfddc344c3e30` on a newly created disposable database, using the unchanged Odoo core. It commits synthetic SP04 voyage, report and approved request records, updates the changed SP05 modules and verifies stable IDs, original content, prior snapshot and fail-closed approval validation. New test evidence is pending CI. It is not a production migration, Enterprise validation or owner acceptance.
