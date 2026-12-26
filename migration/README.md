# Additive migration policy for MG-SP00 / MG-SP01

No vessel, voyage, company, location or shared approval model is renamed. The new
maritime addons extend valid existing technical identifiers. Historical logistics
and land modules remain on disk and remain installed in databases that used them;
installing `mg_maritime_suite` does not uninstall or delete them.

Before installing on a copy of an existing database, capture model counts and
selected non-sensitive test references, install/upgrade the new addons, then
assert the references and external IDs still resolve. Do not infer that a clean
install proves migration preservation. `mg_maritime_suite` tests must supply
specific preservation assertions. No production data import has been executed.

Future breaking field/model changes require a versioned addon upgrade script and
a repeatable migration rehearsal on an authorized isolated database copy. Never
write a blanket SQL rename or delete historical audit records to simplify an
upgrade.
