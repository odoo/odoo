#!/usr/bin/env python3
"""Disposable SP04 native UI records; credentials are private and ignored."""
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
    parser.add_argument('--database', default='mg_mms_sp04_dev_test')
    parser.add_argument('--base-url', default='http://127.0.0.1:18104')
    parser.add_argument('--cleanup', action='store_true')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Use a disposable mg_*test* database.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    private = root / '.runtime/sp04-ui-accounts.json'
    with Registry(args.database).cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True})
        if args.cleanup:
            data = json.loads(private.read_text())
            if data['database'] != args.database:
                raise RuntimeError('Fixture database mismatch.')
            env['res.users'].browse([a['id'] for a in data['accounts']]).write({'active': False})
            env['mg.approval.policy'].browse(data['policies']).write({'active': False})
            env['mg.vessel'].browse(data['vessel']).write({'active': False})
            env['res.company'].browse(data['company']).write({'active': False})
            cursor.commit()
            private.unlink()
            print('UI users/company archived; private credentials removed; history retained.')
            return
        if private.exists():
            raise RuntimeError('A UI fixture already exists; clean up or preserve its private file before reseeding.')
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state', '=', 'installed')])._update_translations(
            filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = env['res.company'].create({'name': 'SP04 UI TEST ' + token})
        env = env(context=dict(env.context, allowed_company_ids=company.ids))
        accounts = []
        for language, role in [('en_US', 'manager'), ('ar_001', 'manager'), ('en_US', 'approver')]:
            groups = ['mg_chartering.group_chartering_user', 'sales_team.group_sale_salesman_all_leads']
            if role == 'manager':
                groups += ['mg_chartering.group_chartering_manager',
                    'mg_vessel_management.group_agreement_manager', 'analytic.group_analytic_accounting']
            login = 'sp04_ui_' + secrets.token_hex(6)
            password = secrets.token_urlsafe(28)
            user = env['res.users'].create({'name': 'SP04 UI ' + role + ' ' + language,
                'login': login, 'password': password, 'lang': language,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set([env.ref(group).id for group in groups])]})
            accounts.append({'id': user.id, 'language': language, 'role': role,
                'login': login, 'password': password})
        maker = accounts[0]['id']; approver = accounts[2]['id']
        def actor(record, user=maker):
            return record.with_user(user).with_context(allowed_company_ids=company.ids)
        parties = env['res.partner'].create([{'name': 'UI contractual ' + kind + ' ' + token,
            'company_id': company.id} for kind in ['owner', 'payer', 'operator', 'customer']])
        category = env['mg.reference.type'].create({'name': 'UI port service ' + token,
            'code': 'UI-SP04-' + token, 'kind': 'cost', 'company_id': company.id})
        typ = env['mg.vessel.type'].create({'name': 'UI General Cargo ' + token,
            'company_id': company.id, 'block_critical_maintenance': False})
        vessel = env['mg.vessel'].create({'name': 'UI General Cargo Vessel ' + token,
            'code': 'SP04-UI-' + token, 'company_id': company.id, 'vessel_type_id': typ.id,
            'owner_id': parties[0].id, 'operator_id': parties[2].id,
            'dwt': 12000, 'bale_capacity_m3': 14000, 'operational_state': 'available'})
        policies = []
        for model in ['mg.vessel.agreement', 'mg.charter.fixture', 'mg.voyage.estimate']:
            policies += env['mg.approval.policy'].create({'name': 'UI explicit test authority ' + model,
                'company_id': company.id, 'model_id': env['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set([approver])], 'quorum': 1}).ids
        agreement = actor(env['mg.vessel.agreement']).create({
            'name': 'UI Management Agreement ' + token, 'reference': 'UI-SP04-MA-' + token,
            'company_id': company.id, 'partner_id': parties[3].id, 'amount': 100,
            'currency_id': company.currency_id.id, 'agreement_type': 'managed',
            'vessel_ids': [Command.set(vessel.ids)],
            'effective_from': fields.Date.today() - timedelta(days=30),
            'effective_until': fields.Date.today() + timedelta(days=365)})
        actor(env['mg.vessel.agreement.party']).create({'agreement_id': agreement.id,
            'vessel_id': vessel.id, 'company_id': company.id,
            'role': 'legal_owner', 'partner_id': parties[0].id})
        actor(env['mg.vessel.responsibility']).create({'agreement_id': agreement.id,
            'vessel_id': vessel.id, 'company_id': company.id, 'cost_category_id': category.id,
            'responsible_partner_id': parties[2].id, 'cost_bearer_id': parties[0].id,
            'payer_id': parties[1].id, 'revenue_beneficiary_id': parties[3].id})
        agreement.action_submit(); actor(agreement, approver).action_approve(); agreement.action_activate()
        lead = actor(env['crm.lead']).create({'name': 'UI Chartering Opportunity ' + token,
            'type': 'opportunity', 'partner_id': parties[3].id, 'company_id': company.id,
            'user_id': maker, 'mg_maritime_inquiry': True,
            'mg_vessel_ids': [Command.set(vessel.ids)]})
        product = env['product.product'].create({'name': 'UI Freight Service ' + token,
            'type': 'service', 'invoice_policy': 'order', 'taxes_id': [Command.clear()]})
        fuel_product = env['product.product'].create({'name': 'UI Bunker Fuel ' + token,
            'type': 'consu', 'taxes_id': [Command.clear()]})
        quote = actor(env['sale.order']).create({'company_id': company.id,
            'partner_id': parties[3].id, 'user_id': maker, 'opportunity_id': lead.id,
            'order_line': [Command.create({'product_id': product.id,
                'product_uom_qty': 1000, 'price_unit': 50, 'tax_ids': [Command.clear()]})]})
        fixture = actor(env['mg.charter.fixture']).create({'sale_order_id': quote.id,
            'lead_id': lead.id, 'agreement_id': agreement.id,
            'vessel_ids': [Command.set(vessel.ids)],
            'laycan_from': fields.Date.today() + timedelta(days=14),
            'laycan_to': fields.Date.today() + timedelta(days=17),
            'cargo_tonnes': 1000, 'cargo_description': 'Synthetic general cargo for isolated UI verification'})
        tce = actor(env['mg.voyage.tce.policy']).create({'name': 'UI explicit total-days policy ' + token,
            'company_id': company.id, 'definition': 'SYNTHETIC TEST POLICY: revenue less port and bunker cost divided by total days.',
            'denominator': 'total_days', 'include_bunker': True,
            'cost_category_ids': [Command.set(category.ids)],
            'effective_from': fields.Date.today() - timedelta(days=30)})
        estimate = actor(env['mg.voyage.estimate']).create({'company_id': company.id, 'fixture_id': fixture.id, 'vessel_id': vessel.id,
            'estimate_date': fields.Date.today(), 'tce_policy_id': tce.id,
            'laden_distance_nm': 240, 'ballast_distance_nm': 120,
            'laden_speed_knots': 10, 'ballast_speed_knots': 10,
            'loading_days': 2, 'discharging_days': 1, 'waiting_days': .5, 'cargo_tonnes': 1000})
        actor(env['mg.voyage.estimate.bunker']).create({'estimate_id': estimate.id,
            'product_id': fuel_product.id, 'sea_laden_tpd': 12, 'sea_ballast_tpd': 10,
            'port_tpd': 2, 'unit_price': 500})
        actor(env['mg.voyage.estimate.line']).create([
            {'estimate_id': estimate.id, 'description': 'UI freight assumption', 'line_type': 'revenue',
             'revenue_kind': 'freight', 'quantity_basis': 'tonnes', 'quantity': 1,
             'currency_id': company.currency_id.id, 'unit_price': 50},
            {'estimate_id': estimate.id, 'description': 'UI port cost assumption', 'line_type': 'voyage_cost',
             'cost_category_id': category.id, 'quantity_basis': 'fixed', 'quantity': 1,
             'currency_id': company.currency_id.id, 'unit_price': 3000}])
        assert fixture.name.startswith('FIX/'), 'A new company must receive a native fixture reference.'
        assert estimate.name.startswith('EST/'), 'A new company must receive a native study reference.'
        assert estimate.partner_id == fixture.partner_id, 'Study customer must default from its native quote.'
        fixture.action_submit(); estimate.action_submit()
        data = {'database': args.database, 'base_url': args.base_url,
            'output': str(root / '.runtime/sp04-ui'), 'company': company.id,
            'vessel': vessel.id, 'agreement': agreement.id, 'lead': lead.id,
            'quote': quote.id, 'fixture': fixture.id, 'estimate': estimate.id,
            'policies': policies, 'accounts': accounts,
            'vessel_action': env.ref('mg_vessel.action_vessels').id,
            'fixture_action': env.ref('mg_chartering.action_charter_fixtures').id,
            'estimate_action': env.ref('mg_voyage_estimation.action_voyage_estimates').id,
            'quote_action': env.ref('sale.action_quotations_with_onboarding').id,
            'lead_action': env.ref('crm.crm_lead_action_pipeline').id}
        private.parent.mkdir(exist_ok=True)
        private.write_text(json.dumps(data, indent=2) + '\n'); private.chmod(0o600)
        cursor.commit()
        print('Isolated SP04 UI fixtures prepared; credentials not printed.')


if __name__ == '__main__':
    main()
