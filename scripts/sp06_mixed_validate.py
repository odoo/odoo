#!/usr/bin/env python3
"""Run every test-bearing addon in both actual suites in a new disposable DB."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

from sp06_package import mixed_addon_closure, source_fingerprint

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--mode', choices=('install', 'upgrade'), default='install')
    args = parser.parse_args()
    if not re.fullmatch(r'mg_mms_sp06_mixed_test_[a-zA-Z0-9_]+', args.database):
        parser.error('Use a new disposable mg_mms_sp06_mixed_test_* database.')
    import psycopg2
    connection = psycopg2.connect(host=os.environ.get('MG_DB_HOST', '127.0.0.1'),
        port=os.environ.get('MG_DB_PORT', '55432'),
        user=os.environ.get('MG_DB_USER', 'mg_test'), dbname='postgres')
    connection.set_session(readonly=True)
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1 FROM pg_database WHERE datname=%s', (args.database,))
        exists = cursor.fetchone() is not None
    connection.rollback()
    connection.close()
    if exists and args.mode == 'install':
        raise SystemExit('Mixed clean validation requires a NEW disposable database.')
    if not exists and args.mode == 'upgrade':
        raise SystemExit('Mixed upgrade requires an existing disposable test database.')
    modules = sorted(mixed_addon_closure())
    tests = [name for name in modules
             if list((ROOT / 'custom_addons' / name / 'tests').glob('test_*.py'))]
    fingerprint = source_fingerprint(modules)
    result_path = ROOT / '.runtime/sp06-mixed-result.json'
    log = ROOT / '.runtime/sp06-mixed-final.log'
    result = {'database': args.database, 'mode': args.mode, 'passed': False,
        'custom_modules': modules, 'test_modules': tests,
        'custom_source_sha256_before': fingerprint,
        'started_at_utc': datetime.now(timezone.utc).isoformat(),
        'edition': 'Community19 common code; Enterprise/Odoo.sh and owner UAT are separate gates'}
    result_path.parent.mkdir(exist_ok=True)
    result_path.write_text(json.dumps(result, indent=2) + '\n')
    log.write_text('')
    selection = ['-i', 'mg_maritime_suite,mg_logistics_suite'] if args.mode == 'install' else ['-u', ','.join(modules)]
    command = ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
        *selection, '--without-demo=True',
        '--test-enable', '--test-tags', ','.join('/' + name for name in tests),
        '--http-interface=127.0.0.1', '--http-port=18135', '--no-http',
        '--stop-after-init', '--logfile=' + str(log)]
    subprocess.run(command, cwd=ROOT, env=dict(os.environ, MG_DB_NAME=args.database), check=True)
    text = log.read_text()
    totals = re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests', text)
    if not totals:
        raise SystemExit('Native Odoo test summary missing.')
    failed, errors, methods = map(int, totals[-1])
    missing = [name for name in tests if not re.search(
        r'odoo\.tests\.stats: ' + re.escape(name) + r': [1-9]\d* tests', text)]
    after = source_fingerprint(modules)
    result.update(failed=failed, errors=errors, methods=methods,
        missing_test_modules=missing, custom_source_sha256=after, log=str(log),
        completed_at_utc=datetime.now(timezone.utc).isoformat())
    result['passed'] = not (failed or errors or missing) and methods > 0 and after == fingerprint
    result_path.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
