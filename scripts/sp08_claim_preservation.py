#!/usr/bin/env python3
"""Verify exact released SP08 calculation sources upgrading to claim lifecycle.

Only disposable fixture databases are allowed. Real independent approvals,
calculation snapshots, source IDs and physical clocks must survive unchanged.
"""
import argparse
from datetime import date, datetime, timezone
from hashlib import sha1
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import uuid

from sp08_preservation import FIELDS, closure, fingerprint

ROOT = Path(__file__).resolve().parents[1]
BASELINE = '0fa37e3209d2564047fc7572c7ce22a6cde746bd'
TREE = '0a4b52491f3f204d1660d695e3527bcf3dda6d6d'
SOURCE = 'faec1186c58a6744ccb225889f6876cbbdea036ff011e3cbb13afe17d1f2a361'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def extract(destination):
    assert git('rev-parse', BASELINE + '^{tree}').decode().strip() == TREE
    destination.mkdir(parents=True, exist_ok=False)
    count = 0
    for entry in git('ls-tree', '-r', '-z', BASELINE, '--', 'custom_addons').split(b'\0'):
        if not entry:
            continue
        metadata, name = entry.split(b'\t', 1)
        mode, kind, identifier = metadata.decode().split()
        path = PurePosixPath(name.decode())
        assert kind == 'blob' and mode in ('100644', '100755')
        assert not path.is_absolute() and '..' not in path.parts and path.parts[0] == 'custom_addons'
        data = git('cat-file', 'blob', identifier)
        assert sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() == identifier
        target = destination.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        count += 1
    addons = destination / 'custom_addons'
    modules = closure(addons)
    assert len(modules) == 19 and 'mg_laytime_claims' in modules
    assert fingerprint(addons, modules) == SOURCE
    return addons, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--mode', choices=('run', 'capture', 'verify'), default='run')
    parser.add_argument('--baseline-addons', type=Path)
    args = parser.parse_args()
    if not args.database.startswith('mg_mms_sp08_test_preservation_'):
        parser.error('Use a NEW mg_mms_sp08_test_preservation_* database.')
    runtime = ROOT / '.runtime'
    runtime.mkdir(exist_ok=True)
    report = runtime / 'sp08-claim-preservation.json'
    state_file = runtime / 'sp08-claim-preservation-state.json'
    private = runtime / 'sp08-ui-fixture.json'
    if args.mode == 'run':
        import psycopg2
        with psycopg2.connect(host=os.environ.get('MG_DB_HOST', '127.0.0.1'),
                port=os.environ.get('MG_DB_PORT', '55432'), user=os.environ.get('MG_DB_USER', 'mg_test'),
                dbname='postgres') as conn:
            conn.set_session(readonly=True)
            with conn.cursor() as cr:
                cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (args.database,))
                if cr.fetchone():
                    raise RuntimeError('Refusing to reuse an existing preservation database.')
        if private.exists():
            raise RuntimeError('Retire the previous laytime UI fixture before preservation.')
        old_addons, count = extract(runtime / ('sp08-release-' + uuid.uuid4().hex[:10]))
        modules = closure(ROOT / 'custom_addons')
        source = fingerprint(ROOT / 'custom_addons', modules)
        result = {'passed': False, 'database': args.database, 'baseline_commit': BASELINE,
            'baseline_tree': TREE, 'baseline_maritime_source_sha256': SOURCE,
            'verified_git_blobs': count, 'custom_source_sha256_before': source,
            'started_at_utc': datetime.now(timezone.utc).isoformat(),
            'scope': 'Exact released SP08 custom add-ons, actual native calculation/review, current Odoo19 common runtime; no Enterprise/UAT claim.'}
        report.write_text(json.dumps(result, indent=2) + '\n')
        env = dict(os.environ, MG_DB_NAME=args.database)
        def run(command):
            subprocess.run(command, cwd=ROOT, env=env, check=True)
        command = [sys.executable, str(Path(__file__).resolve()), '--database', args.database]
        try:
            run(['bash', 'scripts/runtime_odoo.sh', '--addons-path=' + str(ROOT / 'addons') + ',' + str(old_addons),
                '-i', 'mg_maritime_suite', '--without-demo=True', '--no-http', '--stop-after-init',
                '--logfile=' + str(runtime / 'sp08-claim-preservation-baseline-install.log')])
            run([sys.executable, 'scripts/sp08_ui_seed.py', '--database', args.database,
                '--baseline-addons', str(old_addons), '--review-statements',
                '--output', str(runtime / 'sp08-claim-preservation-fixture')])
            run(command + ['--mode', 'capture', '--baseline-addons', str(old_addons)])
            run(['bash', 'scripts/runtime_odoo.sh', '-u', ','.join(modules), '--without-demo=True',
                '--no-http', '--stop-after-init',
                '--logfile=' + str(runtime / 'sp08-claim-preservation-current-upgrade.log')])
            run(command + ['--mode', 'verify'])
            assert fingerprint(ROOT / 'custom_addons', modules) == source
            result.update(json.loads(report.read_text()), custom_source_sha256=source, passed=True)
        except Exception as error:
            result.update(error=type(error).__name__ + ': ' + str(error), passed=False)
            raise
        finally:
            if private.exists():
                try:
                    run([sys.executable, 'scripts/sp08_ui_seed.py', '--cleanup', '--database', args.database,
                        '--output', str(runtime / 'sp08-claim-preservation-fixture')])
                    result['synthetic_company_and_users_archived_credentials_removed'] = True
                except Exception:
                    result['passed'] = False
                    result['cleanup_error'] = 'Synthetic fixture cleanup did not complete.'
            result['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
            report.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
        return

    sys.path.insert(0, str(ROOT))
    import odoo.init
    from odoo import api, SUPERUSER_ID
    from odoo.exceptions import AccessError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    addons = args.baseline_addons or ROOT / 'custom_addons'
    config.parse_config(['--addons-path', f'{ROOT}/addons,{addons}', '--data-dir', str(runtime / 'odoo'),
        '--no-http', '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    fixture = json.loads(private.read_text())
    assert fixture['database'] == args.database
    fields = dict(FIELDS)
    with Registry(args.database).cursor() as cr:
        env = api.Environment(cr, SUPERUSER_ID, {'allowed_company_ids': [fixture['company']], 'lang': False})
        cases = env['mg.laytime.case'].browse([case['statement'] for case in fixture['cases']])
        fields.update({
            'mg.laytime.case': sorted(cases._approval_material_fields() | {
                'name', 'voyage_id', 'fixture_id', 'vessel_id', 'captured_vessel_ids', 'state', 'sealed',
                'revision', 'previous_id', 'calculation_id', 'approval_request_id', 'approval_snapshot',
                'approval_snapshot_hash', 'approval_valid', 'approval_revision', 'approval_content_revision',
                'demurrage_amount', 'despatch_amount'}),
            'mg.laytime.operation': ['case_id', 'port_call_id', 'operation', 'reference',
                'nor_event_id', 'start_event_id', 'end_event_id', 'allowed_hours'],
            'mg.laytime.result': ['case_id', 'company_id', 'currency_id', 'input_hash', 'output_hash',
                'input_snapshot', 'output_snapshot', 'actor_id', 'calculated_at', 'demurrage_amount', 'despatch_amount']})
        requests = cases.approval_request_id | cases.fixture_id.approval_request_id
        refs = {'mg.laytime.case': cases.ids, 'mg.laytime.operation': cases.operation_ids.ids,
            'mg.laytime.result': cases.calculation_id.ids, 'mg.voyage': cases.voyage_id.ids,
            'mg.charter.fixture': cases.fixture_id.ids, 'mg.approval.request': requests.ids,
            'mg.approval.decision': requests.decision_ids.ids}
        def serial(value):
            if isinstance(value, (datetime, date)):
                return value.isoformat()
            return value
        def capture():
            result = {}
            for model, ids in refs.items():
                result[model] = []
                for record in env[model].browse(ids).sorted('id'):
                    row = {'id': record.id}
                    for name in sorted(set(fields[model]) | {'create_uid', 'create_date', 'write_uid', 'write_date'}):
                        field = record._fields[name]
                        value = record[name]
                        row[name] = value.id if field.type == 'many2one' else (
                            sorted(value.ids) if field.type in ('one2many', 'many2many') else serial(value))
                    result[model].append(row)
            return result
        for case in cases:
            case.with_user(case.create_uid)._require_approved()
            assert case.sealed and case.state == 'approved' and case.demurrage_amount == 200
        snapshot = capture()
        if args.mode == 'capture':
            assert 'mg.maritime.claim' not in env
            state_file.write_text(json.dumps({'refs': refs, 'snapshot': snapshot}, indent=2) + '\n')
            state_file.chmod(0o600)
            cr.rollback()
            return
        before = json.loads(state_file.read_text())
        assert before['refs'] == refs and before['snapshot'] == snapshot, 'Released SP08 source or authority changed across upgrade.'
        assert env['mg.maritime.claim'].search_count([('company_id', '=', fixture['company'])]) == 0
        assert env['account.move'].search_count([('company_id', '=', fixture['company'])]) == 0
        for case in cases:
            actor = case.with_user(case.create_uid)
            try:
                with cr.savepoint():
                    actor.write({'demurrage_rate': 1})
            except (AccessError, UserError):
                pass
            else:
                raise AssertionError('Previously sealed case became mutable after upgrade.')
            try:
                with cr.savepoint():
                    actor.calculation_id.write({'demurrage_amount': 1})
            except AccessError:
                pass
            else:
                raise AssertionError('Previously immutable calculation became mutable after upgrade.')
        result = json.loads(report.read_text())
        result.update(passed=True, original_ids_values_clocks_and_approval_preserved=True,
            four_original_reviewed_calculations_preserved=True, old_snapshots_remain_immutable=True,
            no_claims_or_accounting_fabricated=True)
        report.write_text(json.dumps(result, indent=2) + '\n')
        cr.rollback()


if __name__ == '__main__':
    main()
