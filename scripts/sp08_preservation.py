#!/usr/bin/env python3
"""Rehearse the exact released SP07 sources upgrading to SP08 in a NEW test DB.

The baseline is extracted from checked Git blob objects, not reconstructed from
current classes. Real independent SP07 workflows seed operational evidence. The
upgrade must preserve IDs, live authority, physical clocks, snapshots and bytes.
No production database, provider or financial transaction is involved.
"""
from __future__ import annotations
import argparse
import ast
import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha1, sha256
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
os.environ['PATH'] = str(ROOT / '.venv/bin') + os.pathsep + os.environ.get('PATH', '')
BASELINE_COMMIT = 'a601dc7cc53c9413161aab9c1cb1a0c2eb089abf'
BASELINE_TREE = '4f6f77f8ec0cf2f4c39a05317096a946fb1c3e1c'
BASELINE_ALL_SOURCE_SHA256 = '68c2209ed614641b1da8f9b475402bee8adb0ae3d9f95cae5b84fbff434c5be5'
BASELINE_MARITIME_SHA256 = '4b4c78c170bb1f1ca32117744ccb097fe5d653e94556ec3e8761cdb1f36cd0a6'
FIELDS = {
    'mg.vessel': ['name', 'code', 'company_id', 'vessel_type_id', 'dwt', 'operational_state'],
    'mg.shipment': ['name', 'company_id', 'partner_id', 'origin_id', 'destination_id', 'state', 'reference'],
    'mg.shipment.line': ['shipment_id', 'company_id', 'name', 'quantity', 'uom_id', 'gross_weight', 'volume'],
    'mg.voyage': ['name', 'company_id', 'vessel_id', 'voyage_type', 'fixture_id', 'estimate_id',
        'state', 'planned_start', 'planned_end', 'actual_start', 'actual_end', 'amount', 'currency_id',
        'approval_revision', 'approval_request_id', 'approval_snapshot', 'approval_snapshot_hash', 'approval_valid',
        'mg_operations_revision', 'leg_ids', 'cargo_ids', 'port_call_ids', 'readiness_ids', 'budget_ids', 'forecast_ids'],
    'mg.voyage.cargo': ['voyage_id', 'company_id', 'shipment_id', 'description', 'weight_tonnes', 'volume_m3'],
    'mg.voyage.leg': ['voyage_id', 'company_id', 'origin_id', 'destination_id', 'planned_start', 'planned_end',
        'distance_nm', 'state', 'actual_start', 'actual_end'],
    'mg.voyage.port.call': ['voyage_id', 'company_id', 'port_id', 'sequence', 'planned_start', 'planned_end',
        'state', 'actual_arrival', 'actual_departure', 'terminal_name'],
    'mg.voyage.noon.report': ['voyage_id', 'company_id', 'report_type', 'reported_at', 'issued_at',
        'received_at', 'recorded_at', 'position_reported', 'latitude', 'longitude', 'distance_nm', 'sailing_hours',
        'fuel_consumed_tonnes', 'remaining_on_board_tonnes', 'remarks', 'source_uuid', 'payload_digest',
        'state', 'revision_number', 'previous_report_id', 'filed_at', 'filed_by_id', 'filed_evidence'],
    'mg.voyage.readiness': ['voyage_id', 'vessel_id', 'company_id', 'actor_id', 'recorded_at', 'stage',
        'result', 'snapshot', 'snapshot_hash'],
    'mg.voyage.budget': ['voyage_id', 'vessel_id', 'company_id', 'actor_id', 'recorded_at', 'version_number',
        'source_estimate_id', 'source_request_id', 'snapshot', 'snapshot_hash', 'estimated_revenue', 'estimated_cost'],
    'mg.voyage.forecast': ['voyage_id', 'vessel_id', 'company_id', 'actor_id', 'recorded_at', 'version_number',
        'source_estimate_id', 'source_request_id', 'snapshot', 'snapshot_hash', 'estimated_revenue', 'estimated_cost'],
    'sale.order': ['name', 'company_id', 'partner_id', 'state', 'amount_total', 'order_line', 'mg_charter_fixture_id'],
    'sale.order.line': ['order_id', 'product_id', 'product_uom_qty', 'price_unit', 'price_total'],
    'mg.charter.fixture': ['name', 'company_id', 'vessel_ids', 'sale_order_id', 'state', 'fixed_at', 'fixed_by_id',
        'amount', 'currency_id', 'approval_request_id', 'approval_snapshot', 'approval_snapshot_hash', 'approval_valid'],
    'mg.voyage.estimate': ['name', 'company_id', 'fixture_id', 'vessel_id', 'state', 'estimate_kind',
        'voyage_revenue', 'total_expenses', 'operating_result', 'tce', 'approval_request_id',
        'approval_snapshot', 'approval_snapshot_hash', 'approval_valid'],
    'mg.approval.request': ['source_model', 'source_id', 'company_id', 'requested_by_id', 'revision',
        'snapshot', 'snapshot_hash', 'policy_snapshot', 'policy_hash', 'status', 'decision_ids'],
    'mg.approval.decision': ['request_id', 'company_id', 'actor_id', 'principal_id', 'decision', 'create_date'],
    'ir.attachment': ['name', 'res_model', 'res_id', 'company_id', 'checksum', 'file_size', 'public', 'access_token'],
}


