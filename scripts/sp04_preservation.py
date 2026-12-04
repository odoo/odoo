#!/usr/bin/env python3
"""Rehearse a genuine SP03-release to SP04 upgrade in a NEW fixture database.

The old addons are extracted from the exact reviewed SP03 Git commit and every
source blob identity is checked before use. Genuine SP03 workflows create an
independently approved executing voyage, an activated agreement with frozen
binary evidence, and a private vessel certificate attachment. Current sources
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
        'mg_vessel_agreement_id', 'snapshot', 'snapshot_hash', 'policy_snapshot', 'policy_hash', 'route', 'quorum',
        'mode', 'amount_company', 'effective_amount', 'deadline', 'status'],
    'mg.approval.decision': ['request_id', 'company_id', 'principal_id', 'actor_id',
        'delegation_id', 'delegation_snapshot', 'decision'],
    'mg.vessel.agreement': ['name', 'reference', 'company_id', 'version_number',
        'previous_version_id', 'agreement_type', 'vessel_ids', 'effective_from', 'effective_until',
        'amendment_reason', 'party_ids', 'responsibility_ids', 'activated_by_id', 'activated_at',
        'superseded_on', 'amendment_revision', 'state', 'amount', 'currency_id', 'partner_id',
        'approval_policy_id', 'approval_revision', 'approval_content_revision', 'approval_valid',
        'approval_deadline', 'approval_approver_ids', 'approval_vote_user_ids', 'approval_quorum',
        'approval_request_id', 'approval_snapshot', 'approval_snapshot_hash'],
    'mg.vessel.agreement.party': ['agreement_id', 'company_id', 'vessel_id', 'role', 'partner_id'],
    'mg.vessel.responsibility': ['agreement_id', 'company_id', 'vessel_id', 'cost_category_id',
        'responsible_partner_id', 'cost_bearer_id', 'payer_id', 'revenue_beneficiary_id',
        'rebillable', 'rebill_to_id'],
    'ir.attachment': ['name', 'res_model', 'res_id', 'company_id', 'public',
        'access_token', 'checksum', 'file_size', 'mimetype', 'mg_agreement_evidence_frozen'],
}


BASELINE_COMMIT = '2f978faea8a416e33243b7718bb4fc32678dcc78'


def extract_baseline(commit, destination):
    """Extract exact reviewed SP03 Git objects, validating every blob identity."""
    if commit != BASELINE_COMMIT:
        raise RuntimeError('This rehearsal accepts only the reviewed SP03 release commit.')
    resolved = subprocess.check_output(['git', 'rev-parse', '--verify', commit + '^{commit}'],
        cwd=ROOT, text=True).strip()
    if resolved != BASELINE_COMMIT:
        raise RuntimeError('The reviewed baseline commit is not available in this checkout.')
    tree = subprocess.check_output(['git', 'rev-parse', commit + '^{tree}'], cwd=ROOT, text=True).strip()
    entries = subprocess.check_output(['git', 'ls-tree', '-r', '-z', commit, '--', 'custom_addons'], cwd=ROOT)
    destination.mkdir(parents=True, exist_ok=False)
    fingerprint = sha256()
    count = 0
    for entry in entries.split(b'\0'):
        if not entry:
            continue
        metadata, raw_path = entry.split(b'\t', 1)
        mode, kind, object_id = metadata.decode('ascii').split()
        path = PurePosixPath(raw_path.decode('utf-8'))
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise RuntimeError('Only regular reviewed baseline source files may be extracted.')
        if path.is_absolute() or '..' in path.parts or path.parts[0] != 'custom_addons':
            raise RuntimeError('Unsafe reviewed baseline source path: ' + str(path))
        content = subprocess.check_output(['git', 'cat-file', 'blob', object_id], cwd=ROOT)
        from hashlib import sha1
        if sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest() != object_id:
            raise RuntimeError('Reviewed baseline source blob checksum mismatch: ' + str(path))
        target = destination.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        fingerprint.update(str(path).encode() + b'\0' + content + b'\0')
        count += 1
    addons = destination / 'custom_addons'
    manifest = ast.literal_eval((addons / 'mg_maritime_suite/__manifest__.py').read_text())
    if manifest.get('version') != '19.0.3.0.0' or not (addons / 'mg_vessel_management').is_dir():
        raise RuntimeError('The reviewed baseline is not the SP03 maritime suite with management agreements.')
    if (addons / 'mg_chartering').exists() or (addons / 'mg_voyage_estimation').exists():
        raise RuntimeError('The baseline must precede the new SP04 commercial addons.')
    return {'baseline_commit': resolved, 'baseline_tree': tree,
        'baseline_custom_source_sha256': fingerprint.hexdigest(),
        'verified_old_custom_source_files': count}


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
    if not {'mg_chartering', 'mg_voyage_estimation'} <= seen:
        raise RuntimeError('The current suite must actually install both SP04 commercial addons.')
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('run', 'seed', 'verify'), default='run')
    parser.add_argument('--database')
    parser.add_argument('--baseline-commit', default=BASELINE_COMMIT)
    parser.add_argument('--baseline-addons', type=Path)
    parser.add_argument('--state', type=Path, default=ROOT / '.runtime/sp04-preservation-state.json')
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/sp04-preservation.json')
    args = parser.parse_args()
    database = args.database or ('mg_mms_sp04_preservation_test_' + uuid.uuid4().hex[:10])
    if not database.startswith('mg_mms_sp04_preservation_test_'):
        parser.error('Only a NEW disposable mg_mms_sp04_preservation_test_* database is supported.')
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
        baseline = ROOT / '.runtime' / ('sp03-baseline-' + uuid.uuid4().hex[:10])
        source = extract_baseline(args.baseline_commit, baseline)
        modules = current_closure()
        taskenv = dict(os.environ, MG_DB_NAME=database)
        self_command = [sys.executable, str(Path(__file__).resolve()), '--database', database,
            '--state', str(args.state), '--report', str(args.report)]
        commands = [
            ('old_source_install', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
                '--addons-path=' + str(ROOT / 'addons') + ',' + str(baseline / 'custom_addons'),
                '-i', 'mg_maritime_suite', '--without-demo=True', '--stop-after-init', '--no-http',
                '--http-port=18194', '--logfile=' + str(ROOT / '.runtime/sp04-preservation-sp03-install.log')]),
            ('seed', self_command + ['--mode', 'seed', '--baseline-addons', str(baseline / 'custom_addons')]),
            ('current_source_upgrade', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'),
                '-i', 'mg_chartering,mg_voyage_estimation', '-u', ','.join(modules), '--without-demo=True',
                '--stop-after-init', '--no-http', '--http-port=18194',
                '--logfile=' + str(ROOT / '.runtime/sp04-preservation-sp04-upgrade.log')]),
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
        parser.error('Seed requires the verified extracted SP03 addon directory.')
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
            if ('mg.vessel.agreement' not in env or 'mg.approval.request' not in env
                    or 'mg.charter.fixture' in env or 'mg.voyage.estimate' in env):
                raise RuntimeError('Seed must use genuine SP03 source with agreements and immutable approvals before SP04 commercial addons.')
            token = uuid.uuid4().hex[:10]
            company = env['res.company'].create({'name': 'SP04 PRIOR RELEASE UPGRADE FIXTURE ' + token})
            env = api.Environment(cursor, SUPERUSER_ID, dict(env.context, allowed_company_ids=company.ids))
            group = env.ref('mg_maritime_governance.group_maritime_operator')
            approver = env['res.users'].create({'name': 'SP04 prior release approver ' + token,
                'login': 'sp04_upgrade_approver_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(group.ids)]})
            partner = env['res.partner'].create({'name': 'SP04 retained legal owner ' + token,
                'company_id': company.id})
            certificate_type = env['mg.marine.certificate.type'].create({
                'name': 'SP04 preserved certificate type ' + token, 'code': 'SP04-UP-CERT-' + token,
                'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'SP04 preserved vessel type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False,
                'certificate_type_ids': [Command.set(certificate_type.ids)]})
            vessel = env['mg.vessel'].create({'name': 'SP04 genuine SP03 vessel ' + token,
                'code': 'SP04-UP-' + token, 'company_id': company.id, 'vessel_type_id': vessel_type.id,
                'owner_id': partner.id, 'mmsi': '123456789', 'dwt': 1234})
            vessel.write({'operational_state': 'available', 'operator_id': partner.id})
            certificate = env['mg.vessel.certificate'].create({'company_id': company.id,
                'vessel_id': vessel.id, 'certificate_type_id': certificate_type.id,
                'reference': 'SP04-PRESERVED-' + token, 'issuer_id': partner.id,
                'valid_from': fields.Date.today() - timedelta(days=30),
                'valid_until': fields.Date.today() + timedelta(days=365)})
            content = b'SP04 private SP03 certificate evidence ' + token.encode()
            attachment = env['ir.attachment'].create({'name': 'SP04 retained private certificate ' + token + '.txt',
                'company_id': company.id, 'res_model': certificate._name, 'res_id': certificate.id,
                'datas': base64.b64encode(content)})
            certificate.write({'attachment_ids': [Command.link(attachment.id)]})
            country = env['res.country'].search([], limit=1)
            locations = env['mg.location'].create([{'name': 'SP04 retained port ' + suffix + ' ' + token,
                'code': 'SP04-UP-' + suffix + '-' + token, 'company_id': company.id,
                'country_id': country.id, 'kind': 'port'} for suffix in ('O', 'D')])
            shipment = env['mg.shipment'].create({'company_id': company.id, 'partner_id': partner.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id,
                'reference': 'SP04-UP-' + token})
            start = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=30)
            voyage = env['mg.voyage'].create({'name': 'SP04-RETAINED-' + token,
                'company_id': company.id, 'partner_id': partner.id, 'vessel_id': vessel.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id, 'amount': 100,
                'planned_start': start, 'planned_end': start + timedelta(days=2)})
            leg = env['mg.voyage.leg'].create({'voyage_id': voyage.id, 'company_id': company.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id,
                'planned_start': start, 'planned_end': start + timedelta(days=2), 'distance_nm': 240})
            cargo = env['mg.voyage.cargo'].create({'voyage_id': voyage.id, 'company_id': company.id,
                'shipment_id': shipment.id, 'description': 'SP04 retained genuine general cargo',
                'weight_tonnes': 10, 'volume_m3': 20})
            env['mg.approval.policy'].create({'name': 'SP04 retained explicit SP03 policy ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
                'minimum_amount': 0, 'approver_ids': [Command.set(approver.ids)], 'quorum': 1})
            voyage.action_submit()
            voyage.with_user(approver).action_approve()
            voyage.action_ready()
            voyage.action_start()
            voyage._require_approved()
            request = voyage.approval_request_id
            category = env['mg.reference.type'].create({'name': 'SP04 preserved cost category ' + token,
                'code': 'SP04-UP-COST-' + token, 'kind': 'cost', 'company_id': company.id})
            agreement = env['mg.vessel.agreement'].create({'reference': 'SP04-UP-AG-' + token,
                'company_id': company.id, 'partner_id': partner.id, 'amount': 100,
                'currency_id': company.currency_id.id, 'agreement_type': 'managed',
                'vessel_ids': [Command.set(vessel.ids)],
                'effective_from': fields.Date.today() - timedelta(days=30),
                'effective_until': fields.Date.today() + timedelta(days=365)})
            parties = env['mg.vessel.agreement.party'].create({'agreement_id': agreement.id,
                'company_id': company.id, 'vessel_id': vessel.id, 'role': 'legal_owner',
                'partner_id': partner.id})
            responsibility = env['mg.vessel.responsibility'].create({'agreement_id': agreement.id,
                'company_id': company.id, 'vessel_id': vessel.id, 'cost_category_id': category.id,
                'responsible_partner_id': partner.id, 'cost_bearer_id': partner.id,
                'payer_id': partner.id, 'revenue_beneficiary_id': partner.id, 'rebillable': False})
            agreement_content = b'SP04 retained approved SP03 agreement evidence ' + token.encode()
            agreement_attachment = env['ir.attachment'].create({'name': 'SP04 retained SP03 contract ' + token + '.txt',
                'company_id': company.id, 'res_model': agreement._name, 'res_id': agreement.id,
                'datas': base64.b64encode(agreement_content)})
            env['mg.approval.policy'].create({'name': 'SP04 retained explicit SP03 contract policy ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.vessel.agreement'),
                'minimum_amount': 0, 'approver_ids': [Command.set(approver.ids)], 'quorum': 1})
            agreement.action_submit()
            agreement.with_user(approver).action_approve()
            agreement.action_activate()
            agreement._require_approved()
            agreement_request = agreement.approval_request_id
            if (agreement.state != 'active' or not agreement.activated_at
                    or not agreement_attachment.mg_agreement_evidence_frozen
                    or len(agreement_request.decision_ids) != 1):
                raise AssertionError('The original SP03 source did not create an activated independently approved contract with frozen bytes.')
            if voyage.state != 'in_progress' or not voyage.actual_start or len(request.decision_ids) != 1:
                raise AssertionError('The original SP03 source did not create genuine approved execution evidence.')
            refs = {'mg.vessel': vessel.ids, 'mg.vessel.history': vessel.history_ids.ids,
                'mg.vessel.certificate': certificate.ids, 'ir.attachment': (attachment | agreement_attachment).ids,
                'mg.voyage': voyage.ids, 'mg.voyage.leg': leg.ids, 'mg.voyage.cargo': cargo.ids,
                'mg.location': locations.ids, 'mg.shipment': shipment.ids,
                'mg.vessel.agreement': agreement.ids, 'mg.vessel.agreement.party': parties.ids,
                'mg.vessel.responsibility': responsibility.ids,
                'mg.approval.request': (request | agreement_request).ids,
                'mg.approval.decision': (request.decision_ids | agreement_request.decision_ids).ids}
            external = env['ir.model.data'].create({'module': 'sp04_upgrade_fixture',
                'name': 'vessel_' + token, 'model': 'mg.vessel', 'res_id': vessel.id, 'noupdate': True})
            state = {'database': database, 'company_id': company.id, 'refs': refs, 'before': capture(refs),
                'vessel_id': vessel.id, 'voyage_id': voyage.id, 'request_id': request.id,
                'attachment_id': attachment.id, 'content_sha256': sha256(content).hexdigest(),
                'agreement_id': agreement.id, 'agreement_request_id': agreement_request.id,
                'agreement_attachment_id': agreement_attachment.id,
                'agreement_content_sha256': sha256(agreement_content).hexdigest(),
                'xml_id': external.complete_name, 'prepared_at_utc': datetime.now(timezone.utc).isoformat()}
            cursor.commit()
            args.state.write_text(json.dumps(state, indent=2) + '\n')
            args.state.chmod(0o600)
            print(json.dumps({'seeded_genuine_sp03_workflow': True, 'database': database}))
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
        agreement = env['mg.vessel.agreement'].browse(state['agreement_id'])
        agreement._require_approved()
        if (agreement.state != 'active' or not agreement.activated_at
                or agreement.approval_request_id.id != state['agreement_request_id']):
            raise AssertionError('The activated contract or immutable approval binding changed.')
        contract_attachment = env['ir.attachment'].browse(state['agreement_attachment_id'])
        if (sha256(contract_attachment.raw).hexdigest() != state['agreement_content_sha256']
                or not contract_attachment.mg_agreement_evidence_frozen
                or contract_attachment.public or contract_attachment.access_token):
            raise AssertionError('Frozen contract evidence bytes, freeze marker or private binding changed.')
        if env['mg.charter.fixture'].search_count([('company_id', '=', state['company_id'])]):
            raise AssertionError('The upgrade fabricated a commercial fixture for an existing vessel or contract.')
        if env['mg.voyage.estimate'].search_count([('company_id', '=', state['company_id'])]):
            raise AssertionError('The upgrade fabricated an original estimate for an existing operation.')
        if (vessel.agreement_count != 1 or vessel.agreement_ids != agreement
                or vessel.voyage_count != 1 or vessel.cargo_allocation_count != 1):
            raise AssertionError('Vessel360 no longer reflects preserved contracts and operations.')
        for method in ('action_voyages', 'action_cargo_allocations', 'action_agreements', 'action_operating_history'):
            action = getattr(vessel, method)()
            if action.get('type') != 'ir.actions.act_window' or not action.get('views') or not action.get('domain'):
                raise AssertionError('The preserved Vessel360 native action is not usable: ' + method)
        for addon in ('mg_chartering', 'mg_voyage_estimation'):
            installed = env['ir.module.module'].search([('name', '=', addon)]).state
            if installed != 'installed':
                raise AssertionError('The new SP04 commercial addon was not actually installed: ' + addon)
        result = {'passed': True, 'database': database,
            'completed_at_utc': datetime.now(timezone.utc).isoformat(),
            'scope': 'Genuine released SP03 addons upgraded to SP04 in an isolated Community19 fixture database',
            'models_and_ids': state['refs'], 'external_id_preserved': state['xml_id'],
            'original_values_and_record_ids_preserved': True,
            'original_request_snapshot_policy_hash_votes_preserved': True,
            'in_progress_and_actual_start_preserved': True,
            'private_certificate_reference_metadata_and_bytes_preserved': True,
            'activated_agreement_parties_responsibilities_and_approval_preserved': True,
            'frozen_private_agreement_evidence_bytes_and_marker_preserved': True,
            'no_fabricated_fixture_or_estimate': True, 'vessel360_actual_counts_and_native_actions_verified': True,
            'fixture_database_retained': True,
            'enterprise_odoo_sh_and_production_acceptance': 'Blocked — separately licensed environment and owner UAT required'}
        args.report.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
