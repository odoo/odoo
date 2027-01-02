#!/usr/bin/env python3
"""Exercise cargo planning, rebinding and observation races on physical backends.

Synthetic parent records are committed before opening racing transactions. Each
operation calls the public ORM action as its original actor. A loser must fail
on the native shared row lock, and a fresh retry must enforce committed bounds.
This creates no company stock, invoice, journal item, payment or provider effect.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import uuid

from sp06_preservation import closure, fingerprint
ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default=os.environ.get('MG_DB_NAME', 'mg_mms_sp06_test'))
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/sp06-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Use an installed disposable mg_*test* database.')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    result = {'passed': False, 'database': args.database, 'status': 'starting',
        'started_at_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'Distinct physical PostgreSQL backends enforcing planned hold capacity, stale destination edits after source rebinding, filed loading totals and one correction lineage',
        'edition': 'Actual Community19 common code; Enterprise/Odoo.sh and production/UAT acceptance remain separate.'}
    args.report.write_text(json.dumps(result, indent=2) + '\n')
    modules = closure(ROOT / 'custom_addons')
    if 'mg_general_cargo' not in modules:
        raise RuntimeError('The actual maritime suite must install general cargo before this rehearsal.')
    result.update(custom_modules=sorted(modules), custom_source_sha256_before=fingerprint(ROOT / 'custom_addons', modules))
    sys.path.insert(0, str(ROOT)); import odoo.init  # noqa:F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.exceptions import LockError, UserError, ValidationError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    from psycopg2.errors import SerializationFailure
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{ROOT / "custom_addons"}',
        '--data-dir', str(ROOT / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'), '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database); token = uuid.uuid4().hex[:10]; fixture = None
    def env_for(cr, company_id, uid=SUPERUSER_ID):
        return api.Environment(cr, uid, {'allowed_company_ids': [company_id], 'tracking_disable': True,
            'mail_create_nolog': True, 'no_reset_password': True})
    def pids(first, second):
        ids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
        if ids[0] == ids[1]: raise AssertionError('A real race requires distinct physical PG backends.')
        return ids
    def no_financial_or_stock(env, company_id):
        for model in ('account.move', 'account.payment', 'stock.move'):
            if env[model].search_count([('company_id', '=', company_id)]):
                raise AssertionError('Cargo observation rehearsal unexpectedly created ' + model)
    def prepare():
        with registry.cursor() as cr:
            admin = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
            if admin['ir.module.module'].search_count([('name', '=', 'mg_general_cargo'), ('state', '=', 'installed')]) != 1:
                raise AssertionError('Install the actual general cargo addon before the race.')
            company = admin['res.company'].create({'name': 'SP06 PHYSICAL CARGO TEST ' + token})
            admin = env_for(cr, company.id)
            group = admin.ref('mg_chartering.group_chartering_manager')
            users = admin['res.users'].create([{'name': 'SP06 ' + role + ' ' + token, 'login': 'sp06_race_' + role + '_' + token,
                'company_id': company.id, 'company_ids': [Command.set(company.ids)], 'group_ids': [Command.set(group.ids)]}
                for role in ('maker', 'approver')])
            maker, approver = users; env = env_for(cr, company.id, maker.id)
            partner = admin['res.partner'].create({'name': 'SP06 synthetic cargo customer ' + token, 'company_id': company.id})
            vtype = admin['mg.vessel.type'].create({'name': 'SP06 synthetic cargo type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessel = admin['mg.vessel'].create({'name': 'SP06 synthetic cargo vessel ' + token, 'code': 'SP06-RACE-' + token,
                'company_id': company.id, 'vessel_type_id': vtype.id, 'dwt': 100, 'operational_state': 'available'})
            hold = admin['mg.vessel.hold'].create({'name': 'SP06 synthetic hold', 'code': 'HOLD-' + token,
                'vessel_id': vessel.id, 'source_reference': 'Synthetic technical fixture; not a real approved engineering plan',
                'maximum_weight_t': 10, 'volume_m3': 100})
            ports = admin['mg.location'].create([{'name': 'SP06 synthetic port ' + k + ' ' + token,
                'code': 'SP06-RACE-' + k + '-' + token, 'company_id': company.id,
                'country_id': admin.ref('base.tr').id, 'kind': 'port'} for k in ('O', 'D')])
            shipment = env['mg.shipment'].create({'company_id': company.id, 'partner_id': partner.id,
                'origin_id': ports[0].id, 'destination_id': ports[1].id, 'maritime_cargo': True,
                'stowage_plan_reference': 'Synthetic authorized fixture reference only'})
            line = env['mg.shipment.line'].create({'shipment_id': shipment.id, 'name': 'SP06 race cargo line', 'quantity': 20,
                'uom_id': admin.ref('uom.product_uom_unit').id, 'gross_weight': 20000, 'volume': 40, 'package_count': 20})
            now = fields.Datetime.now(); start = now - timedelta(days=1); end = now + timedelta(days=2)
            voyage = env['mg.voyage'].create({'company_id': company.id, 'vessel_id': vessel.id, 'voyage_type': 'laden',
                'origin_id': ports[0].id, 'destination_id': ports[1].id, 'planned_start': start,
                'planned_end': end, 'amount': 100, 'currency_id': company.currency_id.id})
            env['mg.voyage.leg'].create({'voyage_id': voyage.id, 'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': start, 'planned_end': end, 'distance_nm': 120})
            cargos = env['mg.voyage.cargo'].create([{'voyage_id': voyage.id, 'shipment_id': shipment.id,
                'shipment_line_id': line.id, 'hold_id': hold.id, 'description': 'SP06 capacity candidate ' + k,
                'weight_tonnes': 1, 'volume_m3': 2, 'planned_package_count': 1,
                'stowage_reference': 'Synthetic capacity test allocation ' + k} for k in ('first', 'second')])
            rebind_shipments = env['mg.shipment'].create([{
                'company_id': company.id, 'partner_id': partner.id,
                'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'maritime_cargo': True,
                'stowage_plan_reference': 'Synthetic source-rebinding fixture ' + k,
            } for k in ('old', 'destination')])
            rebind_lines = env['mg.shipment.line'].create([{
                'shipment_id': item.id, 'name': 'SP06 source-rebinding cargo',
                'quantity': 10, 'uom_id': admin.ref('uom.product_uom_unit').id,
                'gross_weight': 10000, 'volume': 20, 'package_count': 10,
            } for item in rebind_shipments])
            # Keep this source-only planning race separate from the voyage
            # later approved and executed by the observation tests.
            rebind_voyage = env['mg.voyage'].create({
                'company_id': company.id, 'vessel_id': vessel.id, 'voyage_type': 'laden',
                'origin_id': ports[0].id, 'destination_id': ports[1].id,
                'planned_start': end + timedelta(days=1),
                'planned_end': end + timedelta(days=3),
                'amount': 0, 'currency_id': company.currency_id.id})
            rebind_cargo = env['mg.voyage.cargo'].create({
                'voyage_id': rebind_voyage.id, 'shipment_id': rebind_shipments[0].id,
                'shipment_line_id': rebind_lines[0].id, 'hold_id': hold.id,
                'description': 'SP06 stale destination-edit candidate',
                'weight_tonnes': 6, 'volume_m3': 12, 'planned_package_count': 6,
                'stowage_reference': 'Synthetic source-rebinding plan'})
            policy = admin['mg.approval.policy'].create({'name': 'SP06 explicit synthetic voyage authority ' + token,
                'company_id': company.id, 'model_id': admin['ir.model']._get_id('mg.voyage'),
                'minimum_amount': 0, 'approver_ids': [Command.set(approver.ids)], 'quorum': 1})
            no_financial_or_stock(admin, company.id)
            ids = {'company': company.id, 'users': users.ids, 'maker': maker.id, 'approver': approver.id,
                'vessel': vessel.id, 'hold': hold.id, 'shipment': shipment.id, 'line': line.id,
                'voyage': voyage.id, 'cargos': cargos.ids, 'policy': policy.id,
                'rebind_shipments': rebind_shipments.ids, 'rebind_lines': rebind_lines.ids,
                'rebind_voyage': rebind_voyage.id, 'rebind_cargo': rebind_cargo.id}
            cr.commit(); return ids
    def capacity_race(f):
        with registry.cursor() as first, registry.cursor() as second:
            a = env_for(first, f['company'], f['maker']); b = env_for(second, f['company'], f['maker']); backends = pids(first, second)
            a['mg.voyage.cargo'].browse(f['cargos'][0]).write({'weight_tonnes': 6, 'volume_m3': 12, 'planned_package_count': 6})
            try:
                with second.savepoint(): b['mg.voyage.cargo'].browse(f['cargos'][1]).write({'weight_tonnes': 6, 'volume_m3': 12, 'planned_package_count': 6})
            except LockError: pass
            else: raise AssertionError('Concurrent cargo allocation bypassed the shared physical voyage lock.')
            second.rollback(); first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, f['company'], f['maker'])
            try:
                with retry.savepoint(): env['mg.voyage.cargo'].browse(f['cargos'][1]).write({'weight_tonnes': 6, 'volume_m3': 12, 'planned_package_count': 6})
            except ValidationError: pass
            else: raise AssertionError('Fresh transaction accepted planned hold capacity12 > configured10 tonnes.')
            retry.rollback()
        with registry.cursor() as check:
            env = env_for(check, f['company'], f['maker']); rows = env['mg.voyage.cargo'].browse(f['cargos'])
            if rows.mapped('weight_tonnes') != [6, 1]: raise AssertionError('Rejected capacity update changed accepted source values.')
        return {'backend_pids': backends, 'concurrent_parent_lock_enforced': True,
            'fresh_overcapacity_retry_rejected': True, 'accepted_6_plus_1_tonnes_preserved_with_10_tonne_hold': True}

    def destination_rebind_race(f):
        with registry.cursor() as first, registry.cursor() as second:
            a = env_for(first, f['company'], f['maker'])
            b = env_for(second, f['company'], f['maker'])
            backends = pids(first, second)
            destination = b['mg.shipment'].browse(f['rebind_shipments'][1])
            line = b['mg.shipment.line'].browse(f['rebind_lines'][1])
            # Establish the second connection's genuine REPEATABLE READ
            # snapshot while the destination still has no allocation.
            if line.gross_weight != 10000 or b['mg.voyage.cargo'].search_count([
                    ('shipment_id', '=', destination.id)]):
                raise AssertionError('The stale edit must begin before destination allocation.')
            previous_revision = destination.operation_revision
            a['mg.voyage.cargo'].browse(f['rebind_cargo']).write({
                'shipment_id': destination.id, 'shipment_line_id': line.id})
            first.commit()
            try:
                with second.savepoint():
                    line.write({'gross_weight': 5000})
            except (SerializationFailure, LockError) as exc:
                stale_error = type(exc).__name__
            else:
                raise AssertionError(
                    'A stale destination edit overlooked a committed six-tonne source rebind.')
            second.rollback()
        with registry.cursor() as retry:
            env = env_for(retry, f['company'], f['maker'])
            destination = env['mg.shipment'].browse(f['rebind_shipments'][1])
            if destination.operation_revision <= previous_revision:
                raise AssertionError('Rebinding did not advance its destination source revision.')
            try:
                with retry.savepoint():
                    env['mg.shipment.line'].browse(f['rebind_lines'][1]).write({'gross_weight': 5000})
            except ValidationError:
                pass
            else:
                raise AssertionError('Fresh destination edit accepted five tonnes beneath a six-tonne allocation.')
            retry.rollback()
        with registry.cursor() as check:
            env = env_for(check, f['company'], f['maker'])
            cargo = env['mg.voyage.cargo'].browse(f['rebind_cargo'])
            line = env['mg.shipment.line'].browse(f['rebind_lines'][1])
            if (cargo.shipment_id.id != f['rebind_shipments'][1]
                    or cargo.shipment_line_id != line or cargo.weight_tonnes != 6
                    or line.gross_weight != 10000):
                raise AssertionError('A rejected stale/fresh edit changed accepted source-rebinding facts.')
            if cargo.voyage_id.state != 'draft':
                raise AssertionError('Source-rebinding proof unexpectedly committed an operational voyage.')
            no_financial_or_stock(env_for(check, f['company']), f['company'])
        return {'backend_pids': backends, 'stale_snapshot_established_before_rebind': True,
            'stale_destination_edit_error': stale_error,
            'stale_destination_edit_rejected': True, 'destination_revision_advanced': True,
            'fresh_source_shrink_below_allocation_rejected': True,
            'accepted_destination_and_six_tonne_allocation_preserved': True}
    def prepare_loading(f):
        with registry.cursor() as cr:
            env = env_for(cr, f['company'], f['maker']); voyage = env['mg.voyage'].browse(f['voyage'])
            voyage.action_plan(); voyage.action_submit(); voyage.with_user(f['approver']).action_approve(); voyage.action_ready(); voyage.action_start()
            event_time = fields.Datetime.now()
            tallies = env['mg.cargo.tally'].create([{'cargo_id': f['cargos'][0], 'event_type': 'loading', 'occurred_at': event_time,
                'weight_tonnes': 4, 'package_count': 4, 'remarks': 'SP06 synthetic competing loading ' + k} for k in ('first', 'second')])
            f.update(tallies=tallies.ids, voyage_snapshot_hash=voyage.approval_snapshot_hash,
                voyage_request_id=voyage.approval_request_id.id, original_departure=fields.Datetime.to_string(voyage.actual_start))
            cr.commit()
    def loading_race(f):
        with registry.cursor() as first, registry.cursor() as second:
            a = env_for(first, f['company'], f['maker']); b = env_for(second, f['company'], f['maker']); backends = pids(first, second)
            a['mg.cargo.tally'].browse(f['tallies'][0]).action_file()
            try:
                with second.savepoint(): b['mg.cargo.tally'].browse(f['tallies'][1]).action_file()
            except LockError: pass
            else: raise AssertionError('Concurrent loading bypassed the shared physical source lock.')
            second.rollback(); first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, f['company'], f['maker'])
            try:
                with retry.savepoint(): env['mg.cargo.tally'].browse(f['tallies'][1]).action_file()
            except ValidationError: pass
            else: raise AssertionError('Fresh transaction accepted loaded8 > planned6 tonnes/packages.')
            retry.rollback()
        with registry.cursor() as check:
            env = env_for(check, f['company'], f['maker']); cargo = env['mg.voyage.cargo'].browse(f['cargos'][0])
            rows = env['mg.cargo.tally'].browse(f['tallies'])
            if rows.mapped('state') != ['filed', 'draft'] or cargo.loaded_weight_tonnes != 4 or cargo.loaded_package_count != 4:
                raise AssertionError('Filed loading was duplicated, lost or counted from an unfiled draft.')
            original = rows[0]; f['original_tally_facts'] = original.read(['state', 'filed_at', 'filed_by_id', 'snapshot', 'snapshot_hash', 'filed_evidence'])[0]
        return {'backend_pids': backends, 'simultaneous_loading_filing_blocked': True,
            'fresh_loaded_8_over_planned_6_retry_rejected': True, 'one_filed_loading_and_one_unfiled_draft': True}
    def correction_race(f):
        with registry.cursor() as first, registry.cursor() as second:
            a = env_for(first, f['company'], f['maker']); b = env_for(second, f['company'], f['maker']); backends = pids(first, second)
            action = a['mg.cargo.tally'].browse(f['tallies'][0]).action_create_correction('Synthetic physical correction lineage proof')
            if not isinstance(action, dict) or not action.get('res_id'): raise AssertionError('Correction action must return the actual native new draft.')
            correction_id = action['res_id']
            try:
                with second.savepoint(): b['mg.cargo.tally'].browse(f['tallies'][0]).action_create_correction('Competing synthetic lineage')
            except LockError: pass
            else: raise AssertionError('Two concurrent corrections bypassed the shared source revision lock.')
            second.rollback(); first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, f['company'], f['maker'])
            try:
                with retry.savepoint(): env['mg.cargo.tally'].browse(f['tallies'][0]).action_create_correction('Fresh conflicting synthetic lineage')
            except UserError: pass
            else: raise AssertionError('A fresh retry created a second correction of the same filed source.')
            retry.rollback()
        with registry.cursor() as filing:
            env = env_for(filing, f['company'], f['maker']); correction = env['mg.cargo.tally'].browse(correction_id)
            cargo = env['mg.voyage.cargo'].browse(f['cargos'][0])
            if cargo.loaded_weight_tonnes != 4: raise AssertionError('An unfiled correction prematurely removed the previous filed quantity.')
            correction.write({'weight_tonnes': 3, 'package_count': 3}); correction.action_file(); cargo.invalidate_recordset()
            old = env['mg.cargo.tally'].browse(f['tallies'][0])
            if old.read(['state', 'filed_at', 'filed_by_id', 'snapshot', 'snapshot_hash', 'filed_evidence'])[0] != f['original_tally_facts']:
                raise AssertionError('Appending correction rewrote the original filed observation or evidence.')
            if (cargo.loaded_weight_tonnes != 3 or cargo.loaded_package_count != 3
                    or correction.previous_id != old or correction.revision_number != 2):
                raise AssertionError('The one effective filed correction did not replace, rather than duplicate, its old quantity.')
            if env['mg.cargo.tally'].search_count([('previous_id', '=', old.id)]) != 1:
                raise AssertionError('More than one correction lineage was created.')
            voyage = cargo.voyage_id
            if (not voyage.approval_valid or voyage.approval_request_id.id != f['voyage_request_id']
                    or voyage.approval_snapshot_hash != f['voyage_snapshot_hash']
                    or fields.Datetime.to_string(voyage.actual_start) != f['original_departure']):
                raise AssertionError('Cargo facts rewrote voyage approval or physical departure.')
            filing.commit()
        return {'backend_pids': backends, 'correction_id': correction_id, 'concurrent_correction_creation_blocked': True,
            'fresh_competing_correction_rejected': True, 'only_one_correction_head': True,
            'draft_correction_keeps_old_quantity_effective': True, 'filed_correction_replaces_quantity_once': True,
            'original_filed_snapshot_and_voyage_authority_preserved': True}
    def cleanup(f):
        with registry.cursor() as cr:
            env = env_for(cr, f['company']); no_financial_or_stock(env, f['company'])
            env['mg.approval.policy'].browse(f['policy']).write({'active': False})
            env['mg.shipment'].browse([f['shipment']] + f.get('rebind_shipments', [])).write({'active': False})
            env['mg.vessel'].browse(f['vessel']).write({'active': False})
            env['res.users'].browse(f['users']).write({'active': False}); env['res.company'].browse(f['company']).write({'active': False}); cr.commit()
        return {'synthetic_company_users_vessel_shipment_policy_archived': True,
            'operational_cargo_voyage_and_approval_evidence_retained': True, 'no_company_stock_or_financial_transactions_created': True}
    try:
        fixture = prepare(); result['fixture_company_id'] = fixture['company']; result['voyage_id'] = fixture['voyage']
        result['allocation_capacity'] = capacity_race(fixture)
        result['source_rebinding'] = destination_rebind_race(fixture)
        prepare_loading(fixture)
        result['loading'] = loading_race(fixture); result['correction'] = correction_race(fixture); result.update(passed=True, status='completed')
    except Exception as exc:
        result.update(passed=False, status='failed', error=type(exc).__name__ + ': ' + str(exc))
    finally:
        if fixture:
            try: result['cleanup'] = cleanup(fixture)
            except Exception as exc: result.update(passed=False, cleanup_error=type(exc).__name__ + ': ' + str(exc))
        result['custom_source_sha256'] = fingerprint(ROOT / 'custom_addons', modules)
        if result['custom_source_sha256'] != result['custom_source_sha256_before']:
            result.update(passed=False, source_changed_during_rehearsal=True)
        result['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        args.report.write_text(json.dumps(result, indent=2, default=str) + '\n')
    print(json.dumps(result, indent=2, default=str)); return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
