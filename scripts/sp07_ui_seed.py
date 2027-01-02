#!/usr/bin/env python3
"""Prepare/retire synthetic SP07 browser accounts and original native finance.

Credentials stay in a mode0600 runtime file. Native supplier bills/payments are
test fixtures, never production data; the browser workflow must add no ledger
transactions. Only localhost and disposable test databases are accepted.
"""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
import secrets
import sys

from sp06_package import source_fingerprint
from sp06_preservation import closure

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:18140')
    parser.add_argument('--cleanup', action='store_true')
    args = parser.parse_args()
    if not args.database.startswith('mg_mms_sp07') or 'test' not in args.database:
        parser.error('Use a disposable MG-SP07 test database.')
    if not args.base_url.startswith(('http://127.0.0.1:', 'http://localhost:')):
        parser.error('Use the localhost test service.')
    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa:F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{ROOT / "custom_addons"}',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'), '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    private = ROOT / '.runtime/sp07-ui-fixture.json'
    output = ROOT / '.runtime/sp07-ui'
    output.mkdir(exist_ok=True)
    with Registry(args.database).cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
        if args.cleanup:
            data = json.loads(private.read_text())
            if data['database'] != args.database:
                raise RuntimeError('The UI fixture belongs to another disposable database.')
            company = data['company']
            after = {name: env[name].search_count([('company_id', '=', company)]) for name in data['initial_native_counts']}
            for name in ('mg.port.agency.appointment', 'mg.port.pda', 'mg.port.fda', 'mg.maritime.document'):
                env[name].search([('company_id', '=', company)]).write({'active': False})
            env['mg.approval.policy'].browse(data['policies']).write({'active': False})
            env['res.users'].browse([user['id'] for user in data['accounts']]).write({'active': False})
            env['mg.vessel'].browse(data['vessel']).write({'active': False})
            env['mg.shipment'].browse([case['shipment'] for case in data['cases']]).write({'active': False})
            env['res.company'].browse(company).write({'active': False})
            cursor.commit()
            result_path = output / 'results.json'
            if result_path.exists():
                result = json.loads(result_path.read_text())
                result['cleanup'] = {'synthetic_users_company_sources_archived': True,
                    'native_finance_seed_facts_retained': True, 'private_credentials_removed': True,
                    'native_counts_before_browser': data['initial_native_counts'], 'native_counts_after_browser': after,
                    'no_browser_created_native_financial_or_stock_transactions': after == data['initial_native_counts']}
                result['passed'] = result['passed'] and after == data['initial_native_counts']
                result_path.write_text(json.dumps(result, indent=2) + '\n')
            private.unlink()
            if after != data['initial_native_counts']:
                raise RuntimeError('The browser workflow unexpectedly changed native stock/finance counts.')
            print('SP07 synthetic accounts and sources archived; credentials removed; native seed facts retained.')
            return
        if private.exists():
            raise RuntimeError('An isolated SP07 UI fixture already exists; clean it up first.')
        for name in ('mg_port_agency', 'mg_maritime_documents'):
            if not env['ir.module.module'].search_count([('name', '=', name), ('state', '=', 'installed')]):
                raise RuntimeError('Install actual SP07 modules before the browser rehearsal.')
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state', '=', 'installed')])._update_translations(filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = env['res.company'].create({'name': 'SP07 UI TEST ' + token, 'iap_enrich_auto_done': True})
        env = env(context=dict(env.context, allowed_company_ids=company.ids))
        groups = (env.ref('mg_chartering.group_chartering_manager')
            | env.ref('mg_port_agency.group_agency_manager') | env.ref('mg_port_agency.group_agency_finance')
            | env.ref('mg_maritime_documents.group_document_manager'))
        accounts = []
        for language in ('en_US', 'ar_001'):
            for role in ('maker', 'approver', 'issuer'):
                login = 'sp07_ui_' + role + '_' + language + '_' + token
                password = secrets.token_urlsafe(24)
                user = env['res.users'].create({'name': 'SP07 UI ' + role + ' ' + language,
                    'login': login, 'password': password, 'lang': language,
                    'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                    'group_ids': [Command.set(groups.ids)]})
                accounts.append({'id': user.id, 'login': login, 'password': password, 'language': language, 'role': role})
        agent = env['res.partner'].create({'name': 'SP07 UI synthetic agent', 'company_id': company.id})
        vtype = env['mg.vessel.type'].create({'name': 'SP07 UI cargo vessel type', 'company_id': company.id,
            'block_critical_maintenance': False})
        vessel = env['mg.vessel'].create({'name': 'SP07 UI vessel ' + token, 'code': 'SP07-UI-' + token,
            'company_id': company.id, 'vessel_type_id': vtype.id, 'operational_state': 'available', 'dwt': 1000})
        ports = env['mg.location'].create([{'name': 'SP07 UI port ' + key, 'code': 'SP07-UI-' + key + '-' + token,
            'company_id': company.id, 'country_id': env.ref('base.tr').id, 'kind': 'port'} for key in ('O', 'D')])
        issuers = [u['id'] for u in accounts if u['role'] == 'issuer']
        approvers = [u['id'] for u in accounts if u['role'] == 'approver']
        policies = env['mg.approval.policy']
        for model in ('mg.port.agency.appointment', 'mg.port.pda', 'mg.port.fda', 'mg.maritime.document'):
            policies |= env['mg.approval.policy'].create({'name': 'SP07 synthetic browser authority ' + model,
                'company_id': company.id, 'model_id': env['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set(approvers)], 'quorum': 1})
        authority = env['mg.maritime.document.type'].create({'name': 'SP07 UI synthetic manifest authority',
            'code': 'SP07-UI-' + token, 'kind': 'manifest', 'company_id': company.id,
            'authority_reference': 'Synthetic browser authority; not a production legal policy',
            'issuer_ids': [Command.set(issuers)], 'effective_from': fields.Date.today()})
        Account = env['account.account'].with_company(company)
        expense, payable, outstanding = Account.create([
            {'name': 'SP07 UI native expense', 'code': 'S7UIEXP', 'account_type': 'expense', 'company_ids': [Command.set(company.ids)]},
            {'name': 'SP07 UI native payable', 'code': 'S7UIPAY', 'account_type': 'liability_payable', 'reconcile': True, 'company_ids': [Command.set(company.ids)]},
            {'name': 'SP07 UI native outstanding', 'code': 'S7UIOUT', 'account_type': 'asset_current', 'reconcile': True, 'company_ids': [Command.set(company.ids)]}])
        agent.with_company(company).property_account_payable_id = payable
        purchase = env['account.journal'].create({'name': 'SP07 UI vendor bills', 'code': 'S7B', 'type': 'purchase',
            'company_id': company.id, 'default_account_id': expense.id})
        bank = env['account.journal'].create({'name': 'SP07 UI bank register', 'code': 'S7N', 'type': 'bank', 'company_id': company.id})
        bank.outbound_payment_method_line_ids.payment_account_id = outstanding
        cases = []
        for key, language in (('desktop-en', 'en_US'), ('mobile-en', 'en_US'), ('desktop-ar', 'ar_001'), ('mobile-ar', 'ar_001')):
            maker = next(u for u in accounts if u['role'] == 'maker' and u['language'] == language)
            actor = env(user=maker['id'])
            now = fields.Datetime.now()
            voyage = actor['mg.voyage'].create({'company_id': company.id, 'vessel_id': vessel.id,
                'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': now - timedelta(days=1), 'planned_end': now + timedelta(days=2),
                'voyage_type': 'laden', 'currency_id': company.currency_id.id, 'amount': 0})
            call = actor['mg.voyage.port.call'].create({'voyage_id': voyage.id, 'port_id': ports[0].id,
                'planned_start': now - timedelta(hours=3), 'planned_end': now - timedelta(hours=1), 'agent_id': agent.id})
            appointment = actor['mg.port.agency.appointment'].create({'port_call_id': call.id, 'partner_id': agent.id,
                'contract_reference': 'SP07 UI agency instructions ' + key, 'effective_from': fields.Date.today()})
            shipment = actor['mg.shipment'].create({'company_id': company.id, 'partner_id': agent.id,
                'origin_id': ports[0].id, 'destination_id': ports[1].id})
            actor['mg.voyage.cargo'].create({'voyage_id': voyage.id, 'shipment_id': shipment.id,
                'description': 'SP07 UI customer cargo reference', 'weight_tonnes': 10, 'volume_m3': 10})
            document = actor['mg.maritime.document'].create({'type_id': authority.id, 'vessel_id': vessel.id,
                'voyage_id': voyage.id, 'port_call_id': call.id, 'shipment_id': shipment.id,
                'title': 'بيان حمولة تجريبي' if language == 'ar_001' else 'SP07 UI reviewed cargo manifest',
                'content': 'بضائع عامة مملوكة للعميل. سجل اختبار فقط.' if language == 'ar_001' else 'Customer-owned general cargo. Synthetic browser fixture only.',
                'document_language': language})
            bill = env['account.move'].with_company(company).create({'company_id': company.id,
                'partner_id': agent.id, 'move_type': 'in_invoice', 'journal_id': purchase.id,
                'invoice_date': fields.Date.today(), 'currency_id': company.currency_id.id,
                'ref': 'SP07 UI ORIGINAL ' + key, 'invoice_line_ids': [Command.create({
                    'name': 'SP07 UI original native port charge', 'account_id': expense.id,
                    'quantity': 1, 'price_unit': 110, 'tax_ids': [Command.clear()]})]})
            bill.action_post()
            payment = env['account.payment'].with_company(company).create({'company_id': company.id,
                'journal_id': bank.id, 'partner_id': agent.id, 'payment_type': 'outbound', 'partner_type': 'supplier',
                'amount': 30, 'currency_id': company.currency_id.id})
            payment.action_post()
            cases.append({'key': key, 'language': language, 'appointment': appointment.id, 'document': document.id,
                'shipment': shipment.id, 'voyage': voyage.id, 'call': call.id, 'bill': bill.id, 'payment': payment.id})
        modules = sorted(closure(ROOT / 'custom_addons'))
        data = {'database': args.database, 'base_url': args.base_url, 'company': company.id,
            'vessel': vessel.id, 'agent': agent.id, 'accounts': accounts, 'cases': cases, 'policies': policies.ids,
            'custom_modules': modules, 'custom_source_sha256_before': source_fingerprint(modules),
            'output': str(output), 'actions': {key: env.ref(value).id for key, value in {
                'appointment': 'mg_port_agency.action_appointment', 'pda': 'mg_port_agency.action_pda',
                'fda': 'mg_port_agency.action_fda', 'document': 'mg_maritime_documents.action_documents'}.items()},
            'initial_native_counts': {name: env[name].search_count([('company_id', '=', company.id)])
                for name in ('account.move', 'account.move.line', 'account.payment', 'stock.picking', 'stock.move')}}
        private.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        private.chmod(0o600)
        cursor.commit()
        print('Prepared four synthetic bilingual browser cases; private credentials: .runtime/sp07-ui-fixture.json')


if __name__ == '__main__':
    main()
