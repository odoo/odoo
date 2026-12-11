#!/usr/bin/env python3
"""Exercise commercial study revision allocation on separate PostgreSQL backends.

Use an installed, disposable mg_*test* database. Each execution creates uniquely
named synthetic master data, native Sales quotation, maritime fixture and draft
study through public ORM entry points. Two wizard rows are committed before the
race to isolate the study-series business lock from PostgreSQL foreign-key
insertion waits. No invoice, payment, integration or production operation occurs.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import uuid


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default=os.environ.get('MG_DB_NAME', 'mg_mms_sp04_test'))
    parser.add_argument('--report', type=Path, default=root / '.runtime/sp04-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database may be used.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, fields, SUPERUSER_ID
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
    report = {'scope': 'Independent physical PostgreSQL connections allocating scenario revisions of one draft commercial study',
        'database': args.database, 'fixture_token': token, 'passed': False,
        'edition': 'Actual Community19 common-code rehearsal; Enterprise/Odoo.sh and owner acceptance are separate'}
    owned = None

    def env_for(cursor, company, actor=SUPERUSER_ID):
        return api.Environment(cursor, actor, {'allowed_company_ids': [company],
            'tracking_disable': True, 'mail_create_nolog': True, 'no_reset_password': True})

    def scenario(env, study_id, wizard_id=None):
        wizard = env['mg.voyage.estimate.revision'].browse(wizard_id) if wizard_id else env['mg.voyage.estimate.revision'].create({
            'estimate_id': study_id, 'revision_kind': 'scenario',
            'reason': 'Synthetic scenario-allocation concurrency rehearsal'})
        action = wizard.action_create()
        return env['mg.voyage.estimate'].browse(action['res_id'])

    def prepare():
        with registry.cursor() as cursor:
            admin = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
            company = admin['res.company'].create({'name': 'SP04 CONCURRENCY TEST ' + token})
            env = env_for(cursor, company.id)
            manager = env['res.users'].create({'name': 'SP04 scenario manager ' + token,
                'login': 'sp04_conc_manager_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(env.ref('mg_chartering.group_chartering_manager').ids)]})
            partner = env['res.partner'].create({'name': 'SP04 synthetic counterparty ' + token,
                'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'SP04 concurrency type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'SP04 concurrency vessel ' + token,
                'code': 'SP04-CONC-' + token, 'company_id': company.id, 'vessel_type_id': vessel_type.id})
            product = env['product.product'].create({'name': 'SP04 synthetic freight service ' + token,
                'type': 'service', 'company_id': company.id, 'invoice_policy': 'order',
                'taxes_id': [Command.clear()]})
            actor = env_for(cursor, company.id, manager.id)
            quote = actor['sale.order'].create({'company_id': company.id, 'partner_id': partner.id,
                'user_id': manager.id, 'order_line': [Command.create({'product_id': product.id,
                    'product_uom_qty': 1, 'price_unit': 100, 'tax_ids': [Command.clear()]})]})
            today = fields.Date.today()
            fixture = actor['mg.charter.fixture'].create({'sale_order_id': quote.id,
                'vessel_ids': [Command.set(vessel.ids)], 'laycan_from': today,
                'laycan_to': today + timedelta(days=3), 'cargo_description': 'Synthetic concurrency cargo',
                'cargo_tonnes': 1000})
            study = actor['mg.voyage.estimate'].create({'name': 'SP04 original concurrency study ' + token,
                'company_id': company.id, 'currency_id': company.currency_id.id,
                'fixture_id': fixture.id, 'vessel_id': vessel.id, 'estimate_date': today,
                'laden_distance_nm': 240, 'laden_speed_knots': 10, 'loading_days': 1,
                'cargo_tonnes': 1000})
            actor['mg.voyage.estimate.line'].create({'estimate_id': study.id,
                'line_type': 'revenue', 'revenue_kind': 'freight', 'description': 'Synthetic freight',
                'quantity_basis': 'tonnes', 'quantity': 1, 'unit_price': 50,
                'currency_id': company.currency_id.id})
            wizards = actor['mg.voyage.estimate.revision'].create([
                {'estimate_id': study.id, 'revision_kind': 'scenario',
                 'reason': 'Opened before simultaneous scenario submission'} for _ in range(2)])
            if study.state != 'draft' or study.revision_number != 1 or study.voyage_revenue != 50000:
                raise AssertionError('The original fixture must be a real draft commercial study with native source data.')
            fixture_ids = {'company': company.id, 'manager': manager.id, 'vessel': vessel.id,
                'original': study.id, 'wizards': wizards.ids,
                'original_input': {'cargo_tonnes': study.cargo_tonnes, 'voyage_revenue': study.voyage_revenue,
                    'laden_distance_nm': study.laden_distance_nm, 'state': study.state}}
            cursor.commit()
            return fixture_ids

    def cleanup(fixture):
        with registry.cursor() as cursor:
            env = env_for(cursor, fixture['company'])
            studies = env['mg.voyage.estimate'].with_context(active_test=False).search([
                '|', ('id', '=', fixture['original']), ('original_id', '=', fixture['original'])])
            studies.write({'active': False})
            env['mg.vessel'].browse(fixture['vessel']).write({'active': False})
            env['res.users'].browse(fixture['manager']).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            return {'company_user_vessel_and_studies_archived': True,
                'source_quotation_fixture_and_revision_history_retained': True,
                'no_invoice_or_payment_created': True}

    try:
        owned = prepare()
        report['fixture_company_id'] = owned['company']
        with registry.cursor() as first, registry.cursor() as second:
            first_env = env_for(first, owned['company'], owned['manager'])
            second_env = env_for(second, owned['company'], owned['manager'])
            pids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
            if pids[0] == pids[1]:
                raise AssertionError('Independent PostgreSQL backends are required.')
            report['backend_pids'] = pids
            initial = scenario(first_env, owned['original'], owned['wizards'][0])
            if initial.revision_number != 2 or initial.original_id.id != owned['original']:
                raise AssertionError('The first scenario must allocate revision2 of the original study.')
            report['first_scenario_id'] = initial.id
            try:
                with second.savepoint():
                    scenario(second_env, owned['original'], owned['wizards'][1])
            except LockError:
                report['concurrent_scenario_blocked'] = True
            else:
                raise AssertionError('Simultaneous scenario creation bypassed the original study row lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, owned['company'], owned['manager'])
            third = scenario(env, owned['original'], owned['wizards'][1])
            if third.revision_number != 3:
                raise AssertionError('A fresh transaction must allocate revision3 after the committed competing scenario.')
            report['retry_allocated_revision3'] = True
            retry.commit()
        with registry.cursor() as next_version:
            env = env_for(next_version, owned['company'], owned['manager'])
            original = env['mg.voyage.estimate'].browse(owned['original'])
            env['mg.voyage.estimate'].browse(report['first_scenario_id']).action_cancel()
            fourth = scenario(env, owned['original'])
            series = env['mg.voyage.estimate'].with_context(active_test=False).search([
                '|', ('id', '=', owned['original']), ('original_id', '=', owned['original'])], order='revision_number')
            if series.mapped('revision_number') != [1, 2, 3, 4] or fourth.revision_number != 4:
                raise AssertionError('Cancelled scenario2 must remain historical; revision numbers must not be reused.')
            current_input = {name: original[name] for name in owned['original_input']}
            if current_input != owned['original_input'] or original.original_id:
                raise AssertionError('Scenario allocation changed the original commercial inputs or state.')
            if env['mg.voyage.estimate'].browse(report['first_scenario_id']).state != 'cancelled':
                raise AssertionError('Cancelled scenario history was changed.')
            next_version.commit()
            report['version_numbers_preserved'] = [1, 2, 3, 4]
            report['cancelled_version_not_reused'] = True
            report['original_inputs_preserved'] = True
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
    report['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
