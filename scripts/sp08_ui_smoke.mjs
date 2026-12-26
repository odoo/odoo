/** Actual EN/AR desktop/mobile laytime calculation and independent review. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)('playwright');
const root=path.resolve(path.dirname(new URL(import.meta.url).pathname),'..');
const fixture=JSON.parse(await fs.readFile(path.join(root,'.runtime/sp08-ui-fixture.json'),'utf8'));
assert.equal(fixture.database,'mg_mms_sp08_native_test');
assert.equal(fixture.base_url,'http://127.0.0.1:18150');
const output=fixture.output;
const result={passed:false,custom_modules:fixture.custom_modules,
 custom_source_sha256_before:fixture.custom_source_sha256_before,scenarios:[],page_errors:[],
 scope:'Actual native laytime source forms, calculation, immutable result drilldown and independent review, EN/AR desktop/mobile. Source drafts and fixed contractual/filed port facts API-prepared. No financial recognition or complete claim lifecycle/Enterprise/UAT claim.'};
const browser=await chromium.launch({headless:true,executablePath:'/usr/bin/chromium',args:['--no-sandbox']});
async function fingerprint() {
    assert.equal(fixture.custom_modules.length,19);
    const digest=createHash('sha256');
    for(const module of [...fixture.custom_modules].sort()) {
        const files=[];
        async function collect(directory) {
            for(const entry of await fs.readdir(directory,{withFileTypes:true})) {
                if(entry.name==='__pycache__')continue;
                const file=path.join(directory,entry.name);
                if(entry.isDirectory())await collect(file);
                else if(entry.isFile()&&!/\.py[co]$/.test(file))files.push(file);
            }
        }
        await collect(path.join(root,'custom_addons',module));
        for(const file of files.sort()) {
            digest.update(path.relative(root,file).split(path.sep).join('/')+'\0');
            digest.update(await fs.readFile(file));digest.update('\0');
        }
    }
    return digest.digest('hex');
}
async function session(account,viewport) {
    const context=await browser.newContext({viewport});
    const response=await context.request.post(fixture.base_url+'/web/session/authenticate',{
        data:{jsonrpc:'2.0',method:'call',params:{db:fixture.database,login:account.login,password:account.password}}});
    assert.equal(response.status(),200);assert.ok((await response.json()).result?.uid,'Synthetic authentication failed');
    return context;
}
async function rpc(context,model,method,args,kwargs={}) {
    const response=await context.request.post(fixture.base_url+'/web/dataset/call_kw',{
        data:{jsonrpc:'2.0',method:'call',params:{model,method,args,kwargs:{...kwargs,
            context:{allowed_company_ids:[fixture.company],...(kwargs.context||{})}}}}});
    assert.equal(response.status(),200);const data=await response.json();
    assert.ok(!data.error,JSON.stringify(data.error));return data.result;
}
async function read(context,model,id,fields=['state']) {return (await rpc(context,model,'read',[[id]],{fields}))[0];}
async function waitState(context,model,id,expected) {
    for(let i=0;i<80;i++) {
        if((await read(context,model,id)).state===expected)return;
        await new Promise(resolve=>setTimeout(resolve,200));
    }
    throw new Error(model+' did not reach '+expected);
}
async function click(page,name) {
    const button=page.locator('button[name="'+name+'"]:visible').first();
    if(!(await button.isVisible())) {
        // Native Odoo19 moves secondary status buttons into More on phones.
        const more=page.locator('.o_statusbar_buttons button:has(i.oi-ellipsis-v):visible').first();
        if(await more.isVisible())await more.click();
    }
    await button.waitFor({timeout:30000});await button.click();
}
async function screenshot(page,name) {await page.screenshot({path:path.join(output,name+'.png'),fullPage:true,animations:'disabled'});}

async function openCase(page,id,language) {
 await page.goto(fixture.base_url+'/odoo/action-'+fixture.action+'/'+id);
 const form=page.locator('.o_form_view');await form.waitFor({timeout:120000});
 await form.locator('.o_mg_cargo_heading').waitFor({timeout:30000});
 assert.equal(await form.evaluate(el=>getComputedStyle(el).direction),language==='ar_001'?'rtl':'ltr');
 if(language==='ar_001') {
  assert.match(await form.locator('.o_mg_cargo_eyebrow').innerText(),/[\u0600-\u06ff]/);
  assert.ok((await form.locator('.o_form_label').allTextContents()).some(s=>/[\u0600-\u06ff]/.test(s)));
 }
 const size=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth}));
 assert.ok(size.scroll<=size.client+1,'Form overflow: '+JSON.stringify(size));
 return form;
}
try {
 assert.equal(await fingerprint(),fixture.custom_source_sha256_before);
 for(const item of fixture.cases) {
  const viewport=item.key.startsWith('mobile')?{width:390,height:844}:{width:1440,height:1080};
  const contexts={},pages={};
  for(const role of ['maker','approver']) {
   contexts[role]=await session(fixture.accounts.find(u=>u.role===role&&u.language===item.language),viewport);
   pages[role]=await contexts[role].newPage();
   pages[role].on('pageerror',error=>result.page_errors.push(item.key+': '+String(error)));
  }
  try {
   await openCase(pages.maker,item.statement,item.language);
   await click(pages.maker,'action_calculate');
   let source;
   for(let n=0;n<80;n++) {
    source=await read(contexts.maker,'mg.laytime.case',item.statement,['calculation_id','demurrage_amount','despatch_amount','state']);
    if(source.calculation_id)break;
    await new Promise(r=>setTimeout(r,200));
   }
   assert.ok(source.calculation_id);assert.equal(source.demurrage_amount,200);assert.equal(source.despatch_amount,0);
   await pages.maker.locator('.o_form_view .o_field_widget[name="input_snapshot"]').waitFor({timeout:30000});
   await screenshot(pages.maker,item.key+'-calculation');
   const snapshot=await read(contexts.maker,'mg.laytime.result',source.calculation_id[0],['input_hash','output_hash','actor_id','output_snapshot']);
   assert.equal(snapshot.actor_id[0],fixture.accounts.find(u=>u.role==='maker'&&u.language===item.language).id);
   assert.ok(snapshot.output_snapshot.atoms.length>=2);
   await openCase(pages.maker,item.statement,item.language);
   await click(pages.maker,'action_submit');await waitState(contexts.maker,'mg.laytime.case',item.statement,'pending');
   await openCase(pages.approver,item.statement,item.language);
   await click(pages.approver,'action_approve');await waitState(contexts.approver,'mg.laytime.case',item.statement,'approved');
   await pages.approver.reload();await pages.approver.locator('.o_mg_cargo_heading').waitFor();
   const approved=await read(contexts.approver,'mg.laytime.case',item.statement,['sealed','approval_snapshot_hash','calculation_id']);
   assert.equal(approved.sealed,true);assert.equal(approved.calculation_id[0],source.calculation_id[0]);
   assert.match(approved.approval_snapshot_hash,/^[a-f0-9]{64}$/);
   await screenshot(pages.approver,item.key+'-approved');
   const unchanged=await read(contexts.approver,'mg.laytime.result',source.calculation_id[0],['input_hash','output_hash']);
   assert.equal(unchanged.input_hash,snapshot.input_hash);assert.equal(unchanged.output_hash,snapshot.output_hash);
   result.scenarios.push({key:item.key,language:item.language,viewport,passed:true,
    native_calculation_and_result_drilldown:true,independent_approval:true,sealed_result_preserved:true,
    demurrage_amount:200,despatch_amount:0,input_hash:snapshot.input_hash,output_hash:snapshot.output_hash});
  } finally {for(const context of Object.values(contexts))await context.close();}
 }
 result.custom_source_sha256=await fingerprint();
 assert.equal(result.custom_source_sha256,fixture.custom_source_sha256_before);
 assert.equal(result.page_errors.length,0);result.passed=true;
} catch(error) {result.error=String(error);throw error;}
finally {await browser.close();await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2)+'\n');}
