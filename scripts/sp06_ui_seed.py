#!/usr/bin/env python3
"""Prepare isolated general-cargo browser records; keep credentials private."""
import argparse
import ast
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys


def source_fingerprint(root):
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
    if 'mg_general_cargo' not in selected:
        raise AssertionError('The actual suite must contain general cargo.')
    digest = sha256()
    for module in sorted(selected):
        for path in sorted((root / 'custom_addons' / module).rglob('*')):
            if (path.is_file() and '__pycache__' not in path.parts
                    and path.suffix not in ('.pyc', '.pyo')):
                digest.update(str(path.relative_to(root)).encode() + b'\0'
                    + path.read_bytes() + b'\0')
    return sorted(selected), digest.hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='mg_mms_sp06_ui_test')
    parser.add_argument('--base-url', default='http://127.0.0.1:18130')
    parser.add_argument('--cleanup', action='store_true')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Use a disposable mg_*test* database.')
    if not args.base_url.startswith(('http://127.0.0.1:', 'http://localhost:')):
        parser.error('The disposable browser rehearsal uses a localhost server.')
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
    private = root / '.runtime/sp06-ui-accounts.json'
    with Registry(args.database).cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True})
        if args.cleanup:
            data = json.loads(private.read_text())
            if data['database'] != args.database:
                raise RuntimeError('Fixture database mismatch.')
            company_domain = [('company_id', '=', data['company'])]
            after_counts = {model: env[model].search_count(company_domain)
                for model in data['initial_side_effect_counts']}
            no_native_effects = after_counts == data['initial_side_effect_counts']
            env['res.users'].browse([a['id'] for a in data['accounts']]).write({'active': False})
            env['mg.approval.policy'].browse(data['policies']).write({'active': False})
            env['mg.vessel'].browse(data['vessel']).write({'active': False})
            env['mg.shipment'].browse(data['shipment']).write({'active': False})
            env['product.product'].browse(data.get('product', [])).write({'active': False})
            env['res.company'].browse(data['company']).write({'active': False})
            env['ir.actions.act_window'].browse(data.get('temporary_actions', [])).unlink()
            cursor.commit()
            private.unlink()
            result_path = root / '.runtime/sp06-ui/results.json'
            if result_path.exists():
                result = json.loads(result_path.read_text())
                result['cleanup'] = {
                    'synthetic_users_archived': True,
                    'synthetic_policy_archived': True,
                    'synthetic_company_vessel_shipment_product_archived': True,
                    'temporary_ui_actions_removed': True,
                    'private_credentials_removed': True,
                    'operational_evidence_retained': True,
                    'native_side_effect_counts_before': data['initial_side_effect_counts'],
                    'native_side_effect_counts_after': after_counts,
                    'native_stock_and_financial_counts_unchanged': no_native_effects,
                }
                if not no_native_effects:
                    result['passed'] = False
                    result['cleanup']['error'] = 'Native stock/financial record counts changed during the cargo rehearsal.'
                result_path.write_text(json.dumps(result, indent=2) + '\n')
            print('SP06 synthetic users/policy/company/vessel/shipment archived; private credentials removed.')
            if not no_native_effects:
                raise RuntimeError('The general-cargo workflow changed native stock/financial record counts.')
            return
        if private.exists():
            raise RuntimeError('A UI fixture already exists; clean up before reseeding.')
        custom_modules, source_hash = source_fingerprint(root)
        if not env['ir.module.module'].search_count([
                ('name', '=', 'mg_general_cargo'), ('state', '=', 'installed')]):
            raise RuntimeError('Install the actual general-cargo module before seeding.')
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state', '=', 'installed')])._update_translations(
            filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = env['res.company'].create({'name': 'SP06 UI TEST ' + token})
        env = env(context=dict(env.context, allowed_company_ids=company.ids))
        accounts = []
        for language, role in [('en_US', 'manager'), ('ar_001', 'manager'), ('en_US', 'approver')]:
            groups = ['mg_chartering.group_chartering_user', 'sales_team.group_sale_salesman_all_leads']
            if role == 'manager':
                groups += ['mg_chartering.group_chartering_manager', 'mg_vessel_management.group_agreement_manager']
            login = 'sp06_ui_' + secrets.token_hex(6)
            password = secrets.token_urlsafe(28)
            user = env['res.users'].create({'name': 'SP06 UI ' + role + ' ' + language,
                'login': login, 'password': password, 'lang': language,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set([env.ref(group).id for group in groups])]})
            accounts.append({'id': user.id, 'language': language, 'role': role,
                'login': login, 'password': password})
        maker = accounts[0]['id']; approver = accounts[2]['id']

        def actor(record, user=maker):
            return record.with_user(user).with_context(allowed_company_ids=company.ids)

        vessel_type = env['mg.vessel.type'].create({'name': 'UI configurable cargo vessel type ' + token,
            'company_id': company.id, 'block_critical_maintenance': False, 'minimum_crew': 0})
        vessel = env['mg.vessel'].create({'name': 'UI General Cargo Vessel ' + token,
            'code': 'SP06-UI-' + token, 'company_id': company.id,
            'vessel_type_id': vessel_type.id, 'operational_state': 'available', 'dwt': 1000})
        hold = env['mg.vessel.hold'].create({'name': 'UI Cargo Hold ' + token,
            'code': 'SP06-HOLD-' + token, 'company_id': company.id, 'vessel_id': vessel.id,
            'maximum_weight_t': 100, 'volume_m3': 200, 'tank_top_t_m2': 10,
            'source_reference': 'Synthetic browser specification; not an engineering certificate'})
        hatch = env['mg.vessel.hatch'].create({'name': 'UI Cargo Hatch ' + token,
            'code': 'SP06-HATCH-' + token, 'company_id': company.id, 'vessel_id': vessel.id,
            'hold_id': hold.id, 'length_m': 10, 'width_m': 10, 'maximum_load_t': 20,
            'source_reference': 'Synthetic browser hatch specification'})
        origin, destination = env['mg.location'].create([
            {'name': 'UI loading port ' + token, 'code': 'SP06-UI-LOAD-' + token,
             'company_id': company.id, 'kind': 'port', 'country_id': env.ref('base.tr').id},
            {'name': 'UI discharge port ' + token, 'code': 'SP06-UI-DISCH-' + token,
             'company_id': company.id, 'kind': 'port', 'country_id': env.ref('base.my').id}])
        customer, shipper, consignee = env['res.partner'].create([
            {'name': 'UI cargo ' + role + ' ' + token, 'company_id': company.id}
            for role in ('customer', 'shipper', 'consignee')])
        product = env['product.product'].create({'name': 'UI general cargo commodity ' + token,
            'company_id': company.id})
        package_type = env['stock.package.type'].create({'name': 'UI cargo package type ' + token,
            'company_id': company.id})
        policy = env['mg.approval.policy'].create({'name': 'UI explicit voyage authority ' + token,
            'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
            'minimum_amount': 0, 'approver_ids': [Command.set([approver])], 'quorum': 1})
        shipment = actor(env['mg.shipment']).create({'company_id': company.id,
            'partner_id': customer.id, 'shipper_id': shipper.id, 'consignee_id': consignee.id,
            'notify_party_id': customer.id, 'maritime_cargo': True,
            'origin_id': origin.id, 'destination_id': destination.id,
            'freight_basis': 'Synthetic metric-tonne basis',
            'freight_terms': 'Synthetic browser terms; no commercial billing',
            'customs_reference': 'UI-CUSTOMS-' + token,
            'stowage_plan_reference': 'UI-STOWAGE-' + token})
        line = actor(env['mg.shipment.line']).create({'shipment_id': shipment.id,
            'name': 'Synthetic general cargo line ' + token, 'product_id': product.id,
            'quantity': 10, 'uom_id': env.ref('uom.product_uom_unit').id,
            'gross_weight': 10000, 'net_weight_kg': 9000, 'volume': 10,
            'package_count': 10, 'package_type_id': package_type.id,
            'length_m': 1, 'width_m': 1, 'height_m': 1, 'stowage_factor': 1,
            'handling_instructions': 'Synthetic protected cargo handling instructions.',
            'condition_notes': 'Synthetic intact cargo condition.'})
        package = actor(env['mg.cargo.package']).create({'shipment_line_id': line.id,
            'reference': 'UI-PACKAGE-' + token, 'piece_count': 10,
            'gross_weight_kg': 10000, 'net_weight_kg': 9000, 'volume_m3': 10,
            'length_m': 1, 'width_m': 1, 'height_m': 1,
            'marks': 'Synthetic browser package group; no inventory asset.'})
        start = fields.Datetime.now() - timedelta(days=1)
        end = start + timedelta(days=3)
        voyage = actor(env['mg.voyage']).create({'company_id': company.id,
            'vessel_id': vessel.id, 'voyage_type': 'laden', 'partner_id': customer.id,
            'origin_id': origin.id, 'destination_id': destination.id,
            'planned_start': start, 'planned_end': end, 'distance_nm': 240,
            'amount': 0, 'currency_id': company.currency_id.id})
        leg = actor(env['mg.voyage.leg']).create({'voyage_id': voyage.id,
            'company_id': company.id, 'origin_id': origin.id, 'destination_id': destination.id,
            'planned_start': start, 'planned_end': end, 'distance_nm': 240})
        allocation = actor(env['mg.voyage.cargo']).create({'voyage_id': voyage.id,
            'company_id': company.id, 'shipment_id': shipment.id, 'shipment_line_id': line.id,
            'description': 'Synthetic cargo allocation ' + token, 'hold_id': hold.id,
            'hatch_id': hatch.id, 'weight_tonnes': 10, 'volume_m3': 10,
            'planned_package_count': 10, 'stowage_reference': shipment.stowage_plan_reference})
        tally = actor(env['mg.cargo.tally']).create({'cargo_id': allocation.id,
            'event_type': 'loading', 'occurred_at': fields.Datetime.now(),
            'weight_tonnes': 8, 'package_count': 8,
            'remarks': 'Synthetic loading observation; browser filing pending.'})
        survey = actor(env['mg.cargo.survey']).create({'cargo_id': allocation.id,
            'survey_type': 'condition', 'reference': 'UI-SURVEY-' + token,
            'occurred_at': fields.Datetime.now(), 'surveyor_id': customer.id,
            'description': 'Synthetic intact cargo observations; not a technical or legal certificate.',
            'weight_tonnes': 0, 'package_count': 0})
        voyage.action_plan(); voyage.action_submit()
        assert voyage.state == 'pending' and shipment.maritime_planning_locked
        assert allocation.weight_tonnes == 10 and allocation.loaded_weight_tonnes == 0
        temporary_action = env['ir.actions.act_window'].create({'name': 'SP06 UI Sea Leg',
            'res_model': 'mg.voyage.leg', 'view_mode': 'form'})
        data = {'database': args.database, 'base_url': args.base_url,
            'output': str(root / '.runtime/sp06-ui'), 'company': company.id,
            'custom_modules': custom_modules, 'custom_source_sha256_before': source_hash,
            'accounts': accounts, 'policies': policy.ids,
            'temporary_actions': temporary_action.ids, 'vessel': vessel.id,
            'product': product.ids, 'package_type': package_type.id,
            'shipment': shipment.id, 'line': line.id, 'package': package.id,
            'voyage': voyage.id, 'leg': leg.id, 'hold': hold.id,
            'allocation': allocation.id, 'tally': tally.id, 'survey': survey.id,
            'shipment_action': env.ref('mg_general_cargo.action_general_cargo').id,
            'line_action': env.ref('mg_general_cargo.action_cargo_lines').id,
            'package_action': env.ref('mg_general_cargo.action_cargo_packages').id,
            'allocation_action': env.ref('mg_general_cargo.action_cargo_allocations').id,
            'tally_action': env.ref('mg_general_cargo.action_cargo_tallies').id,
            'survey_action': env.ref('mg_general_cargo.action_cargo_surveys').id,
            'voyage_action': env.ref('mg_voyage_control.action_voyage_control').id,
            'leg_action': temporary_action.id,
            'initial_side_effect_counts': {model: env[model].search_count([
                ('company_id', '=', company.id)]) for model in (
                    'account.move', 'account.payment', 'stock.move', 'stock.picking', 'stock.quant')}}
        if source_fingerprint(root) != (custom_modules, source_hash):
            raise AssertionError('Addon sources changed while preparing the browser fixture.')
        private.parent.mkdir(exist_ok=True)
        private.write_text(json.dumps(data, indent=2) + '\n'); private.chmod(0o600)
        cursor.commit()
        print('Isolated SP06 UI records prepared; private credentials not printed.')


if __name__ == '__main__':
    main()
