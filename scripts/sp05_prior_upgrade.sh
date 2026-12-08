#!/usr/bin/env bash
# Rehearse migration using the exact historical SP04 addons, never a company database.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
prior="45858a60661af9eb77f5919a00ddfddc344c3e30"
export MG_DB_NAME="mg_mms_sp05_prior_upgrade_test"
mkdir -p .runtime/sp05-prior-source .runtime/odoo
git fetch --depth=1 origin "$prior"
git diff --quiet "$prior" HEAD -- odoo addons || { echo 'Odoo core differs from SP04; abort.' >&2; exit 1; }
git archive "$prior" custom_addons | tar -x -C .runtime/sp05-prior-source
export MG_SP05_PRIOR_ADDONS="$root/.runtime/sp05-prior-source/custom_addons"
.venv/bin/python - <<'PY'
import os, psycopg2
with psycopg2.connect(host=os.environ.get('MG_DB_HOST','127.0.0.1'), port=os.environ.get('MG_DB_PORT','5432'),
                      user=os.environ.get('MG_DB_USER','mg_test'), dbname='postgres') as con:
    with con.cursor() as cur:
        cur.execute('SELECT 1 FROM pg_database WHERE datname=%s', (os.environ['MG_DB_NAME'],))
        if cur.fetchone():
            raise SystemExit('Prior-source upgrade requires a fresh disposable database.')
PY
.venv/bin/python odoo-bin --addons-path="$root/addons,$MG_SP05_PRIOR_ADDONS" --data-dir="$root/.runtime/odoo" \
  --db_host="${MG_DB_HOST:-127.0.0.1}" --db_port="${MG_DB_PORT:-5432}" --db_user="${MG_DB_USER:-mg_test}" \
  -d "$MG_DB_NAME" -i mg_maritime_suite --without-demo=True --stop-after-init --no-http --http-port=18104 \
  --logfile="$root/.runtime/sp05-prior-install.log"
.venv/bin/python scripts/sp05_prior_upgrade.py seed
bash scripts/runtime_odoo.sh -u mg_voyage,mg_maritime_security,mg_maritime_suite --without-demo=True \
  --stop-after-init --no-http --http-port=18104 --logfile="$root/.runtime/sp05-prior-upgrade.log"
.venv/bin/python scripts/sp05_prior_upgrade.py verify
