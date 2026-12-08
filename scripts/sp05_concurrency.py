#!/usr/bin/env python3
"""Real, independent database connection tests for vessel reservations and voyage evidence."""
import argparse
from datetime import timedelta, datetime, timezone
import json
import os
from pathlib import Path
import sys
import uuid


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default=os.environ.get('MG_DB_NAME', 'mg_mms_sp05_test'))
    parser.add_argument('--report', type=Path, default=root / '.runtime/sp05-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database is allowed.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.exceptions import LockError, ValidationError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    from psycopg2.errors import SerializationFailure
    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    token = uuid.uuid4().hex[:10]
    report = {'database': args.database, 'fixture': token, 'passed': False}
    ids = {}

    def env_for(cr, actor=SUPERUSER_ID):
        ctx = {'tracking_disable': True, 'mail_create_nolog': True, 'no_reset_password': True}
        if ids.get('company'):
            ctx['allowed_company_ids'] = [ids['company']]
        return api.Environment(cr, actor, ctx)

    try:
        with registry.cursor() as cr:
            admin = env_for(cr)
            company = admin['res.company'].create({'name': 'SP05 synthetic concurrency ' + token})
            ids['company'] = company.id
            env = env_for(cr)
            typ = env['mg.vessel.type'].create({'name': 'SP05 type ' + token,
                'company_id': company.id, 'minimum_crew': 0, 'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'SP05 ship ' + token,
                'code': 'SP05-' + token, 'company_id': company.id, 'vessel_type_id': typ.id,
                'operational_state': 'available'})
            ids['vessel'] = vessel.id
            origin, dest = env['mg.location'].create([
                {'name': 'SP05 origin ' + token, 'code': 'O-' + token, 'company_id': company.id,
                 'country_id': env.ref('base.my').id},
                {'name': 'SP05 dest ' + token, 'code': 'D-' + token, 'company_id': company.id,
                 'country_id': env.ref('base.tr').id}])
            start = fields.Datetime.now() + timedelta(days=10)
            vals = {'vessel_id': vessel.id, 'company_id': company.id, 'currency_id': company.currency_id.id,
                    'origin_id': origin.id, 'destination_id': dest.id, 'planned_start': start,
                    'planned_end': start + timedelta(days=2)}
            first, second = env['mg.voyage'].create([dict(vals), dict(vals)])
            adjacent = env['mg.voyage'].create(dict(vals, planned_start=start + timedelta(days=2),
                                                     planned_end=start + timedelta(days=4)))
            controlled = env['mg.voyage'].create(dict(vals, planned_start=start + timedelta(days=6),
                planned_end=start + timedelta(days=8), operation_control_enabled=True, voyage_type='ballast'))
            leg = env['mg.voyage.leg'].create({'voyage_id': controlled.id, 'company_id': company.id,
                'origin_id': origin.id, 'destination_id': dest.id,
                'planned_start': controlled.planned_start, 'planned_end': controlled.planned_end})
            approver = env['res.users'].create({'name': 'SP05 approver ' + token,
                'login': 'sp05_approver_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(env.ref('mg_logistics_core.group_logistics_user').ids)]})
            env['mg.approval.policy'].create({'name': 'SP05 policy ' + token, 'company_id': company.id,
                'model_id': env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
                'approver_ids': [Command.set(approver.ids)]})
            controlled.action_submit()
            controlled.with_user(approver).action_approve()
            controlled.action_ready()
            controlled.action_start()
            ids.update(first=first.id, second=second.id, adjacent=adjacent.id,
                       controlled=controlled.id, leg=leg.id, approver=approver.id)
            cr.commit()

        with registry.cursor() as first_cr, registry.cursor() as second_cr:
            first_env, second_env = env_for(first_cr), env_for(second_cr)
            report['reservation_backend_pids'] = [first_cr._cnx.get_backend_pid(), second_cr._cnx.get_backend_pid()]
            assert len(set(report['reservation_backend_pids'])) == 2
            first_env['mg.voyage'].browse(ids['first']).action_plan()
            try:
                with second_cr.savepoint():
                    second_env['mg.voyage'].browse(ids['second']).action_plan()
            except (LockError, SerializationFailure, ValidationError):
                report['competing_reservation_rejected'] = True
            else:
                raise AssertionError('Concurrent overlapping reservation succeeded.')
            second_cr.rollback()
            first_cr.commit()

        with registry.cursor() as cr:
            env = env_for(cr)
            try:
                with cr.savepoint():
                    env['mg.voyage'].browse(ids['second']).action_plan()
            except ValidationError:
                report['overlap_rejected_after_commit'] = True
            else:
                raise AssertionError('Overlapping reservation succeeded on retry.')
            adjacent = env['mg.voyage'].browse(ids['adjacent'])
            adjacent.action_plan()
            assert adjacent.state == 'planned'
            report['adjacent_reservation_accepted'] = True
            cr.commit()

        with registry.cursor() as first_cr, registry.cursor() as second_cr:
            first_env, second_env = env_for(first_cr), env_for(second_cr)
            report['leg_backend_pids'] = [first_cr._cnx.get_backend_pid(), second_cr._cnx.get_backend_pid()]
            assert len(set(report['leg_backend_pids'])) == 2
            first_env['mg.voyage.leg'].browse(ids['leg']).action_start_leg()
            try:
                with second_cr.savepoint():
                    second_env['mg.voyage.leg'].browse(ids['leg']).action_start_leg()
            except (LockError, SerializationFailure, UserError):
                report['concurrent_leg_start_rejected'] = True
            else:
                raise AssertionError('Concurrent duplicate leg start succeeded.')
            second_cr.rollback()
            first_cr.commit()
        with registry.cursor() as cr:
            env = env_for(cr)
            leg = env['mg.voyage.leg'].browse(ids['leg'])
            assert leg.leg_state == 'in_progress'
            starts = leg.execution_record_ids.filtered(lambda r: r.record_type == 'leg_start')
            assert len(starts) == 1
            leg.action_complete_leg()
            assert leg.leg_state == 'completed'
            assert leg.voyage_id._approval_is_valid()
            report['single_leg_start_preserved'] = True
            report['leg_completion_and_approval_preserved'] = True
            cr.commit()
        report['passed'] = True
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        # All data are synthetic and isolated in a disposable CI database.
        report['fixture_ids'] = ids
        report['completed_at_utc'] = datetime.now(timezone.utc).isoformat()
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
