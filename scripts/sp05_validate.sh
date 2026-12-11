#!/usr/bin/env bash
# SP05 validation is restricted to explicitly disposable test databases.
set -euo pipefail
sp05_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
sp05_database="${MG_DB_NAME:-mg_mms_sp05_test}"
sp05_mode="${SP05_VALIDATION_MODE:-all}"
sp05_legacy="${SP05_INCLUDE_LEGACY:-0}"
sp05_port="${MG_TEST_HTTP_PORT:-18122}"
if [[ "$sp05_database" != mg_*test* ]]; then
  echo 'Refusing validation outside a disposable mg_*test* database.' >&2
  exit 2
fi
if [[ "$sp05_mode" != all && "$sp05_mode" != upgrade ]]; then
  echo 'SP05_VALIDATION_MODE must be all or upgrade.' >&2
  exit 2
fi
if [[ "$sp05_legacy" != 0 && "$sp05_legacy" != 1 ]]; then
  echo 'SP05_INCLUDE_LEGACY must be 0 or 1.' >&2
  exit 2
fi
export MG_DB_NAME="$sp05_database"
mkdir -p "$sp05_root/.runtime"
sp05_plan="$sp05_root/.runtime/sp05-plan.json"
python3 - "$sp05_root" "$sp05_legacy" "$sp05_plan" <<'PY'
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
required={'mg_voyage_control','mg_voyage','mg_chartering','mg_voyage_estimation','mg_vessel_management','mg_maritime_security','mg_maritime_audit','mg_maritime_governance','mg_logistics_approval'}
if not required <= selected:
    raise SystemExit('The actual maritime suite does not yet install all SP05 voyage control, commercial and governance components.')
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
sp05_installs="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["install"])' "$sp05_plan")"
sp05_modules="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["upgrade"])' "$sp05_plan")"
sp05_tags="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["tags"])' "$sp05_plan")"
python3 "$sp05_root/scripts/mms_assess.py" --output "$sp05_root/.runtime/sp05-environment.json"
python3 "$sp05_root/scripts/check_addons.py" --report "$sp05_root/.runtime/sp05-static.json" --graph "$sp05_root/.runtime/sp05-dependencies.mmd"
"$sp05_root/.venv/bin/python" "$sp05_root/scripts/mms_traceability.py" --runtime-po --report "$sp05_root/.runtime/sp05-traceability.json"
"$sp05_root/.venv/bin/python" - "$sp05_database" "$sp05_mode" <<'PY'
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
if [[ "$sp05_mode" == all ]]; then
  : > "$sp05_root/.runtime/sp05-install.log"
  bash "$sp05_root/scripts/runtime_odoo.sh" -i "$sp05_installs" --without-demo=True \
    --test-enable --test-tags "$sp05_tags" --http-interface=127.0.0.1 --http-port="$sp05_port" --no-http \
    --stop-after-init --logfile="$sp05_root/.runtime/sp05-install.log"
fi
: > "$sp05_root/.runtime/sp05-upgrade.log"
bash "$sp05_root/scripts/runtime_odoo.sh" -u "$sp05_modules" --without-demo=True \
  --test-enable --test-tags "$sp05_tags" --http-interface=127.0.0.1 --http-port="$sp05_port" --no-http \
  --stop-after-init --logfile="$sp05_root/.runtime/sp05-upgrade.log"
python3 - "$sp05_root" "$sp05_database" "$sp05_mode" <<'PY'
import hashlib,json,re,sys
from datetime import datetime,timezone
from pathlib import Path
root=Path(sys.argv[1]); plan=json.loads((root/'.runtime/sp05-plan.json').read_text()); results={}
for kind in (('install','upgrade') if sys.argv[3]=='all' else ('upgrade',)):
    logfile=root/'.runtime'/f'sp05-{kind}.log';log=logfile.read_text()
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
    raise SystemExit('Addon sources changed during the SP05 validation run; freeze source and rerun.')
(root/'.runtime/sp05-validation.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
PY
