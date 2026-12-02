#!/usr/bin/env python3
"""Exercise a genuine SP01-source to SP02 upgrade in a NEW disposable database.

Install addons extracted from the prior source release, commit an independently
approved voyage already in progress and legacy public/token evidence, upgrade
with current sources, then verify preservation and controlled reapproval. This
is development evidence, not Enterprise/Odoo.sh or production migration acceptance.
"""
from __future__ import annotations

import argparse
import ast
import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'mg.vessel': ['name', 'code', 'company_id', 'vessel_type_id', 'owner_id', 'dwt', 'operational_state'],
    'mg.voyage': ['name', 'company_id', 'vessel_id', 'origin_id', 'destination_id',
        'planned_start', 'planned_end', 'actual_start', 'actual_end', 'state', 'amount',
        'currency_id', 'partner_id', 'approval_policy_id', 'approval_revision', 'approval_valid',
        'approval_deadline', 'approval_approver_ids', 'approval_vote_user_ids', 'approval_quorum'],
    'mg.voyage.leg': ['voyage_id', 'company_id', 'origin_id', 'destination_id',
        'planned_start', 'planned_end', 'distance_nm'],
    'mg.voyage.cargo': ['voyage_id', 'company_id', 'shipment_id', 'description', 'weight_tonnes', 'volume_m3'],
    'mg.location': ['name', 'code', 'company_id', 'country_id', 'kind'],
    'mg.shipment': ['name', 'company_id', 'partner_id', 'origin_id', 'destination_id', 'reference', 'state'],
    'mg.vessel.history': ['vessel_id', 'company_id', 'recorded_at', 'user_id', 'operational_state'],
    'ir.attachment': ['name', 'res_model', 'res_id', 'company_id', 'public', 'access_token', 'checksum', 'file_size'],
}


def extract_baseline(archive_path, destination):
    digest = sha256(archive_path.read_bytes()).hexdigest()
    checksum_file = archive_path.with_suffix('.zip.sha256')
    if not checksum_file.is_file() or checksum_file.read_text().split()[0] != digest:
        raise RuntimeError('Prior SP01 source archive checksum must match its release checksum file.')
    destination.mkdir(parents=True, exist_ok=False)
    count = 0
    with zipfile.ZipFile(archive_path) as archive:
        if archive.testzip():
            raise RuntimeError('Corrupt SP01 source archive.')
        checksums = json.loads(archive.read('SHA256SUMS.json'))
        for item in archive.infolist():
            path = PurePosixPath(item.filename)
            if item.is_dir() or not path.parts or path.parts[0] != 'custom_addons':
                continue
            if path.is_absolute() or '..' in path.parts:
                raise RuntimeError('Unsafe source archive path: ' + item.filename)
            content = archive.read(item)
            if checksums.get(item.filename) != sha256(content).hexdigest():
                raise RuntimeError('SP01 source checksum mismatch: ' + item.filename)
            target = destination.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            count += 1
    if not (destination / 'custom_addons/mg_maritime_suite/__manifest__.py').is_file():
        raise RuntimeError('SP01 native maritime suite sources are missing.')
    return {'archive_sha256': digest, 'verified_source_files': count}


