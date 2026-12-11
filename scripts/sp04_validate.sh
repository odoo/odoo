#!/usr/bin/env bash
# SP04 validation is restricted to explicitly disposable test databases.
set -euo pipefail
sp04_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
sp04_database="${MG_DB_NAME:-mg_mms_sp04_test}"
sp04_mode="${SP04_VALIDATION_MODE:-all}"
sp04_legacy="${SP04_INCLUDE_LEGACY:-0}"
sp04_port="${MG_TEST_HTTP_PORT:-18102}"
if [[ "$sp04_database" != mg_*test* ]]; then
  echo 'Refusing validation outside a disposable mg_*test* database.' >&2
  exit 2
fi
if [[ "$sp04_mode" != all && "$sp04_mode" != upgrade ]]; then
  echo 'SP04_VALIDATION_MODE must be all or upgrade.' >&2
  exit 2
fi
export MG_DB_NAME="$sp04_database"
mkdir -p "$sp04_root/.runtime"
sp04_plan="$sp04_root/.runtime/sp04-plan.json"
python3 - "$sp04_root" "$sp04_legacy" "$sp04_plan" <<'PY'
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
required={'mg_chartering','mg_voyage_estimation','mg_vessel_management','mg_maritime_security','mg_maritime_audit','mg_maritime_governance','mg_logistics_approval'}
if not required <= selected:
    raise SystemExit('The actual maritime suite does not yet install all SP04 chartering, estimation and governance components.')
if {'mg_land_transport','mg_container','mg_logistics_accounting','mg_logistics_suite'} & selected:
    raise SystemExit('Maritime suite unexpectedly includes legacy land/container/accounting dependencies.')
# Later additive maritime slices remain part of the actual suite. Required
# commercial/governance modules and forbidden legacy dependencies above stay
# enforced; a historical module count must not reject a valid higher bridge.
installs=['mg_maritime_suite']
if legacy:
    visit('mg_logistics_suite');installs.append('mg_logistics_suite')
test_modules=[name for name in ordered if list((root/'custom_addons'/name/'tests').glob('test_*.py'))]
plan={'custom_modules':ordered,'test_modules':test_modules,'install':','.join(installs),
      'upgrade':','.join(ordered),'tags':','.join('/'+name for name in test_modules),'legacy_regression_included':legacy}
fingerprint=hashlib.sha256()
for module in sorted(ordered):
    for source in sorted((root/'custom_addons'/module).rglob('*')):
        if source.is_file() and '__pycache__' not in source.parts and source.suffix not in ('.pyc','.pyo'):
            fingerprint.update(str(source.relative_to(root)).encode()+b'\0'+source.read_bytes()+b'\0')
plan['custom_source_sha256_before']=fingerprint.hexdigest()
Path(sys.argv[3]).write_text(json.dumps(plan,indent=2)+'\n')
PY
sp04_installs="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["install"])' "$sp04_plan")"
sp04_modules="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["upgrade"])' "$sp04_plan")"
sp04_tags="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["tags"])' "$sp04_plan")"
python3 "$sp04_root/scripts/mms_assess.py" --output "$sp04_root/.runtime/sp04-environment.json"
python3 "$sp04_root/scripts/check_addons.py" --report "$sp04_root/.runtime/sp04-static.json" --graph "$sp04_root/.runtime/sp04-dependencies.mmd"
"$sp04_root/.venv/bin/python" "$sp04_root/scripts/mms_traceability.py" --runtime-po --report "$sp04_root/.runtime/sp04-traceability.json"
"$sp04_root/.venv/bin/python" - "$sp04_database" "$sp04_mode" <<'PY'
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
if [[ "$sp04_mode" == all ]]; then
  : > "$sp04_root/.runtime/sp04-install.log"
  bash "$sp04_root/scripts/runtime_odoo.sh" -i "$sp04_installs" --without-demo=True \
    --test-enable --test-tags "$sp04_tags" --http-interface=127.0.0.1 --http-port="$sp04_port" --no-http \
    --stop-after-init --logfile="$sp04_root/.runtime/sp04-install.log"
fi
: > "$sp04_root/.runtime/sp04-upgrade.log"
bash "$sp04_root/scripts/runtime_odoo.sh" -u "$sp04_modules" --without-demo=True \
  --test-enable --test-tags "$sp04_tags" --http-interface=127.0.0.1 --http-port="$sp04_port" --no-http \
  --stop-after-init --logfile="$sp04_root/.runtime/sp04-upgrade.log"
python3 - "$sp04_root" "$sp04_database" "$sp04_mode" <<'PY'
import hashlib,json,re,sys
from datetime import datetime,timezone
from pathlib import Path
root=Path(sys.argv[1]); plan=json.loads((root/'.runtime/sp04-plan.json').read_text()); results={}
for kind in (('install','upgrade') if sys.argv[3]=='all' else ('upgrade',)):
    logfile=root/'.runtime'/f'sp04-{kind}.log';log=logfile.read_text()
    matches=re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests',log)
    if not matches: raise SystemExit('Missing actual Odoo test summary: '+str(logfile))
    failed,errors,total=map(int,matches[-1])
    if failed or errors or total==0: raise SystemExit('Failed or empty Odoo run: '+str(logfile))
    missing=[name for name in plan['test_modules'] if not re.search(r'odoo\.tests\.stats: '+re.escape(name)+r': \d+ tests',log)]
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
    raise SystemExit('Addon sources changed during the SP04 validation run; freeze source and rerun.')
(root/'.runtime/sp04-validation.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
PY
