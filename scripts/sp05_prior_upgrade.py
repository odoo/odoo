#!/usr/bin/env python3
"""Persist synthetic records on SP04 and verify their identity and state after SP05 upgrade."""
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ('seed', 'verify'):
        raise SystemExit('Specify seed or verify.')
    mode = sys.argv[1]
    db = os.environ.get('MG_DB_NAME')
    if db != 'mg_mms_sp05_prior_upgrade_test':
        raise SystemExit('Only the dedicated disposable prior-source database may be used.')
    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa: F401
    from odoo import api, Command, fields, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    custom = Path(os.environ['MG_SP05_PRIOR_ADDONS']) if mode == 'seed' else ROOT / 'custom_addons'
    config.parse_config(['--addons-path', f'{ROOT / "addons"},{custom}', '--data-dir', str(ROOT / '.runtime/odoo'),
        '--no-http', '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '5432'), '--db_user', os.environ.get('MG_DB_USER', 'mg_test'), '-d', db])
    state_file = ROOT / '.runtime/sp05-prior-state.json'
    report_file = ROOT / '.runtime/sp05-prior-upgrade.json'
    registry = Registry(db)
    with registry.cursor() as cr:
        env = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True, 'no_reset_password': True})
        if mode == 'seed':
            assert 'voyage_type' not in env['mg.voyage']._fields, 'Seed must run actual SP04 source.'
            typ = env['mg.vessel.type'].create({'name': 'Prior upgrade synthetic type', 'minimum_crew': 0,
                                              'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'Prior upgrade synthetic vessel', 'code': 'SP05-PRIOR',
                'vessel_type_id': typ.id, 'operational_state': 'available'})
            origin, destination = env['mg.location'].create([
                {'name': 'Prior origin', 'code': 'SP05-PRIOR-O', 'country_id': env.ref('base.my').id},
                {'name': 'Prior destination', 'code': 'SP05-PRIOR-D', 'country_id': env.ref('base.tr').id}])
            start = fields.Datetime.now() + timedelta(days=10)
            voyage = env['mg.voyage'].create({'vessel_id': vessel.id, 'origin_id': origin.id,
                'destination_id': destination.id, 'planned_start': start, 'planned_end': start + timedelta(days=3)})
            report = env['mg.voyage.noon.report'].create({'voyage_id': voyage.id, 'reported_at': start,
                'remarks': 'Historical SP04 report', 'distance_nm': 17})
            approver = env['res.users'].create({'name': 'Prior upgrade approver', 'login': 'sp05_prior_approver',
                'company_id': env.company.id, 'company_ids': [Command.set(env.company.ids)],
                'group_ids': [Command.set(env.ref('mg_logistics_core.group_logistics_user').ids)]})
            env['mg.approval.policy'].create({'name': 'Prior upgrade approval',
                'model_id': env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
                'approver_ids': [Command.set(approver.ids)]})
            voyage.action_submit()
            voyage.with_user(approver).action_approve()
            assert voyage._approval_is_valid()
            state = {'voyage_id': voyage.id, 'name': voyage.name, 'vessel_id': vessel.id, 'report_id': report.id,
                'approval_id': voyage.approval_request_id.id, 'snapshot_hash': voyage.approval_snapshot_hash,
                'planned_start': fields.Datetime.to_string(voyage.planned_start),
                'planned_end': fields.Datetime.to_string(voyage.planned_end)}
            cr.commit()
            state_file.write_text(json.dumps(state, indent=2) + '\n')
            return 0
        state = json.loads(state_file.read_text())
        voyage = env['mg.voyage'].browse(state['voyage_id']).exists()
        report = env['mg.voyage.noon.report'].browse(state['report_id']).exists()
        assert voyage and report and voyage.name == state['name'] and voyage.vessel_id.id == state['vessel_id']
        assert voyage.state == 'approved' and voyage.approval_request_id.id == state['approval_id']
        assert voyage.approval_snapshot_hash == state['snapshot_hash']
        assert fields.Datetime.to_string(voyage.planned_start) == state['planned_start']
        assert fields.Datetime.to_string(voyage.planned_end) == state['planned_end']
        assert voyage.voyage_type == 'commercial' and not voyage.operation_control_enabled
        assert not voyage.port_call_ids and not voyage.operation_record_ids
        assert report.voyage_id == voyage and report.report_type == 'noon'
        assert report.remarks == 'Historical SP04 report' and report.distance_nm == 17
        assert not report.revision_record_ids
        # An expanded material payload must never silently acquire a new approval.
        assert not voyage._approval_is_valid()
        result = {'passed': True, 'database': db, 'source_commit': '45858a60661af9eb77f5919a00ddfddc344c3e30',
            'stable_voyage_report_and_approval_ids': True, 'previous_snapshot_preserved': True,
            'legacy_control_disabled': True, 'changed_approval_payload_fails_closed': True}
        report_file.write_text(json.dumps(result, indent=2) + '\n')
        print(report_file.read_text())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
