#!/usr/bin/env python3
"""Rehearse a genuine SP02-release to SP03 upgrade in a NEW fixture database.

The old addons are extracted only after release and per-file checksum validation.
A real SP02 workflow creates an independently approved, executing voyage with
immutable evidence plus a private vessel certificate attachment. Current sources
are then installed/upgraded and all captured identities, values and bytes checked.
This is Community19 development evidence, not production migration acceptance.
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
    'mg.vessel': ['name', 'code', 'company_id', 'vessel_type_id', 'owner_id',
        'operator_id', 'technical_manager_id', 'commercial_manager_id', 'mmsi',
        'dwt', 'operational_state', 'beneficial_owner_id', 'ism_company_id',
        'technical_condition', 'technical_reference'],
    'mg.vessel.history': ['vessel_id', 'company_id', 'recorded_at', 'user_id',
        'owner_id', 'operator_id', 'technical_manager_id', 'commercial_manager_id',
        'flag_id', 'operational_state'],
    'mg.vessel.certificate': ['vessel_id', 'company_id', 'certificate_type_id',
        'reference', 'issuer_id', 'valid_from', 'valid_until', 'attachment_ids'],
    'mg.voyage': ['name', 'company_id', 'vessel_id', 'origin_id', 'destination_id',
        'planned_start', 'planned_end', 'actual_start', 'actual_end', 'state',
        'amount', 'currency_id', 'partner_id', 'approval_policy_id', 'approval_revision',
        'approval_valid', 'approval_deadline', 'approval_approver_ids',
        'approval_vote_user_ids', 'approval_quorum', 'approval_request_id',
        'approval_snapshot', 'approval_snapshot_hash'],
    'mg.voyage.leg': ['voyage_id', 'company_id', 'origin_id', 'destination_id',
        'planned_start', 'planned_end', 'distance_nm'],
    'mg.voyage.cargo': ['voyage_id', 'company_id', 'shipment_id', 'description',
        'weight_tonnes', 'volume_m3'],
    'mg.location': ['name', 'code', 'company_id', 'country_id', 'kind'],
    'mg.shipment': ['name', 'company_id', 'partner_id', 'origin_id', 'destination_id',
        'reference', 'state'],
    'mg.approval.request': ['source_model', 'source_id', 'source_vessel_id', 'company_id',
        'revision', 'requested_by_id', 'beneficiary_id', 'policy_id', 'policy_revision',
        'snapshot', 'snapshot_hash', 'policy_snapshot', 'policy_hash', 'route', 'quorum',
        'mode', 'amount_company', 'effective_amount', 'deadline', 'status'],
    'mg.approval.decision': ['request_id', 'company_id', 'principal_id', 'actor_id',
        'delegation_id', 'delegation_snapshot', 'decision'],
    'ir.attachment': ['name', 'res_model', 'res_id', 'company_id', 'public',
        'access_token', 'checksum', 'file_size', 'mimetype'],
}


def extract_baseline(archive_path, destination):
    digest = sha256(archive_path.read_bytes()).hexdigest()
    checksum_file = archive_path.with_suffix('.zip.sha256')
    if not checksum_file.is_file() or checksum_file.read_text().split()[0] != digest:
        raise RuntimeError('Prior SP02 source archive must match its release checksum file.')
    destination.mkdir(parents=True, exist_ok=False)
    count = 0
    with zipfile.ZipFile(archive_path) as archive:
        if archive.testzip() or len(archive.namelist()) != len(set(archive.namelist())):
            raise RuntimeError('Prior SP02 source archive is corrupt or contains duplicate paths.')
        checksums = json.loads(archive.read('SHA256SUMS.json'))
        for item in archive.infolist():
            path = PurePosixPath(item.filename)
            if item.is_dir() or not path.parts or path.parts[0] != 'custom_addons':
                continue
            if path.is_absolute() or '..' in path.parts:
                raise RuntimeError('Unsafe prior-source archive path: ' + item.filename)
            content = archive.read(item)
            if checksums.get(item.filename) != sha256(content).hexdigest():
                raise RuntimeError('Prior-source checksum mismatch: ' + item.filename)
            target = destination.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            count += 1
    addons = destination / 'custom_addons'
    suite = addons / 'mg_maritime_suite/__manifest__.py'
    if not suite.is_file() or ast.literal_eval(suite.read_text()).get('version') != '19.0.2.0.0':
        raise RuntimeError('The previous archive is not the released SP02 maritime suite.')
    if (addons / 'mg_vessel_management').exists():
        raise RuntimeError('The baseline must precede the new SP03 management addon.')
    return {'baseline_archive_sha256': digest, 'verified_old_custom_source_files': count}


def current_closure():
    manifests = {path.parent.name: ast.literal_eval(path.read_text())
        for path in (ROOT / 'custom_addons').glob('*/__manifest__.py')}
    ordered, seen, visiting = [], set(), set()
    def visit(name):
        if name in visiting:
            raise RuntimeError('Circular custom dependency: ' + name)
        if name in seen:
            return
        if name not in manifests:
            if name.startswith('mg_'):
                raise RuntimeError('Missing custom dependency: ' + name)
            return
        visiting.add(name)
        for dependency in manifests[name].get('depends', []):
            visit(dependency)
        visiting.remove(name)
        seen.add(name)
        ordered.append(name)
    visit('mg_maritime_suite')
    if 'mg_vessel_management' not in seen:
        raise RuntimeError('The current suite must actually install the SP03 management addon.')
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('run', 'seed', 'verify'), default='run')
    parser.add_argument('--database')
    parser.add_argument('--baseline-archive', type=Path, default=ROOT / 'dist/mg-mms19-sp02.zip')
    parser.add_argument('--baseline-addons', type=Path)
    parser.add_argument('--state', type=Path, default=ROOT / '.runtime/sp03-preservation-state.json')
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/sp03-preservation.json')
    args = parser.parse_args()
    database = args.database or ('mg_mms_sp03_preservation_test_' + uuid.uuid4().hex[:10])
    if not database.startswith('mg_mms_sp03_preservation_test_'):
        parser.error('Only a NEW disposable mg_mms_sp03_preservation_test_* database is supported.')
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if args.mode == 'run':
        import psycopg2
        connection = psycopg2.connect(host=os.environ.get('MG_DB_HOST', '127.0.0.1'),
            port=os.environ.get('MG_DB_PORT', '55432'),
            user=os.environ.get('MG_DB_USER', 'mg_test'), dbname='postgres')
        connection.set_session(readonly=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,))
            exists = cursor.fetchone() is not None
        connection.rollback()
        connection.close()
        if exists:
            raise RuntimeError('Refusing to reuse an existing database for the old-source installation.')
        baseline = ROOT / '.runtime' / ('sp02-baseline-' + uuid.uuid4().hex[:10])
        source = extract_baseline(args.baseline_archive, baseline)
        modules = current_closure()
        taskenv = dict(os.environ, MG_DB_NAME=database)
        self_command = [sys.executable, str(Path(__file__).resolve()), '--database', database,
            '--state', str(args.state), '--report', str(args.report)]
        commands = [
            ('old_source_install', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
                '--addons-path=' + str(ROOT / 'addons') + ',' + str(baseline / 'custom_addons'),
                '-i', 'mg_maritime_suite', '--without-demo=True', '--stop-after-init', '--no-http',
                '--http-port=18193', '--logfile=' + str(ROOT / '.runtime/sp03-preservation-sp02-install.log')]),
            ('seed', self_command + ['--mode', 'seed', '--baseline-addons', str(baseline / 'custom_addons')]),
            ('current_source_upgrade', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
                '-i', 'mg_vessel_management', '-u', ','.join(modules), '--without-demo=True',
                '--stop-after-init', '--no-http', '--http-port=18193',
                '--logfile=' + str(ROOT / '.runtime/sp03-preservation-sp03-upgrade.log')]),
            ('verify', self_command + ['--mode', 'verify']),
        ]
        phase = 'prepare'
        try:
            for phase, command in commands:
                subprocess.run(command, cwd=ROOT, env=taskenv, check=True)
            result = json.loads(args.report.read_text())
            result.update(source, old_source_addons_path=str(baseline / 'custom_addons'))
            args.report.write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result, indent=2))
            return 0
        except Exception as exc:
            args.report.write_text(json.dumps({'passed': False, 'database': database,
                'phase': phase, 'error': f'{type(exc).__name__}: {exc}', **source}, indent=2) + '\n')
            raise

    if args.mode == 'seed' and (not args.baseline_addons or not args.baseline_addons.is_dir()):
        parser.error('Seed requires the verified extracted SP02 addon directory.')
    addons = args.baseline_addons if args.mode == 'seed' else ROOT / 'custom_addons'
    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa: F401
    from odoo import api, Command, SUPERUSER_ID, fields
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{addons}',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'), '--db_user', os.environ.get('MG_DB_USER', 'mg_test'),
        '--database', database, '--no-http'])
    with Registry(database).cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
        def capture(refs):
            return {model: json.loads(json.dumps(env[model].browse(ids).read(FIELDS[model]), default=str))
                for model, ids in refs.items()}
        if args.mode == 'seed':
            if 'mg.vessel.agreement' in env or 'mg.approval.request' not in env:
                raise RuntimeError('Seed must use genuine SP02 source with its immutable approvals but no SP03 contract model.')
            token = uuid.uuid4().hex[:10]
            company = env['res.company'].create({'name': 'SP03 PRIOR RELEASE UPGRADE FIXTURE ' + token})
            env = api.Environment(cursor, SUPERUSER_ID, dict(env.context, allowed_company_ids=company.ids))
            group = env.ref('mg_maritime_governance.group_maritime_operator')
            approver = env['res.users'].create({'name': 'SP03 prior release approver ' + token,
                'login': 'sp03_upgrade_approver_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(group.ids)]})
            partner = env['res.partner'].create({'name': 'SP03 retained legal owner ' + token,
                'company_id': company.id})
            certificate_type = env['mg.marine.certificate.type'].create({
                'name': 'SP03 preserved certificate type ' + token, 'code': 'SP03-UP-CERT-' + token,
                'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'SP03 preserved vessel type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False,
                'certificate_type_ids': [Command.set(certificate_type.ids)]})
            vessel = env['mg.vessel'].create({'name': 'SP03 genuine SP02 vessel ' + token,
                'code': 'SP03-UP-' + token, 'company_id': company.id, 'vessel_type_id': vessel_type.id,
                'owner_id': partner.id, 'mmsi': '123456789', 'dwt': 1234})
            vessel.write({'operational_state': 'available', 'operator_id': partner.id})
            certificate = env['mg.vessel.certificate'].create({'company_id': company.id,
                'vessel_id': vessel.id, 'certificate_type_id': certificate_type.id,
                'reference': 'SP03-PRESERVED-' + token, 'issuer_id': partner.id,
                'valid_from': fields.Date.today() - timedelta(days=30),
                'valid_until': fields.Date.today() + timedelta(days=365)})
            content = b'SP03 private SP02 certificate evidence ' + token.encode()
            attachment = env['ir.attachment'].create({'name': 'SP03 retained private certificate ' + token + '.txt',
                'company_id': company.id, 'res_model': certificate._name, 'res_id': certificate.id,
                'datas': base64.b64encode(content)})
            certificate.write({'attachment_ids': [Command.link(attachment.id)]})
            country = env['res.country'].search([], limit=1)
            locations = env['mg.location'].create([{'name': 'SP03 retained port ' + suffix + ' ' + token,
                'code': 'SP03-UP-' + suffix + '-' + token, 'company_id': company.id,
                'country_id': country.id, 'kind': 'port'} for suffix in ('O', 'D')])
            shipment = env['mg.shipment'].create({'company_id': company.id, 'partner_id': partner.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id,
                'reference': 'SP03-UP-' + token})
            start = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=30)
            voyage = env['mg.voyage'].create({'name': 'SP03-RETAINED-' + token,
                'company_id': company.id, 'partner_id': partner.id, 'vessel_id': vessel.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id, 'amount': 100,
                'planned_start': start, 'planned_end': start + timedelta(days=2)})
            leg = env['mg.voyage.leg'].create({'voyage_id': voyage.id, 'company_id': company.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id,
                'planned_start': start, 'planned_end': start + timedelta(days=2), 'distance_nm': 240})
            cargo = env['mg.voyage.cargo'].create({'voyage_id': voyage.id, 'company_id': company.id,
                'shipment_id': shipment.id, 'description': 'SP03 retained genuine general cargo',
                'weight_tonnes': 10, 'volume_m3': 20})
            env['mg.approval.policy'].create({'name': 'SP03 retained explicit SP02 policy ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
                'minimum_amount': 0, 'approver_ids': [Command.set(approver.ids)], 'quorum': 1})
            voyage.action_submit()
            voyage.with_user(approver).action_approve()
            voyage.action_ready()
            voyage.action_start()
            voyage._require_approved()
            request = voyage.approval_request_id
            if voyage.state != 'in_progress' or not voyage.actual_start or len(request.decision_ids) != 1:
                raise AssertionError('The original SP02 source did not create genuine approved execution evidence.')
            refs = {'mg.vessel': vessel.ids, 'mg.vessel.history': vessel.history_ids.ids,
                'mg.vessel.certificate': certificate.ids, 'ir.attachment': attachment.ids,
                'mg.voyage': voyage.ids, 'mg.voyage.leg': leg.ids, 'mg.voyage.cargo': cargo.ids,
                'mg.location': locations.ids, 'mg.shipment': shipment.ids,
                'mg.approval.request': request.ids, 'mg.approval.decision': request.decision_ids.ids}
            external = env['ir.model.data'].create({'module': 'sp03_upgrade_fixture',
                'name': 'vessel_' + token, 'model': 'mg.vessel', 'res_id': vessel.id, 'noupdate': True})
            state = {'database': database, 'company_id': company.id, 'refs': refs, 'before': capture(refs),
                'vessel_id': vessel.id, 'voyage_id': voyage.id, 'request_id': request.id,
                'attachment_id': attachment.id, 'content_sha256': sha256(content).hexdigest(),
                'xml_id': external.complete_name, 'prepared_at_utc': datetime.now(timezone.utc).isoformat()}
            cursor.commit()
            args.state.write_text(json.dumps(state, indent=2) + '\n')
            args.state.chmod(0o600)
            print(json.dumps({'seeded_genuine_sp02_workflow': True, 'database': database}))
            return 0

        state = json.loads(args.state.read_text())
        if state['database'] != database:
            raise RuntimeError('The preserved snapshot belongs to another database.')
        env = api.Environment(cursor, SUPERUSER_ID, dict(env.context, allowed_company_ids=[state['company_id']]))
        if capture(state['refs']) != state['before']:
            raise AssertionError('Stored source IDs, historical values, immutable approval evidence or certificate metadata changed.')
        vessel = env['mg.vessel'].browse(state['vessel_id'])
        voyage = env['mg.voyage'].browse(state['voyage_id'])
        if env.ref(state['xml_id']) != vessel:
            raise AssertionError('The old vessel XML ID no longer resolves to its original record.')
        voyage._require_approved()
        if voyage.state != 'in_progress' or not voyage.actual_start or voyage.approval_request_id.id != state['request_id']:
            raise AssertionError('The already executing voyage or original approval relationship changed.')
        attachment = env['ir.attachment'].browse(state['attachment_id'])
        if sha256(attachment.raw).hexdigest() != state['content_sha256']:
            raise AssertionError('The private certificate evidence bytes changed on upgrade.')
        if attachment.public or attachment.access_token:
            raise AssertionError('Private certificate evidence was published or tokenized by the upgrade.')
        if env['mg.vessel.agreement'].search_count([('company_id', '=', state['company_id'])]):
            raise AssertionError('The upgrade fabricated a management contract for an existing vessel.')
        if vessel.agreement_count or vessel.agreement_ids or vessel.voyage_count != 1 or vessel.cargo_allocation_count != 1:
            raise AssertionError('Vessel360 does not reflect the actual preserved source operations.')
        for method in ('action_voyages', 'action_cargo_allocations', 'action_agreements', 'action_operating_history'):
            action = getattr(vessel, method)()
            if action.get('type') != 'ir.actions.act_window' or not action.get('views') or not action.get('domain'):
                raise AssertionError('The new Vessel360 native action is not usable: ' + method)
        installed = env['ir.module.module'].search([('name', '=', 'mg_vessel_management')]).state
        if installed != 'installed':
            raise AssertionError('The new management addon was not actually installed.')
        result = {'passed': True, 'database': database,
            'completed_at_utc': datetime.now(timezone.utc).isoformat(),
            'scope': 'Genuine released SP02 addons upgraded to SP03 in an isolated Community19 fixture database',
            'models_and_ids': state['refs'], 'external_id_preserved': state['xml_id'],
            'original_values_and_record_ids_preserved': True,
            'original_request_snapshot_policy_hash_votes_preserved': True,
            'in_progress_and_actual_start_preserved': True,
            'private_certificate_reference_metadata_and_bytes_preserved': True,
            'no_fabricated_management_agreement': True, 'vessel360_actual_counts_and_native_actions_verified': True,
            'fixture_database_retained': True,
            'enterprise_odoo_sh_and_production_acceptance': 'Blocked — separately licensed environment and owner UAT required'}
        args.report.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
