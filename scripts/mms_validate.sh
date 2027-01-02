#!/usr/bin/env bash
# Run only against a disposable development database, never a production name.
set -euo pipefail
mms_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
mms_database="${MG_DB_NAME:-mg_mms_foundation_test}"
if [[ "$mms_database" != mg_*test* ]]; then
  echo 'Refusing to install/update outside a disposable mg_*test* database.' >&2
  exit 2
fi
export MG_DB_NAME="$mms_database"
mms_port="${MG_TEST_HTTP_PORT:-18079}"
mms_tags='/mg_maritime_core,/mg_maritime_governance,/mg_maritime_dashboard,/mg_maritime_suite,/mg_vessel,/mg_voyage,/mg_shipment'
mms_modules='mg_maritime_suite,mg_maritime_core,mg_maritime_governance,mg_maritime_dashboard,mg_logistics_core,mg_logistics_approval,mg_vessel,mg_voyage,mg_shipment'
mkdir -p "$mms_root/.runtime"
python3 "$mms_root/scripts/mms_assess.py"
python3 "$mms_root/scripts/check_addons.py" --report "$mms_root/.runtime/mms-static.json" --graph "$mms_root/.runtime/mms-all-dependencies.mmd"
"$mms_root/.venv/bin/python" "$mms_root/scripts/mms_traceability.py" --runtime-po
bash "$mms_root/scripts/runtime_odoo.sh" -i mg_maritime_suite --without-demo=True \
  --test-enable --test-tags "$mms_tags" --stop-after-init --no-http \
  --http-port="$mms_port" --logfile="$mms_root/.runtime/mms-install.log"
bash "$mms_root/scripts/runtime_odoo.sh" -u "$mms_modules" --without-demo=True \
  --test-enable --test-tags "$mms_tags" --stop-after-init --no-http \
  --http-port="$mms_port" --logfile="$mms_root/.runtime/mms-upgrade.log"
python3 - "$mms_root" "$mms_database" <<'PY'
import json,re,sys
from pathlib import Path
root=Path(sys.argv[1]); results={}
for kind in ('install','upgrade'):
    logfile=root/'.runtime'/f'mms-{kind}.log'
    text=logfile.read_text()
    matches=re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests',text)
    if not matches:
        raise SystemExit(f'No actual Odoo test-result summary in {logfile}')
    failed,errors,total=map(int,matches[-1])
    if failed or errors or total==0:
        raise SystemExit(f'Unsuccessful or empty test run in {logfile}')
    results[kind]={'failed':failed,'errors':errors,'methods':total,'log':str(logfile)}
results['database']=sys.argv[2]
results['edition']='Community local validation; Enterprise/Odoo.sh not verified'
(root/'.runtime/mms-validation.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
PY