FIELDS['mg.shipment'] += ['maritime_cargo', 'stowage_plan_reference']
FIELDS['mg.shipment.line'] += ['package_count', 'net_weight_kg']
FIELDS['mg.voyage.cargo'] += ['shipment_line_id', 'hold_id', 'planned_package_count', 'stowage_reference']
FIELDS.update({
    'mg.vessel.hold': ['vessel_id', 'company_id', 'name', 'code', 'maximum_weight_t', 'volume_m3', 'source_reference'],
    'mg.cargo.package': ['shipment_id', 'shipment_line_id', 'company_id', 'reference', 'piece_count', 'gross_weight_kg', 'net_weight_kg', 'volume_m3'],
    'mg.cargo.tally': ['cargo_id', 'voyage_id', 'shipment_id', 'company_id', 'name', 'occurred_at', 'received_at', 'recorded_at', 'state',
        'revision_number', 'previous_id', 'event_type', 'weight_tonnes', 'package_count', 'filed_at', 'filed_by_id', 'snapshot', 'snapshot_hash', 'filed_evidence'],
    'mg.cargo.survey': ['cargo_id', 'company_id', 'name', 'occurred_at', 'received_at', 'recorded_at', 'state', 'revision_number',
        'previous_id', 'survey_type', 'reference', 'description', 'filed_at', 'filed_by_id', 'snapshot', 'snapshot_hash'],
    'mg.shipment.document': ['name', 'shipment_id', 'company_id', 'document_type', 'revision', 'attachment_id'],
})


# Explicit retained SP07 agency/document fields, including real native PDF bytes.
FIELDS['mg.voyage.port.call'] += ['agent_id','mg_agency_revision']
FIELDS['mg.shipment.document'] += ['controlled_document_id']
FIELDS.update({
 'mg.port.agency.appointment':['name','company_id','port_call_id','voyage_id','vessel_id','partner_id','state','sealed','activated_at','activated_by_id','captured_vessel_ids','approval_snapshot','approval_snapshot_hash','approval_request_id'],
 'mg.port.pda':['name','company_id','appointment_id','port_call_id','voyage_id','vessel_id','partner_id','state','sealed','amount','currency_id','contract_reference','line_ids','approval_snapshot','approval_snapshot_hash','approval_request_id'],
 'mg.port.pda.line':['pda_id','description','quantity','unit_price','amount'],
 'mg.maritime.document':['name','revision','type_id','company_id','vessel_id','voyage_id','port_call_id','shipment_id','title','content','state','sealed','artifact_id','artifact_sha256','issued_at','issued_by_id','issue_payload','approval_snapshot','approval_snapshot_hash','approval_request_id'],
})


def closure(addons):
    manifests = {p.parent.name: ast.literal_eval(p.read_text()) for p in addons.glob('*/__manifest__.py')}
    seen, visiting, ordered = set(), set(), []
    def visit(name):
        if name in visiting: raise RuntimeError('Circular custom addon dependency: ' + name)
        if name in seen: return
        if name not in manifests:
            if name.startswith('mg_'): raise RuntimeError('Missing custom dependency: ' + name)
            return
        visiting.add(name)
        for dep in manifests[name].get('depends', []): visit(dep)
        visiting.remove(name); seen.add(name); ordered.append(name)
    visit('mg_maritime_suite')
    return ordered


