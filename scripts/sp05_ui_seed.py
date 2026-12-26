#!/usr/bin/env python3
"""Seed isolated SP05 browser records; private accounts never leave .runtime."""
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
    if 'mg_voyage_control' not in selected:
        raise AssertionError('The maritime suite must contain voyage control.')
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
    parser.add_argument('--database', default='mg_mms_sp05_dev_test')
    parser.add_argument('--base-url', default='http://127.0.0.1:18124')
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
    private = root / '.runtime/sp05-ui-accounts.json'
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
            env['ir.actions.act_window'].browse(data.get('temporary_actions', [])).unlink()
            cursor.commit()
            private.unlink()
            print('SP05 synthetic users/policies/company archived; private credentials removed.')
            return
        if private.exists():
            raise RuntimeError('A UI fixture already exists; clean up before reseeding.')
        custom_modules, source_hash = source_fingerprint(root)
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state', '=', 'installed')])._update_translations(
            filter_lang=['ar_001'], overwrite=True)
        token = secrets.token_hex(5)
        company = env['res.company'].create({'name': 'SP05 UI TEST ' + token})
        env = env(context=dict(env.context, allowed_company_ids=company.ids))
        accounts = []
        for language, role in [('en_US', 'manager'), ('ar_001', 'manager'), ('en_US', 'approver')]:
            groups = ['mg_chartering.group_chartering_user', 'sales_team.group_sale_salesman_all_leads']
            if role == 'manager':
                groups += ['mg_chartering.group_chartering_manager', 'mg_vessel_management.group_agreement_manager']
            login = 'sp05_ui_' + secrets.token_hex(6)
            password = secrets.token_urlsafe(28)
            user = env['res.users'].create({'name': 'SP05 UI ' + role + ' ' + language,
                'login': login, 'password': password, 'lang': language,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set([env.ref(group).id for group in groups])]})
            accounts.append({'id': user.id, 'language': language, 'role': role,
                'login': login, 'password': password})
        maker = accounts[0]['id']; approver = accounts[2]['id']
        def actor(record, user=maker):
            return record.with_user(user).with_context(allowed_company_ids=company.ids)
        vessel_type = env['mg.vessel.type'].create({'name': 'UI configurable vessel type ' + token,
            'company_id': company.id, 'block_critical_maintenance': False, 'minimum_crew': 0})
        vessel = env['mg.vessel'].create({'name': 'UI General Cargo Vessel ' + token,
            'code': 'SP05-UI-' + token, 'company_id': company.id,
            'vessel_type_id': vessel_type.id, 'operational_state': 'available', 'dwt': 12000})
        origin, destination = env['mg.location'].create([
            {'name': 'UI departure port ' + token, 'code': 'SP05-UI-DEP-' + token,
             'company_id': company.id, 'kind': 'port', 'country_id': env.ref('base.tr').id},
            {'name': 'UI arrival port ' + token, 'code': 'SP05-UI-ARR-' + token,
             'company_id': company.id, 'kind': 'port', 'country_id': env.ref('base.my').id}])
        policy = env['mg.approval.policy'].create({'name': 'UI explicit voyage authority ' + token,
            'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.voyage'),
            'minimum_amount': 0, 'approver_ids': [Command.set([approver])], 'quorum': 1})
        # This distinct draft voyage supplies real planning evidence without
        # reserving the operating vessel or generating accounting transactions.
        owner, customer, payer, operator = env['res.partner'].create([
            {'name': 'UI contractual ' + role + ' ' + token, 'company_id': company.id}
            for role in ('owner', 'customer', 'payer', 'operator')])
        category = env['mg.reference.type'].create({'name': 'UI port cost ' + token,
            'code': 'SP05-UI-COST-' + token, 'kind': 'cost', 'company_id': company.id})
        planning_policies = []
        for model in ('mg.vessel.agreement', 'mg.charter.fixture', 'mg.voyage.estimate'):
            planning_policies += env['mg.approval.policy'].create({
                'name': 'UI explicit planning authority ' + model + ' ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set([approver])], 'quorum': 1}).ids
        agreement = actor(env['mg.vessel.agreement']).create({
            'name': 'UI Planning Management Agreement ' + token,
            'reference': 'UI-SP05-AG-' + token, 'company_id': company.id,
            'partner_id': customer.id, 'currency_id': company.currency_id.id, 'amount': 100,
            'agreement_type': 'managed', 'vessel_ids': [Command.set(vessel.ids)],
            'effective_from': fields.Date.today() - timedelta(days=30),
            'effective_until': fields.Date.today() + timedelta(days=365)})
        actor(env['mg.vessel.agreement.party']).create({
            'agreement_id': agreement.id, 'company_id': company.id, 'vessel_id': vessel.id,
            'role': 'legal_owner', 'partner_id': owner.id})
        actor(env['mg.vessel.responsibility']).create({
            'agreement_id': agreement.id, 'company_id': company.id, 'vessel_id': vessel.id,
            'cost_category_id': category.id, 'responsible_partner_id': operator.id,
            'cost_bearer_id': owner.id, 'payer_id': payer.id,
            'revenue_beneficiary_id': customer.id})
        agreement.action_submit()
        actor(agreement, approver).action_approve()
        agreement.action_activate()
        product = env['product.product'].create({'name': 'UI freight service ' + token,
            'type': 'service', 'invoice_policy': 'order', 'taxes_id': [Command.clear()]})
        quote = actor(env['sale.order']).create({'company_id': company.id,
            'partner_id': customer.id, 'user_id': maker,
            'order_line': [Command.create({'product_id': product.id, 'name': product.name,
                'product_uom_qty': 1000, 'price_unit': 50, 'tax_ids': [Command.clear()]})]})
        fixture = actor(env['mg.charter.fixture']).create({'company_id': company.id,
            'sale_order_id': quote.id, 'agreement_id': agreement.id,
            'vessel_ids': [Command.set(vessel.ids)], 'laycan_from': fields.Date.today(),
            'laycan_to': fields.Date.today() + timedelta(days=3), 'cargo_tonnes': 1000})
        fixture.action_submit()
        actor(fixture, approver).action_approve()
        fixture.action_fix()
        tce = actor(env['mg.voyage.tce.policy']).create({
            'name': 'UI explicit two-day commercial methodology ' + token,
            'definition': 'Synthetic planning methodology: revenue less port costs per total voyage day; not accounting profit.',
            'company_id': company.id, 'denominator': 'total_days',
            'effective_from': fields.Date.today() - timedelta(days=1),
            'cost_category_ids': [Command.set(category.ids)], 'include_bunker': False})
        estimate = actor(env['mg.voyage.estimate']).create({'company_id': company.id,
            'currency_id': company.currency_id.id, 'fixture_id': fixture.id,
            'vessel_id': vessel.id, 'estimate_date': fields.Date.today(), 'tce_policy_id': tce.id,
            'laden_distance_nm': 240, 'laden_speed_knots': 10, 'loading_days': 1,
            'cargo_tonnes': 1000})
        actor(env['mg.voyage.estimate.line']).create([
            {'estimate_id': estimate.id, 'description': 'UI freight planning revenue',
             'line_type': 'revenue', 'revenue_kind': 'freight', 'quantity_basis': 'fixed',
             'quantity': 1, 'unit_price': 50000, 'currency_id': company.currency_id.id},
            {'estimate_id': estimate.id, 'description': 'UI port planning cost',
             'line_type': 'voyage_cost', 'cost_category_id': category.id, 'quantity_basis': 'fixed',
             'quantity': 1, 'unit_price': 3000, 'currency_id': company.currency_id.id}])
        estimate.action_submit()
        actor(estimate, approver).action_approve()
        assert estimate.voyage_revenue == 50000 and estimate.total_expenses == 3000
        assert estimate.tce == 23500
        start = fields.Datetime.now() - timedelta(days=1)
        end = start + timedelta(days=3)
        voyage = actor(env['mg.voyage']).create({'company_id': company.id,
            'vessel_id': vessel.id, 'voyage_type': 'ballast', 'origin_id': origin.id,
            'destination_id': destination.id, 'planned_start': start, 'planned_end': end,
            'distance_nm': 240, 'amount': 0, 'currency_id': company.currency_id.id,
            'financial_review_note': 'Synthetic administrative handover only; no financial close is certified.',
            'close_note': 'Synthetic browser operational review; no journal, payment or reconciliation.',
            'reopen_reason': 'Synthetic browser review correction rehearsal.'})
        planning_voyage = actor(env['mg.voyage']).create({
            'company_id': company.id, 'vessel_id': vessel.id, 'voyage_type': 'commercial',
            'fixture_id': fixture.id, 'estimate_id': estimate.id, 'partner_id': customer.id,
            'origin_id': origin.id, 'destination_id': destination.id,
            'planned_start': start, 'planned_end': end, 'distance_nm': 240,
            'currency_id': company.currency_id.id, 'amount': estimate.total_expenses})
        budget = env['mg.voyage.budget'].browse(planning_voyage.action_capture_budget(
            estimate.id, 'Synthetic approved-estimate planning baseline')['res_id'])
        forecast = env['mg.voyage.forecast'].browse(planning_voyage.action_capture_forecast(
            estimate.id, 'Synthetic first planning forecast')['res_id'])
        assert budget.estimated_cost == 3000 and forecast.version_number == 1
        leg = actor(env['mg.voyage.leg']).create({'voyage_id': voyage.id,
            'company_id': company.id, 'origin_id': origin.id, 'destination_id': destination.id,
            'planned_start': start, 'planned_end': end, 'distance_nm': 240})
        port = actor(env['mg.voyage.port.call']).create({'voyage_id': voyage.id,
            'company_id': company.id, 'port_id': destination.id, 'sequence': 20,
            'planned_start': end - timedelta(hours=2), 'planned_end': end,
            'terminal_name': 'Synthetic UI terminal', 'notes': 'Synthetic port observation only.'})
        report = actor(env['mg.voyage.noon.report']).create({'voyage_id': voyage.id,
            'company_id': company.id, 'report_type': 'noon', 'reported_at': fields.Datetime.now(),
            'issued_at': fields.Datetime.now(), 'position_reported': False,
            'distance_nm': 120, 'sailing_hours': 12, 'average_speed': 10,
            'running_hours': 12, 'fuel_consumed_tonnes': 3, 'remaining_on_board_tonnes': 40,
            'weather': 'Synthetic calm conditions', 'equipment_status': 'Synthetic normal status',
            'remarks': 'Original isolated browser report'})
        readiness_action = voyage.action_inspect_readiness()
        readiness = env['mg.voyage.readiness'].browse(readiness_action['res_id'])
        assert readiness.result == 'passed'
        assert not report.position_reported
        assert voyage.name.startswith('VOY/')
        voyage.action_plan(); voyage.action_submit()
        temporary_actions = []
        def form_action(model, label):
            action = env['ir.actions.act_window'].create({'name': label,
                'res_model': model, 'view_mode': 'form'})
            temporary_actions.extend(action.ids)
            return action.id
        data = {'database': args.database, 'base_url': args.base_url,
            'custom_modules': custom_modules, 'custom_source_sha256_before': source_hash,
            'output': str(root / '.runtime/sp05-ui'), 'company': company.id,
            'vessel': vessel.id, 'voyage': voyage.id, 'leg': leg.id, 'port': port.id,
            'report': report.id, 'readiness': readiness.id,
            'planning_voyage': planning_voyage.id, 'estimate': estimate.id,
            'budget': budget.id, 'forecast': forecast.id,
            'policies': policy.ids + planning_policies, 'accounts': accounts, 'temporary_actions': temporary_actions,
            'voyage_action': env.ref('mg_voyage_control.action_voyage_control').id,
            'vessel_action': env.ref('mg_vessel.action_vessels').id,
            'port_action': env.ref('mg_voyage_control.action_port_calls').id,
            'report_action': env.ref('mg_voyage_control.action_vessel_reports').id,
            'leg_action': form_action('mg.voyage.leg', 'SP05 UI Sea Leg'),
            'readiness_action': form_action('mg.voyage.readiness', 'SP05 UI Readiness Evidence'),
            'budget_action': form_action('mg.voyage.budget', 'SP05 UI Budget Planning Evidence'),
            'forecast_action': form_action('mg.voyage.forecast', 'SP05 UI Forecast Evidence'),
            'close_action': form_action('mg.voyage.close', 'SP05 UI Administrative Close Evidence')}
        # form_action mutates the referenced list; keep it separate from source
        # operational records and never remove pre-existing native actions.
        data['temporary_actions'] = temporary_actions
        if source_fingerprint(root) != (custom_modules, source_hash):
            raise RuntimeError('Addon source changed while preparing UI records.')
        private.parent.mkdir(exist_ok=True)
        private.write_text(json.dumps(data, indent=2) + '\n'); private.chmod(0o600)
        cursor.commit()
        print('Isolated SP05 UI records prepared; credentials not printed.')


if __name__ == '__main__':
    main()
