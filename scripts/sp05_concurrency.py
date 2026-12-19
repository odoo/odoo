#!/usr/bin/env python3
"""Rehearse voyage reservation, execution and report races on physical backends.

Only an installed, disposable ``mg_*test*`` database is accepted. Synthetic
masters, both candidate voyages and independent approval are committed before
the race so foreign-key creation is not confused with the business row locks.
All racing operations use public ORM methods as the original operational actor.
No invoice, payment, integration or production operation is performed.
"""
import argparse
import ast
from hashlib import sha256
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import uuid


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default=os.environ.get('MG_DB_NAME', 'mg_mms_sp05_test'))
    parser.add_argument('--report', type=Path, default=root / '.runtime/sp05-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database may be used.')

    started_at = datetime.now(timezone.utc).isoformat()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    # A failed preflight must not leave a previous successful report looking current.
    args.report.write_text(json.dumps({'passed': False, 'status': 'starting',
        'database': args.database, 'started_at_utc': started_at}, indent=2) + '\n')

    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.exceptions import LockError, UserError, ValidationError
    from odoo.modules.registry import Registry
    from odoo.tools import config

    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    token = uuid.uuid4().hex[:10]
    report = {
        'scope': 'Independent physical PostgreSQL backends reserving and executing voyages, then replaying one vessel report UUID',
        'database': args.database, 'fixture_token': token, 'passed': False,
        'started_at_utc': started_at,
        'edition': 'Actual Community19 common-code rehearsal; Enterprise/Odoo.sh and owner UAT are separate gates',
    }
    owned = None

    def source_fingerprint():
        manifests = {path.parent.name: ast.literal_eval(path.read_text())
                     for path in (root / 'custom_addons').glob('*/__manifest__.py')}
        selected, visiting = set(), set()

        def visit(name):
            if name in visiting:
                raise AssertionError('Circular custom-addon dependency in the source under test.')
            if name in selected:
                return
            if name not in manifests:
                if name.startswith('mg_'):
                    raise AssertionError('Missing custom addon in the source under test: ' + name)
                return
            visiting.add(name)
            for dependency in manifests[name].get('depends', []):
                visit(dependency)
            visiting.remove(name)
            selected.add(name)

        visit('mg_maritime_suite')
        if 'mg_voyage_control' not in selected:
            raise AssertionError('The actual maritime suite must contain voyage control.')
        digest = sha256()
        for module in sorted(selected):
            for path in sorted((root / 'custom_addons' / module).rglob('*')):
                if (path.is_file() and '__pycache__' not in path.parts
                        and path.suffix not in ('.pyc', '.pyo')):
                    digest.update(str(path.relative_to(root)).encode() + b'\0'
                                  + path.read_bytes() + b'\0')
        return sorted(selected), digest.hexdigest()

    report['custom_modules'], report['custom_source_sha256_before'] = source_fingerprint()

    def env_for(cursor, company_id, actor=SUPERUSER_ID):
        return api.Environment(cursor, actor, {
            'allowed_company_ids': [company_id], 'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True,
        })

    def different_backends(first, second):
        pids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
        if pids[0] == pids[1]:
            raise AssertionError('The race requires independent physical PostgreSQL backends.')
        return pids

    def prepare():
        with registry.cursor() as cursor:
            admin = api.Environment(cursor, SUPERUSER_ID, {
                'tracking_disable': True, 'no_reset_password': True})
            if admin['ir.module.module'].search_count([
                    ('name', '=', 'mg_voyage_control'), ('state', '=', 'installed')]) != 1:
                raise AssertionError('Install the actual SP05 voyage-control addon before the race.')
            if 'position_reported' not in admin['mg.voyage.noon.report']._fields:
                raise AssertionError('The final operational report schema is not installed.')
            company = admin['res.company'].create({'name': 'SP05 CONCURRENCY TEST ' + token})
            env = env_for(cursor, company.id)
            group = env.ref('mg_chartering.group_chartering_user')
            users = env['res.users'].create([
                {'name': 'SP05 ' + role + ' ' + token,
                 'login': 'sp05_race_' + role + '_' + token,
                 'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                 'group_ids': [Command.set(group.ids)]}
                for role in ('maker', 'approver')])
            maker, approver = users
            vessel_type = env['mg.vessel.type'].create({
                'name': 'SP05 synthetic ballast readiness ' + token,
                'company_id': company.id, 'minimum_crew': 0,
                'block_critical_maintenance': False})
            vessels = env['mg.vessel'].create([
                {'name': 'SP05 ' + kind + ' vessel ' + token,
                 'code': 'SP05-RACE-' + kind.upper() + '-' + token,
                 'company_id': company.id, 'vessel_type_id': vessel_type.id,
                 'operational_state': 'available'}
                for kind in ('planning', 'execution')])
            plan_vessel, execution_vessel = vessels
            origin, destination = env['mg.location'].create([
                {'name': 'SP05 race ' + kind + ' ' + token,
                 'code': 'SP05-' + kind.upper() + '-' + token, 'kind': 'port',
                 'company_id': company.id, 'country_id': env.ref(country).id}
                for kind, country in (('origin', 'base.tr'), ('destination', 'base.my'))])
            policy = env['mg.approval.policy'].create({
                'name': 'SP05 explicit synthetic voyage authority ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
                'minimum_amount': 0, 'quorum': 1,
                'approver_ids': [Command.set(approver.ids)], 'valid_days': 1})
            actor = env_for(cursor, company.id, maker.id)
            now = fields.Datetime.now()

            def voyage(vessel, start, end):
                source = actor['mg.voyage'].create({
                    'company_id': company.id, 'currency_id': company.currency_id.id,
                    'vessel_id': vessel.id, 'voyage_type': 'ballast', 'amount': 100,
                    'origin_id': origin.id, 'destination_id': destination.id,
                    'planned_start': start, 'planned_end': end, 'distance_nm': 120})
                actor['mg.voyage.leg'].create({
                    'company_id': company.id, 'voyage_id': source.id,
                    'origin_id': origin.id, 'destination_id': destination.id,
                    'planned_start': start, 'planned_end': end, 'distance_nm': 120})
                return source

            plan_start = now + timedelta(days=10)
            plan_end = plan_start + timedelta(days=1)
            first_plan = voyage(plan_vessel, plan_start, plan_end)
            overlap = voyage(plan_vessel, plan_start + timedelta(hours=12),
                             plan_end + timedelta(hours=12))
            adjacent = voyage(plan_vessel, plan_end, plan_end + timedelta(days=1))
            # The first planned end is already past. Its real execution must
            # still prevent starting the next adjacent scheduled voyage.
            first_execution = voyage(execution_vessel, now - timedelta(days=2), now - timedelta(days=1))
            second_execution = voyage(execution_vessel, now - timedelta(days=1), now + timedelta(days=1))
            for source in (first_execution, second_execution):
                source.action_plan()
                source.action_submit()
                source.with_user(approver).action_approve()
                source.action_ready()
                if source.state != 'ready' or not source.approval_valid:
                    raise AssertionError('Both execution candidates require real independent approval and readiness.')
            if len(users) != 2 or maker == approver:
                raise AssertionError('Preparation and approval must use different operational actors.')
            all_voyages = first_plan | overlap | adjacent | first_execution | second_execution
            if env['account.move'].search_count([('company_id', '=', company.id)]) or env['account.payment'].search_count([
                    ('company_id', '=', company.id)]):
                raise AssertionError('Synthetic operational setup unexpectedly created financial records.')
            identifiers = {
                'company': company.id, 'maker': maker.id, 'approver': approver.id,
                'users': users.ids, 'vessels': vessels.ids, 'policy': policy.id,
                'voyages': all_voyages.ids, 'plan_first': first_plan.id,
                'plan_overlap': overlap.id, 'plan_adjacent': adjacent.id,
                'execution_first': first_execution.id, 'execution_second': second_execution.id,
                'report_uuid': str(uuid.uuid4()),
                'report_payload': {
                    'report_type': 'noon', 'reported_at': fields.Datetime.to_string(now),
                    'issued_at': fields.Datetime.to_string(now), 'position_reported': False,
                    'sailing_hours': 6, 'distance_nm': 120, 'fuel_consumed_tonnes': 1,
                    'remarks': 'Synthetic SP05 authenticated UUID replay rehearsal'},
            }
            cursor.commit()
            return identifiers

    def planning_race(fixture):
        with registry.cursor() as first, registry.cursor() as second:
            first_env = env_for(first, fixture['company'], fixture['maker'])
            second_env = env_for(second, fixture['company'], fixture['maker'])
            pids = different_backends(first, second)
            first_env['mg.voyage'].browse(fixture['plan_first']).action_plan()
            try:
                with second.savepoint():
                    second_env['mg.voyage'].browse(fixture['plan_overlap']).action_plan()
            except LockError:
                pass
            else:
                raise AssertionError('Competing planning bypassed the shared vessel lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, fixture['company'], fixture['maker'])
            try:
                with retry.savepoint():
                    env['mg.voyage'].browse(fixture['plan_overlap']).action_plan()
            except ValidationError:
                pass
            else:
                raise AssertionError('A fresh transaction accepted an overlapping committed reservation.')
            retry.rollback()
        with registry.cursor() as adjacent:
            env = env_for(adjacent, fixture['company'], fixture['maker'])
            source = env['mg.voyage'].browse(fixture['plan_adjacent'])
            source.action_plan()
            if source.state != 'planned':
                raise AssertionError('Half-open adjacent planned intervals must be accepted.')
            adjacent.commit()
        return {'backend_pids': pids, 'concurrent_reservation_blocked': True,
            'fresh_retry_rejected_overlap': True, 'half_open_adjacent_interval_accepted': True}

    def execution_race(fixture):
        with registry.cursor() as first, registry.cursor() as second:
            first_env = env_for(first, fixture['company'], fixture['maker'])
            second_env = env_for(second, fixture['company'], fixture['maker'])
            pids = different_backends(first, second)
            source = first_env['mg.voyage'].browse(fixture['execution_first'])
            source.action_start()
            original_departure = fields.Datetime.to_string(source.actual_start)
            try:
                with second.savepoint():
                    second_env['mg.voyage'].browse(fixture['execution_second']).action_start()
            except LockError:
                pass
            else:
                raise AssertionError('Two actual departures bypassed the shared vessel execution lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, fixture['company'], fixture['maker'])
            first_voyage = env['mg.voyage'].browse(fixture['execution_first'])
            second_voyage = env['mg.voyage'].browse(fixture['execution_second'])
            try:
                with retry.savepoint():
                    second_voyage.action_start()
            except UserError:
                pass
            else:
                raise AssertionError('A delayed executing voyage did not prevent the next actual departure.')
            retry.rollback()
        with registry.cursor() as verify:
            env = env_for(verify, fixture['company'], fixture['maker'])
            first_voyage = env['mg.voyage'].browse(fixture['execution_first'])
            second_voyage = env['mg.voyage'].browse(fixture['execution_second'])
            if (first_voyage.state != 'in_progress' or second_voyage.state != 'ready'
                    or fields.Datetime.to_string(first_voyage.actual_start) != original_departure
                    or second_voyage.actual_start):
                raise AssertionError('Execution race changed the accepted departure or the rejected candidate.')
        return {'backend_pids': pids, 'concurrent_actual_departure_blocked': True,
            'fresh_retry_rejected_while_other_voyage_executing': True,
            'delayed_past_planned_end_still_exclusive': True,
            'first_departure_preserved': True, 'second_candidate_remains_ready_without_departure': True}

    def report_race(fixture):
        # Capture the operational message only after its voyage has actually
        # departed; both backends then race the exact same fixed payload.
        event_time = fields.Datetime.to_string(fields.Datetime.now())
        report_payload = dict(fixture['report_payload'], reported_at=event_time, issued_at=event_time)

        def ingest(env, voyage_id=None, payload=None):
            return env['mg.voyage.noon.report'].ingest(
                voyage_id or fixture['execution_first'], fixture['report_uuid'],
                payload or report_payload)

        with registry.cursor() as first, registry.cursor() as second:
            first_env = env_for(first, fixture['company'], fixture['maker'])
            second_env = env_for(second, fixture['company'], fixture['maker'])
            pids = different_backends(first, second)
            result = ingest(first_env)
            if type(result) is not int or result <= 0:
                raise AssertionError('Public report ingestion must return a real report ID.')
            source = first_env['mg.voyage.noon.report'].browse(result)
            digest = source.payload_digest
            approval_request_id = source.voyage_id.approval_request_id.id
            approval_snapshot_hash = source.voyage_id.approval_snapshot_hash
            if not source.voyage_id.approval_valid:
                raise AssertionError('Operational report filing invalidated the independently approved voyage.')
            received_at = fields.Datetime.to_string(source.received_at)
            if source.state != 'filed':
                raise AssertionError('The accepted authenticated report must be filed.')
            try:
                with second.savepoint():
                    ingest(second_env)
            except LockError:
                pass
            else:
                raise AssertionError('A simultaneous uncommitted report bypassed its source-row lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, fixture['company'], fixture['maker'])
            parent = env['mg.voyage'].browse(fixture['execution_first'])
            operations_revision = parent.mg_operations_revision
            repeated = ingest(env)
            parent.invalidate_recordset()
            if parent.mg_operations_revision != operations_revision:
                raise AssertionError('Exact replay must not append another operational update.')
            if repeated != result:
                raise AssertionError('Exact authenticated retry created a second report.')
            source = env['mg.voyage.noon.report'].browse(result)
            if (source.payload_digest != digest or fields.Datetime.to_string(source.received_at) != received_at
                    or source.state != 'filed' or parent.approval_request_id.id != approval_request_id
                    or parent.approval_snapshot_hash != approval_snapshot_hash or not parent.approval_valid):
                raise AssertionError('Replay rewrote original content, receipt time or filing state.')
            if env['mg.voyage.noon.report'].search_count([
                    ('company_id', '=', fixture['company']), ('source_uuid', '=', fixture['report_uuid'])]) != 1:
                raise AssertionError('One company/message UUID must resolve to exactly one stored report.')
            retry.commit()
        for variant in ('changed_payload', 'different_voyage'):
            with registry.cursor() as conflict:
                env = env_for(conflict, fixture['company'], fixture['maker'])
                payload = dict(report_payload, remarks='Different synthetic report content')
                try:
                    with conflict.savepoint():
                        if variant == 'changed_payload':
                            ingest(env, payload=payload)
                        else:
                            ingest(env, voyage_id=fixture['execution_second'])
                except ValidationError:
                    pass
                else:
                    raise AssertionError('An existing report UUID accepted a different payload or source voyage.')
                conflict.rollback()
        return {'backend_pids': pids, 'report_id': result,
            'concurrent_report_ingestion_blocked': True, 'exact_retry_returns_original_id': True,
            'single_uuid_record': True, 'exact_replay_does_not_append_operations': True,
            'voyage_approval_request_and_snapshot_preserved': True,
            'original_digest_receipt_and_filing_preserved': True,
            'different_payload_rejected': True, 'different_source_voyage_rejected': True}

    def cleanup(fixture):
        with registry.cursor() as cursor:
            env = env_for(cursor, fixture['company'])
            if env['account.move'].search_count([('company_id', '=', fixture['company'])]) or env['account.payment'].search_count([
                    ('company_id', '=', fixture['company'])]):
                raise AssertionError('The operational rehearsal created an invoice, journal entry or payment.')
            env['mg.approval.policy'].browse(fixture['policy']).write({'active': False})
            env['mg.vessel'].browse(fixture['vessels']).write({'active': False})
            env['res.users'].browse(fixture['users']).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            return {'synthetic_company_users_vessels_and_policy_archived': True,
                'voyage_report_readiness_and_approval_history_retained': True,
                'no_invoice_journal_entry_or_payment_created': True}

    try:
        owned = prepare()
        report['fixture_company_id'] = owned['company']
        report['voyage_ids'] = owned['voyages']
        report['planning'] = planning_race(owned)
        report['execution'] = execution_race(owned)
        report['report_replay'] = report_race(owned)
        report['passed'] = True
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if owned:
            try:
                report['cleanup'] = cleanup(owned)
            except Exception as exc:
                report['passed'] = False
                report['cleanup_error'] = f'{type(exc).__name__}: {exc}'
                report['fixture_ids'] = owned
    try:
        modules_after, report['custom_source_sha256'] = source_fingerprint()
        if (modules_after != report['custom_modules']
                or report['custom_source_sha256'] != report['custom_source_sha256_before']):
            report['passed'] = False
            report['source_changed_during_rehearsal'] = True
    except Exception as exc:
        report['passed'] = False
        report['source_verification_error'] = f'{type(exc).__name__}: {exc}'
    report['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