def fingerprint(addons, modules):
    digest = sha256()
    for module in sorted(modules):
        for p in sorted((addons / module).rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.pyo'):
                digest.update(('custom_addons/' + str(p.relative_to(addons))).encode() + b'\0' + p.read_bytes() + b'\0')
    return digest.hexdigest()


def extract_baseline(destination):
    resolved = subprocess.check_output(['git', 'rev-parse', '--verify', BASELINE_COMMIT + '^{commit}'], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(['git', 'rev-parse', BASELINE_COMMIT + '^{tree}'], cwd=ROOT, text=True).strip()
    if resolved != BASELINE_COMMIT or tree != BASELINE_TREE:
        raise RuntimeError('The exact reviewed SP07 commit/tree is unavailable or changed.')
    entries = subprocess.check_output(['git', 'ls-tree', '-r', '-z', BASELINE_COMMIT, '--', 'custom_addons'], cwd=ROOT)
    destination.mkdir(parents=True, exist_ok=False)
    count = 0
    for entry in entries.split(b'\0'):
        if not entry: continue
        metadata, raw_path = entry.split(b'\t', 1)
        mode, kind, object_id = metadata.decode().split(); path = PurePosixPath(raw_path.decode())
        if kind != 'blob' or mode not in ('100644', '100755') or path.is_absolute() or '..' in path.parts or path.parts[0] != 'custom_addons':
            raise RuntimeError('Unsafe baseline Git object: ' + str(path))
        content = subprocess.check_output(['git', 'cat-file', 'blob', object_id], cwd=ROOT)
        if sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest() != object_id:
            raise RuntimeError('Baseline Git blob verification failed: ' + str(path))
        target = destination.joinpath(*path.parts); target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(content); count += 1
    addons = destination / 'custom_addons'; old_modules = closure(addons)
    all_modules = [p.parent.name for p in addons.glob('*/__manifest__.py')]
    if fingerprint(addons, all_modules) != BASELINE_ALL_SOURCE_SHA256 or fingerprint(addons, old_modules) != BASELINE_MARITIME_SHA256:
        raise RuntimeError('Baseline SP07 addon bytes do not match the released source fingerprints.')
    if len(old_modules) != 18 or 'mg_maritime_documents' not in old_modules or (addons / 'mg_laytime_claims').exists():
        raise RuntimeError('The baseline must be genuine18-addon SP07 before contractual laytime extensions.')
    return {'baseline_commit': resolved, 'baseline_tree': tree, 'baseline_custom_source_sha256': BASELINE_ALL_SOURCE_SHA256,
        'baseline_maritime_source_sha256': BASELINE_MARITIME_SHA256, 'verified_old_custom_source_files': count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('run', 'seed', 'verify'), default='run')
    parser.add_argument('--database'); parser.add_argument('--baseline-addons', type=Path)
    parser.add_argument('--state', type=Path, default=ROOT / '.runtime/sp08-preservation-state.json')
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/sp08-preservation.json')
    args = parser.parse_args(); database = args.database or 'mg_mms_sp08_preservation_test_' + uuid.uuid4().hex[:10]
    if not database.startswith('mg_mms_sp08_preservation_test_'):
        parser.error('Only NEW disposable mg_mms_sp08_preservation_test_* databases are allowed.')
    args.state.parent.mkdir(parents=True, exist_ok=True); args.report.parent.mkdir(parents=True, exist_ok=True)
    if args.mode in ('run', 'verify'):
        args.report.write_text(json.dumps({'passed': False, 'phase': args.mode + '_preflight', 'database': database,
            'baseline_commit': BASELINE_COMMIT, 'started_at_utc': datetime.now(timezone.utc).isoformat()}, indent=2) + '\n')
    if args.mode == 'run':
        import psycopg2
        conn = psycopg2.connect(host=os.environ.get('MG_DB_HOST', '127.0.0.1'), port=os.environ.get('MG_DB_PORT', '55432'),
            user=os.environ.get('MG_DB_USER', 'mg_test'), dbname='postgres'); conn.set_session(readonly=True)
        with conn.cursor() as cr:
            cr.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,)); exists = cr.fetchone() is not None
        conn.rollback(); conn.close()
        if exists: raise RuntimeError('Refusing to reuse an existing database for old-source installation.')
        baseline = ROOT / '.runtime' / ('sp07-baseline-' + uuid.uuid4().hex[:10]); source = extract_baseline(baseline)
        modules = closure(ROOT / 'custom_addons')
        if 'mg_general_cargo' not in modules: raise RuntimeError('The current suite must install real general cargo.')
        source.update(target_custom_modules=modules,
            target_preparation_source_sha256=fingerprint(ROOT / 'custom_addons', modules))
        command = [sys.executable, str(Path(__file__).resolve()), '--database', database, '--state', str(args.state), '--report', str(args.report)]
        commands = [
            ('old_source_install', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'), '--addons-path=' + str(ROOT / 'addons') + ',' + str(baseline / 'custom_addons'),
                '-i', 'mg_maritime_suite', '--without-demo=True', '--no-http', '--stop-after-init', '--logfile=' + str(ROOT / '.runtime/sp08-preservation-sp07-install.log')]),
            ('seed', command + ['--mode', 'seed', '--baseline-addons', str(baseline / 'custom_addons')]),
            ('current_source_upgrade', ['bash', str(ROOT / 'scripts/runtime_odoo.sh'), '-i', 'mg_laytime_claims', '-u', ','.join(modules),
                '--without-demo=True', '--no-http', '--stop-after-init', '--logfile=' + str(ROOT / '.runtime/sp08-preservation-sp08-upgrade.log')]),
            ('verify', command + ['--mode', 'verify']),
        ]
        phase = 'prepare'
        try:
            for name in ('sp07-install', 'sp08-upgrade'): (ROOT / '.runtime' / ('sp08-preservation-' + name + '.log')).write_text('')
            for phase, cmd in commands:
                if phase == 'current_source_upgrade':
                    if closure(ROOT / 'custom_addons') != modules:
                        raise AssertionError('Target module dependencies changed while preparing the old-source fixture.')
                    # The old-source install/seed never loads target addons.
                    # Bind the actual target just before it is first loaded,
                    # and require those exact bytes through upgrade/verification.
                    source['target_custom_source_sha256'] = fingerprint(ROOT / 'custom_addons', modules)
                    source['target_upgrade_started_at_utc'] = datetime.now(timezone.utc).isoformat()
                subprocess.run(cmd, cwd=ROOT, env=dict(os.environ, MG_DB_NAME=database), check=True)
            if fingerprint(ROOT / 'custom_addons', modules) != source['target_custom_source_sha256']:
                raise AssertionError('Current addon sources changed during the preservation rehearsal.')
            result = json.loads(args.report.read_text()); result.update(source)
            args.report.write_text(json.dumps(result, indent=2) + '\n'); print(json.dumps(result, indent=2)); return 0
        except Exception as exc:
            args.report.write_text(json.dumps({'passed': False, 'database': database, 'phase': phase,
                'error': type(exc).__name__ + ': ' + str(exc), **source}, indent=2) + '\n'); raise
    if args.mode == 'seed' and (not args.baseline_addons or not args.baseline_addons.is_dir()):
        parser.error('Seed mode requires the verified extracted SP07 addon directory.')
    addons = args.baseline_addons if args.mode == 'seed' else ROOT / 'custom_addons'
    sys.path.insert(0, str(ROOT)); import odoo.init  # noqa:F401
    from odoo import api, fields, Command, SUPERUSER_ID
    from odoo.exceptions import AccessError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{addons}', '--data-dir', str(ROOT / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'), '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', database])
    with Registry(database).cursor() as cr:
        admin = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
        def normalise_relations(records):
            # X2many IDs represent membership. Native pre-commit caches may
            # retain insertion order while a fresh registry uses model _order.
            # Actual clocks, payload strings and scalar values stay exact.
            for model, rows in records.items():
                relation_names = {name for name in FIELDS[model]
                    if admin[model]._fields[name].type in ('one2many', 'many2many')}
                for row in rows:
                    for name in relation_names:
                        row[name] = sorted(row[name])
            return records
        def capture(refs):
            return normalise_relations({model: json.loads(json.dumps(
                admin[model].browse(ids).read(FIELDS[model]), default=str)) for model, ids in refs.items()})
        if args.mode == 'seed':
            if 'mg.port.pda' not in admin or 'mg.laytime.case' in admin:
                raise RuntimeError('Seed must use genuine released SP07 port/document models before SP08 laytime models.')
            token = uuid.uuid4().hex[:10]; company = admin['res.company'].create({'name': 'SP08 PRIOR SP07 TEST ' + token, 'iap_enrich_auto_done': True})
            ctx = dict(admin.context, allowed_company_ids=company.ids); admin = api.Environment(cr, SUPERUSER_ID, ctx)
            groups = (admin.ref('mg_chartering.group_chartering_manager') | admin.ref('sales_team.group_sale_salesman_all_leads') | admin.ref('mg_vessel_management.group_agreement_manager') | admin.ref('mg_port_agency.group_agency_manager') | admin.ref('mg_port_agency.group_agency_finance') | admin.ref('mg_maritime_documents.group_document_manager'))
            users = admin['res.users'].create([{'name': 'SP08 prior ' + role + ' ' + token, 'login': 'sp08_prior_' + role + '_' + token,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(groups.ids)]} for role in ('maker', 'approver')])
            maker, approver = users; env = api.Environment(cr, maker.id, ctx)
            partner = admin['res.partner'].create({'name': 'SP08 retained customer ' + token, 'company_id': company.id})
            vt = admin['mg.vessel.type'].create({'name': 'SP08 prior cargo vessel type ' + token, 'company_id': company.id, 'block_critical_maintenance': False})
            vessel = admin['mg.vessel'].create({'name': 'SP08 prior SP07 vessel ' + token, 'code': 'SP08-OLD-' + token,
                'company_id': company.id, 'vessel_type_id': vt.id, 'dwt': 1000, 'operational_state': 'available'})
            ports = admin['mg.location'].create([{'name': 'SP08 prior port ' + k + ' ' + token, 'code': 'SP08-OLD-' + k + '-' + token,
                'company_id': company.id, 'country_id': admin.ref('base.tr').id, 'kind': 'port'} for k in ('O', 'D')])
            shipment = env['mg.shipment'].create({'company_id': company.id, 'partner_id': partner.id,
                'origin_id': ports[0].id, 'destination_id': ports[1].id, 'reference': 'SP08-OLD-' + token})
            line = env['mg.shipment.line'].create({'shipment_id': shipment.id, 'name': 'Genuine prior cargo line', 'quantity': 10,
                'uom_id': admin.ref('uom.product_uom_unit').id, 'gross_weight': 10000, 'volume': 20})
            for model in ('mg.voyage', 'mg.charter.fixture', 'mg.voyage.estimate', 'mg.vessel.agreement', 'mg.port.agency.appointment', 'mg.port.pda', 'mg.maritime.document'):
                admin['mg.approval.policy'].create({'name': 'SP08 explicit prior ' + model + ' ' + token, 'company_id': company.id,
                    'model_id': admin['ir.model']._get_id(model), 'minimum_amount': 0, 'quorum': 1, 'approver_ids': [Command.set(approver.ids)]})
            now = fields.Datetime.now(); start = now - timedelta(days=1); end = now + timedelta(days=2)
            voyage = env['mg.voyage'].create({'company_id': company.id, 'partner_id': partner.id, 'vessel_id': vessel.id,
                'voyage_type': 'laden', 'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': start, 'planned_end': end, 'amount': 100, 'currency_id': company.currency_id.id})
            leg = env['mg.voyage.leg'].create({'voyage_id': voyage.id, 'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': start, 'planned_end': end, 'distance_nm': 240})
            cargo = env['mg.voyage.cargo'].create({'voyage_id': voyage.id, 'shipment_id': shipment.id,
                'description': 'Genuine prior SP07 allocation', 'weight_tonnes': 10, 'volume_m3': 20})
            call = env['mg.voyage.port.call'].create({'voyage_id': voyage.id, 'port_id': ports[1].id,
                'planned_start': end - timedelta(hours=2), 'planned_end': end, 'terminal_name': 'Retained prior terminal', 'agent_id': partner.id})
            shipment.write({'maritime_cargo': True, 'stowage_plan_reference': 'Genuine SP07 authorized cargo plan'})
            line.write({'package_count': 10, 'net_weight_kg': 9000})
            hold = env['mg.vessel.hold'].create({'name': 'Genuine SP07 hold', 'code': 'HOLD-' + token,
                'vessel_id': vessel.id, 'maximum_weight_t': 100, 'volume_m3': 100,
                'source_reference': 'Synthetic SP07 technical plan; not actual engineering certification'})
            cargo.write({'shipment_line_id': line.id, 'hold_id': hold.id, 'planned_package_count': 10,
                'stowage_reference': 'Genuine SP07 approved allocation plan'})
            package = env['mg.cargo.package'].create({'shipment_line_id': line.id, 'reference': 'SP07-PACKAGE-' + token,
                'piece_count': 1, 'gross_weight_kg': 1000, 'net_weight_kg': 900, 'volume_m3': 2})
            voyage.action_plan(); voyage.action_submit(); voyage.with_user(approver).action_approve(); voyage.action_ready(); voyage.action_start()
            tally = env['mg.cargo.tally'].create({'cargo_id': cargo.id, 'occurred_at': fields.Datetime.now(),
                'event_type': 'loading', 'weight_tonnes': 5, 'package_count': 5, 'remarks': 'Actual filed SP07 synthetic loading'})
            tally.action_file()
            survey = env['mg.cargo.survey'].create({'cargo_id': cargo.id, 'occurred_at': fields.Datetime.now(),
                'survey_type': 'condition', 'reference': 'Genuine SP07 survey', 'description': 'Genuine prior filed cargo observation'})
            survey.action_file()
            shipment_file = env['ir.attachment'].create({'name': 'Genuine SP07 uploaded manifest', 'raw': b'Original SP07 manifest bytes ' + token.encode(),
                'company_id': company.id, 'res_model': 'mg.shipment', 'res_id': shipment.id})
            legacy_document = env['mg.shipment.document'].create({'shipment_id': shipment.id, 'name': 'SP07-MANIFEST-' + token,
                'document_type': 'manifest', 'revision': 1, 'attachment_id': shipment_file.id})

            leg.action_start(); leg.action_complete(); call.action_arrive(); call.action_depart()
            report = env['mg.voyage.noon.report'].create({'voyage_id': voyage.id, 'report_type': 'noon', 'reported_at': fields.Datetime.now(),
                'position_reported': True, 'latitude': 1.25, 'longitude': 2.5, 'distance_nm': 50, 'sailing_hours': 6,
                'fuel_consumed_tonnes': 1, 'remaining_on_board_tonnes': 40, 'remarks': 'Genuine filed prior SP07 report'})
            content = b'SP08 preserved filed SP07 report bytes ' + token.encode()
            attachment = env['ir.attachment'].create({'name': 'SP08 prior filed report ' + token + '.txt', 'company_id': company.id,
                'res_model': report._name, 'res_id': report.id, 'datas': base64.b64encode(content)})
            report.action_file(); voyage._require_approved()
            product = admin['product.product'].create({'name': 'SP08 prior freight service ' + token, 'type': 'service', 'invoice_policy': 'order', 'taxes_id': [Command.clear()]})
            quote = env['sale.order'].create({'company_id': company.id, 'partner_id': partner.id,
                'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 10, 'price_unit': 50, 'tax_ids': [Command.clear()]})]})
            agreement_category = admin['mg.reference.type'].create({'name': 'Prior agreement cost ' + token,
                'code': 'SP08-OLD-AG-' + token, 'kind': 'cost', 'company_id': company.id})
            agreement = env['mg.vessel.agreement'].create({'name': 'Prior activated agreement ' + token,
                'reference': 'SP08-AG-' + token, 'company_id': company.id, 'partner_id': partner.id,
                'currency_id': company.currency_id.id, 'amount': 100, 'agreement_type': 'managed',
                'vessel_ids': [Command.set(vessel.ids)], 'effective_from': fields.Date.today() - timedelta(days=365),
                'effective_until': fields.Date.today() + timedelta(days=365)})
            env['mg.vessel.agreement.party'].create({'agreement_id': agreement.id, 'company_id': company.id,
                'vessel_id': vessel.id, 'role': 'legal_owner', 'partner_id': partner.id})
            env['mg.vessel.responsibility'].create({'agreement_id': agreement.id, 'company_id': company.id,
                'vessel_id': vessel.id, 'cost_category_id': agreement_category.id, 'responsible_partner_id': partner.id,
                'cost_bearer_id': partner.id, 'payer_id': partner.id, 'revenue_beneficiary_id': partner.id})
            agreement.action_submit(); agreement.with_user(approver).action_approve(); agreement.action_activate()
            fixture = env['mg.charter.fixture'].create({'company_id': company.id, 'sale_order_id': quote.id, 'agreement_id': agreement.id,
                'vessel_ids': [Command.set(vessel.ids)], 'laycan_from': fields.Date.today(), 'laycan_to': fields.Date.today() + timedelta(days=1), 'cargo_tonnes': 10})
            fixture.action_submit(); fixture.with_user(approver).action_approve(); fixture.action_fix()
            category = admin['mg.reference.type'].create({'name': 'SP08 prior voyage cost ' + token, 'code': 'SP08-OLD-COST-' + token, 'kind': 'cost', 'company_id': company.id})
            policy = env['mg.voyage.tce.policy'].create({'name': 'SP08 prior total-days method ' + token, 'company_id': company.id,
                'effective_from': fields.Date.today() - timedelta(days=1),
                'definition': 'Synthetic prior-release total-days method', 'denominator': 'total_days', 'include_bunker': True,
                'cost_category_ids': [Command.set(category.ids)]})
            estimate = env['mg.voyage.estimate'].create({'company_id': company.id, 'currency_id': company.currency_id.id, 'fixture_id': fixture.id,
                'vessel_id': vessel.id, 'tce_policy_id': policy.id, 'estimate_date': fields.Date.today(), 'laden_distance_nm': 240,
                'laden_speed_knots': 10, 'loading_days': 1, 'cargo_tonnes': 10})
            env['mg.voyage.estimate.line'].create([{'estimate_id': estimate.id, 'description': 'Preserved freight', 'line_type': 'revenue',
                'revenue_kind': 'freight', 'quantity_basis': 'tonnes', 'quantity': 1, 'unit_price': 50, 'currency_id': company.currency_id.id},
                {'estimate_id': estimate.id, 'description': 'Preserved port expense', 'line_type': 'voyage_cost', 'cost_category_id': category.id,
                'quantity_basis': 'fixed', 'quantity': 1, 'unit_price': 100, 'currency_id': company.currency_id.id}])
            estimate.action_submit(); estimate.with_user(approver).action_approve(); estimate._require_approved()
            planning = env['mg.voyage'].create({'company_id': company.id, 'vessel_id': vessel.id, 'voyage_type': 'commercial',
                'fixture_id': fixture.id, 'estimate_id': estimate.id, 'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': end + timedelta(days=1), 'planned_end': end + timedelta(days=3), 'amount': 100, 'currency_id': company.currency_id.id})
            budget = env['mg.voyage.budget'].browse(planning.action_capture_budget(estimate.id, 'Genuine prior approved-estimate baseline')['res_id'])
            forecast = env['mg.voyage.forecast'].browse(planning.action_capture_forecast(estimate.id, 'Genuine prior approved-estimate forecast')['res_id'])

            appointment=env['mg.port.agency.appointment'].create({'port_call_id':call.id,'partner_id':partner.id,
                'contract_reference':'Genuine prior SP07 appointment','effective_from':fields.Date.today()})
            appointment.action_submit();appointment.with_user(approver).action_approve();appointment.action_activate()
            pda=env['mg.port.pda'].create({'appointment_id':appointment.id,'contract_reference':'Genuine prior SP07 gross quotation',
                'line_ids':[Command.create({'description':'Prior gross port service','quantity':2,'unit_price':50})]})
            pda.action_submit();pda.with_user(approver).action_approve()
            authority=admin['mg.maritime.document.type'].create({'name':'Genuine prior SP07 issuing authority','code':'OLD-'+token,
                'company_id':company.id,'kind':'manifest','authority_reference':'Synthetic prior authority only',
                'issuer_ids':[Command.set(approver.ids)],'effective_from':fields.Date.today()})
            document=env['mg.maritime.document'].create({'type_id':authority.id,'vessel_id':vessel.id,'voyage_id':voyage.id,
                'port_call_id':call.id,'shipment_id':shipment.id,'title':'Genuine prior SP07 controlled manifest',
                'content':'Approved prior source content '+token})
            document.action_submit();document.with_user(approver).action_approve();document.with_user(approver).action_issue()
            projection=env['mg.shipment.document'].search([('controlled_document_id','=',document.id)])
            assert projection.attachment_id==document.artifact_id

            requests = voyage.approval_request_id | fixture.approval_request_id | estimate.approval_request_id | appointment.approval_request_id | pda.approval_request_id | document.approval_request_id
            refs = {'mg.vessel': vessel.ids, 'mg.shipment': shipment.ids, 'mg.shipment.line': line.ids,
                'mg.voyage': (voyage | planning).ids, 'mg.voyage.cargo': cargo.ids, 'mg.voyage.leg': leg.ids,
                'mg.voyage.port.call': call.ids, 'mg.voyage.noon.report': report.ids,
                'mg.voyage.readiness': voyage.readiness_ids.ids, 'mg.voyage.budget': budget.ids, 'mg.voyage.forecast': forecast.ids,
                'sale.order': quote.ids, 'sale.order.line': quote.order_line.ids, 'mg.charter.fixture': fixture.ids,
                'mg.voyage.estimate': estimate.ids, 'mg.approval.request': requests.ids,
                'mg.approval.decision': requests.decision_ids.ids, 'ir.attachment': (attachment | shipment_file | document.artifact_id).ids,
                'mg.vessel.hold': hold.ids, 'mg.cargo.package': package.ids, 'mg.cargo.tally': tally.ids,
                'mg.cargo.survey': survey.ids, 'mg.shipment.document': (legacy_document | projection).ids,
                'mg.port.agency.appointment':appointment.ids,'mg.port.pda':pda.ids,'mg.port.pda.line':pda.line_ids.ids,'mg.maritime.document':document.ids}
            external = admin['ir.model.data'].create({'module': 'sp08_upgrade_fixture', 'name': 'vessel_' + token, 'model': 'mg.vessel', 'res_id': vessel.id, 'noupdate': True})
            if not voyage.approval_valid or report.state != 'filed' or leg.state != 'completed' or call.state != 'departed':
                raise AssertionError('The prior source did not produce real SP07 execution and filed evidence.')
            state = {'database': database, 'company_id': company.id, 'maker_id': maker.id, 'refs': refs, 'before': capture(refs),
                'vessel_id': vessel.id, 'voyage_id': voyage.id, 'report_id': report.id, 'attachment_id': attachment.id,
                'report_bytes_sha256': sha256(content).hexdigest(), 'xml_id': external.complete_name,
                'legacy_document_id':legacy_document.id,'controlled_document_id':document.id,'controlled_pdf_sha256':sha256(document.artifact_id.raw).hexdigest(),
                'prepared_at_utc': datetime.now(timezone.utc).isoformat()}
            cr.commit(); args.state.write_text(json.dumps(state, indent=2) + '\n'); args.state.chmod(0o600)
            print(json.dumps({'database': database, 'seeded_genuine_sp07_workflows': True})); return 0
        state = json.loads(args.state.read_text())
        if state['database'] != database: raise RuntimeError('Preserved source snapshot belongs to another database.')
        state['before'] = normalise_relations(state['before'])
        after = capture(state['refs'])
        if after != state['before']:
            differences = [{'model': model, 'id': old['id'], 'field': key,
                'before': old[key], 'after': new.get(key)}
                for model in state['before']
                for old, new in zip(state['before'][model], after[model])
                for key in old if old[key] != new.get(key)]
            (ROOT / '.runtime/sp08-preservation-diff.json').write_text(
                json.dumps(differences, indent=2) + '\n')
            raise AssertionError('Source IDs, physical clocks, authority, snapshots or private metadata changed across upgrade.')
        voyage = admin['mg.voyage'].browse(state['voyage_id']); report = admin['mg.voyage.noon.report'].browse(state['report_id'])
        attachment = admin['ir.attachment'].browse(state['attachment_id']); voyage._require_approved()
        if voyage.state != 'in_progress' or not voyage.actual_start or not voyage.approval_valid or report.state != 'filed':
            raise AssertionError('Executing identity, live approval or filed report status changed.')
        if sha256(attachment.raw).hexdigest() != state['report_bytes_sha256'] or attachment.public or attachment.access_token:
            raise AssertionError('Filed private report bytes or private binding changed.')
        actor = api.Environment(cr, state['maker_id'], dict(admin.context, allowed_company_ids=[state['company_id']]))
        try:
            with cr.savepoint(): actor['ir.attachment'].browse(attachment.id).write({'datas': base64.b64encode(b'Forbidden rewrite')})
        except AccessError: pass
        else: raise AssertionError('The upgraded source allowed rewriting previously filed report bytes.')
        if admin.ref(state['xml_id']).id != state['vessel_id']: raise AssertionError('The prior vessel XML ID no longer resolves.')
        for model in ('mg.laytime.case','mg.laytime.result'):
            if admin[model].search_count([('company_id','=',state['company_id'])]):
                raise AssertionError('Upgrade manufactured contractual calculations or claims.')
        legacy_document=admin['mg.shipment.document'].browse(state['legacy_document_id'])
        if legacy_document.controlled_document_id:
            raise AssertionError('Upgrade invented controlled issuance for an old uploaded document.')
        document=actor['mg.maritime.document'].browse(state['controlled_document_id'])
        if document.state!='issued' or sha256(document.artifact_id.raw).hexdigest()!=state['controlled_pdf_sha256']:
            raise AssertionError('The real prior SP07 canonical PDF changed across upgrade.')
        try:
            with cr.savepoint():document.artifact_id.write({'raw':b'Forbidden old-artifact overwrite'})
        except AccessError:pass
        else:raise AssertionError('Prior issued artifact became mutable after upgrade.')
        if admin['mg.cargo.tally'].browse(state['refs']['mg.cargo.tally']).state != 'filed':
            raise AssertionError('The genuine prior SP07 cargo tally lost its filed identity.')
        if admin['account.move'].search_count([('company_id', '=', state['company_id'])]) or admin['account.payment'].search_count([('company_id', '=', state['company_id'])]):
            raise AssertionError('The operational upgrade generated unexpected financial transactions.')
        result = {'passed': True, 'database': database, 'completed_at_utc': datetime.now(timezone.utc).isoformat(),
            'scope': 'Exact released SP07 native workflows upgraded to SP08 in an isolated Community19 fixture database',
            'models_and_ids': state['refs'], 'original_ids_values_approval_and_physical_clocks_preserved': True,
            'live_executing_voyage_authority_preserved': True, 'filed_report_payload_and_private_bytes_preserved': True,
            'filed_bytes_remain_immutable': True, 'readiness_and_approved_estimate_planning_snapshots_preserved': True,
            'cargo_plan_package_filed_tally_survey_and_uploaded_document_preserved': True,
            'prior_approved_appointment_pda_and_issued_pdf_preserved': True,
            'canonical_pdf_and_shipment_projection_preserved':True,'no_laytime_calculations_or_claims_fabricated': True,
            'no_financial_transactions_created': True, 'fixture_database_retained': True,
            'edition_boundary': 'Community19 common code only; Enterprise/Odoo.sh and production migration acceptance remain separate gates.'}
        args.report.write_text(json.dumps(result, indent=2) + '\n'); print(json.dumps(result, indent=2)); cr.rollback(); return 0


if __name__ == '__main__':
    raise SystemExit(main())
