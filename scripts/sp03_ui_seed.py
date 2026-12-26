#!/usr/bin/env python3
"""Isolated UI fixtures; credentials remain in a private, ignored runtime file."""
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
    parser.add_argument('--database', default='mg_mms_sp03_dev_test')
    parser.add_argument('--cleanup', action='store_true')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Use a disposable mg_*test* database.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    private = root / '.runtime/sp03-ui-accounts.json'
    with Registry(args.database).cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True})
        if args.cleanup:
            fixture = json.loads(private.read_text())
            if fixture['database'] != args.database:
                raise RuntimeError('Fixture database mismatch.')
            env['res.users'].browse([a['id'] for a in fixture['accounts']]).write({'active': False})
            env['mg.vessel'].browse(fixture['vessel']).write({'active': False})
            env['mg.approval.policy'].browse(fixture['policy']).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            private.unlink()
            print('UI users/company archived; private credentials removed; history retained.')
            return
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state', '=', 'installed')])._update_translations(
            filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = env['res.company'].create({'name': 'SP03 UI TEST ' + token})
        env = env(context=dict(env.context, allowed_company_ids=company.ids))
        manager_groups = [env.ref(x).id for x in [
            'mg_vessel_management.group_agreement_manager', 'stock.group_stock_user',
            'analytic.group_analytic_accounting', 'maintenance.group_equipment_manager', 'hr.group_hr_user']]
        accounts = []
        for language, role in [('en_US', 'manager'), ('ar_001', 'manager'), ('en_US', 'approver')]:
            login = 'sp03_ui_' + secrets.token_hex(6)
            password = secrets.token_urlsafe(28)
            user = env['res.users'].create({'name': 'SP03 UI ' + role + ' ' + language,
                'login': login, 'password': password, 'lang': language,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(manager_groups if role == 'manager' else
                    env.ref('mg_maritime_governance.group_maritime_operator').ids)]})
            accounts.append({'id': user.id, 'language': language, 'role': role,
                             'login': login, 'password': password})
        parties = env['res.partner'].create([{'name': 'UI contractual ' + kind + ' ' + token,
            'company_id': company.id} for kind in ['owner', 'payer', 'operator', 'customer']])
        category = env['mg.reference.type'].create({'name': 'UI bunker service ' + token,
            'code': 'UI-COST-' + token, 'kind': 'cost', 'company_id': company.id})
        typ = env['mg.vessel.type'].create({'name': 'UI General Cargo ' + token,
            'company_id': company.id, 'block_critical_maintenance': False})
        stores = env['stock.location'].create({'name': 'UI vessel stores ' + token,
            'usage': 'internal', 'company_id': company.id})
        plan = env['account.analytic.plan'].create({'name': 'UI fleet dimension ' + token})
        analytic = env['account.analytic.account'].create({'name': 'UI vessel cost center ' + token,
            'plan_id': plan.id, 'company_id': company.id})
        vessel = env['mg.vessel'].create({'name': 'UI General Cargo Vessel ' + token,
            'code': 'SP03-UI-' + token, 'company_id': company.id, 'vessel_type_id': typ.id,
            'owner_id': parties[0].id, 'operator_id': parties[2].id,
            'stock_location_id': stores.id, 'analytic_account_id': analytic.id,
            'dwt': 12000, 'bale_capacity_m3': 14000, 'operational_state': 'available'})
        env['maintenance.equipment'].create({'name': 'UI Main Engine ' + token,
            'company_id': company.id, 'mg_vessel_id': vessel.id})
        env['mg.vessel.hold'].create({'vessel_id': vessel.id, 'name': 'UI Hold 1',
            'code': 'UI-H1', 'source_reference': 'SYNTHETIC UI TEST PLAN',
            'volume_m3': 7000, 'maximum_weight_t': 5500})
        ports = env['mg.location'].create([{'name': 'UI port ' + str(i) + ' ' + token,
            'code': 'UI-' + str(i) + '-' + token, 'company_id': company.id,
            'country_id': env.ref('base.tr').id} for i in range(2)])
        start = fields.Datetime.now() + timedelta(days=30)
        voyage = env['mg.voyage'].create({'name': 'UI-VOY-' + token, 'vessel_id': vessel.id,
            'company_id': company.id, 'origin_id': ports[0].id, 'destination_id': ports[1].id,
            'planned_start': start, 'planned_end': start + timedelta(days=3)})
        agreement = env['mg.vessel.agreement'].with_user(accounts[0]['id']).create({
            'name': 'UI Management Agreement ' + token, 'reference': 'UI-MA-' + token,
            'company_id': company.id, 'partner_id': parties[3].id, 'amount': 100,
            'currency_id': company.currency_id.id, 'agreement_type': 'managed',
            'vessel_ids': [Command.set(vessel.ids)],
            'effective_from': fields.Date.today() - timedelta(days=30),
            'effective_until': fields.Date.today() + timedelta(days=365)})
        env['mg.vessel.agreement.party'].create({'agreement_id': agreement.id,
            'vessel_id': vessel.id, 'company_id': company.id,
            'role': 'legal_owner', 'partner_id': parties[0].id})
        env['mg.vessel.responsibility'].create({'agreement_id': agreement.id,
            'vessel_id': vessel.id, 'company_id': company.id, 'cost_category_id': category.id,
            'responsible_partner_id': parties[2].id, 'cost_bearer_id': parties[0].id,
            'payer_id': parties[1].id, 'revenue_beneficiary_id': parties[3].id})
        policy = env['mg.approval.policy'].create({'name': 'UI explicit test policy ' + token,
            'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.vessel.agreement'),
            'minimum_amount': 0, 'approver_ids': [Command.set([accounts[2]['id']])], 'quorum': 1})
        agreement.action_submit()
        fixture = {'database': args.database, 'base_url': 'http://127.0.0.1:18094',
            'output': str(root / '.runtime/sp03-ui'), 'company': company.id,
            'vessel': vessel.id, 'voyage': voyage.id, 'agreement': agreement.id,
            'policy': policy.id, 'accounts': accounts,
            'amendment_date': fields.Date.to_string(fields.Date.today()),
            'vessel_action': env.ref('mg_vessel.action_vessels').id,
            'agreement_action': env.ref('mg_vessel_management.action_agreements').id}
        private.write_text(json.dumps(fixture, indent=2) + '\n')
        private.chmod(0o600)
        cursor.commit()
        print('Isolated SP03 UI fixtures prepared; credentials not printed.')


if __name__ == '__main__':
    main()
