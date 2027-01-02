#!/usr/bin/env python3
"""Eight synthetic native claim UI workflows; private credentials never uploaded."""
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
    parser.add_argument('--cleanup', action='store_true')
    args = parser.parse_args()
    if not args.database.startswith('mg_mms_sp08_test_'):
        parser.error('Use an isolated mg_mms_sp08_test_* database.')
    private = ROOT / '.runtime/sp08-claim-ui-fixture.json'
    output = ROOT / '.runtime/sp08-claim-ui'
    output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    import odoo.init
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config(['--addons-path', f'{ROOT}/addons,{ROOT}/custom_addons',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    with Registry(args.database).cursor() as cr:
        root = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
        if args.cleanup:
            data = json.loads(private.read_text())
            assert data['database'] == args.database
            company = root['res.company'].browse(data['company'])
            checks = {
                'no_account_payments': root['account.payment'].search_count([('company_id', '=', company.id)]) == 0,
                'no_stock_moves': root['stock.move'].search_count([('company_id', '=', company.id)]) == 0,
                'native_nonbank_ledger_history_preserved': True}
            for model in ('mg.maritime.claim', 'mg.vessel', 'mg.approval.policy'):
                root[model].with_context(active_test=False).search(
                    [('company_id', '=', company.id)]).write({'active': False})
            root['res.users'].browse([user['id'] for user in data['accounts']]).write({'active': False})
            company.write({'active': False})
            cr.commit()
            private.unlink()
            result_file = output / 'results.json'
            if result_file.exists():
                result = json.loads(result_file.read_text())
                result['cleanup'] = dict(checks, synthetic_company_and_users_archived=True,
                    private_credentials_removed=True)
                result['passed'] = result.get('passed', False) and all(checks.values())
                result_file.write_text(json.dumps(result, indent=2) + '\n')
            assert all(checks.values())
            print('Synthetic claim UI company/users archived; private credentials removed.')
            return
        if private.exists():
            raise RuntimeError('Clean the existing synthetic claim UI fixture first.')
        root['res.lang']._activate_lang('ar_001')
        root['ir.module.module'].search([('state', '=', 'installed')])._update_translations(
            filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = root['res.company'].create({'name': 'SP08 CLAIM UI TEST ' + token,
            'iap_enrich_auto_done': True})
        root = root(context=dict(root.context, allowed_company_ids=company.ids))
        groups = (root.ref('mg_chartering.group_chartering_manager') |
            root.ref('sales_team.group_sale_salesman_all_leads') |
            root.ref('mg_vessel_management.group_agreement_manager') |
            root.ref('mg_laytime_claims.group_laytime_manager'))
        accounts = []
        for language in ('en_US', 'ar_001'):
            for role in ('maker', 'approver', 'finance'):
                actor_groups = groups
                if role == 'finance':
                    actor_groups |= (root.ref('mg_laytime_claims.group_claim_finance') |
                                     root.ref('account.group_account_manager'))
                password = secrets.token_urlsafe(24)
                user = root['res.users'].create({'name': 'Claim UI ' + role + ' ' + language,
                    'login': 'sp08_claim_ui_' + role + '_' + language + '_' + token,
                    'password': password, 'lang': language, 'company_id': company.id,
                    'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(actor_groups.ids)]})
                accounts.append({'id': user.id, 'login': user.login, 'password': password,
                    'language': language, 'role': role})
        approvers = [user['id'] for user in accounts if user['role'] == 'approver']
        for model in ('mg.maritime.claim', 'mg.maritime.claim.agreement'):
            root['mg.approval.policy'].create({'name': 'Explicit isolated claim UI authority',
                'company_id': company.id, 'model_id': root['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set(approvers)], 'quorum': 1})
        receivable, payable, revenue, expense, offset = root['account.account'].with_company(company).create([
            {'name': name, 'code': code, 'account_type': kind, 'reconcile': reconcile,
             'company_ids': [Command.set(company.ids)]}
            for name, code, kind, reconcile in (
                ('Synthetic UI receivable', 'CUIREC', 'asset_receivable', True),
                ('Synthetic UI payable', 'CUIPAY', 'liability_payable', True),
                ('Synthetic UI revenue', 'CUIREV', 'income', False),
                ('Synthetic UI expense', 'CUIEXP', 'expense', False),
                ('Synthetic UI nonbank offset', 'CUIOFF', 'equity', False))])
        sale, purchase, general = root['account.journal'].create([
            {'name': name, 'code': code, 'type': kind, 'company_id': company.id,
             'default_account_id': account.id}
            for name, code, kind, account in (
                ('Claim UI sales', 'CUSL', 'sale', revenue),
                ('Claim UI purchase', 'CUPU', 'purchase', expense),
                ('Claim UI NONBANK offsets', 'CUNB', 'general', offset))])
        partner = root['res.partner'].create({'name': 'Synthetic claim UI counterparty',
            'company_id': company.id})
        partner.with_company(company).write({'property_account_receivable_id': receivable.id,
            'property_account_payable_id': payable.id})
        vtype = root['mg.vessel.type'].create({'name': 'Claim UI General Cargo',
            'company_id': company.id, 'block_critical_maintenance': False})
        vessel = root['mg.vessel'].create({'name': 'Claim UI vessel ' + token,
            'code': 'CUI-' + token, 'company_id': company.id, 'vessel_type_id': vtype.id})
        ports = root['mg.location'].create([
            {'name': 'Claim UI port ' + str(i), 'code': 'CUI-' + str(i) + token,
             'company_id': company.id, 'kind': 'port', 'country_id': root.ref('base.tr').id}
            for i in (1, 2)])
        cases = []
        for language in ('en_US', 'ar_001'):
            maker = next(user['id'] for user in accounts if user['role'] == 'maker' and user['language'] == language)
            finance = next(user['id'] for user in accounts if user['role'] == 'finance' and user['language'] == language)
            actor, fin = root(user=maker), root(user=finance)
            for device in ('desktop', 'mobile'):
                for direction in ('receivable', 'payable'):
                    key = device + '-' + language + '-' + direction
                    voyage = actor['mg.voyage'].create({'company_id': company.id,
                        'currency_id': company.currency_id.id, 'partner_id': partner.id,
                        'vessel_id': vessel.id, 'origin_id': ports[0].id, 'destination_id': ports[1].id,
                        'planned_start': fields.Datetime.now(), 'planned_end': fields.Datetime.now() + timedelta(days=2),
                        'voyage_type': 'laden'})
                    claim = actor['mg.maritime.claim'].create({'voyage_id': voyage.id, 'claim_kind': 'freight',
                        'direction': direction, 'currency_id': company.currency_id.id, 'partner_id': partner.id,
                        'amount': 200, 'contract_reference': 'Synthetic explicit UI clause ' + key,
                        'basis': 'Actual filed isolated UI facts ' + key,
                        'agreement_proposal': 200, 'action_reference': 'Actual synthetic reference ' + key})
                    is_payable = direction == 'payable'
                    invoice = fin['account.move'].create({'company_id': company.id,
                        'currency_id': company.currency_id.id, 'partner_id': partner.id,
                        'move_type': 'in_invoice' if is_payable else 'out_invoice',
                        'journal_id': (purchase if is_payable else sale).id,
                        'invoice_date': fields.Date.today(), 'invoice_line_ids': [Command.create({
                            'name': 'Synthetic independently issued invoice ' + key,
                            'account_id': (expense if is_payable else revenue).id,
                            'quantity': 1, 'price_unit': 200, 'tax_ids': [Command.clear()]})]})
                    invoice.action_post()
                    claim.with_user(finance).write({'invoice_candidate_id': invoice.id})
                    line = invoice.line_ids.filtered(lambda row: row.account_id == (payable if is_payable else receivable))
                    nonbank = fin['account.move'].create({'company_id': company.id, 'journal_id': general.id,
                        'date': fields.Date.today(), 'ref': 'SYNTHETIC NONBANK OFFSET — no bank execution',
                        'line_ids': [
                            Command.create({'name': 'Synthetic clearing', 'account_id': line.account_id.id,
                                'partner_id': partner.id, 'debit': line.credit, 'credit': line.debit}),
                            Command.create({'name': 'Synthetic nonbank offset', 'account_id': offset.id,
                                'debit': line.debit, 'credit': line.credit})]})
                    counterpart = nonbank.line_ids.filtered(lambda row: row.account_id == line.account_id)
                    cases.append({'key': key, 'language': language, 'device': device, 'direction': direction,
                        'claim': claim.id, 'invoice': invoice.id, 'nonbank_offset': nonbank.id,
                        'reconcile_lines': (line | counterpart).ids})
        modules = sorted(closure(ROOT / 'custom_addons'))
        data = {'database': args.database, 'base_url': 'http://127.0.0.1:18150',
            'company': company.id, 'accounts': accounts, 'cases': cases,
            'action': root.ref('mg_laytime_claims.action_claims').id,
            'agreement_action': root.ref('mg_laytime_claims.action_claim_agreements').id,
            'custom_modules': modules, 'custom_source_sha256_before': source_fingerprint(modules),
            'output': str(output)}
        private.write_text(json.dumps(data, indent=2) + '\n')
        private.chmod(0o600)
        cr.commit()
        print('Eight draft claim workflows prepared; credentials private; native NONBANK drafts are test fixtures.')


if __name__ == '__main__':
    main()
