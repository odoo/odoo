# MG-MMS 19 Maritime Foundation — MG-SP01

Extends the existing native company, contact, location, reference and vessel
models without renaming their technical IDs. Adds General Cargo hold, hatch and
crane master records and a separate **MAJESTIC GLOBAL** maritime navigation root.

Dependencies include the existing maritime vessel/voyage and shared governance
foundation. No road transport or container addon is required. No legal entity,
vessel, flag, account code, currency, monetary approval limit or regulatory matrix
is created as production data.

Configure company maritime profiles through the standard Company form and
classify maritime contacts in the standard Contact form. Configure ports,
terminals, classification source versions and vessel technical masters in the
new maritime menus. Operations users can read hold/hatch/crane masters; operations
managers may maintain them, subject to company rules.

Linking a crane to standard Maintenance Equipment also requires that user's
standard Maintenance write permission. A protected equipment binding revision
serializes links and reassignment. The reverse reassignment guard uses a narrow
`sudo()` relationship lookup over linked crane IDs so it remains effective for
Maintenance managers without maritime read access; no crane names or contents
are exposed or changed by that lookup.

Technical values are recorded from the user's referenced plans/manuals. This
foundation does not calculate stowage, stability, strength or lift plans and does
not issue class, flag, engineering or master approvals. UN/LOCODE validation
checks syntax and country consistency; official directory registration is not
verified automatically. Zero capacity values are unspecified master data and
must not be interpreted as a positive operational authorization.

Critical tests: `tests/test_foundation.py` (tag `/mg_maritime_core`). Parent release
evidence records actual execution; source syntax checks are not runtime proof.
The supplied environment contains Odoo19 Community sources, so Enterprise and
Odoo.sh deployment acceptance remain separate checks.
