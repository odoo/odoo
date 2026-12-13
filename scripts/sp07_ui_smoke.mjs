/** Native bilingual port approvals, FDA review and immutable PDF issuance. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)('playwright');
const privatePath=process.argv[2];
const fixture=JSON.parse(await fs.readFile(privatePath,'utf8'));
assert.match(fixture.database,/^mg_mms_sp07.*test/);
assert.match(fixture.base_url,/^http:\/\/(127\.0\.0\.1|localhost):\d+$/);
const root=path.resolve(path.dirname(new URL(import.meta.url).pathname),'..');
const output=fixture.output;
async function fingerprint() {
    assert.equal(fixture.custom_modules.length,18);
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
assert.equal(await fingerprint(),fixture.custom_source_sha256_before);
const result={passed:false,custom_modules:fixture.custom_modules,
    custom_source_sha256_before:fixture.custom_source_sha256_before,scenarios:[],page_errors:[],
    scope:'Actual EN/AR desktop/mobile native forms, independent appointment/PDA/FDA approval, accounting review/close and original QWeb PDF download. Draft quote/claim and native bill/payment references are API-prepared; native new-form saves are separate ORM Form tests. No bank execution, digital signature, Enterprise/Odoo.sh or owner acceptance.'};
const browser=await chromium.launch({headless:true,executablePath:process.env.MMS_BROWSER_EXECUTABLE||'/usr/bin/chromium',args:['--no-sandbox']});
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
async function open(page,kind,id,language) {
    await page.goto(fixture.base_url+'/odoo/action-'+fixture.actions[kind]+'/'+id);
    const form=page.locator('.o_form_view');await form.waitFor({timeout:120000});
    await form.locator('.o_mg_cargo_heading').waitFor({timeout:30000});
    const direction=await form.evaluate(element=>getComputedStyle(element).direction);
    assert.equal(direction,language==='ar_001'?'rtl':'ltr');
    if(language==='ar_001') {
        assert.match(await form.locator('.o_mg_cargo_eyebrow').innerText(),/[\u0600-\u06ff]/);
        assert.ok((await form.locator('.o_form_label').allTextContents()).some(text=>/[\u0600-\u06ff]/.test(text)));
    }
    const size=await form.evaluate(element=>({client:element.clientWidth,scroll:element.scrollWidth}));
    assert.ok(size.scroll<=size.client+1,'Native form overflow: '+JSON.stringify(size));
    return form;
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
async function approve(record,model,kind,pages,contexts,language) {
    await open(pages.maker,kind,record,language);
    if((await read(contexts.maker,model,record)).state==='draft') {
        await click(pages.maker,'action_submit');await waitState(contexts.maker,model,record,'pending');
    }
    if((await read(contexts.approver,model,record)).state==='pending') {
        await open(pages.approver,kind,record,language);await click(pages.approver,'action_approve');
        await waitState(contexts.approver,model,record,'approved');
    }
}
async function checkpoint() {await fs.writeFile(privatePath,JSON.stringify(fixture,null,2)+'\n',{mode:0o600});}
try {
    for(const item of fixture.cases) {
        const viewport=item.key.startsWith('mobile')?{width:390,height:844}:{width:1440,height:1080};
        const contexts={},pages={};
        for(const role of ['maker','approver','issuer']) {
            contexts[role]=await session(fixture.accounts.find(account=>account.role===role&&account.language===item.language),viewport);
            pages[role]=await contexts[role].newPage();
            pages[role].on('pageerror',error=>result.page_errors.push(item.key+': '+String(error)));
        }
        try {
            await approve(item.appointment,'mg.port.agency.appointment','appointment',pages,contexts,item.language);
            if((await read(contexts.issuer,'mg.port.agency.appointment',item.appointment)).state==='approved') {
                await open(pages.issuer,'appointment',item.appointment,item.language);
                await click(pages.issuer,'action_activate');await waitState(contexts.issuer,'mg.port.agency.appointment',item.appointment,'in_progress');
            }
            await open(pages.issuer,'appointment',item.appointment,item.language);await screenshot(pages.issuer,item.key+'-appointment');
            if(!item.pda) {
                item.pda=await rpc(contexts.maker,'mg.port.pda','create',[{
                    appointment_id:item.appointment,contract_reference:'SP07 UI original quote '+item.key,
                    line_ids:[[0,0,{description:'SP07 UI quoted port service',quantity:1,unit_price:100}]]}]);await checkpoint();
            }
            await approve(item.pda,'mg.port.pda','pda',pages,contexts,item.language);
            await open(pages.issuer,'pda',item.pda,item.language);await screenshot(pages.issuer,item.key+'-pda');
            if(!item.advance) {
                item.advance=await rpc(contexts.issuer,'mg.port.agent.advance','create',[{
                    pda_id:item.pda,payment_id:item.payment,reference_reason:'SP07 UI native registered advance'}]);await checkpoint();
            }
            if(!item.fda) {
                item.fda=await rpc(contexts.maker,'mg.port.fda','create',[{pda_id:item.pda,
                    contract_reference:'SP07 UI final agent claim '+item.key,variance_reason:'Explicit synthetic extra port service',
                    line_ids:[[0,0,{description:'SP07 UI final claimed port service',quantity:1,unit_price:110}]]}]);await checkpoint();
            }
            await approve(item.fda,'mg.port.fda','fda',pages,contexts,item.language);
            if(!item.bill_reference) {
                item.bill_reference=await rpc(contexts.issuer,'mg.port.invoice.reference','create',[{
                    fda_id:item.fda,invoice_id:item.bill,reference_reason:'SP07 UI original posted vendor bill'}]);await checkpoint();
            }
            if((await read(contexts.issuer,'mg.port.fda',item.fda)).state==='approved') {
                const form=await open(pages.issuer,'fda',item.fda,item.language);
                await form.locator('.o_notebook .nav-link').nth(3).click();
                await form.locator('[name="review_note"] textarea').fill('Independent review of original posted bill and registered advance');
                await click(pages.issuer,'action_record_accounting_review');await waitState(contexts.issuer,'mg.port.fda',item.fda,'financial_review');
            }
            if((await read(contexts.issuer,'mg.port.fda',item.fda)).state==='financial_review') {
                await open(pages.issuer,'fda',item.fda,item.language);await click(pages.issuer,'action_close');
                await waitState(contexts.issuer,'mg.port.fda',item.fda,'closed');
            }
            await open(pages.issuer,'fda',item.fda,item.language);await screenshot(pages.issuer,item.key+'-fda');
            await approve(item.document,'mg.maritime.document','document',pages,contexts,item.language);
            if((await read(contexts.issuer,'mg.maritime.document',item.document)).state==='approved') {
                await open(pages.issuer,'document',item.document,item.language);await click(pages.issuer,'action_issue');
                await waitState(contexts.issuer,'mg.maritime.document',item.document,'issued');
            }
            await open(pages.issuer,'document',item.document,item.language);await screenshot(pages.issuer,item.key+'-document');
            const document=await read(contexts.issuer,'mg.maritime.document',item.document,['artifact_sha256','artifact_id','issued_by_id','state']);
            const downloaded=pages.issuer.waitForEvent('download',{timeout:60000});
            await click(pages.issuer,'action_download');const download=await downloaded;
            const filename=path.join(output,item.key+'-issued.pdf');await download.saveAs(filename);
            const bytes=await fs.readFile(filename);assert.ok(bytes.subarray(0,5).equals(Buffer.from('%PDF-')));
            assert.equal(createHash('sha256').update(bytes).digest('hex'),document.artifact_sha256);
            const projections=await rpc(contexts.issuer,'mg.shipment.document','search_read',[[['controlled_document_id','=',item.document]]],{fields:['attachment_id']});
            assert.equal(projections.length,1);assert.equal(projections[0].attachment_id[0],document.artifact_id[0]);
            const review=await read(contexts.issuer,'mg.port.fda',item.fda,['review_ids','state']);
            assert.equal(review.review_ids.length,1);
            const facts=await read(contexts.issuer,'mg.port.accounting.review',review.review_ids[0],['snapshot']);
            assert.equal(facts.snapshot.bank_execution_certified,false);assert.equal(facts.snapshot.financial_ledger_created,false);
            result.scenarios.push({key:item.key,language:item.language,viewport,passed:true,
                independent_appointment_and_financial_approval:true,fda_reviewed_and_closed:true,
                native_bill_and_registered_payment_preserved:true,pdf_sha256:document.artifact_sha256,
                stored_pdf_bytes_downloaded:true,single_shipment_artifact:true});
        } finally {for(const context of Object.values(contexts))await context.close();}
    }
    assert.equal(result.page_errors.length,0,JSON.stringify(result.page_errors));
    assert.equal(await fingerprint(),fixture.custom_source_sha256_before,'Sources changed during browser rehearsal');
    result.passed=true;
} catch(error) {result.error=String(error);throw error;}
finally {
    result.custom_source_sha256=await fingerprint();
    await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2)+'\n');
    await browser.close();
}
