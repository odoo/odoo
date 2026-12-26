#!/usr/bin/env python3
"""Run the actual SP08 closure through native clean installation and upgrade.

Use --profile mixed for retained logistics/land regression. This refuses an
existing database in clean mode, records executed modules and binds results to
unchanged addon bytes. Enterprise/Odoo.sh and owner UAT are separate gates.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

from sp06_package import mixed_addon_closure, source_fingerprint
from sp06_preservation import closure

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--profile', choices=('maritime', 'mixed'), default='maritime')
    parser.add_argument('--mode', choices=('all', 'upgrade'), default='all')
    parser.add_argument('--http-port', type=int, default=18147)
    args = parser.parse_args()
    if not re.fullmatch(r'mg_mms_sp08_test_[a-zA-Z0-9_]+', args.database):
        parser.error('Use a disposable mg_mms_sp08_test_* database.')
    import psycopg2
    with psycopg2.connect(host=os.environ.get('MG_DB_HOST', '127.0.0.1'),
            port=os.environ.get('MG_DB_PORT', '55432'), user=os.environ.get('MG_DB_USER', 'mg_test'),
            dbname='postgres') as connection:
        connection.set_session(readonly=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1 FROM pg_database WHERE datname=%s', (args.database,))
            exists = cursor.fetchone() is not None
    if args.mode == 'all' and exists:
        raise SystemExit('Clean installation requires a NEW disposable database.')
    if args.mode == 'upgrade' and not exists:
        raise SystemExit('Upgrade requires an existing disposable test database.')
    maritime = sorted(closure(ROOT / 'custom_addons'))
    if not {'mg_laytime_claims', 'mg_port_agency', 'mg_maritime_documents', 'mg_general_cargo'} <= set(maritime):
        raise SystemExit('The actual suite must install laytime, ports, documents and retained general cargo.')
    modules = sorted(mixed_addon_closure()) if args.profile == 'mixed' else maritime
    tests = [module for module in modules if list((ROOT / 'custom_addons' / module / 'tests').glob('test_*.py'))]
    if not tests:
        raise SystemExit('No executable native tests were selected.')
    source = source_fingerprint(modules)
    output = ROOT / ('.runtime/sp08-' + args.profile + '-validation.json')
    result = {'passed': False, 'database': args.database, 'profile': args.profile,
        'maritime_modules': maritime, 'custom_modules': modules, 'test_modules': tests,
        'custom_source_sha256_before': source, 'started_at_utc': datetime.now(timezone.utc).isoformat(),
        'edition': 'Actual Community19 common code; Enterprise/Odoo.sh and owner UAT are separate gates', 'runs': {}}
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n')
    try:
        for mode in (('install', 'upgrade') if args.mode == 'all' else ('upgrade',)):
            log = ROOT / ('.runtime/sp08-' + args.profile + '-' + mode + '.log')
            log.write_text('')
            selection = ['-i', 'mg_maritime_suite' + (',mg_logistics_suite' if args.profile == 'mixed' else '')]
            if mode == 'upgrade':
                selection = ['-u', ','.join(modules)]
            command = ['bash', str(ROOT / 'scripts/runtime_odoo.sh'), *selection,
                '--without-demo=True', '--test-enable', '--test-tags', ','.join('/' + module for module in tests),
                '--http-interface=127.0.0.1', '--http-port=' + str(args.http_port), '--no-http',
                '--stop-after-init', '--logfile=' + str(log)]
            completed = subprocess.run(command, cwd=ROOT, env=dict(os.environ, MG_DB_NAME=args.database))
            text = log.read_text()
            summaries = re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests', text)
            if not summaries:
                raise RuntimeError('The native test summary is missing: ' + mode)
            failed, errors, methods = map(int, summaries[-1])
            missing = [module for module in tests if not re.search(
                r'odoo\.tests\.stats: ' + re.escape(module) + r': [1-9]\d* tests', text)]
            result['runs'][mode] = {'failed': failed, 'errors': errors, 'methods': methods,
                'missing_test_modules': missing, 'exit_code': completed.returncode,
                'log': str(log.relative_to(ROOT))}
            if completed.returncode or failed or errors or not methods or missing:
                raise RuntimeError('Native installation/upgrade tests failed: ' + mode)
        if source_fingerprint(modules) != source:
            raise RuntimeError('Addon sources changed during native validation; repeat on frozen source.')
        result['passed'] = True
    except Exception as error:
        result['error'] = type(error).__name__ + ': ' + str(error)
        raise
    finally:
        result.update(custom_source_sha256=source_fingerprint(modules),
            completed_at_utc=datetime.now(timezone.utc).isoformat())
        output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
