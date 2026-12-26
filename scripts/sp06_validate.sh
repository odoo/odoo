#!/usr/bin/env bash
# SP06 validation is restricted to explicitly disposable test databases.
set -euo pipefail
sp06_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
sp06_database="${MG_DB_NAME:-mg_mms_sp06_test}"
sp06_mode="${SP06_VALIDATION_MODE:-all}"
sp06_legacy="${SP06_INCLUDE_LEGACY:-0}"
sp06_port="${MG_TEST_HTTP_PORT:-18132}"
if [[ "$sp06_database" != mg_*test* ]]; then
  echo 'Refusing validation outside a disposable mg_*test* database.' >&2
  exit 2
fi
if [[ "$sp06_mode" != all && "$sp06_mode" != upgrade ]]; then
  echo 'SP06_VALIDATION_MODE must be all or upgrade.' >&2
  exit 2
fi
if [[ "$sp06_legacy" != 0 && "$sp06_legacy" != 1 ]]; then
  echo 'SP06_INCLUDE_LEGACY must be 0 or 1.' >&2
  exit 2
fi
export MG_DB_NAME="$sp06_database"
mkdir -p "$sp06_root/.runtime"
sp06_plan="$sp06_root/.runtime/sp06-plan.json"
python3 - "$sp06_root" "$sp06_legacy" "$sp06_plan" <<'PY'
import ast,hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]); legacy=sys.argv[2]=='1'
manifests={p.parent.name:ast.literal_eval(p.read_text()) for p in (root/'custom_addons').glob('*/__manifest__.py')}
selected=set(); visiting=set(); ordered=[]
def visit(name):
    if name in visiting: raise SystemExit('Circular dependency: '+name)
    if name in selected or name not in manifests:
        if name.startswith('mg_') and name not in manifests: raise SystemExit('Missing custom dependency: '+name)
        return
    visiting.add(name)
    for dep in manifests[name].get('depends',[]): visit(dep)
    visiting.remove(name);selected.add(name);ordered.append(name)
visit('mg_maritime_suite')
maritime_modules=list(ordered)
required={'mg_general_cargo','mg_voyage_control','mg_voyage','mg_chartering','mg_voyage_estimation','mg_vessel_management','mg_maritime_security','mg_maritime_audit','mg_maritime_governance','mg_logistics_approval'}
if not required <= selected:
    raise SystemExit('The actual maritime suite does not yet install all SP06 general cargo, voyage control, commercial and governance components.')
if {'mg_land_transport','mg_container','mg_logistics_accounting','mg_logistics_suite'} & selected:
    raise SystemExit('Maritime suite unexpectedly includes legacy land/container/accounting dependencies.')
installs=['mg_maritime_suite']
if legacy:
    visit('mg_logistics_suite');installs.append('mg_logistics_suite')
test_modules=[name for name in ordered if list((root/'custom_addons'/name/'tests').glob('test_*.py'))]
if not test_modules:
    raise SystemExit('The actual suite must contain executable Odoo tests.')
plan={'maritime_modules':maritime_modules,'custom_modules':ordered,'test_modules':test_modules,'install':','.join(installs),
      'upgrade':','.join(ordered),'tags':','.join('/'+name for name in test_modules),'legacy_regression_included':legacy}
fingerprint=hashlib.sha256()
for module in sorted(ordered):
    for source in sorted((root/'custom_addons'/module).rglob('*')):
        if source.is_file() and '__pycache__' not in source.parts and source.suffix not in ('.pyc','.pyo'):
            fingerprint.update(str(source.relative_to(root)).encode()+b'\0'+source.read_bytes()+b'\0')
