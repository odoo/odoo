#!/usr/bin/env python3
"""Synthetic native laytime browser fixture; no production or external effects."""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
import secrets
import sys
from sp06_package import source_fingerprint
from sp06_preservation import closure
ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cleanup',action='store_true')
    parser.add_argument('--database',default='mg_mms_sp08_native_test')
    parser.add_argument('--output',type=Path,default=ROOT/'.runtime/sp08-ui')
    parser.add_argument('--baseline-addons',type=Path)
    parser.add_argument('--review-statements',action='store_true')
    args=parser.parse_args()
    database=args.database
    if not database.startswith('mg_mms_sp08') or 'test' not in database:
        parser.error('Use an isolated mg_mms_sp08*test* database.')
    private=ROOT/'.runtime/sp08-ui-fixture.json'
    output=args.output;output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(ROOT))
    import odoo.init
    from odoo import api,Command,fields,SUPERUSER_ID
    from odoo.modules.registry import Registry
    from odoo.tools import config
    addons=args.baseline_addons or ROOT/'custom_addons'
    config.parse_config(['--addons-path',f'{ROOT}/addons,{addons}','--data-dir',str(ROOT/'.runtime/odoo'),
        '--no-http','--db_host','127.0.0.1','--db_port',os.environ.get('MG_DB_PORT','55432'),
        '--db_user',os.environ.get('MG_DB_USER','mg_test'),'-d',database])
    with Registry(database).cursor() as cr:
        env=api.Environment(cr,SUPERUSER_ID,{'tracking_disable':True,'no_reset_password':True})
        if args.cleanup:
            data=json.loads(private.read_text());assert data['database']==database
            counts={name:env[name].search_count([('company_id','=',data['company'])]) for name in data['initial_native_counts']}
            for model in ('mg.laytime.case','mg.vessel','mg.approval.policy'):
                env[model].search([('company_id','=',data['company'])]).write({'active':False})
            env['res.users'].browse([user['id'] for user in data['accounts']]).write({'active':False})
            env['res.company'].browse(data['company']).write({'active':False});cr.commit()
            cleanup={'synthetic_entities_archived':True,'private_credentials_removed':True,
                'native_counts_before_browser':data['initial_native_counts'],'native_counts_after_browser':counts,
                'no_financial_or_stock_transactions':counts==data['initial_native_counts']}
            if (output/'results.json').exists():
                result=json.loads((output/'results.json').read_text())
                result['cleanup']=cleanup
                result['passed']=result['passed'] and counts==data['initial_native_counts']
                (output/'results.json').write_text(json.dumps(result,indent=2)+'\n')
            # A CI physical-race fixture has no browser result. Retire it
            # without manufacturing a successful UI report.
            private.unlink()
            assert cleanup['no_financial_or_stock_transactions']
            print('Synthetic UI entities archived; credentials removed; no finance/stock changes.');return
        if private.exists():raise RuntimeError('Clean the existing synthetic fixture first.')
        env['res.lang']._activate_lang('ar_001')
        env['ir.module.module'].search([('state','=','installed')])._update_translations(filter_lang=['ar_001'],overwrite=True)
        token=secrets.token_hex(5)
        company=env['res.company'].create({'name':'SP08 UI TEST '+token,'iap_enrich_auto_done':True})
        env=env(context=dict(env.context,allowed_company_ids=company.ids))
        groups=(env.ref('mg_chartering.group_chartering_manager')|env.ref('sales_team.group_sale_salesman_all_leads')|
            env.ref('mg_vessel_management.group_agreement_manager')|env.ref('mg_laytime_claims.group_laytime_manager'))
        accounts=[]
        for language in ('en_US','ar_001'):
            for role in ('maker','approver'):
                password=secrets.token_urlsafe(24)
                user=env['res.users'].create({'name':'SP08 UI '+role+' '+language,'login':'sp08_ui_'+role+'_'+language+'_'+token,
                    'password':password,'lang':language,'company_id':company.id,'company_ids':[Command.set(company.ids)],
                    'group_ids':[Command.set(groups.ids)]})
                accounts.append({'id':user.id,'login':user.login,'password':password,'language':language,'role':role})
        approvers=env['res.users'].browse([user['id'] for user in accounts if user['role']=='approver'])
        maker=env['res.users'].browse(accounts[0]['id']);approver=approvers[0]
        policies=env['mg.approval.policy']
        for name in ('mg.vessel.agreement','mg.charter.fixture','mg.laytime.case'):
            policies|=env['mg.approval.policy'].create({'name':'SP08 explicit synthetic UI authority '+name,
                'company_id':company.id,'model_id':env['ir.model']._get_id(name),'minimum_amount':0,
                'approver_ids':[Command.set(approvers.ids)],'quorum':1})
        partner=env['res.partner'].create({'name':'SP08 UI synthetic contractual customer','company_id':company.id})
        category=env['mg.reference.type'].create({'name':'SP08 test cost category','code':'SP08-UI-'+token,'kind':'cost','company_id':company.id})
        vtype=env['mg.vessel.type'].create({'name':'SP08 UI General Cargo','company_id':company.id,'block_critical_maintenance':False})
        vessel=env['mg.vessel'].create({'name':'SP08 UI vessel '+token,'code':'SP08-UI-'+token,'company_id':company.id,'vessel_type_id':vtype.id,'dwt':1000})
        ports=env['mg.location'].create([{'name':'SP08 UI port '+str(i),'code':'SP08-UI-'+str(i)+'-'+token,
            'company_id':company.id,'kind':'port','country_id':env.ref('base.tr').id} for i in (1,2)])
        product=env['product.product'].create({'name':'SP08 UI native freight service','type':'service','invoice_policy':'order','taxes_id':[Command.clear()]})
        actor=env(user=maker.id)
        agreement=actor['mg.vessel.agreement'].create({'name':'SP08 UI actual agreement','reference':'SP08-UI-'+token,
            'company_id':company.id,'currency_id':company.currency_id.id,'partner_id':partner.id,'amount':100,
            'agreement_type':'managed','vessel_ids':[Command.set(vessel.ids)],'effective_from':fields.Date.today()-timedelta(days=60),
            'effective_until':fields.Date.today()+timedelta(days=365)})
        actor['mg.vessel.agreement.party'].create({'agreement_id':agreement.id,'company_id':company.id,'vessel_id':vessel.id,'role':'legal_owner','partner_id':partner.id})
        actor['mg.vessel.responsibility'].create({'agreement_id':agreement.id,'company_id':company.id,'vessel_id':vessel.id,
            'cost_category_id':category.id,'responsible_partner_id':partner.id,'cost_bearer_id':partner.id,'payer_id':partner.id,'revenue_beneficiary_id':partner.id})
        agreement.action_submit();agreement.with_user(approver).action_approve();agreement.action_activate()
        quote=actor['sale.order'].create({'company_id':company.id,'partner_id':partner.id,'user_id':maker.id,
            'order_line':[Command.create({'product_id':product.id,'product_uom_qty':100,'price_unit':10,'tax_ids':[Command.clear()]})]})
        fixture=actor['mg.charter.fixture'].create({'sale_order_id':quote.id,'agreement_id':agreement.id,'vessel_ids':[Command.set(vessel.ids)],
            'laycan_from':fields.Date.today()-timedelta(days=30),'laycan_to':fields.Date.today()+timedelta(days=30),'cargo_tonnes':100})
        fixture.action_submit();fixture.with_user(approver).action_approve();fixture.action_fix()
        cases=[]
        for key,language in [('desktop-en','en_US'),('mobile-en','en_US'),('desktop-ar','ar_001'),('mobile-ar','ar_001')]:
            user=next(user['id'] for user in accounts if user['role']=='maker' and user['language']==language)
            actor=env(user=user);start=fields.Datetime.now()-timedelta(days=3)
            voyage=actor['mg.voyage'].create({'company_id':company.id,'currency_id':company.currency_id.id,'partner_id':partner.id,
                'vessel_id':vessel.id,'fixture_id':fixture.id,'origin_id':ports[0].id,'destination_id':ports[1].id,
                'planned_start':start,'planned_end':start+timedelta(days=4),'voyage_type':'laden','amount':100})
            call=actor['mg.voyage.port.call'].create({'voyage_id':voyage.id,'company_id':company.id,'port_id':ports[0].id,'planned_start':start,'planned_end':start+timedelta(hours=24)})
            events=[]
            for kind,hour in [('nor',0),('cargo_handling',2),('sof',14)]:
                events.append(actor['mg.voyage.event'].create({'name':'SP08 actual '+kind,'port_call_id':call.id,
                    'agency_event_kind':kind,'agency_reference':'Explicit filed NOR/SOF reference','occurred_at':start+timedelta(hours=hour)}))
            statement=actor['mg.laytime.case'].create({'voyage_id':voyage.id,'contract_reference':'Synthetic independently checked contract clause 8',
                'terms_confirmed':True,'commencement':'operation','counting_mode':'continuous','dst_policy':'reject','exception_mode':'override',
                'despatch_basis':'working','pooling':'separate','demurrage_rate':2400,'despatch_rate':1200,
                'operation_ids':[Command.create({'port_call_id':call.id,'operation':'loading','reference':'Filed loading SOF',
                    'nor_event_id':events[0].id,'start_event_id':events[1].id,'end_event_id':events[2].id,'allowed_hours':10})]})
            if args.review_statements:
                statement.action_calculate();statement.action_submit()
                reviewer=next(u['id'] for u in accounts if u['role']=='approver' and u['language']==language)
                statement.with_user(reviewer).action_approve()
            cases.append({'key':key,'language':language,'statement':statement.id})
        modules=sorted(closure(ROOT/'custom_addons'))
        data={'database':database,'base_url':'http://127.0.0.1:18150','company':company.id,'accounts':accounts,'cases':cases,
            'action':env.ref('mg_laytime_claims.action_cases').id,'custom_modules':modules,'custom_source_sha256_before':source_fingerprint(modules),
            'output':str(output),'initial_native_counts':{name:env[name].search_count([('company_id','=',company.id)]) for name in ('account.move','account.move.line','account.payment','stock.move')}}
        private.write_text(json.dumps(data,indent=2)+'\n');private.chmod(0o600);cr.commit()
        print('Four synthetic source-bound laytime browser scenarios prepared; credentials private.')
if __name__=='__main__':main()
