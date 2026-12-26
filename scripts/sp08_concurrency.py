#!/usr/bin/env python3
"""Five physical races on synthetic native laytime sources prepared by UI seeder.

Run only after sp08_ui_seed.py, before its cleanup. No credentials are printed.
Ordinary fixture actors execute mutations; test source history is archived.
"""
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sys
from sp06_package import source_fingerprint
from sp06_preservation import closure
ROOT=Path(__file__).resolve().parents[1]

def main():
    fixture=json.loads((ROOT/'.runtime/sp08-ui-fixture.json').read_text())
    assert fixture['database'].startswith('mg_mms_sp08') and 'test' in fixture['database']
    sys.path.insert(0,str(ROOT))
    import odoo.init
    from odoo import api,Command,fields
    from odoo.exceptions import AccessError,UserError,LockError
    from odoo.modules.registry import Registry
    from odoo.tools import config
    from psycopg2.errors import SerializationFailure
    config.parse_config(['--addons-path',f'{ROOT}/addons,{ROOT}/custom_addons','--data-dir',str(ROOT/'.runtime/odoo'),
        '--no-http','--db_host','127.0.0.1','--db_port',os.environ.get('MG_DB_PORT','55432'),
        '--db_user',os.environ.get('MG_DB_USER','mg_test'),'-d',fixture['database']])
    registry=Registry(fixture['database'])
    maker=next(u['id'] for u in fixture['accounts'] if u['role']=='maker' and u['language']=='en_US')
    approver=next(u['id'] for u in fixture['accounts'] if u['role']=='approver' and u['language']=='en_US')
    modules=sorted(closure(ROOT/'custom_addons'));source=source_fingerprint(modules)
    result={'passed':False,'database':fixture['database'],'custom_modules':modules,'custom_source_sha256_before':source,
        'started_at_utc':datetime.now(timezone.utc).isoformat(),'scope':'Actual Community19 distinct physical PostgreSQL connections and ordinary actors; synthetic source-only records.'}
    created=[]
    def environment(cr,user=maker):
        return api.Environment(cr,user,{'allowed_company_ids':[fixture['company']],'tracking_disable':True,'no_reset_password':True})
    def values(original,operations=True,voyage=None):
        vals={name:original[name] for name in original._term_fields()-{'operation_ids','calendar_ids','exception_ids'}}
        for name in ('operation_ids','calendar_ids','exception_ids'):
            vals[name]=[Command.create({field:row[field].id if row._fields[field].type=='many2one' else row[field]
                for field in original._approval_child_fields(name)}) for row in original[name]] if operations or name!='operation_ids' else []
        vals['voyage_id']=(voyage or original.voyage_id).id
        return vals
    with registry.cursor() as cr:
        env=environment(cr);original=env['mg.laytime.case'].browse(fixture['cases'][0]['statement'])
        a,b,c=env['mg.laytime.case'].create([values(original),values(original),values(original)])
        b.action_calculate();c.action_calculate();c.action_submit();c.with_user(approver).action_approve()
        oldvoyage=original.voyage_id
        voyage=env['mg.voyage'].create({'company_id':oldvoyage.company_id.id,'currency_id':oldvoyage.currency_id.id,
            'partner_id':oldvoyage.partner_id.id,'vessel_id':oldvoyage.vessel_id.id,'fixture_id':oldvoyage.fixture_id.id,
            'origin_id':oldvoyage.origin_id.id,'destination_id':oldvoyage.destination_id.id,
            'planned_start':oldvoyage.planned_start,'planned_end':oldvoyage.planned_end,'voyage_type':'laden'})
        new_source_values=values(original,operations=False,voyage=voyage)
        # Another source with no operation protects first port binding, not a pre-existing dependency.
        d=env['mg.laytime.case'].create(values(original,operations=False))
        call=env['mg.voyage.port.call'].create({'voyage_id':oldvoyage.id,'company_id':oldvoyage.company_id.id,
            'port_id':oldvoyage.origin_id.id,'planned_start':oldvoyage.planned_start+timedelta(days=1),'planned_end':oldvoyage.planned_start+timedelta(days=2)})
        oldrow=original.operation_ids
        events=[]
        for old in (oldrow.nor_event_id,oldrow.start_event_id,oldrow.end_event_id):
            events.append(env['mg.voyage.event'].create({'name':old.name,'port_call_id':call.id,
                'agency_event_kind':old.agency_event_kind,'agency_reference':'Synthetic first-binding race '+old.agency_reference,
                'occurred_at':old.occurred_at,'service_end_at':old.service_end_at}))
        operation={'case_id':d.id,'port_call_id':call.id,'operation':'loading','reference':'Synthetic race SOF',
            'nor_event_id':events[0].id,'start_event_id':events[1].id,'end_event_id':events[2].id,'allowed_hours':10}
        ids={'calculation':a.id,'submission':b.id,'revision':c.id,'port_case':d.id,'voyage':voyage.id,
            'port':call.id,'other_port':oldvoyage.destination_id.id,'input':b.operation_ids.id}
        created=[a.id,b.id,c.id,d.id];cr.commit()
    def backends(first,second):
        pids=[first._cnx.get_backend_pid(),second._cnx.get_backend_pid()];assert len(set(pids))==2;return pids
    try:
        # Competing calculations: loser retries to exactly the winner's canonical snapshot.
        with registry.cursor() as first,registry.cursor() as second:
            pids=backends(first,second)
            a=environment(first)['mg.laytime.case'].browse(ids['calculation'])
            b=environment(second)['mg.laytime.case'].browse(ids['calculation']);b.read(['state'])
            a.action_calculate();winner=a.calculation_id.id
            try:b.action_calculate()
            except (LockError,SerializationFailure) as error:loser=type(error).__name__;second.rollback()
            else:raise AssertionError('Competing physical calculation unexpectedly succeeded.')
            first.commit()
        with registry.cursor() as cr:
            retry=environment(cr)['mg.laytime.case'].browse(ids['calculation']);retry.action_calculate()
            assert retry.calculation_id.id==winner and len(retry.result_ids)==1;cr.commit()
        result['calculation']={'passed':True,'backend_pids':pids,'loser':loser,'fresh_retry_same_result':True}
        # A stale child editor cannot alter the independently submitted snapshot.
        with registry.cursor() as first,registry.cursor() as second:
            pids=backends(first,second)
            a=environment(first)['mg.laytime.case'].browse(ids['submission'])
            b=environment(second)['mg.laytime.operation'].browse(ids['input']);b.read(['allowed_hours']);b.case_id.read(['state'])
            a.action_submit();first.commit()
            try:b.write({'allowed_hours':99})
            except (LockError,SerializationFailure) as error:loser=type(error).__name__;second.rollback()
            else:raise AssertionError('Stale submitted child changed contractual terms.')
        with registry.cursor() as cr:
            env=environment(cr);source_case=env['mg.laytime.case'].browse(ids['submission'])
            try:env['mg.laytime.operation'].browse(ids['input']).write({'allowed_hours':99})
            except UserError:cr.rollback()
            else:raise AssertionError('Fresh child edit ignored committed Pending state.')
            source_case.approval_request_id._assert_current(source_case)
        result['submission']={'passed':True,'backend_pids':pids,'loser':loser,'fresh_retry':'UserError','snapshot_preserved':True}
        with registry.cursor() as first,registry.cursor() as second:
            pids=backends(first,second);a=environment(first)['mg.laytime.case'].browse(ids['revision'])
            b=environment(second)['mg.laytime.case'].browse(ids['revision']);b.read(['sealed'])
            successor=a.action_new_revision('Synthetic physical successor review')['res_id'];created.append(successor)
            try:b.action_new_revision('Competing synthetic successor')
            except (LockError,SerializationFailure) as error:loser=type(error).__name__;second.rollback()
            else:raise AssertionError('Competing successor unexpectedly succeeded.')
            first.commit()
        with registry.cursor() as cr:
            env=environment(cr)
            try:env['mg.laytime.case'].browse(ids['revision']).action_new_revision('Fresh duplicate successor')
            except UserError:cr.rollback()
            else:raise AssertionError('Fresh successor retry created a duplicate.')
            assert env['mg.laytime.case'].search_count([('previous_id','=',ids['revision'])])==1
        result['revision']={'passed':True,'backend_pids':pids,'loser':loser,'fresh_retry':'UserError','one_successor':True}
        # First anchor creation writes the synchronization row before committing the relation.
        with registry.cursor() as first,registry.cursor() as second:
            pids=backends(first,second);a=environment(first);b=environment(second)['mg.voyage'].browse(ids['voyage'])
            b.read(['fixture_id','mg_operations_revision'])
            saved=a['mg.laytime.case'].create(new_source_values);created.append(saved.id);first.commit()
            try:b.write({'fixture_id':False})
            except (LockError,SerializationFailure) as error:loser=type(error).__name__;second.rollback()
            else:raise AssertionError('Stale first-source rebinding unexpectedly succeeded.')
        with registry.cursor() as cr:
            try:environment(cr)['mg.voyage'].browse(ids['voyage']).write({'fixture_id':False})
            except UserError:cr.rollback()
            else:raise AssertionError('Fresh voyage rebinding bypassed historical source.')
        result['first_voyage_anchor']={'passed':True,'backend_pids':pids,'loser':loser,'fresh_retry':'UserError'}
        with registry.cursor() as first,registry.cursor() as second:
            pids=backends(first,second);a=environment(first);b=environment(second)['mg.voyage.port.call'].browse(ids['port'])
            b.read(['port_id','mg_agency_revision']);b.voyage_id.read(['mg_operations_revision'])
            a['mg.laytime.operation'].create(operation);first.commit()
            try:b.write({'port_id':ids['other_port']})
            except (LockError,SerializationFailure) as error:loser=type(error).__name__;second.rollback()
            else:raise AssertionError('Stale first port binding unexpectedly succeeded.')
        with registry.cursor() as cr:
            try:environment(cr)['mg.voyage.port.call'].browse(ids['port']).write({'port_id':ids['other_port']})
            except UserError:cr.rollback()
            else:raise AssertionError('Fresh port rebinding bypassed contractual facts.')
        result['first_port_anchor']={'passed':True,'backend_pids':pids,'loser':loser,'fresh_retry':'UserError'}
        result['passed']=True
    except Exception as error:
        result['error']=type(error).__name__+': '+str(error);raise
    finally:
        with registry.cursor() as cr:
            environment(cr)['mg.laytime.case'].browse(created).exists().write({'active':False});cr.commit()
        result['cleanup']='Synthetic race statements archived; actual evidence retained; ordinary browser fixture cleanup retires accounts/company.'
        result['custom_source_sha256']=source_fingerprint(modules)
        if result['custom_source_sha256']!=source:result['passed']=False
        result['completed_at_utc']=datetime.now(timezone.utc).isoformat()
        (ROOT/'.runtime/sp08-concurrency.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
