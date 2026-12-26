#!/usr/bin/env python3
"""Physical PostgreSQL races for appointment, document issue and version lineage.

Only synthetic committed records in an already installed disposable database are
used. Actions run as ordinary independent users; privileged setup/archival is
separate. Distinct backends and stale snapshots are recorded, not simulated.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import uuid

from sp06_package import source_fingerprint
from sp06_preservation import closure

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Use an installed disposable mg_*test* database.')
    output = ROOT / '.runtime/sp07-concurrency.json'
    modules = sorted(closure(ROOT / 'custom_addons'))
    source = source_fingerprint(modules)
    result = {'passed': False, 'database': args.database, 'custom_modules': modules,
        'custom_source_sha256_before': source, 'started_at_utc': datetime.now(timezone.utc).isoformat(),
        'edition': 'Actual Community19 common code; no Enterprise/Odoo.sh, production or UAT acceptance'}
    output.write_text(json.dumps(result, indent=2) + '\n')
    os.environ['PATH'] = str(ROOT / '.venv/bin') + os.pathsep + os.environ.get('PATH', '')
    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa:F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.exceptions import AccessError, LockError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    from psycopg2.errors import SerializationFailure
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{ROOT / "custom_addons"}',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    fixture = None

    def environment(cursor, company, user=SUPERUSER_ID):
        return api.Environment(cursor, user, {'allowed_company_ids': [company], 'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True})

    def prepare():
        token = uuid.uuid4().hex[:10]
        with registry.cursor() as cursor:
            admin = api.Environment(cursor, SUPERUSER_ID, {'no_reset_password': True, 'tracking_disable': True})
            for module in ('mg_port_agency', 'mg_maritime_documents'):
                if admin['ir.module.module'].search_count([('name', '=', module), ('state', '=', 'installed')]) != 1:
                    raise AssertionError('Install the actual SP07 modules before this rehearsal.')
            company = admin['res.company'].create({'name': 'SP07 PHYSICAL TEST ' + token, 'iap_enrich_auto_done': True})
            admin = environment(cursor, company.id)
            groups = (admin.ref('mg_chartering.group_chartering_manager')
                | admin.ref('mg_port_agency.group_agency_manager')
                | admin.ref('mg_maritime_documents.group_document_manager'))
            users = admin['res.users'].create([{'name': 'SP07 physical ' + role + ' ' + token,
                'login': 'sp07_physical_' + role + '_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(groups.ids)]}
                for role in ('maker', 'approver', 'issuer', 'second_issuer')])
            maker, approver, issuer, second = users
            agent = admin['res.partner'].create({'name': 'SP07 physical test agent', 'company_id': company.id})
            vtype = admin['mg.vessel.type'].create({'name': 'SP07 physical vessel type', 'company_id': company.id,
                'block_critical_maintenance': False})
            vessel = admin['mg.vessel'].create({'name': 'SP07 physical vessel ' + token, 'code': 'SP07-' + token,
                'company_id': company.id, 'vessel_type_id': vtype.id, 'operational_state': 'available', 'dwt': 1000})
            ports = admin['mg.location'].create([{'name': 'SP07 physical port ' + key, 'code': 'SP07-' + key + '-' + token,
                'kind': 'port', 'country_id': admin.ref('base.tr').id, 'company_id': company.id} for key in ('O', 'D')])
            policies = admin['mg.approval.policy']
            for model in ('mg.port.agency.appointment', 'mg.maritime.document'):
                policies |= admin['mg.approval.policy'].create({'name': 'SP07 test authority ' + model,
                    'company_id': company.id, 'model_id': admin['ir.model']._get_id(model),
                    'minimum_amount': 0, 'approver_ids': [Command.set(approver.ids)], 'quorum': 1})
            authority = admin['mg.maritime.document.type'].create({'name': 'SP07 test issuing authority',
                'code': 'SP07-' + token, 'kind': 'manifest', 'company_id': company.id,
                'authority_reference': 'Synthetic concurrency authority only',
                'issuer_ids': [Command.set((issuer | second).ids)], 'effective_from': fields.Date.today()})
            env = environment(cursor, company.id, maker.id)
            now = fields.Datetime.now()
            voyage = env['mg.voyage'].create({'company_id': company.id, 'vessel_id': vessel.id,
                'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': now - timedelta(days=1), 'planned_end': now + timedelta(days=2),
                'voyage_type': 'laden', 'currency_id': company.currency_id.id, 'amount': 0})
            call = env['mg.voyage.port.call'].create({'voyage_id': voyage.id,
                'port_id': ports[0].id, 'planned_start': now - timedelta(hours=3),
                'planned_end': now - timedelta(hours=1), 'agent_id': agent.id})
            appointments = env['mg.port.agency.appointment'].create([{'port_call_id': call.id,
                'partner_id': agent.id, 'contract_reference': 'Synthetic appointment ' + key,
                'effective_from': fields.Date.today()} for key in ('first', 'second', 'evidence')])
            for record in appointments[:2]:
                record.action_submit()
                record.with_user(approver).action_approve()
            documents = env['mg.maritime.document'].create([{'type_id': authority.id,
                'vessel_id': vessel.id, 'title': 'SP07 physical document ' + key,
                'content': 'Synthetic native PDF concurrency content ' + key} for key in ('lineage', 'issuance')])
            for record in documents:
                record.action_submit()
                record.with_user(approver).action_approve()
            documents[0].with_user(issuer).action_issue()
            values = {'company': company.id, 'users': users.ids, 'maker': maker.id, 'approver': approver.id,
                'issuer': issuer.id, 'second': second.id, 'vessel': vessel.id, 'voyage': voyage.id,
                'call': call.id, 'appointments': appointments.ids, 'documents': documents.ids, 'policies': policies.ids}
            cursor.commit()
            return values

    def physical_race(key, model, first_id, second_id, method, arguments=(), stale=False):
        with registry.cursor() as first, registry.cursor() as second:
            pids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
            if len(set(pids)) != 2:
                raise AssertionError('Physical race requires distinct PostgreSQL backends.')
            a = environment(first, fixture['company'], fixture['issuer'])[model].browse(first_id)
            b = environment(second, fixture['company'], fixture['second'])[model].browse(second_id)
            a.read(['state']); b.read(['state'])
            # Establish the losing snapshot over the shared synchronization row.
            if model == 'mg.port.agency.appointment':
                b.port_call_id.read(['mg_agency_revision'])
            winner = getattr(a, method)(*arguments)
            if stale:
                first.commit()
            blocked = None
            try:
                getattr(b, method)(*arguments)
            except (LockError, SerializationFailure) as error:
                blocked = type(error).__name__
                second.rollback()
            else:
                raise AssertionError('A physical competing transaction unexpectedly succeeded: ' + key)
            if not stale:
                first.commit()
        with registry.cursor() as retry:
            b = environment(retry, fixture['company'], fixture['second'])[model].browse(second_id)
            try:
                getattr(b, method)(*arguments)
            except (AccessError, UserError) as error:
                retried = type(error).__name__
                retry.rollback()
            else:
                raise AssertionError('Fresh retry did not enforce committed source facts: ' + key)
        return {'passed': True, 'backend_pids': pids, 'stale_snapshot_after_commit': stale,
            'loser': blocked, 'fresh_retry': retried, 'winner_action': winner}

    def evidence_race():
        source_id = fixture['appointments'][2]
        with registry.cursor() as first, registry.cursor() as second:
            pids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
            if len(set(pids)) != 2:
                raise AssertionError('Evidence race requires distinct physical PostgreSQL backends.')
            maker = environment(first, fixture['company'], fixture['maker'])
            uploader = environment(second, fixture['company'], fixture['maker'])
            uploader['mg.port.agency.appointment'].browse(source_id).read(['state'])
            maker['mg.port.agency.appointment'].browse(source_id).action_submit()
            first.commit()
            values = {'name': 'SP07 rejected stale evidence', 'raw': b'No late evidence may be committed',
                'res_model': 'mg.port.agency.appointment', 'res_id': source_id}
            try:
                uploader['ir.attachment'].create(values)
            except (LockError, SerializationFailure) as error:
                blocked = type(error).__name__
                second.rollback()
            else:
                raise AssertionError('A stale Draft uploader appended evidence after committed submission.')
        with registry.cursor() as cursor:
            env = environment(cursor, fixture['company'], fixture['maker'])
            try:
                env['ir.attachment'].create(values)
            except AccessError:
                cursor.rollback()
            else:
                raise AssertionError('Fresh upload retry ignored the committed Pending state.')
            source = environment(cursor, fixture['company'], fixture['maker'])['mg.port.agency.appointment'].browse(source_id)
            source.approval_request_id._assert_current(source)
            if source.attachment_ids:
                raise AssertionError('A rejected stale upload left a source attachment.')
        return {'passed': True, 'backend_pids': pids, 'loser': blocked,
            'fresh_retry': 'AccessError', 'original_submission_snapshot_preserved': True}

    try:
        fixture = prepare()
        result['fixture_company_id'] = fixture['company']
        result['evidence_submission'] = evidence_race()
        result['appointment'] = physical_race('appointment', 'mg.port.agency.appointment',
            fixture['appointments'][0], fixture['appointments'][1], 'action_activate', stale=True)
        result['document_lineage'] = physical_race('lineage', 'mg.maritime.document',
            fixture['documents'][0], fixture['documents'][0], 'action_new_revision', ('Synthetic physical revision',))
        result['document_issuance'] = physical_race('issuance', 'mg.maritime.document',
            fixture['documents'][1], fixture['documents'][1], 'action_issue')
        with registry.cursor() as cursor:
            env = environment(cursor, fixture['company'], fixture['issuer'])
            assert env['mg.port.agency.appointment'].search_count([('port_call_id', '=', fixture['call']), ('state', '=', 'in_progress')]) == 1
            assert env['mg.maritime.document'].search_count([('previous_id', '=', fixture['documents'][0])]) == 1
            document = env['mg.maritime.document'].browse(fixture['documents'][1])
            assert document.state == 'issued' and document.artifact_id.mg_controlled_frozen
            assert env['ir.attachment'].search_count([('res_model', '=', document._name), ('res_id', '=', document.id)]) == 1
            result['exactly_one_active_appointment_successor_and_artifact'] = True
        result['passed'] = True
    except Exception as error:
        result['error'] = type(error).__name__ + ': ' + str(error)
        raise
    finally:
        if fixture:
            with registry.cursor() as cursor:
                admin = environment(cursor, fixture['company'])
                admin['mg.maritime.document'].search([('company_id', '=', fixture['company'])]).write({'active': False})
                admin['mg.port.agency.appointment'].browse(fixture['appointments']).write({'active': False})
                admin['mg.approval.policy'].browse(fixture['policies']).write({'active': False})
                admin['res.users'].browse(fixture['users']).write({'active': False})
                admin['mg.vessel'].browse(fixture['vessel']).write({'active': False})
                admin['res.company'].browse(fixture['company']).write({'active': False})
                cursor.commit()
                result['cleanup'] = 'Synthetic users, policies, company, vessel and source documents archived; operational evidence retained.'
        after = source_fingerprint(modules)
        result.update(custom_source_sha256=after, completed_at_utc=datetime.now(timezone.utc).isoformat())
        if after != source:
            result.update(passed=False, error='Addon source changed during the rehearsal.')
        output.write_text(json.dumps(result, indent=2, default=str) + '\n')
    print(json.dumps(result, indent=2, default=str))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
