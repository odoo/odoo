#!/usr/bin/env python3
"""Prepare/retire isolated SP02 browser fixtures; passwords stay in a private file."""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
import secrets
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='mg_mms_sp02_dev_test')
    parser.add_argument('--cleanup', action='store_true')
    parser.add_argument('--fixture', type=Path, default=root / '.runtime/sp02-ui-accounts.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database is allowed.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, SUPERUSER_ID, fields
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    with Registry(args.database).cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True})
        if args.cleanup:
            fixture = json.loads(args.fixture.read_text())
            if fixture['database'] != args.database:
                raise RuntimeError('Fixture database mismatch.')
            env = env(context=dict(env.context, allowed_company_ids=[fixture['company']]))
            voyage = env['mg.voyage'].browse(fixture['voyage'])
            if voyage.state in ('draft', 'planned', 'pending', 'approved', 'rejected'):
                voyage.action_cancel()
            env['mg.approval.policy'].browse(fixture['policy']).write({'active': False})
            env['mg.vessel'].browse(fixture['vessel']).write({'active': False})
            env['res.users'].browse([account['id'] for account in fixture['accounts']]).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            args.fixture.unlink()
            print('Disposable UI users/company archived; private password file removed; evidence history retained.')
            return
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state', '=', 'installed')])._update_translations(
            filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = env['res.company'].create({'name': 'SP02 UI TEST ' + token})
        env = env(context=dict(env.context, allowed_company_ids=company.ids))
        groups = [env.ref('base.group_user').id,
                  env.ref('mg_maritime_governance.group_governance_officer').id]
        accounts = []
        for language, role in [('en_US', 'officer'), ('ar_001', 'officer'), ('en_US', 'approver')]:
            login = 'sp02_ui_' + secrets.token_hex(5)
            password = secrets.token_urlsafe(28)
            user = env['res.users'].create({'name': 'SP02 UI ' + role + ' ' + language + ' ' + token,
                'login': login, 'password': password, 'lang': language,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(groups if role == 'officer' else
                    [env.ref('base.group_user').id, env.ref('mg_maritime_governance.group_maritime_operator').id])]})
            accounts.append({'language': language, 'role': role, 'login': login, 'password': password, 'id': user.id})
        typ = env['mg.vessel.type'].create({'name': 'SP02 UI fixture type ' + token,
            'company_id': company.id, 'block_critical_maintenance': False})
        vessel = env['mg.vessel'].create({'name': 'SP02 UI fixture vessel ' + token,
            'code': 'SP02-UI-' + token, 'company_id': company.id, 'vessel_type_id': typ.id})
        ports = env['mg.location'].create([{'name': 'SP02 UI port ' + str(i) + ' ' + token,
            'code': 'SP02-UI-' + str(i) + '-' + token, 'company_id': company.id,
            'country_id': env.ref('base.tr').id, 'kind': 'port'} for i in range(2)])
        policy = env['mg.approval.policy'].create({'name': 'SP02 UI policy ' + token,
            'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
            'minimum_amount': 0, 'approver_ids': [Command.set([accounts[2]['id']])], 'quorum': 1})
        start = fields.Datetime.now() + timedelta(days=90)
        voyage = env['mg.voyage'].create({'name': 'SP02-UI-' + token, 'company_id': company.id,
            'currency_id': company.currency_id.id, 'vessel_id': vessel.id,
            'origin_id': ports[0].id, 'destination_id': ports[1].id,
            'planned_start': start, 'planned_end': start + timedelta(days=2), 'amount': 100})
        voyage.action_submit()
        delegation = env['mg.approval.delegation'].with_user(accounts[0]['id']).create({
            'name': 'SP02 UI draft delegation ' + token, 'company_id': company.id,
            'principal_id': accounts[2]['id'], 'delegate_id': accounts[1]['id'],
            'date_start': fields.Datetime.now(), 'date_end': fields.Datetime.now() + timedelta(days=1),
            'model_id': env['ir.model']._get_id('mg.voyage'), 'policy_id': policy.id})
        fixture = {'database': args.database, 'base_url': 'http://127.0.0.1:18084',
            'output': str(root / '.runtime/sp02-ui'), 'accounts': accounts, 'company': company.id,
            'vessel': vessel.id, 'policy': policy.id, 'voyage': voyage.id,
            'request': voyage.approval_request_id.id, 'delegation': delegation.id,
            'actions': {key: env.ref(xmlid).id for key, xmlid in {
                'policy': 'mg_logistics_approval.action_policies',
                'request': 'mg_logistics_approval.action_requests',
                'delegation': 'mg_maritime_governance.action_delegations',
                'voyage': 'mg_voyage.action_voyages'}.items()}}
        args.fixture.parent.mkdir(parents=True, exist_ok=True)
        args.fixture.write_text(json.dumps(fixture, indent=2) + '\n')
        args.fixture.chmod(0o600)
        cursor.commit()
        print('Isolated SP02 UI fixtures created; account credentials retained only in a private runtime file.')


if __name__ == '__main__':
    main()
