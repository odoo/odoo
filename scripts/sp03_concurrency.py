#!/usr/bin/env python3
"""Rehearse amendment-allocation races on two physical PostgreSQL connections.

Run only after the maritime suite is installed in a disposable mg_*test*
database. The script commits uniquely named synthetic fixtures, keeps immutable
contract/approval history, and archives its company, users and vessel afterward.
It never connects to production or creates accounting transactions.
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
    parser.add_argument('--database', default=os.environ.get('MG_DB_NAME', 'mg_mms_sp03_test'))
    parser.add_argument('--report', type=Path, default=root / '.runtime/sp03-concurrency.json')
    args = parser.parse_args()
    if not args.database.startswith('mg_') or 'test' not in args.database:
        parser.error('Only a disposable mg_*test* database may be used.')
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.exceptions import LockError, UserError
    from odoo.modules.registry import Registry
    from odoo.tools import config

    config.parse_config(['--addons-path', f'{root / "addons"},{root / "custom_addons"}',
        '--data-dir', str(root / '.runtime/odoo'), '--no-http',
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', args.database])
    registry = Registry(args.database)
    token = uuid.uuid4().hex[:10]
    report = {'scope': 'Independent physical PostgreSQL connections creating amendments to one activated agreement',
        'database': args.database, 'fixture_token': token, 'passed': False,
        'edition': 'Actual Community19 common-code rehearsal; Enterprise/Odoo.sh and owner acceptance are separate'}
    owned = None

    def env_for(cursor, company, actor=SUPERUSER_ID):
        return api.Environment(cursor, actor, {'allowed_company_ids': [company],
            'tracking_disable': True, 'mail_create_nolog': True, 'no_reset_password': True})

    def amendment(env, agreement_id, start, wizard_id=None):
        wizard = env['mg.vessel.agreement.amendment'].browse(wizard_id) if wizard_id else env['mg.vessel.agreement.amendment'].create({
            'agreement_id': agreement_id, 'effective_from': start,
            'reason': 'Synthetic amendment allocation concurrency rehearsal'})
        action = wizard.action_create()
        return env['mg.vessel.agreement'].browse(action['res_id'])

    def prepare():
        with registry.cursor() as cursor:
            env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
            company = env['res.company'].create({'name': 'SP03 CONCURRENCY TEST ' + token})
            env = env_for(cursor, company.id)
            manager = env['res.users'].create({'name': 'SP03 amendment manager ' + token,
                'login': 'sp03_conc_manager_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(env.ref('mg_vessel_management.group_agreement_manager').ids)]})
            approver = env['res.users'].create({'name': 'SP03 independent approver ' + token,
                'login': 'sp03_conc_approver_' + token, 'company_id': company.id,
                'company_ids': [Command.set(company.ids)],
                'group_ids': [Command.set(env.ref('mg_maritime_governance.group_maritime_operator').ids)]})
            partner = env['res.partner'].create({'name': 'SP03 synthetic counterparty ' + token,
                'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'SP03 concurrency type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'SP03 concurrency vessel ' + token,
                'code': 'SP03-CONC-' + token, 'company_id': company.id, 'vessel_type_id': vessel_type.id})
            category = env['mg.reference.type'].create({'name': 'SP03 explicit test cost ' + token,
                'code': 'SP03-COST-' + token, 'kind': 'cost', 'company_id': company.id})
            policy = env['mg.approval.policy'].create({'name': 'SP03 concurrency authority ' + token,
                'company_id': company.id, 'model_id': env['ir.model']._get_id('mg.vessel.agreement'),
                'minimum_amount': 0, 'quorum': 1, 'approver_ids': [Command.set(approver.ids)]})
            manager_env = env_for(cursor, company.id, manager.id)
            start = fields.Date.today()
            agreement = manager_env['mg.vessel.agreement'].create({
                'reference': 'SP03-CONC-' + token, 'company_id': company.id,
                'agreement_type': 'owned', 'effective_from': start,
                'vessel_ids': [Command.set(vessel.ids)], 'amount': 100,
                'currency_id': company.currency_id.id, 'partner_id': partner.id})
            manager_env['mg.vessel.agreement.party'].create({'agreement_id': agreement.id,
                'company_id': company.id, 'vessel_id': vessel.id,
                'role': 'legal_owner', 'partner_id': partner.id})
            manager_env['mg.vessel.responsibility'].create({'agreement_id': agreement.id,
                'company_id': company.id, 'vessel_id': vessel.id, 'cost_category_id': category.id,
                'responsible_partner_id': partner.id, 'cost_bearer_id': partner.id, 'payer_id': partner.id})
            agreement.action_submit()
            agreement.with_user(approver).action_approve()
            agreement.action_activate()
            if agreement.state != 'active' or agreement.activated_by_id != manager:
                raise AssertionError('Fixture must activate through its real independently approved public workflow.')
            fixture = {'company': company.id, 'users': (manager | approver).ids,
                'manager': manager.id, 'vessel': vessel.id, 'agreement': agreement.id,
                'policy': policy.id, 'effective_from': fields.Date.to_string(start + timedelta(days=30))}
            # Both users have opened their wizard before either submits it.
            # Committing these transient FK rows avoids testing PostgreSQL's FK
            # insertion wait instead of the agreement's amendment-allocation lock.
            fixture['wizards'] = manager_env['mg.vessel.agreement.amendment'].create([
                {'agreement_id': agreement.id, 'effective_from': fixture['effective_from'],
                 'reason': 'Opened before simultaneous amendment submission'} for _ in range(2)]).ids
            cursor.commit()
            return fixture

    def cleanup(fixture):
        with registry.cursor() as cursor:
            env = env_for(cursor, fixture['company'])
            drafts = env['mg.vessel.agreement'].search([
                ('company_id', '=', fixture['company']), ('state', 'in', ['draft', 'pending', 'approved', 'rejected'])])
            for draft in drafts:
                draft.action_cancel()
            env['mg.approval.policy'].browse(fixture['policy']).write({'active': False})
            env['mg.vessel'].browse(fixture['vessel']).write({'active': False})
            env['res.users'].browse(fixture['users']).write({'active': False})
            env['res.company'].browse(fixture['company']).write({'active': False})
            cursor.commit()
            return {'company_archived': True, 'users_and_vessel_archived': True,
                'draft_amendments_cancelled': True, 'activated_agreement_and_history_retained': True}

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
            initial = amendment(first_env, owned['agreement'], owned['effective_from'], owned['wizards'][0])
            if initial.version_number != 2:
                raise AssertionError('First amendment must allocate version2.')
            report['first_amendment_id'] = initial.id
            try:
                with second.savepoint():
                    amendment(second_env, owned['agreement'], owned['effective_from'], owned['wizards'][1])
            except LockError:
                report['concurrent_amendment_blocked'] = True
            else:
                raise AssertionError('A simultaneous amendment bypassed the shared series lock.')
            second.rollback()
            first.commit()
        with registry.cursor() as retry:
            env = env_for(retry, owned['company'], owned['manager'])
            try:
                with retry.savepoint():
                    amendment(env, owned['agreement'], owned['effective_from'])
            except UserError:
                report['retry_detected_outstanding_amendment'] = True
            else:
                raise AssertionError('A second draft amendment was created after the committed first draft.')
            retry.rollback()
        with registry.cursor() as next_version:
            env = env_for(next_version, owned['company'], owned['manager'])
            first_amendment = env['mg.vessel.agreement'].browse(report['first_amendment_id'])
            first_amendment.action_cancel()
            third = amendment(env, owned['agreement'], owned['effective_from'])
            series = env['mg.vessel.agreement'].search([
                ('company_id', '=', owned['company']), ('reference', '=', third.reference)],
                order='version_number')
            if series.mapped('version_number') != [1, 2, 3] or third.version_number != 3:
                raise AssertionError('Cancelled version2 must remain historical; the new amendment must allocate version3.')
            if first_amendment.state != 'cancelled' or third.previous_version_id.id != owned['agreement']:
                raise AssertionError('Amendment predecessor or cancelled history was changed.')
            next_version.commit()
            report['version_numbers_preserved'] = [1, 2, 3]
            report['cancelled_version_not_reused'] = True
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
