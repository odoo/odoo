#!/usr/bin/env python3
"""Verify that committed legacy maritime fixtures survive additive suite installation."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'mg.vessel': ['name', 'code', 'company_id', 'vessel_type_id', 'owner_id', 'dwt', 'operational_state'],
    'mg.voyage': ['name', 'company_id', 'vessel_id', 'origin_id', 'destination_id', 'planned_start', 'planned_end', 'state'],
    'mg.location': ['name', 'code', 'company_id', 'country_id', 'kind'],
    'mg.shipment': ['name', 'company_id', 'partner_id', 'origin_id', 'destination_id', 'reference', 'state'],
    'mg.vessel.history': ['vessel_id', 'company_id', 'recorded_at', 'user_id', 'operational_state'],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('run', 'seed', 'verify'), default='run')
    parser.add_argument('--database')
    parser.add_argument('--state', type=Path, default=ROOT / '.runtime/mms-preservation-state.json')
    parser.add_argument('--report', type=Path, default=ROOT / '.runtime/mms-preservation.json')
    args = parser.parse_args()
    database = args.database or ('mg_mms_preservation_test_' + uuid.uuid4().hex[:10])
    if not database.startswith('mg_mms_') or 'test' not in database:
        parser.error('Only a disposable mg_mms_*test* database is supported')
    args.state.parent.mkdir(parents=True, exist_ok=True)
    if args.mode == 'run':
        taskenv = os.environ.copy()
        taskenv['MG_DB_NAME'] = database
        commands = [
            ['bash', str(ROOT / 'scripts/runtime_odoo.sh'), '-i', 'mg_voyage',
             '--without-demo=True', '--stop-after-init', '--no-http', '--http-port=18189',
             '--logfile', str(ROOT / '.runtime/mms-preservation-legacy-install.log')],
            [sys.executable, str(Path(__file__).resolve()), '--mode', 'seed', '--database', database,
             '--state', str(args.state), '--report', str(args.report)],
            ['bash', str(ROOT / 'scripts/runtime_odoo.sh'), '-i', 'mg_maritime_suite',
             '-u', 'mg_logistics_core,mg_logistics_approval,mg_vessel,mg_voyage,mg_shipment',
             '--without-demo=True', '--stop-after-init', '--no-http', '--http-port=18189',
             '--logfile', str(ROOT / '.runtime/mms-preservation-suite-upgrade.log')],
            [sys.executable, str(Path(__file__).resolve()), '--mode', 'verify', '--database', database,
             '--state', str(args.state), '--report', str(args.report)],
        ]
        for command in commands:
            subprocess.run(command, cwd=ROOT, env=taskenv, check=True)
        return 0

    sys.path.insert(0, str(ROOT))
    import odoo.init  # noqa: F401
    from odoo import api, SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    config.parse_config([
        '--addons-path', f'{ROOT / "addons"},{ROOT / "custom_addons"}',
        '--data-dir', str(ROOT / '.runtime/odoo'),
        '--db_host', os.environ.get('MG_DB_HOST', '127.0.0.1'),
        '--db_port', os.environ.get('MG_DB_PORT', '55432'),
        '--db_user', os.environ.get('MG_DB_USER', 'mg_test'),
        '--database', database, '--no-http',
    ])
    registry = Registry(database)
    with registry.cursor() as cursor:
        env = api.Environment(cursor, SUPERUSER_ID, {'tracking_disable': True})

        def capture(refs):
            return {model: json.loads(json.dumps(env[model].browse(ids).read(FIELDS[model]), default=str))
                    for model, ids in refs.items()}

        if args.mode == 'seed':
            if 'mg.vessel.hold' in env:
                raise RuntimeError('Seed must run on legacy maritime addons before the new foundation is installed')
            token = uuid.uuid4().hex[:10]
            company = env.company
            country = env['res.country'].search([], limit=1)
            partner = env['res.partner'].create({'name': 'MMS preservation fixture ' + token,
                                                 'company_id': company.id})
            vessel_type = env['mg.vessel.type'].create({'name': 'MMS fixture type ' + token,
                'company_id': company.id, 'block_critical_maintenance': False})
            vessel = env['mg.vessel'].create({'name': 'MMS legacy vessel ' + token,
                'code': 'PRES-' + token, 'company_id': company.id, 'vessel_type_id': vessel_type.id,
                'owner_id': partner.id, 'dwt': 1234})
            vessel.write({'operational_state': 'available'})
            locations = env['mg.location'].create([
                {'name': 'MMS legacy origin ' + token, 'code': 'OR-' + token,
                 'company_id': company.id, 'country_id': country.id, 'kind': 'port'},
                {'name': 'MMS legacy destination ' + token, 'code': 'DS-' + token,
                 'company_id': company.id, 'country_id': country.id, 'kind': 'port'},
            ])
            shipment = env['mg.shipment'].create({'partner_id': partner.id,
                'company_id': company.id, 'origin_id': locations[0].id,
                'destination_id': locations[1].id, 'reference': 'LEGACY-' + token})
            start = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=30)
            voyage = env['mg.voyage'].create({'company_id': company.id, 'vessel_id': vessel.id,
                'origin_id': locations[0].id, 'destination_id': locations[1].id,
                'planned_start': start, 'planned_end': start + timedelta(days=2)})
            refs = {'mg.vessel': vessel.ids, 'mg.voyage': voyage.ids,
                    'mg.location': locations.ids, 'mg.shipment': shipment.ids,
                    'mg.vessel.history': vessel.history_ids.ids}
            if not refs['mg.vessel.history']:
                raise AssertionError('Expected a committed immutable ownership/status history fixture')
            external = env['ir.model.data'].create({'module': 'mms_preservation_fixture',
                'name': 'vessel_' + token, 'model': 'mg.vessel', 'res_id': vessel.id, 'noupdate': True})
            state = {'database': database, 'prepared_at_utc': datetime.now(timezone.utc).isoformat(),
                     'refs': refs, 'before': capture(refs), 'xml_id': external.complete_name,
                     'vessel_id': vessel.id, 'legacy_only_before': True}
            cursor.commit()
            args.state.write_text(json.dumps(state, indent=2) + '\n')
            print(json.dumps({'seeded': True, 'database': database, 'state': str(args.state)}))
            return 0

        state = json.loads(args.state.read_text())
        if state['database'] != database:
            raise RuntimeError('The preservation snapshot belongs to another database')
        after = capture(state['refs'])
        if state['before'] != after:
            raise AssertionError('Persisted legacy fixture values or IDs changed across the additive upgrade')
        if env.ref(state['xml_id']).id != state['vessel_id']:
            raise AssertionError('Legacy external ID no longer resolves to the same vessel')
        if 'mg.vessel.hold' not in env or 'technical_condition' not in env['mg.vessel']._fields:
            raise AssertionError('New maritime foundation was not actually installed')
        installed = env['ir.module.module'].search([('name', '=', 'mg_maritime_suite')]).state
        if installed != 'installed':
            raise AssertionError('The maritime suite is not installed')
        report = {'passed': True, 'database': database,
                  'completed_at_utc': datetime.now(timezone.utc).isoformat(),
                  'legacy_only_before': state['legacy_only_before'],
                  'models_and_ids': state['refs'], 'external_id_preserved': state['xml_id'],
                  'existing_values_preserved': True, 'new_foundation_models_available': True,
                  'scope': 'Committed fixture DB upgraded from legacy mg_voyage to new maritime suite; not production migration acceptance',
                  'fixture_database_retained': True}
        args.report.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return 0


if __name__ == '__main__':
    sys.exit(main())
