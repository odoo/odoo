#!/usr/bin/env python3
"""Verify one approval transaction cannot race another quorum vote.

Only use a disposable mg_*test* database after SP02 installation. This commits
uniquely named fixtures; append-only approval/audit evidence is preserved, the
fixture voyage is cancelled and its company/users are archived afterward.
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
    parser.add_argument('--report', type=Path, default=root / '.runtime/sp02-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database may be used.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, SUPERUSER_ID
    from odoo.exceptions import LockError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config

    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    token = uuid.uuid4().hex[:10]
    report = {'scope': 'Two physical PostgreSQL connections voting on one real voyage approval',
              'database': args.database, 'fixture_token': token, 'passed': False}
    owned = None

    def env_for(cursor, company, actor=SUPERUSER_ID):
        return api.Environment(cursor, actor, {'allowed_company_ids': [company],
            'tracking_disable': True, 'mail_create_nolog': True, 'no_reset_password': True})

    def prepare():
        with registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
            company = env['res.company'].create({'name': 'SP02 CONCURRENCY TEST ' + token})
            env = env_for(cursor, company.id)
            group = env.ref('mg_maritime_governance.group_maritime_operator')
            approvers = env['res.users'].create([
                {'name': 'SP02 concurrency first ' + token, 'login': 'sp02_conc_a_' + token,
                 'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                 'group_ids': [Command.set(group.ids)]},
                {'name': 'SP02 concurrency second ' + token, 'login': 'sp02_conc_b_' + token,
                 'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                 'group_ids': [Command.set(group.ids)]},
            ])
            vessel_type = env['mg.vessel.type'].create({'name': 'SP02 concurrency type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'SP02 concurrency vessel ' + token,
                'code': 'SP02-' + token, 'company_id': company.id, 'vessel_type_id': vessel_type.id})
            country = env['res.country'].search([], limit=1)
            locations = env['mg.location'].create([
                {'name': 'SP02 concurrency origin ' + token, 'code': 'SP02-O-' + token,
                 'company_id': company.id, 'country_id': country.id},
                {'name': 'SP02 concurrency destination ' + token, 'code': 'SP02-D-' + token,
                 'company_id': company.id, 'country_id': country.id},
            ])
            policy = env['mg.approval.policy'].create({'name': 'SP02 concurrency policy ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
                'minimum_amount': 0, 'approver_ids': [Command.set(approvers.ids)], 'quorum': 2})
            start = datetime.now() + timedelta(days=30)
            voyage = env['mg.voyage'].create({'name': 'SP02-CONC-' + token,
                'company_id': company.id, 'currency_id': company.currency_id.id,
                'vessel_id': vessel.id, 'origin_id': locations[0].id,
                'destination_id': locations[1].id, 'planned_start': start,
                'planned_end': start + timedelta(days=2), 'amount': 100})
            voyage.action_submit()
            values = {'company': company.id, 'approvers': approvers.ids, 'vessel': vessel.id,
                      'voyage': voyage.id, 'policy': policy.id, 'request': voyage.approval_request_id.id}
            cursor.commit()
            return values

    def cleanup(fixture):
        with registry.cursor() as cursor:
            env = env_for(cursor, fixture['company'])
            voyage = env['mg.voyage'].browse(fixture['voyage'])
            if voyage.state in ('draft', 'planned', 'pending', 'approved', 'rejected'):
                voyage.action_cancel()
            env['mg.approval.policy'].browse(fixture['policy']).write({'active': False})
            env['mg.vessel'].browse(fixture['vessel']).write({'active': False})
            env['res.users'].browse(fixture['approvers']).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            return {'fixture_company_archived': fixture['company'], 'users_archived': True,
                    'approval_and_audit_history_preserved': True, 'voyage_cancelled': True}

    try:
        owned = prepare()
        report['fixture_company_id'] = owned['company']
        with registry.cursor() as first, registry.cursor() as second:
            env1 = env_for(first, owned['company'], owned['approvers'][0])
            env2 = env_for(second, owned['company'], owned['approvers'][1])
            backends = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
            if backends[0] == backends[1]:
                raise AssertionError('Separate PostgreSQL backends are required.')
            report['backend_pids'] = backends
            env1['mg.voyage'].browse(owned['voyage']).action_approve()
            try:
                with second.savepoint():
                    env2['mg.voyage'].browse(owned['voyage']).action_approve()
            except LockError:
                report['concurrent_vote_blocked'] = True
            else:
                raise AssertionError('A concurrent vote unexpectedly bypassed the document lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, owned['company'], owned['approvers'][1])
            voyage = env['mg.voyage'].browse(owned['voyage'])
            voyage.action_approve()
            if voyage.state != 'approved':
                raise AssertionError('The independent retry did not reach quorum.')
            decisions = env['mg.approval.decision'].search([('request_id', '=', owned['request'])])
            if len(decisions) != 2 or set(decisions.actor_id.ids) != set(owned['approvers']):
                raise AssertionError('Expected exactly one decision by each independent actor.')
            retry.commit()
            report['independent_retry_reached_quorum'] = True
        with registry.cursor() as replay:
            env = env_for(replay, owned['company'], owned['approvers'][1])
            try:
                with replay.savepoint():
                    env['mg.voyage'].browse(owned['voyage']).action_approve()
            except UserError:
                report['duplicate_vote_rejected'] = True
            else:
                raise AssertionError('An approved request accepted a duplicate decision.')
            replay.rollback()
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
