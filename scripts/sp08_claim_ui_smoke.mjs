/** Eight native claim workflows: EN/AR, desktop/mobile, receivable/payable. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';

const {chromium}=createRequire(import.meta.url)('playwright');
const root=path.resolve(path.dirname(new URL(import.meta.url).pathname),'..');
const fixture=JSON.parse(await fs.readFile(path.join(root,'.runtime/sp08-claim-ui-fixture.json'),'utf8'));
assert.match(fixture.database,/^mg_mms_sp08_test_/);
assert.equal(fixture.base_url,'http://127.0.0.1:18150');
const result={passed:false,custom_modules:fixture.custom_modules,
 custom_source_sha256_before:fixture.custom_source_sha256_before,scenarios:[],page_errors:[],
 scope:'Actual native claim/agreement forms and workflow buttons, independent ordinary actors, EN/AR desktop/mobile. Draft facts and existing invoices API-prepared. Native synthetic NONBANK reconciliation prepared via standard Accounting methods. No bank execution, Enterprise or owner UAT claim.'};
const launch={headless:true,args:['--no-sandbox']};
if(process.env.MG_CHROMIUM_EXECUTABLE)launch.executablePath=process.env.MG_CHROMIUM_EXECUTABLE;
const browser=await chromium.launch(launch);
async function fingerprint(){
 const hash=createHash('sha256');
 for(const module of [...fixture.custom_modules].sort()){
  const files=[];
  async function collect(dir){
   for(const entry of await fs.readdir(dir,{withFileTypes:true})){
    if(entry.name==='__pycache__')continue;
    const file=path.join(dir,entry.name);
    if(entry.isDirectory())await collect(file);
    else if(entry.isFile()&&!/\.py[co]$/.test(file))files.push(file);
   }
  }
  await collect(path.join(root,'custom_addons',module));
  for(const file of files.sort()){
   hash.update(path.relative(root,file).split(path.sep).join('/')+'\0');
   hash.update(await fs.readFile(file));hash.update('\0');
  }
 }
 return hash.digest('hex');
}
async function session(account,viewport){
 const context=await browser.newContext({viewport});
 const response=await context.request.post(fixture.base_url+'/web/session/authenticate',{
  data:{jsonrpc:'2.0',method:'call',params:{db:fixture.database,login:account.login,password:account.password}}});
 assert.equal(response.status(),200);
 assert.equal((await response.json()).result?.uid,account.id,'Synthetic authentication failed');
 return context;
}
async function rpc(context,model,method,args,kwargs={}){
 const response=await context.request.post(fixture.base_url+'/web/dataset/call_kw',{
  data:{jsonrpc:'2.0',method:'call',params:{model,method,args,kwargs:{...kwargs,
   context:{allowed_company_ids:[fixture.company],...(kwargs.context||{})}}}}});
 assert.equal(response.status(),200);
 const data=await response.json();assert.ok(!data.error,JSON.stringify(data.error));return data.result;
}
async function read(context,model,id,fields){
 return (await rpc(context,model,'read',[[id]],{fields}))[0];
}
async function waitField(context,model,id,field,expected){
 for(let i=0;i<100;i++){
  if((await read(context,model,id,[field]))[field]===expected)return;
  await new Promise(resolve=>setTimeout(resolve,200));
 }
 throw new Error(model+' did not reach '+field+'='+expected);
}
async function click(page,name){
 const button=page.locator('button[name="'+name+'"]:visible').first();
 const deadline=Date.now()+30000;
 while(Date.now()<deadline){
  if(await button.isVisible()){
   await button.click();return;
  }
  const more=page.locator('.o_statusbar_buttons button:has(i.oi-ellipsis-v):visible').first();
  if(await more.isVisible()){
   // Odoo removes More when approval leaves one visible action. Retry
   // only opening that transient menu; never repeat a business action.
   try{await more.click({timeout:1000});}
   catch(error){if(error.name!=='TimeoutError')throw error;}
  }
  await new Promise(resolve=>setTimeout(resolve,150));
 }
 throw new Error('Native action did not become available: '+name);
}
async function open(page,action,id,language,claim=true){
 await page.goto(fixture.base_url+'/odoo/action-'+action+'/'+id);
 const form=page.locator('.o_form_view');
 await form.waitFor({timeout:120000});
 await form.locator('.o_field_widget[name="name"]').waitFor({timeout:30000});
 assert.equal(await form.evaluate(el=>getComputedStyle(el).direction),language==='ar_001'?'rtl':'ltr');
 if(claim){
  const heading=form.locator('.o_mg_cargo_eyebrow');await heading.waitFor();
  if(language==='ar_001'){
   assert.match(await heading.innerText(),/[\u0600-\u06ff]/);
   const labels=await form.locator('.o_form_label').allTextContents();
   for(const expected of ['الشركة','الطرف المقابل','العملة','المبلغ']){
    assert.ok(labels.some(label=>label.trim()===expected),'Missing Arabic field label: '+expected);
   }
  }
 }
 const dimensions=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth}));
 assert.ok(dimensions.scroll<=dimensions.client+1,'Native form overflow: '+JSON.stringify(dimensions));
}
async function screenshot(page,name){
 await page.screenshot({path:path.join(fixture.output,name+'.png'),fullPage:true,animations:'disabled'});
}
try{
 assert.equal(await fingerprint(),fixture.custom_source_sha256_before);
 for(const item of fixture.cases){
  const viewport=item.device==='mobile'?{width:390,height:844}:{width:1440,height:1080};
  const contexts={},pages={};
  for(const role of ['maker','approver','finance']){
   const account=fixture.accounts.find(user=>user.role===role&&user.language===item.language);
   contexts[role]=await session(account,viewport);
   pages[role]=await contexts[role].newPage();
   pages[role].on('pageerror',error=>result.page_errors.push(item.key+': '+String(error)));
  }
  try{
   await open(pages.maker,fixture.action,item.claim,item.language);
   await click(pages.maker,'action_submit');
   await waitField(contexts.maker,'mg.maritime.claim',item.claim,'state','pending');
   await open(pages.approver,fixture.action,item.claim,item.language);
   await click(pages.approver,'action_approve');
   await waitField(contexts.approver,'mg.maritime.claim',item.claim,'state','approved');
   await open(pages.maker,fixture.action,item.claim,item.language);
   await click(pages.maker,'action_prepare');
   await waitField(contexts.maker,'mg.maritime.claim',item.claim,'stage','prepared');
   await click(pages.maker,'action_send_claim');
   await waitField(contexts.maker,'mg.maritime.claim',item.claim,'stage','submitted');
   await click(pages.maker,'action_record_dispute');
   await waitField(contexts.maker,'mg.maritime.claim',item.claim,'stage','disputed');
   await click(pages.maker,'action_propose_agreement');
   await pages.maker.locator('.o_form_view .o_field_widget[name="settlement_amount"]').waitFor({timeout:30000});
   const proposals=await rpc(contexts.maker,'mg.maritime.claim.agreement','search_read',
    [[['claim_id','=',item.claim]]],{fields:['id','version','settlement_amount']});
   assert.equal(proposals.length,1);
   const agreement=proposals[0];assert.equal(agreement.settlement_amount,200);
   await click(pages.maker,'action_submit');
   await waitField(contexts.maker,'mg.maritime.claim.agreement',agreement.id,'state','pending');
   await open(pages.approver,fixture.agreement_action,agreement.id,item.language,false);
   await click(pages.approver,'action_approve');
   await waitField(contexts.approver,'mg.maritime.claim.agreement',agreement.id,'state','approved');
   await click(pages.approver,'action_accept_agreement');
   await waitField(contexts.approver,'mg.maritime.claim',item.claim,'stage','agreed');
   await open(pages.finance,fixture.action,item.claim,item.language);
   await click(pages.finance,'action_recognize');
   await waitField(contexts.finance,'mg.maritime.claim',item.claim,'stage','recognized');
   const recognized=await read(contexts.finance,'mg.maritime.claim',item.claim,
    ['invoice_id','review_id','financial_current','current_residual','bank_execution_certified']);
   assert.equal(recognized.invoice_id[0],item.invoice);
   assert.equal(recognized.financial_current,true);
   assert.equal(recognized.current_residual,200);
   assert.equal(recognized.bank_execution_certified,false);
   const review=await read(contexts.finance,'mg.maritime.claim.review',recognized.review_id[0],
    ['snapshot_hash','actor_id','snapshot']);
   assert.equal(review.actor_id[0],fixture.accounts.find(u=>u.role==='finance'&&u.language===item.language).id);
   assert.equal(review.snapshot.invoice_id,item.invoice);
   const accounting=pages.finance.locator('.o_notebook_headers .nav-link').filter({
    hasText:item.language==='ar_001'?'المحاسبة في أودو':'Native Accounting'});
   await accounting.click();await screenshot(pages.finance,item.key+'-recognized');
   // Standard native ledger methods prepare the clearing condition; all claim
   // workflow transitions are clicked in the actual native web client.
   await rpc(contexts.finance,'account.move','action_post',[[item.nonbank_offset]]);
   await rpc(contexts.finance,'account.move.line','reconcile',[item.reconcile_lines]);
   await waitField(contexts.finance,'account.move',item.invoice,'amount_residual',0);
   await open(pages.finance,fixture.action,item.claim,item.language);
   await click(pages.finance,'action_settle');
   await waitField(contexts.finance,'mg.maritime.claim',item.claim,'stage','settled');
   await click(pages.finance,'action_close_claim');
   await waitField(contexts.finance,'mg.maritime.claim',item.claim,'stage','closed');
   await pages.finance.reload();await pages.finance.locator('.o_mg_cargo_heading').waitFor();
   await screenshot(pages.finance,item.key+'-closed');
   const closed=await read(contexts.finance,'mg.maritime.claim',item.claim,
    ['stage','current_residual','financial_current','bank_execution_certified','event_ids']);
   assert.equal(closed.current_residual,0);assert.equal(closed.financial_current,true);
   assert.equal(closed.bank_execution_certified,false);
   const preserved=await read(contexts.finance,'mg.maritime.claim.review',recognized.review_id[0],['snapshot_hash']);
   assert.equal(preserved.snapshot_hash,review.snapshot_hash);
   result.scenarios.push({key:item.key,language:item.language,viewport,direction:item.direction,
    passed:true,actual_native_workflow_buttons:true,independent_preparation_and_agreement:true,
    existing_invoice_recognition:true,immutable_review_preserved:true,native_nonbank_reconciliation:true,
    accounting_settled_and_closed:true,bank_execution_certified:false,review_hash:review.snapshot_hash});
  }finally{for(const context of Object.values(contexts))await context.close();}
 }
 assert.equal(result.scenarios.length,8);
 assert.equal(result.page_errors.length,0);
 result.custom_source_sha256=await fingerprint();
 assert.equal(result.custom_source_sha256,fixture.custom_source_sha256_before);
 result.passed=true;
}catch(error){result.error=String(error);throw error;}
finally{
 await browser.close();
 await fs.writeFile(path.join(fixture.output,'results.json'),JSON.stringify(result,null,2)+'\n');
}
