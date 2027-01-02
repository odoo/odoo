/** Native general-cargo browser rehearsal on disposable records and accounts. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const require=createRequire(import.meta.url);
const {chromium}=require('playwright');
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const fixture=JSON.parse(await fs.readFile(process.argv[2],'utf8'));
assert.match(fixture.database,/^mg_.*test/);
assert.match(fixture.base_url,/^http:\/\/(?:127\.0\.0\.1|localhost):\d+$/);
for(const key of ['company','shipment','line','package','voyage','leg','allocation','tally','survey']) {
    assert.ok(Number.isInteger(fixture[key])&&fixture[key]>0,'Missing disposable identity: '+key);
}
const output=path.resolve(fixture.output);
await fs.mkdir(output,{recursive:true});

async function sourceFingerprint(modules) {
    assert.ok(Array.isArray(modules)&&modules.length===16,'Expected the actual sixteen-addon suite');
    assert.deepEqual(modules,[...new Set(modules)].sort());
    assert.ok(modules.includes('mg_general_cargo')&&modules.includes('mg_maritime_suite'));
    const digest=createHash('sha256');
    for(const module of modules) {
        assert.match(module,/^mg_[a-z0-9_]+$/);
        const files=[];
        async function collect(directory) {
            for(const entry of await fs.readdir(directory,{withFileTypes:true})) {
                if(entry.name==='__pycache__')continue;
                const filename=path.join(directory,entry.name);
                if(entry.isDirectory())await collect(filename);
                else if(!['.pyc','.pyo'].includes(path.extname(filename))&&
                        (entry.isFile()||(entry.isSymbolicLink()&&(await fs.stat(filename)).isFile())))files.push(filename);
            }
        }
        await collect(path.join(root,'custom_addons',module));
        for(const filename of files.sort()) {
            digest.update(path.relative(root,filename).split(path.sep).join('/')+'\0','utf8');
            digest.update(await fs.readFile(filename));digest.update('\0','utf8');
        }
    }
    return digest.digest('hex');
}
const sourceBefore=await sourceFingerprint(fixture.custom_modules);
assert.equal(sourceBefore,fixture.custom_source_sha256_before,'Addon sources changed after seeding');
const result={passed:false,
    scope:'Native SP06 customer-cargo forms and correction dialogs in English/Arabic desktop/mobile Chromium; actual independent voyage approval, loading/correction/discharge, private binary evidence and operational completion. No Enterprise/UAT, technical certification, offline client or accounting-close certification.',
    custom_modules:fixture.custom_modules,custom_source_sha256_before:sourceBefore,scenarios:[]};
const browser=await chromium.launch({headless:true,
    executablePath:process.env.MMS_BROWSER_EXECUTABLE||'/usr/bin/chromium',args:['--no-sandbox']});
const workflowErrors=[];
const matrix=[
    {key:'desktop-en',language:'en_US',width:1440,height:1080},
    {key:'mobile-en',language:'en_US',width:390,height:844},
    {key:'desktop-ar',language:'ar_001',width:1440,height:1080},
    {key:'mobile-ar',language:'ar_001',width:390,height:844},
];
const route=(action,id)=>fixture.base_url+'/odoo/action-'+fixture[action+'_action']+(id?'/'+id:'');

async function session(account,viewport) {
    assert.ok(account,'Missing isolated browser account');
    const context=await browser.newContext({viewport});
    const response=await context.request.post(fixture.base_url+'/web/session/authenticate',{
        data:{jsonrpc:'2.0',method:'call',params:{db:fixture.database,login:account.login,password:account.password}}});
    assert.equal(response.status(),200);
    assert.ok((await response.json()).result?.uid,'Disposable authentication failed');
    return context;
}
async function rpc(context,model,method,args,kwargs={}) {
    const response=await context.request.post(fixture.base_url+'/web/dataset/call_kw',{
        data:{jsonrpc:'2.0',method:'call',params:{model,method,args,
            kwargs:{...kwargs,context:{allowed_company_ids:[fixture.company],...(kwargs.context||{})}}}}});
    assert.equal(response.status(),200);
    const data=await response.json();assert.ok(!data.error,JSON.stringify(data.error));
    return data.result;
}
async function read(context,model,id,fields) {
    const rows=await rpc(context,model,'read',[[id]],{fields});
    assert.equal(rows.length,1);return rows[0];
}
async function state(context,model,id,expected) {
    for(let i=0;i<60;i++) {
        if((await read(context,model,id,['state'])).state===expected)return;
        await new Promise(resolve=>setTimeout(resolve,250));
    }
    throw new Error(model+' did not reach '+expected);
}
async function openForm(page,action,id) {
    assert.ok(fixture[action+'_action'],'Missing native action: '+action);
    await page.goto(route(action,id));
    const form=page.locator('.o_form_view');await form.waitFor({timeout:120000});
    const heading=['voyage','leg'].includes(action)?'.o_mg_voyage_heading':'.o_mg_cargo_heading';
    await form.locator(heading).waitFor({timeout:30000});return form;
}
async function clickAction(page,name,confirmation=false) {
    const button=page.locator('button[name="'+name+'"]:visible').first();
    await button.waitFor({timeout:30000});await button.click();
    if(confirmation) {
        const dialog=page.locator('.modal-dialog');await dialog.waitFor({timeout:30000});
        await dialog.locator('footer .btn-primary').first().click();
        await dialog.waitFor({state:'hidden',timeout:30000});
    }
}
async function saveForm(page) {
    const save=page.locator('.o_form_status_indicator .o_form_button_save:visible').first();
    await save.waitFor({timeout:30000});await save.click();
    await page.locator('.o_form_renderer.o_form_saved').waitFor({timeout:30000});
}
async function screenshot(page,name) {
    await page.screenshot({path:path.join(output,name+'.png'),fullPage:true,animations:'disabled'});
}
async function assertArabic(form,key) {
    assert.match(await form.locator('.o_mg_cargo_eyebrow').innerText(),/[\u0600-\u06ff]/,key+': translated workspace heading');
    const labels=await form.locator('.o_form_label').allTextContents();
    assert.ok(labels.some(text=>/[\u0600-\u06ff]/.test(text)),key+': translated native labels');
    assert.ok(!labels.some(text=>text.trim()==='Company'),key+': company label must be translated');
    const status=form.locator('.o_statusbar_status');
    if(await status.count())assert.ok(!/Draft|Planned|In Transit|Delivered|Filed/.test(await status.innerText()),key+': translated states');
}
async function layoutOf(locator,language,key) {
    const direction=await locator.evaluate(el=>getComputedStyle(el).direction);
    assert.equal(direction,language==='ar_001'?'rtl':'ltr',key+': text direction');
    const layout=await locator.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth,viewport:innerWidth}));
    assert.ok(layout.scroll<=layout.client+1,key+': '+JSON.stringify(layout));
    return {direction,layout};
}
async function expectCompletionBlocked(page,context) {
    await openForm(page,'voyage',fixture.voyage);
    await clickAction(page,'action_complete');
    const dialog=page.locator('.modal-dialog');await dialog.waitFor({timeout:30000});
    assert.match(await dialog.innerText(),/Record loading and discharge for managed(?: or observed)? cargo/i);
    await screenshot(page,'workflow-completion-blocked-with-onboard-cargo');
    await dialog.locator('footer .btn-primary').first().click();
    await dialog.waitFor({state:'hidden'});
    await state(context,'mg.voyage',fixture.voyage,'in_progress');
}
async function assertFiledFileWriteDenied(context,id) {
    const response=await context.request.post(fixture.base_url+'/web/dataset/call_kw',{
        data:{jsonrpc:'2.0',method:'call',params:{model:'ir.attachment',method:'write',
            args:[[id],{datas:Buffer.from('Forbidden synthetic evidence replacement.\n').toString('base64')}],
            kwargs:{context:{allowed_company_ids:[fixture.company]}}}}});
    assert.equal(response.status(),200);const data=await response.json();
    assert.equal(data.error?.data?.name,'odoo.exceptions.AccessError');
    assert.match(data.error.data.message,/filed|permanent|immutable/i);
}
async function correctionDraft(page,context,kind,source,reason) {
    await openForm(page,kind,source);await clickAction(page,'action_correction');
    const dialog=page.locator('.modal-dialog');await dialog.waitFor();
    await dialog.locator('[name="reason"] textarea').fill(reason);
    await dialog.locator('button[name="action_create"]').click();
    await dialog.waitFor({state:'hidden'});
    await page.locator('.o_mg_cargo_heading').waitFor();
    const rows=await rpc(context,'mg.cargo.'+kind,'search_read',[
        [['previous_id','=',source]]],{fields:['id','revision_number','state']});
    assert.equal(rows.length,1);assert.equal(rows[0].revision_number,2);assert.equal(rows[0].state,'draft');
    return rows[0].id;
}
async function dialogsMatrix(tallyId,surveyId) {
    const scenarios=[];
    for(const item of matrix) {
        const account=fixture.accounts.find(a=>a.language===item.language&&a.role==='manager');
        const context=await session(account,{width:item.width,height:item.height});
        try {
            const page=await context.newPage();const errors=[];
            page.on('pageerror',e=>errors.push(e.message));
            const observed={scenario:item.key,dialogs:[]};
            for(const [kind,id] of [['tally',tallyId],['survey',surveyId]]) {
                await openForm(page,kind,id);await clickAction(page,'action_correction');
                const dialog=page.locator('.modal-dialog');await dialog.waitFor();
                const visual=await layoutOf(dialog,item.language,kind+'-correction');
                await dialog.locator('[name="reason"] textarea').waitFor();
                assert.ok(await dialog.locator('button[name="action_create"]').isVisible());
                if(item.language==='ar_001') {
                    assert.match(await dialog.locator('.modal-title').innerText(),/[\u0600-\u06ff]/);
                    assert.ok(!/Reason|Company/.test((await dialog.locator('.o_form_label').allTextContents()).join(' ')));
                }
                await screenshot(page,item.key+'-'+kind+'-correction-dialog');
                await dialog.locator('button[special="cancel"]').click();
                await dialog.waitFor({state:'hidden'});
                observed.dialogs.push({kind:kind+'-correction',...visual,mode:'read_only_cancelled'});
            }
            assert.deepEqual(errors,[]);observed.page_errors=errors;scenarios.push(observed);
        } finally {await context.close();}
    }
    return scenarios;
}

try {
    for(const item of matrix) {
        const account=fixture.accounts.find(a=>a.language===item.language&&a.role==='manager');
        const context=await session(account,{width:item.width,height:item.height});
        try {
            const page=await context.newPage();const errors=[];
            page.on('pageerror',e=>errors.push(e.message));
            const observed={scenario:item.key,forms:[]};
            for(const kind of ['shipment','line','package','allocation','tally','survey']) {
                const form=await openForm(page,kind,fixture[kind]);
                const visual=await layoutOf(form,item.language,kind);
                if(item.language==='ar_001')await assertArabic(form,kind);
                await screenshot(page,item.key+'-'+kind);
                observed.forms.push({kind,...visual});
            }
            if(item.width>1000) {
                await page.goto(route('shipment'));
                const cards=page.locator('.o_mg_cargo_kanban .o_kanban_record');
                await cards.first().waitFor({timeout:30000});assert.ok(await cards.count()>=1);
                await screenshot(page,item.key+'-cargo-kanban');observed.kanban='actual_source_records';
            }
            assert.deepEqual(errors,[]);observed.page_errors=errors;result.scenarios.push(observed);
        } finally {await context.close();}
    }

    const approvalContext=await session(fixture.accounts.find(a=>a.role==='approver'),{width:1440,height:1080});
    try {
        const page=await approvalContext.newPage();page.on('pageerror',e=>workflowErrors.push(e.message));
        await openForm(page,'voyage',fixture.voyage);await clickAction(page,'action_approve');
        await state(approvalContext,'mg.voyage',fixture.voyage,'approved');
    } finally {await approvalContext.close();}

    const context=await session(fixture.accounts.find(a=>a.language==='en_US'&&a.role==='manager'),{width:1440,height:1080});
    try {
        const page=await context.newPage();page.on('pageerror',e=>workflowErrors.push(e.message));
        await openForm(page,'voyage',fixture.voyage);await clickAction(page,'action_ready');
        await state(context,'mg.voyage',fixture.voyage,'ready');
        await clickAction(page,'action_start');await state(context,'mg.voyage',fixture.voyage,'in_progress');
        const departure=await read(context,'mg.voyage',fixture.voyage,['actual_start','approval_snapshot_hash']);
        assert.ok(departure.actual_start);
        await openForm(page,'leg',fixture.leg);await clickAction(page,'action_start');
        await state(context,'mg.voyage.leg',fixture.leg,'sailing');
        await clickAction(page,'action_complete');await state(context,'mg.voyage.leg',fixture.leg,'completed');

        await openForm(page,'tally',fixture.tally);
        const filename='synthetic-sp06-tally-evidence.txt';
        const bytes=Buffer.from('Synthetic MG-SP06 native browser evidence. No operational or personal data.\n');
        assert.equal(bytes.length,76);
        await page.getByRole('tab',{name:'Evidence Files',exact:true}).click();
        await page.locator('[name="attachment_ids"] .o_field_x2many_list_row_add a').click();
        let dialog=page.locator('.modal-dialog');await dialog.waitFor();
        await dialog.locator('[name="name"] input').fill(filename);
        await dialog.locator('[name="name"] input').press('Tab');
        await dialog.locator('[name="datas"] input[type="file"]').setInputFiles({name:filename,mimeType:'text/plain',buffer:bytes});
        await dialog.locator('[name="datas"] .o_clear_file_button').waitFor();
        await dialog.locator('.o_form_button_save').click();await dialog.waitFor({state:'hidden'});
        await saveForm(page);
        const attachmentFields=['name','type','res_model','res_id','company_id','public','checksum','datas'];
        const files=await rpc(context,'ir.attachment','search_read',[
            [['res_model','=','mg.cargo.tally'],['res_id','=',fixture.tally],['name','=',filename]]],
            {fields:['id',...attachmentFields],context:{bin_size:false}});
        assert.equal(files.length,1);const evidence=files[0];
        assert.equal(evidence.type,'binary');assert.equal(evidence.public,false);
        assert.equal(evidence.res_model,'mg.cargo.tally');assert.equal(evidence.res_id,fixture.tally);
        assert.equal(evidence.company_id[0],fixture.company);
        assert.deepEqual(Buffer.from(evidence.datas,'base64'),bytes);
        assert.equal(evidence.checksum,createHash('sha1').update(bytes).digest('hex'));
        const download=await context.request.get(fixture.base_url+'/web/content/'+evidence.id+'?download=true');
        assert.equal(download.status(),200);assert.deepEqual(await download.body(),bytes);
        await screenshot(page,'workflow-tally-native-evidence-uploaded');
        await clickAction(page,'action_file',true);await state(context,'mg.cargo.tally',fixture.tally,'filed');
        const tallyFields=['state','event_type','occurred_at','received_at','recorded_at','weight_tonnes',
            'package_count','revision_number','previous_id','correction_reason','port_call_id',
            'filed_at','filed_by_id','filed_evidence','snapshot','snapshot_hash'];
        const original=await read(context,'mg.cargo.tally',fixture.tally,tallyFields);
        assert.equal(original.revision_number,1);assert.equal(original.weight_tonnes,8);assert.equal(original.package_count,8);
        assert.ok(original.received_at&&original.recorded_at&&original.filed_at&&original.snapshot_hash);
        assert.deepEqual(original.filed_evidence,[{id:evidence.id,checksum:evidence.checksum,res_model:'mg.cargo.tally',res_id:fixture.tally}]);
        await assertFiledFileWriteDenied(context,evidence.id);
        assert.deepEqual(await read(context,'ir.attachment',evidence.id,attachmentFields),evidence);
        await expectCompletionBlocked(page,context);

        const tallyCorrection=await correctionDraft(page,context,'tally',fixture.tally,'Synthetic browser correction: nine units actually loaded');
        await page.locator('[name="weight_tonnes"] input').fill('9');
        await page.locator('[name="weight_tonnes"] input').press('Tab');
        await page.locator('[name="package_count"] input').fill('9');
        await page.locator('[name="package_count"] input').press('Tab');
        await clickAction(page,'action_file',true);await state(context,'mg.cargo.tally',tallyCorrection,'filed');
        const corrected=await read(context,'mg.cargo.tally',tallyCorrection,tallyFields);
        assert.equal(corrected.previous_id[0],fixture.tally);assert.equal(corrected.revision_number,2);
        assert.equal(corrected.occurred_at,original.occurred_at);assert.deepEqual(corrected.port_call_id,original.port_call_id);
        assert.equal(corrected.weight_tonnes,9);assert.equal(corrected.package_count,9);
        assert.ok(!corrected.filed_evidence||(Array.isArray(corrected.filed_evidence)&&!corrected.filed_evidence.length));
        assert.equal(await rpc(context,'ir.attachment','search_count',[
            [['res_model','=','mg.cargo.tally'],['res_id','=',tallyCorrection]]]),0);
        assert.deepEqual(await read(context,'mg.cargo.tally',fixture.tally,tallyFields),original);
        const fileAfter=await read(context,'ir.attachment',evidence.id,attachmentFields);
        assert.deepEqual(Buffer.from(fileAfter.datas,'base64'),bytes);assert.equal(fileAfter.checksum,evidence.checksum);
        await screenshot(page,'workflow-tally-correction-filed');
        const balanceFields=['weight_tonnes','planned_package_count','loaded_weight_tonnes',
            'discharged_weight_tonnes','onboard_weight_tonnes','loaded_package_count',
            'discharged_package_count','onboard_package_count'];
        let balance=await read(context,'mg.voyage.cargo',fixture.allocation,balanceFields);
        assert.equal(balance.loaded_weight_tonnes,9);assert.equal(balance.loaded_package_count,9);
        assert.equal(balance.onboard_weight_tonnes,9);assert.equal(balance.onboard_package_count,9);

        await openForm(page,'allocation',fixture.allocation);await clickAction(page,'action_cargo_tallies');
        await page.locator('.o_list_view').waitFor({timeout:30000});
        await page.locator('.o_list_button_add:visible').first().click();
        await page.locator('.o_mg_cargo_heading').waitFor();
        // Odoo19 renders SelectionField with its native OWL SelectMenu.
        await page.locator('[name="event_type"] .o_select_menu_toggler').first().click();
        await page.locator('.o_field_selection_menu').getByText('Discharging',{exact:true}).click();
        await page.locator('[name="weight_tonnes"] input').fill('9');
        await page.locator('[name="weight_tonnes"] input').press('Tab');
        await page.locator('[name="package_count"] input').fill('9');
        await page.locator('[name="package_count"] input').press('Tab');
        await saveForm(page);
        const dischargeRows=await rpc(context,'mg.cargo.tally','search_read',[
            [['cargo_id','=',fixture.allocation],['event_type','=','discharging'],['previous_id','=',false]]],
            {fields:['id','state','weight_tonnes','package_count']});
        assert.equal(dischargeRows.length,1);const discharge=dischargeRows[0];assert.equal(discharge.state,'draft');
        await clickAction(page,'action_file',true);await state(context,'mg.cargo.tally',discharge.id,'filed');
        balance=await read(context,'mg.voyage.cargo',fixture.allocation,balanceFields);
        assert.equal(balance.weight_tonnes,10);assert.equal(balance.planned_package_count,10);
        assert.equal(balance.loaded_weight_tonnes,9);assert.equal(balance.discharged_weight_tonnes,9);
        assert.equal(balance.loaded_package_count,9);assert.equal(balance.discharged_package_count,9);
        assert.equal(balance.onboard_weight_tonnes,0);assert.equal(balance.onboard_package_count,0);
        await screenshot(page,'workflow-discharge-filed');

        await openForm(page,'survey',fixture.survey);await clickAction(page,'action_file',true);
        await state(context,'mg.cargo.survey',fixture.survey,'filed');
        const surveyFields=['state','survey_type','occurred_at','received_at','recorded_at','surveyor_id',
            'description','reference','weight_tonnes','package_count','revision_number','previous_id',
            'correction_reason','port_call_id','filed_at','filed_by_id','filed_evidence','snapshot','snapshot_hash'];
        const originalSurvey=await read(context,'mg.cargo.survey',fixture.survey,surveyFields);
        assert.ok(originalSurvey.surveyor_id&&originalSurvey.snapshot_hash);
        const surveyCorrection=await correctionDraft(page,context,'survey',fixture.survey,'Synthetic condition note correction with original retained');
        await page.getByRole('tab',{name:'Survey Findings',exact:true}).click();
        await page.locator('[name="description"] textarea').fill('Corrected synthetic condition observations; original findings retained.');
        await page.locator('[name="description"] textarea').press('Tab');
        await clickAction(page,'action_file',true);await state(context,'mg.cargo.survey',surveyCorrection,'filed');
        const revisedSurvey=await read(context,'mg.cargo.survey',surveyCorrection,surveyFields);
        assert.equal(revisedSurvey.revision_number,2);assert.equal(revisedSurvey.previous_id[0],fixture.survey);
        assert.equal(revisedSurvey.occurred_at,originalSurvey.occurred_at);
        assert.deepEqual(revisedSurvey.surveyor_id,originalSurvey.surveyor_id);
        assert.deepEqual(await read(context,'mg.cargo.survey',fixture.survey,surveyFields),originalSurvey);
        await screenshot(page,'workflow-survey-correction-filed');

        result.dialog_scenarios=await dialogsMatrix(tallyCorrection,surveyCorrection);
        await openForm(page,'voyage',fixture.voyage);await clickAction(page,'action_complete');
        await state(context,'mg.voyage',fixture.voyage,'completed');
        const completed=await read(context,'mg.voyage',fixture.voyage,['state','actual_start','actual_end','approval_snapshot_hash']);
        assert.equal(completed.actual_start,departure.actual_start);assert.ok(completed.actual_end);
        assert.equal(completed.approval_snapshot_hash,departure.approval_snapshot_hash);
        assert.equal((await read(context,'mg.shipment',fixture.shipment,['state'])).state,'draft');
        assert.deepEqual(await read(context,'mg.cargo.tally',fixture.tally,tallyFields),original);
        assert.deepEqual(await read(context,'mg.cargo.survey',fixture.survey,surveyFields),originalSurvey);
        await screenshot(page,'workflow-voyage-operationally-completed');
        assert.deepEqual(workflowErrors,[]);
        result.workflow={independent_voyage_approval:'passed',configured_readiness_and_departure:'passed',
            actual_leg_clocks:'passed',native_loading_filing:'passed',native_binary_upload_download:'passed',
            evidence_byte_count:bytes.length,evidence_sha1:evidence.checksum,filed_evidence_write_denied:true,
            native_tally_correction:'passed',original_tally_and_bytes_preserved:true,
            early_completion_with_onboard_cargo_denied:true,native_discharge_creation_and_filing:'passed',
            effective_loaded_tonnes:9,effective_discharged_tonnes:9,effective_onboard_tonnes:0,
            effective_loaded_packages:9,effective_discharged_packages:9,effective_onboard_packages:0,
            planning_remains_tonnes:10,planning_remains_packages:10,native_survey_correction:'passed',
            original_survey_preserved:true,operational_completion:'passed',shipment_delivery_not_inferred:true,
            original_departure_and_authority_preserved:true,financial_or_stock_apis_called:false,page_errors:workflowErrors};
    } finally {await context.close();}
    result.passed=true;
} catch(error) {
    result.error={name:error.name,message:error.message};
    const page=browser.contexts().at(-1)?.pages().at(-1);
    if(page)await screenshot(page,'failed-workflow-state').catch(()=>{});
    throw error;
} finally {
    try {
        result.custom_source_sha256=await sourceFingerprint(fixture.custom_modules);
        result.source_unchanged=result.custom_source_sha256===sourceBefore;
        if(!result.source_unchanged)result.passed=false;
    } catch(error) {result.passed=false;result.source_verification_error=error.message;}
    result.completed_at_utc=new Date().toISOString();
    await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2)+'\n');
    await browser.close();
}
console.log(JSON.stringify(result,null,2));
if(!result.passed)process.exitCode=1;