plan['custom_source_sha256_before']=fingerprint.hexdigest()
Path(sys.argv[3]).write_text(json.dumps(plan,indent=2)+'\n')
PY
sp06_installs="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["install"])' "$sp06_plan")"
sp06_modules="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["upgrade"])' "$sp06_plan")"
sp06_tags="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["tags"])' "$sp06_plan")"
python3 "$sp06_root/scripts/mms_assess.py" --output "$sp06_root/.runtime/sp06-environment.json"
python3 "$sp06_root/scripts/check_addons.py" --report "$sp06_root/.runtime/sp06-static.json" --graph "$sp06_root/.runtime/sp06-dependencies.mmd"
"$sp06_root/.venv/bin/python" "$sp06_root/scripts/mms_traceability.py" --runtime-po --report "$sp06_root/.runtime/sp06-traceability.json"
"$sp06_root/.venv/bin/python" - "$sp06_database" "$sp06_mode" <<'PY'
import os,sys,psycopg2
connection=psycopg2.connect(host=os.environ.get('MG_DB_HOST','127.0.0.1'),port=os.environ.get('MG_DB_PORT','55432'),
    user=os.environ.get('MG_DB_USER','mg_test'),dbname='postgres')
connection.set_session(readonly=True)
with connection.cursor() as cursor:
    cursor.execute('SELECT 1 FROM pg_database WHERE datname=%s',(sys.argv[1],)); exists=cursor.fetchone() is not None
connection.rollback();connection.close()
if sys.argv[2]=='all' and exists:
    raise SystemExit('Clean installation requires a NEW disposable database; select a new MG_DB_NAME or use explicit upgrade mode.')
if sys.argv[2]=='upgrade' and not exists:
    raise SystemExit('Upgrade mode requires an existing disposable test database.')
PY
if [[ "$sp06_mode" == all ]]; then
  : > "$sp06_root/.runtime/sp06-install.log"
  bash "$sp06_root/scripts/runtime_odoo.sh" -i "$sp06_installs" --without-demo=True \
    --test-enable --test-tags "$sp06_tags" --http-interface=127.0.0.1 --http-port="$sp06_port" --no-http \
    --stop-after-init --logfile="$sp06_root/.runtime/sp06-install.log"
fi
: > "$sp06_root/.runtime/sp06-upgrade.log"
bash "$sp06_root/scripts/runtime_odoo.sh" -u "$sp06_modules" --without-demo=True \
  --test-enable --test-tags "$sp06_tags" --http-interface=127.0.0.1 --http-port="$sp06_port" --no-http \
  --stop-after-init --logfile="$sp06_root/.runtime/sp06-upgrade.log"
python3 - "$sp06_root" "$sp06_database" "$sp06_mode" <<'PY'
import hashlib,json,re,sys
from datetime import datetime,timezone
from pathlib import Path
root=Path(sys.argv[1]); plan=json.loads((root/'.runtime/sp06-plan.json').read_text()); results={}
for kind in (('install','upgrade') if sys.argv[3]=='all' else ('upgrade',)):
    logfile=root/'.runtime'/f'sp06-{kind}.log';log=logfile.read_text()
    matches=re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests',log)
    if not matches: raise SystemExit('Missing actual Odoo test summary: '+str(logfile))
    failed,errors,total=map(int,matches[-1])
    if failed or errors or total==0: raise SystemExit('Failed or empty Odoo run: '+str(logfile))
    missing=[name for name in plan['test_modules'] if not re.search(r'odoo\.tests\.stats: '+re.escape(name)+r': [1-9]\d* tests',log)]
    if missing: raise SystemExit('Selected test-bearing modules did not execute: '+', '.join(missing))
    results[kind]={'failed':failed,'errors':errors,'methods':total,'log':str(logfile)}
results.update({'database':sys.argv[2],'mode':sys.argv[3], 'plan':plan,
    'completed_at_utc':datetime.now(timezone.utc).isoformat(),
    'edition':'Actual Community19 validation; Enterprise/Odoo.sh and owner UAT remain separate gates'})
fingerprint=hashlib.sha256()
for module in sorted(plan['custom_modules']):
    for source in sorted((root/'custom_addons'/module).rglob('*')):
        if source.is_file() and '__pycache__' not in source.parts and source.suffix not in ('.pyc','.pyo'):
            fingerprint.update(str(source.relative_to(root)).encode()+b'\0'+source.read_bytes()+b'\0')
results['custom_source_sha256']=fingerprint.hexdigest()
if results['custom_source_sha256'] != plan['custom_source_sha256_before']:
    raise SystemExit('Addon sources changed during the SP06 validation run; freeze source and rerun.')
(root/'.runtime/sp06-validation.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
PY