def current_closure():
    manifests = {path.parent.name: ast.literal_eval(path.read_text())
                 for path in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    ordered, seen, active = [], set(), set()
    def visit(name):
        if name in active:
            raise RuntimeError('Circular addon dependency: ' + name)
        if name in seen or name not in manifests:
            return
        active.add(name)
        for dependency in manifests[name].get('depends', []):
            visit(dependency)
        active.remove(name)
        seen.add(name)
        ordered.append(name)
    visit('mg_maritime_suite')
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('run', 'seed', 'verify'), default='run')
    parser.add_argument('--database')
    parser.add_argument('--baseline-archive', type=Path, default=ROOT / 'dist/mg-mms19-sp00-sp01.zip')
    parser.add_argument('--baseline-addons', type=Path)
    parser.add_argument('--state', type=Path, default=ROOT / '.runtime/sp02-preservation-state.json')
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/sp02-preservation.json')
    args = parser.parse_args()
    database = args.database or ('mg_mms_sp02_preservation_test_' + uuid.uuid4().hex[:10])
    if not database.startswith('mg_mms_sp02_preservation_test_'):
        parser.error('Only a NEW disposable mg_mms_sp02_preservation_test_* database is supported.')
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if args.mode == 'run':
        import psycopg2
        connection = psycopg2.connect(host=os.environ.get('MG_DB_HOST', '127.0.0.1'),
            port=os.environ.get('MG_DB_PORT', '55432'), user=os.environ.get('MG_DB_USER', 'mg_test'), dbname='postgres')
        connection.set_session(readonly=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,))
            exists = cursor.fetchone() is not None
        connection.rollback()
        connection.close()
        if exists:
            raise RuntimeError('Refusing to reuse an existing database for a clean SP01-source installation.')
        baseline = ROOT / '.runtime' / ('sp01-baseline-' + uuid.uuid4().hex[:10])
        source = extract_baseline(args.baseline_archive, baseline)
        taskenv = dict(os.environ, MG_DB_NAME=database)
        self_command = [sys.executable, str(Path(__file__).resolve()), '--database', database,
            '--state', str(args.state), '--report', str(args.report)]
        commands = [
            ('old_source_install', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
                '--addons-path=' + str(ROOT / 'addons') + ',' + str(baseline / 'custom_addons'),
                '-i', 'mg_maritime_suite', '--without-demo=True', '--stop-after-init', '--no-http',
                '--http-port=18191', '--logfile=' + str(ROOT / '.runtime/sp02-preservation-sp01-install.log')]),
            ('seed', self_command + ['--mode', 'seed', '--baseline-addons', str(baseline / 'custom_addons')]),
            ('current_source_upgrade', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
                '-i', 'mg_maritime_security,mg_maritime_audit', '-u', ','.join(current_closure()),
                '--without-demo=True', '--stop-after-init', '--no-http', '--http-port=18191',
                '--logfile=' + str(ROOT / '.runtime/sp02-preservation-sp02-upgrade.log')]),
            ('verify', self_command + ['--mode', 'verify']),
        ]
        phase = 'prepare'
        try:
            for phase, command in commands:
                subprocess.run(command, cwd=ROOT, env=taskenv, check=True)
            report = json.loads(args.report.read_text())
            report.update(source, old_source_addons_path=str(baseline / 'custom_addons'))
            args.report.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
            return 0
        except Exception as exc:
            report = {'passed': False, 'database': database, 'phase': phase,
                'error': f'{type(exc).__name__}: {exc}', **source}
            args.report.write_text(json.dumps(report, indent=2) + '\n')
            raise

    if args.mode == 'seed' and (not args.baseline_addons or not args.baseline_addons.is_dir()):
        parser.error('Seed requires the verified extracted prior-release addon directory.')
    addons = args.baseline_addons if args.mode == 'seed' else ROOT / 'custom_addons'
    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa: F401
    from odoo import api, Command, SUPERUSER_ID
    from odoo.exceptions import AccessError, MissingError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{addons}',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'), '--db_user', os.environ.get('MG_DB_USER', 'mg_test'),
        '--database', database, '--no-http'])
    registry = Registry(database)
    with registry.cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
        def capture(refs):
            return {model: json.loads(json.dumps(env[model].browse(ids).read(FIELDS[model]), default=str))
                    for model, ids in refs.items()}
        if args.mode == 'seed':
            if 'mg.approval.request' in env or 'approval_request_id' in env['mg.voyage']._fields:
                raise RuntimeError('The seed process must use genuine SP01 source, without SP02 approval models.')
            token = uuid.uuid4().hex[:10]
            company = env['res.company'].create({'name': 'SP02 UPGRADE FIXTURE ' + token})
            env = api.Environment(cursor, SUPERUSER_ID, dict(env.context, allowed_company_ids=company.ids))
            operator_group = env.ref('mg_maritime_governance.group_maritime_operator')
            users = env['res.users'].create([
                {'name': 'SP02 upgrade ' + role + ' ' + token, 'login': 'sp02_upgrade_' + role + '_' + token,
                 'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                 'group_ids': [Command.set(operator_group.ids)]} for role in ('approver', 'officer', 'outsider')])
            country = env['res.country'].search([], limit=1)
            partner = env['res.partner'].create({'name': 'SP02 upgrade beneficiary ' + token, 'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'SP02 upgrade type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'SP02 old-source vessel ' + token, 'code': 'SP02-UP-' + token,
                'company_id': company.id, 'vessel_type_id': vessel_type.id, 'owner_id': partner.id, 'dwt': 1234})
            vessel.write({'operational_state': 'available'})
            locations = env['mg.location'].create([
                {'name': 'SP02 upgrade ' + suffix + ' ' + token, 'code': 'SP02-UP-' + suffix + '-' + token,
                 'country_id': country.id, 'company_id': company.id, 'kind': 'port'} for suffix in ('O', 'D')])
            shipment = env['mg.shipment'].create({'partner_id': partner.id, 'company_id': company.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id, 'reference': 'SP02-UP-' + token})
            start = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=30)
            voyage = env['mg.voyage'].create({'name': 'SP02-OLD-' + token, 'company_id': company.id,
                'partner_id': partner.id, 'amount': 100, 'vessel_id': vessel.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id,
                'planned_start': start, 'planned_end': start + timedelta(days=2)})
            leg = env['mg.voyage.leg'].create({'voyage_id': voyage.id, 'origin_id': locations[0].id,
                'destination_id': locations[1].id, 'planned_start': start, 'planned_end': start + timedelta(days=2),
                'distance_nm': 240})
            cargo = env['mg.voyage.cargo'].create({'voyage_id': voyage.id, 'shipment_id': shipment.id,
                'description': 'Committed old-source general cargo fixture', 'weight_tonnes': 10, 'volume_m3': 20})
            policy = env['mg.approval.policy'].create({'name': 'SP02 retained policy ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
                'minimum_amount': 0, 'approver_ids': [Command.set(users[0].ids)], 'quorum': 1})
            voyage.action_submit()
            voyage.with_user(users[0]).action_approve()
            voyage.action_ready()
            voyage.action_start()
            voyage._require_approved()
            if voyage.state != 'in_progress' or not voyage.actual_start:
                raise AssertionError('Old-source workflow did not actually start the approved voyage.')
            content = b'SP02 genuine old-release public token evidence ' + token.encode()
            attachment = env['ir.attachment'].create({'name': 'SP02 old-source evidence ' + token + '.txt',
                'datas': base64.b64encode(content), 'res_model': 'mg.vessel', 'res_id': vessel.id,
                'company_id': company.id, 'public': True})
            access_token = attachment.generate_access_token()[0]
            limited_token = attachment._get_raw_access_token()
            # Demonstrate this is a real pre-upgrade exposure, not a forged flag.
            public = env.ref('base.public_user')
            old_public_record = env['ir.binary'].with_user(public)._find_record(
                res_id=attachment.id, res_model='ir.attachment', field='raw', access_token=limited_token)
            if old_public_record.raw != content:
                raise AssertionError('Expected actual old-source token access to the public fixture bytes.')
            refs = {'mg.vessel': vessel.ids, 'mg.voyage': voyage.ids, 'mg.voyage.leg': leg.ids,
                'mg.voyage.cargo': cargo.ids, 'mg.location': locations.ids, 'mg.shipment': shipment.ids,
                'mg.vessel.history': vessel.history_ids.ids, 'ir.attachment': attachment.ids}
            external = env['ir.model.data'].create({'module': 'sp02_upgrade_fixture',
                'name': 'vessel_' + token, 'model': 'mg.vessel', 'res_id': vessel.id, 'noupdate': True})
            state = {'database': database, 'company_id': company.id, 'users': users.ids, 'refs': refs,
                'before': capture(refs), 'vessel_id': vessel.id, 'voyage_id': voyage.id, 'policy_id': policy.id,
                'attachment_id': attachment.id, 'content_sha256': sha256(content).hexdigest(),
                'legacy_access_token': access_token, 'legacy_limited_token': limited_token,
                'xml_id': external.complete_name, 'old_source_approval_valid': True,
                'old_public_token_access_demonstrated': True,
                'prepared_at_utc': datetime.now(timezone.utc).isoformat()}
            cursor.commit()
            args.state.write_text(json.dumps(state, indent=2) + '\n')
            args.state.chmod(0o600)
            print(json.dumps({'seeded_from_old_sources': True, 'database': database, 'state': str(args.state)}))
            return 0

        state = json.loads(args.state.read_text())
        if state['database'] != database:
            raise RuntimeError('Preservation state belongs to a different database.')
        env = api.Environment(cursor, SUPERUSER_ID, dict(env.context, allowed_company_ids=[state['company_id']]))
        if capture(state['refs']) != state['before']:
            raise AssertionError('Stored IDs, operational fields, old approval evidence or attachment metadata changed on upgrade.')
        if env.ref(state['xml_id']).id != state['vessel_id']:
            raise AssertionError('Existing XMLID no longer resolves to its original vessel.')
        voyage = env['mg.voyage'].browse(state['voyage_id'])
        if voyage.approval_request_id or voyage.approval_snapshot or voyage.approval_snapshot_hash:
            raise AssertionError('Upgrade fabricated a historical approval snapshot.')
        try:
            voyage._require_approved()
        except UserError:
            pass
        else:
            raise AssertionError('Retained legacy approval must fail closed until fresh reapproval.')
        attachment = env['ir.attachment'].browse(state['attachment_id'])
        if sha256(attachment.raw).hexdigest() != state['content_sha256']:
            raise AssertionError('Original stored attachment bytes were not preserved.')
        users = env['res.users'].browse(state['users'])
        users[1].write({'group_ids': [Command.link(env.ref('mg_maritime_governance.group_governance_officer').id)]})
        users[2].write({'group_ids': [Command.link(env.ref('mg_maritime_security.group_vessel_restricted').id)]})
        for actor in (users[2], env.ref('base.public_user')):
            actor_env = api.Environment(cursor, actor.id, {'allowed_company_ids': [state['company_id']]})
            for token in (None, state['legacy_access_token'], state['legacy_limited_token']):
                try:
                    with cursor.savepoint():
                        actor_env['ir.binary']._find_record(res_model='ir.attachment',
                            res_id=attachment.id, field='raw', access_token=token)
                except (AccessError, MissingError):
                    pass
                else:
                    raise AssertionError('An unauthorized actor retrieved legacy public/token evidence after upgrade.')
        original_actual_start, original_revision = voyage.actual_start, voyage.approval_revision
        voyage.with_user(users[1]).action_request_reapproval()
        if voyage.state != 'in_progress' or voyage.actual_start != original_actual_start:
            raise AssertionError('Reapproval incorrectly replanned the already executing voyage.')
        if voyage.approval_request_id.status != 'pending' or voyage.approval_valid:
            raise AssertionError('A fresh independent pending request is required.')
        voyage.with_user(users[0]).action_approve()
        voyage._require_approved()
        if voyage.state != 'in_progress' or voyage.actual_start != original_actual_start:
            raise AssertionError('Fresh approval did not retain actual operation state and start.')
        if voyage.approval_revision != original_revision + 1 or voyage.approval_resume_state:
            raise AssertionError('Fresh approval must advance revision and clear its resume marker.')
        decisions = voyage.approval_request_id.decision_ids
        if len(decisions) != 1 or decisions.actor_id != users[0]:
            raise AssertionError('The fresh approval must record its independent actual actor.')
        cursor.commit()
        report = {'passed': True, 'database': database,
            'completed_at_utc': datetime.now(timezone.utc).isoformat(),
            'scope': 'Actual SP01 release sources upgraded to current SP02 in a disposable Community19 fixture database',
            'old_source_approval_valid': state['old_source_approval_valid'],
            'old_public_token_access_demonstrated': state['old_public_token_access_demonstrated'],
            'models_and_ids': state['refs'], 'external_id_preserved': state['xml_id'],
            'existing_values_and_legacy_approval_preserved': True, 'no_fabricated_historical_snapshot': True,
            'legacy_approval_requires_fresh_reapproval': True, 'in_progress_state_and_actual_start_preserved': True,
            'fresh_independent_reapproval_valid': True, 'legacy_public_and_both_token_paths_denied': True,
            'authorized_attachment_bytes_preserved': True, 'fixture_database_retained': True,
            'enterprise_odoo_sh_and_production_migration_acceptance': 'Blocked — separate environment and owner acceptance required'}
        args.report.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
