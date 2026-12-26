# Development runtime

The checked-out Odoo source reports **19.0 final** (`odoo/release.py`). All MG
code lives in `custom_addons`; the Odoo source is unchanged. The first verified
source revision was `aa255c890a231708f4b16a467edf9a8235b0020a`.

## Prepare

From this repository, with Python 3.12 and Docker available:

```bash
python3 scripts/runtime_setup.py
bash scripts/runtime_postgres.sh
```

The Python script creates `.venv` and installs the checked-out Odoo requirements
with two development adjustments in a generated copy: `psycopg2-binary` supplies
the normal psycopg2 API without system libpq build headers; optional
`python-ldap` is omitted because `auth_ldap` is outside the tested dependencies.
To use LDAP or deploy production, install the upstream requirements with their
system prerequisites and validate that environment independently.

The PostgreSQL 16 test container is `mg-logistics-postgres`; its port is bound
only to `127.0.0.1:55432`. It uses local trust authentication for this disposable
development database. Do not use this database configuration for deployment.
`MG_PG_CONTAINER`, `MG_DB_HOST`, `MG_DB_PORT`, `MG_DB_USER`, and `MG_DB_NAME`
configure the scripts. Existing production databases are never selected.

The managed Cloud Docker socket requires an approved command outside the
filesystem sandbox. A host Odoo process also needs permission to reach the local
test database. Preserve the runtime proxy and CA settings when fetching packages.

## Install and test

```bash
bash scripts/runtime_odoo.sh -i mg_logistics_suite --without-demo=True \
  --test-enable --test-tags /mg_logistics_suite,/mg_shipment,/mg_container,/mg_vessel,/mg_voyage,/mg_land_transport,/mg_logistics_accounting,/mg_logistics_integration \
  --stop-after-init --no-http --http-port=18070 --logfile=.runtime/test.log
```

For a repeat test of every module, replace `-i mg_logistics_suite` with
`-u mg_logistics_core,mg_logistics_approval,mg_logistics_suite,mg_shipment,mg_container,mg_vessel,mg_voyage,mg_land_transport,mg_logistics_accounting,mg_logistics_integration`.
Odoo runs post-install tests for updated modules and their dependents; test tags
alone do not force tests for untouched modules. Use a fresh `MG_DB_NAME` to
verify installation from zero. Test logs, the Python environment, generated
requirements, and Odoo filestore are local runtime artifacts, not deliverable
source.

Use distinct HTTP ports for simultaneous test processes: Odoo's test-enabled
server can start an HTTP listener even with `--no-http`. The example reserves
18070 for this test process; a separate process must use a different free port.

After installation finishes, run the independent two-connection concurrency
acceptance check on the disposable test database:

```bash
.venv/bin/python scripts/check_concurrency.py --report .runtime/concurrency.json
```

This uses two physical PostgreSQL connections and verifies both an in-flight
vessel lock and the committed overlap constraint through `action_plan`. It commits
fixtures in a unique test company, deletes only its own operational fixtures via
ORM, and retains append-only audit events under an archived fixture company.
Do not run it concurrently with an Odoo module install or upgrade. It refuses
database names that do not match the disposable `mg_*test*` convention.

To run the installed application locally:

```bash
bash scripts/runtime_odoo.sh --http-interface=127.0.0.1 --http-port=8069
```

Initial access and administrator credentials must be configured through Odoo's
standard database/bootstrap administration before real use. No company policy,
financial account, banking credential, or live provider integration is supplied
by the runtime scripts.

To stop the development database, use the same managed Docker endpoint:

```bash
docker --host=unix:///run/codex-docker/docker.sock stop mg-logistics-postgres
```

The script never deletes a database or container. Cleanup, if desired, is a
separate explicit operation after preserving any needed test evidence.
