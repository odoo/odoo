#!/usr/bin/env python3
"""Verify beneficiary aggregation serializes submissions on distinct vessels.

Runs only against a disposable mg_*test* database with SP02 installed. Committed
fixtures are cancelled/archived afterward; immutable approval history is retained.
No production connection, provider credential or financial posting is involved.
"""
import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sys
import uuid


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default=os.environ.get('MG_DB_NAME', 'mg_mms_sp02_test'))
    parser.add_argument('--report', type=Path, default=root / '.runtime/sp02-exposure-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database may be used.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, SUPERUSER_ID
    from odoo.exceptions import LockError
    from odoo.modules.registry import Registry
    from odoo.tools import config

    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    token = uuid.uuid4().hex[:10]
    report = {'scope': 'Two physical PostgreSQL connections submitting different vessels and policies for one beneficiary',
              'database': args.database, 'fixture_token': token, 'passed': False}
    owned = None

    def env_for(cursor, company, actor=SUPERUSER_ID):
        return api.Environment(cursor, actor, {'allowed_company_ids': [company],
            'tracking_disable': True, 'mail_create_nolog': True, 'no_reset_password': True})

    def prepare():
        with registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
            company = env['res.company'].create({'name': 'SP02 EXPOSURE TEST ' + token})
            env = env_for(cursor, company.id)
            group = env.ref('mg_maritime_governance.group_maritime_operator')
            users = env['res.users'].create([
                {'name': 'SP02 exposure maker ' + token, 'login': 'sp02_exp_maker_' + token,
                 'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                 'group_ids': [Command.set(group.ids)]},
                {'name': 'SP02 exposure approver ' + token, 'login': 'sp02_exp_approver_' + token,
                 'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                 'group_ids': [Command.set(group.ids)]},
            ])
            beneficiary = env['res.partner'].create({'name': 'SP02 exposure beneficiary ' + token,
                'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'SP02 exposure type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessels = env['mg.vessel'].create([
                {'name': 'SP02 exposure vessel ' + suffix + ' ' + token,
                 'code': 'SP02-E-' + suffix + '-' + token, 'company_id': company.id,
                 'vessel_type_id': vessel_type.id} for suffix in ('A', 'B')])
            country = env['res.country'].search([], limit=1)
            locations = env['mg.location'].create([
                {'name': 'SP02 exposure ' + suffix + ' ' + token, 'code': 'SP02-E-' + suffix + '-' + token,
                 'company_id': company.id, 'country_id': country.id} for suffix in ('O', 'D')])
            policies = []
            for vessel in vessels:
                route = {'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
                    'vessel_id': vessel.id, 'approver_ids': [Command.set(users[1].ids)],
                    'quorum': 1, 'anti_split_hours': 24}
                low = env['mg.approval.policy'].create(dict(route,
                    name='SP02 exposure low %s %s' % (vessel.id, token), minimum_amount=0, maximum_amount=150))
                high = env['mg.approval.policy'].create(dict(route,
                    name='SP02 exposure high %s %s' % (vessel.id, token), minimum_amount=151, maximum_amount=0))
                policies.append({'low': low.id, 'high': high.id})
            start = datetime.now() + timedelta(days=30)
            voyages = env['mg.voyage'].create([
                {'name': 'SP02-EXP-%s-%s' % (vessel.id, token), 'company_id': company.id,
                 'currency_id': company.currency_id.id, 'vessel_id': vessel.id,
                 'partner_id': beneficiary.id, 'origin_id': locations[0].id, 'destination_id': locations[1].id,
                 'planned_start': start, 'planned_end': start + timedelta(days=2), 'amount': 100}
                for vessel in vessels])
            fixture = {'company': company.id, 'users': users.ids, 'maker': users[0].id,
                'vessels': vessels.ids, 'voyages': voyages.ids, 'policies': policies}
            cursor.commit()
            return fixture

    def cleanup(fixture):
        with registry.cursor() as cursor:
            env = env_for(cursor, fixture['company'])
            for voyage in env['mg.voyage'].browse(fixture['voyages']):
                if voyage.state in ('draft', 'planned', 'pending', 'approved', 'rejected'):
                    voyage.action_cancel()
            policy_ids = [value for pair in fixture['policies'] for value in pair.values()]
            env['mg.approval.policy'].browse(policy_ids).write({'active': False})
            env['mg.vessel'].browse(fixture['vessels']).write({'active': False})
            env['res.users'].browse(fixture['users']).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            return {'fixture_company_archived': fixture['company'], 'users_archived': True,
                'approval_and_audit_history_preserved': True, 'voyages_cancelled': True}

    try:
        owned = prepare()
        report['fixture_company_id'] = owned['company']
        report['different_vessels_and_policy_rows'] = True
        with registry.cursor() as first, registry.cursor() as second:
            env1 = env_for(first, owned['company'], owned['maker'])
            env2 = env_for(second, owned['company'], owned['maker'])
            backends = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
            if backends[0] == backends[1]:
                raise AssertionError('Separate PostgreSQL backends are required.')
            report['backend_pids'] = backends
            voyage1 = env1['mg.voyage'].browse(owned['voyages'][0])
            voyage1.action_submit()
            if voyage1.approval_policy_id.id != owned['policies'][0]['low']:
                raise AssertionError('First standalone submission did not choose its low policy.')
            try:
                with second.savepoint():
                    env2['mg.voyage'].browse(owned['voyages'][1]).action_submit()
            except LockError:
                report['concurrent_submission_blocked_on_shared_company'] = True
            else:
                raise AssertionError('The second submission bypassed the company exposure lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, owned['company'], owned['maker'])
            voyage2 = env['mg.voyage'].browse(owned['voyages'][1])
            voyage2.action_submit()
            if voyage2.approval_policy_id.id != owned['policies'][1]['high']:
                raise AssertionError('The independent retry did not select the aggregated high policy.')
            requests = env['mg.approval.request'].sudo().search([
                ('company_id', '=', owned['company']), ('source_id', 'in', owned['voyages']),
                ('source_model', '=', 'mg.voyage')], order='source_id')
            if len(requests) != 2 or requests.mapped('amount_company') != [100, 100]:
                raise AssertionError('Expected exactly two unduplicated source amounts.')
            if requests.mapped('effective_amount') != [100, 200]:
                raise AssertionError('Expected first standalone100 and second aggregate200.')
            report['source_amounts'] = requests.mapped('amount_company')
            report['effective_amounts'] = requests.mapped('effective_amount')
            report['independent_retry_selected_high_policy'] = True
            retry.commit()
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
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
