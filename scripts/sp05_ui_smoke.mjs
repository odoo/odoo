/** Native SP05 browser rehearsal against disposable records and accounts. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const require = createRequire(import.meta.url);
const {chromium} = require('playwright');
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');

async function sourceFingerprint(modules) {
    assert.ok(Array.isArray(modules)&&modules.length>0,'Missing custom-addon source scope');
    assert.deepEqual(modules,[...new Set(modules)].sort(),'Custom-addon source scope must be sorted and unique');
    assert.ok(modules.includes('mg_maritime_suite')&&modules.includes('mg_voyage_control'));
    const digest=createHash('sha256');
    for(const module of modules) {
        assert.match(module,/^mg_[a-z0-9_]+$/,'Invalid custom-addon source identity');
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
            digest.update(await fs.readFile(filename));
            digest.update('\0','utf8');
        }
    }
    return digest.digest('hex');
}

const fixture = JSON.parse(await fs.readFile(process.argv[2], 'utf8'));
assert.match(fixture.database, /^mg_.*test/);
assert.match(fixture.base_url, /^http:\/\/(?:127\.0\.0\.1|localhost):\d+$/);
for (const name of ['company', 'voyage', 'leg', 'port', 'report', 'readiness',
    'planning_voyage', 'estimate', 'budget', 'forecast']) {
    assert.ok(Number.isInteger(fixture[name]) && fixture[name] > 0, 'Missing seed identity: '+name);
}
assert.match(fixture.custom_source_sha256_before,/^[a-f0-9]{64}$/,'Missing seeded source fingerprint');
const sourceBefore=await sourceFingerprint(fixture.custom_modules);
assert.equal(sourceBefore,fixture.custom_source_sha256_before,'Custom addons changed after fixture preparation');
const output = path.resolve(fixture.output);
await fs.mkdir(output, {recursive:true});
const closingMatrixOnly=process.argv.includes('--closing-matrix');
const priorResult=closingMatrixOnly?
    JSON.parse(await fs.readFile(path.join(output,'results.json'),'utf8')):null;
if(closingMatrixOnly) {
    assert.equal(priorResult.passed,true,'A closing supplement requires an already-passed workflow rehearsal');
    assert.deepEqual(priorResult.custom_modules,fixture.custom_modules);
    assert.equal(priorResult.custom_source_sha256_before,sourceBefore);
    assert.equal(priorResult.custom_source_sha256,sourceBefore);
}
const browser = await chromium.launch({headless:true,
    executablePath:process.env.MMS_BROWSER_EXECUTABLE || '/usr/bin/chromium',
    args:['--no-sandbox']});
const result = priorResult||{passed:false,
    scope:'Native SP05 voyage, passage, port, daily report, readiness and planning forms in English/Arabic desktop/mobile Chromium. Actual independent approval, passage/port execution, report filing/correction, estimate-based forecast and administrative review. No Enterprise/UAT, financial closing or accessibility certification.',
    custom_modules:fixture.custom_modules,custom_source_sha256_before:sourceBefore,scenarios:[]};
if(closingMatrixOnly) {
    result.initial_completed_at_utc=result.initial_completed_at_utc||result.completed_at_utc;
    result.passed=false;
}
const workflowErrors=[];
const formMatrix=[
    {key:'desktop-en',language:'en_US',width:1440,height:1080},
    {key:'mobile-en',language:'en_US',width:390,height:844},
    {key:'desktop-ar',language:'ar_001',width:1440,height:1080},
    {key:'mobile-ar',language:'ar_001',width:390,height:844},
];

async function session(account, viewport) {
    assert.ok(account, 'Missing isolated browser account');
    const context = await browser.newContext({viewport});
    const response = await context.request.post(fixture.base_url+'/web/session/authenticate', {
        data:{jsonrpc:'2.0',method:'call',params:{db:fixture.database,
            login:account.login,password:account.password}}});
    assert.equal(response.status(),200);
    assert.ok((await response.json()).result?.uid, 'Disposable browser authentication failed');
    return context;
}
async function rpc(context,model,method,args,kwargs={}) {
    const response = await context.request.post(fixture.base_url+'/web/dataset/call_kw', {
        data:{jsonrpc:'2.0',method:'call',params:{model,method,args,
            kwargs:{...kwargs,context:{allowed_company_ids:[fixture.company],...(kwargs.context||{})}}}}});
    assert.equal(response.status(),200);
    const data=await response.json();
    assert.ok(!data.error,JSON.stringify(data.error));
    return data.result;
}
async function assertFiledFileWriteDenied(context,id) {
    const response=await context.request.post(fixture.base_url+'/web/dataset/call_kw',{
        data:{jsonrpc:'2.0',method:'call',params:{model:'ir.attachment',method:'write',
            args:[[id],{datas:Buffer.from('Forbidden synthetic evidence replacement.\n').toString('base64')}],
            kwargs:{context:{allowed_company_ids:[fixture.company]}}}}});
    assert.equal(response.status(),200);
    const data=await response.json();
    assert.equal(data.error?.data?.name,'odoo.exceptions.AccessError',
        'Filed evidence content changes must fail on the server');
    assert.match(data.error.data.message,/filed|permanent|immutable/i);
}
const route = (action,id) => fixture.base_url+'/odoo/action-'+fixture[action+'_action']+(id?'/'+id:'');
async function openForm(page,action,id) {
    assert.ok(fixture[action+'_action'], 'Missing native action: '+action);
    await page.goto(route(action,id));
    await page.locator('.o_form_view').waitFor({timeout:120000});
    await page.locator('.o_mg_voyage_heading').waitFor({timeout:30000});
    return page.locator('.o_form_view');
}
async function read(context,model,id,fields) {
    const rows=await rpc(context,model,'read',[[id]],{fields});
    assert.equal(rows.length,1);
    return rows[0];
}
async function state(context,model,id,expected) {
    for(let i=0;i<60;i++) {
        const row=await read(context,model,id,['state']);
        if(row.state===expected)return;
        await new Promise(resolve=>setTimeout(resolve,250));
    }
    throw new Error(model+' did not reach '+expected);
}
async function clickAction(page,name,confirm=false) {
    const button=page.locator('button[name="'+name+'"]:visible').first();
    await button.waitFor({timeout:30000});
    await button.click();
    if(confirm) {
        const dialog=page.locator('.modal-dialog');
        await dialog.waitFor({timeout:30000});
        await dialog.locator('footer .btn-primary').first().click();
        await dialog.waitFor({state:'hidden',timeout:30000});
    }
}
async function screenshot(page,name) {
    await page.screenshot({path:path.join(output,name+'.png'),fullPage:true,animations:'disabled'});
}
async function assertArabic(form,key) {
    assert.match(await form.innerText(),/[\u0600-\u06ff]/, key+': Arabic content is required');
    assert.match(await form.locator('.o_mg_voyage_eyebrow').innerText(),/[\u0600-\u06ff]/,
        key+': branded workspace heading must be translated');
    const status=form.locator('.o_statusbar_status');
    if(await status.count()) {
        const text=await status.innerText();
        assert.ok(!/Pending Approval|In Progress|Approved|Draft|Planned|Sailing|Completed|Arrived|Departed|Filed/.test(text),
            key+': workflow statuses must be translated');
    }
    const labels=await form.locator('.o_form_label').allTextContents();
    assert.ok(labels.some(text=>/[\u0600-\u06ff]/.test(text)),key+': native field labels must be translated');
    assert.ok(!labels.some(text=>text.trim()==='Company'),key+': rendered company label must be translated');
}
async function closingFormMatrix(closingId) {
    const scenarios=[];
    for(const item of formMatrix) {
        const account=fixture.accounts.find(a=>a.language===item.language&&a.role==='manager');
        const context=await session(account,{width:item.width,height:item.height});
        try {
            const page=await context.newPage();
            const errors=[];page.on('pageerror',e=>errors.push(e.message));
            const form=await openForm(page,'close',closingId);
            const direction=await form.evaluate(el=>getComputedStyle(el).direction);
            assert.equal(direction,item.language==='ar_001'?'rtl':'ltr');
            const layout=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth,viewport:innerWidth}));
            assert.ok(layout.scroll<=layout.client+1,'administrative-close: '+JSON.stringify(layout));
            if(item.language==='ar_001')await assertArabic(form,'administrative-close');
            await screenshot(page,item.key+'-administrative-close');
            assert.deepEqual(errors,[]);
            scenarios.push({scenario:item.key,forms:[{kind:'administrative-close',direction,layout}],page_errors:errors});
        } finally {await context.close();}
    }
    return scenarios;
}

try {
    if(closingMatrixOnly) {
        const manager=fixture.accounts.find(a=>a.language==='en_US'&&a.role==='manager');
        const context=await session(manager,{width:1440,height:1080});
        try {
            const closeFields=['id','kind','snapshot','snapshot_hash'];
            const voyageFields=['state','actual_start','actual_end','approval_snapshot_hash'];
            const rows=await rpc(context,'mg.voyage.close','search_read',[
                [['voyage_id','=',fixture.voyage],['kind','=','administrative_close']]],{fields:closeFields});
            assert.equal(rows.length,1,'Read-only supplement requires one actual administrative closing record');
            const voyageBefore=await read(context,'mg.voyage',fixture.voyage,voyageFields);
            result.closing_scenarios=await closingFormMatrix(rows[0].id);
            assert.deepEqual(await read(context,'mg.voyage.close',rows[0].id,closeFields),rows[0]);
            assert.deepEqual(await read(context,'mg.voyage',fixture.voyage,voyageFields),voyageBefore);
            result.closing_supplement={mode:'read_only',workflow_replayed:false,
                closing_and_voyage_evidence_preserved:true,completed_at_utc:new Date().toISOString()};
            result.passed=true;
        } finally {await context.close();}
    } else {
    for (const item of formMatrix) {
        const account=fixture.accounts.find(a=>a.language===item.language&&a.role==='manager');
        const context=await session(account,{width:item.width,height:item.height});
        const page=await context.newPage();
        const errors=[];page.on('pageerror',e=>errors.push(e.message));
        const observed={scenario:item.key,forms:[]};
        const forms=[
            {key:'voyage',action:'voyage',id:fixture.voyage},
            {key:'leg',action:'leg',id:fixture.leg},
            {key:'port',action:'port',id:fixture.port},
            {key:'report',action:'report',id:fixture.report},
            {key:'readiness',action:'readiness',id:fixture.readiness},
            {key:'planning-voyage',action:'voyage',id:fixture.planning_voyage},
            {key:'budget',action:'budget',id:fixture.budget},
            {key:'forecast',action:'forecast',id:fixture.forecast},
        ];
        for(const entry of forms) {
            const form=await openForm(page,entry.action,entry.id);
            const direction=await form.evaluate(el=>getComputedStyle(el).direction);
            assert.equal(direction,item.language==='ar_001'?'rtl':'ltr');
            const layout=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth,viewport:innerWidth}));
            assert.ok(layout.scroll<=layout.client+1,entry.key+': '+JSON.stringify(layout));
            if(item.language==='ar_001')await assertArabic(form,entry.key);
            if(entry.key==='report') {
                const row=await read(context,'mg.voyage.noon.report',fixture.report,['position_reported']);
                assert.equal(row.position_reported,false);
                assert.equal(await form.locator('[name="latitude"]').isVisible(),false);
                assert.equal(await form.locator('[name="longitude"]').isVisible(),false);
            }
            await screenshot(page,item.key+'-'+entry.key);
            observed.forms.push({kind:entry.key,direction,layout});
        }
        if(item.width>1000) {
            await page.goto(route('voyage'));
            const cards=page.locator('.o_mg_voyage_kanban .o_kanban_record');
            await cards.first().waitFor({timeout:30000});
            assert.ok(await cards.count()>=2);
            await screenshot(page,item.key+'-voyage-kanban');
            observed.kanban='actual_source_records';
        }
        assert.deepEqual(errors,[]);
        observed.page_errors=errors;
        result.scenarios.push(observed);
        await context.close();
    }

    const approver=fixture.accounts.find(a=>a.role==='approver');
    const approvalContext=await session(approver,{width:1440,height:1080});
    const approvalPage=await approvalContext.newPage();
    approvalPage.on('pageerror',e=>workflowErrors.push(e.message));
    await openForm(approvalPage,'voyage',fixture.voyage);
    await clickAction(approvalPage,'action_approve');
    await state(approvalContext,'mg.voyage',fixture.voyage,'approved');
    await approvalContext.close();

    const manager=fixture.accounts.find(a=>a.language==='en_US'&&a.role==='manager');
    const context=await session(manager,{width:1440,height:1080});
    const page=await context.newPage();
    page.on('pageerror',e=>workflowErrors.push(e.message));
    const planFields=['version_number','previous_id','source_estimate_id','currency_id',
        'estimated_revenue','estimated_cost','estimated_tce','snapshot','snapshot_hash'];
    const forecastBefore=await read(context,'mg.voyage.forecast',fixture.forecast,planFields);
    assert.equal(forecastBefore.version_number,1);
    await openForm(page,'voyage',fixture.planning_voyage);
    await page.getByRole('tab',{name:'Planning Snapshots',exact:true}).click();
    await clickAction(page,'action_forecast_wizard');
    let dialog=page.locator('.modal-dialog');
    await dialog.waitFor();
    await dialog.locator('[name="reason"] textarea').fill('Synthetic SP05 native browser planning refresh');
    await dialog.locator('[name="reason"] textarea').press('Tab');
    await dialog.locator('button[name="action_create"]').click();
    await dialog.waitFor({state:'hidden'});
    await page.locator('.o_mg_voyage_heading').waitFor();
    const forecastRows=await rpc(context,'mg.voyage.forecast','search_read',[
        [['voyage_id','=',fixture.planning_voyage],['version_number','=',2]]],
        {fields:['id','version_number','previous_id','source_estimate_id','estimated_revenue','estimated_cost']});
    assert.equal(forecastRows.length,1);
    assert.equal(forecastRows[0].previous_id[0],fixture.forecast);
    assert.equal(forecastRows[0].source_estimate_id[0],fixture.estimate);
    assert.equal(forecastRows[0].estimated_revenue,forecastBefore.estimated_revenue);
    assert.equal(forecastRows[0].estimated_cost,forecastBefore.estimated_cost);
    assert.deepEqual(await read(context,'mg.voyage.forecast',fixture.forecast,planFields),forecastBefore);
    await screenshot(page,'workflow-forecast-v2');

    await openForm(page,'voyage',fixture.voyage);
    await clickAction(page,'action_ready');
    await state(context,'mg.voyage',fixture.voyage,'ready');
    await clickAction(page,'action_start');
    await state(context,'mg.voyage',fixture.voyage,'in_progress');
    const departure=await read(context,'mg.voyage',fixture.voyage,['actual_start','approval_snapshot_hash']);
    assert.ok(departure.actual_start);
    await screenshot(page,'workflow-voyage-started');

    await openForm(page,'leg',fixture.leg);
    await clickAction(page,'action_start');
    await state(context,'mg.voyage.leg',fixture.leg,'sailing');
    await clickAction(page,'action_complete');
    await state(context,'mg.voyage.leg',fixture.leg,'completed');
    const leg=await read(context,'mg.voyage.leg',fixture.leg,['actual_start','actual_end']);
    assert.ok(leg.actual_start&&leg.actual_end&&leg.actual_end>=leg.actual_start);
    await screenshot(page,'workflow-leg-completed');

    await openForm(page,'port',fixture.port);
    await clickAction(page,'action_arrive');
    await state(context,'mg.voyage.port.call',fixture.port,'arrived');
    await clickAction(page,'action_depart');
    await state(context,'mg.voyage.port.call',fixture.port,'departed');
    const port=await read(context,'mg.voyage.port.call',fixture.port,['actual_arrival','actual_departure']);
    assert.ok(port.actual_arrival&&port.actual_departure&&port.actual_departure>=port.actual_arrival);
    await screenshot(page,'workflow-port-departed');

    await openForm(page,'report',fixture.report);
    const evidenceFilename='synthetic-sp05-report-evidence.txt';
    const evidenceBytes=Buffer.from('Synthetic MG-SP05 native browser evidence. No operational or personal data.\n');
    const attachmentFields=['name','type','res_model','res_id','company_id','public','checksum','datas'];
    await page.getByRole('tab',{name:'Evidence Files',exact:true}).click();
    await page.locator('[name="attachment_ids"] .o_field_x2many_list_row_add a').click();
    dialog=page.locator('.modal-dialog');await dialog.waitFor();
    await dialog.locator('[name="name"] input').fill(evidenceFilename);
    await dialog.locator('[name="name"] input').press('Tab');
    await dialog.locator('[name="datas"] input[type="file"]').setInputFiles({
        name:evidenceFilename,mimeType:'text/plain',buffer:evidenceBytes});
    await dialog.locator('[name="datas"] .o_clear_file_button').waitFor();
    await dialog.locator('.o_form_button_save').click();
    await dialog.waitFor({state:'hidden'});
    await page.locator('.o_form_status_indicator .o_form_button_save:visible').click();
    let evidenceRows=[];
    for(let i=0;i<60;i++) {
        evidenceRows=await rpc(context,'ir.attachment','search_read',[
            [['res_model','=','mg.voyage.noon.report'],['res_id','=',fixture.report],['name','=',evidenceFilename]]],
            {fields:['id',...attachmentFields],context:{bin_size:false}});
        if(evidenceRows.length)break;
        await new Promise(resolve=>setTimeout(resolve,250));
    }
    assert.equal(evidenceRows.length,1,'Native upload must create one bound report evidence file');
    const evidence=evidenceRows[0];
    assert.equal(evidence.type,'binary');assert.equal(evidence.public,false);
    assert.equal(evidence.res_model,'mg.voyage.noon.report');assert.equal(evidence.res_id,fixture.report);
    assert.equal(evidence.company_id[0],fixture.company);
    assert.deepEqual(Buffer.from(evidence.datas,'base64'),evidenceBytes);
    assert.equal(evidence.checksum,createHash('sha1').update(evidenceBytes).digest('hex'));
    const download=await context.request.get(fixture.base_url+'/web/content/'+evidence.id+'?download=true');
    assert.equal(download.status(),200);assert.deepEqual(await download.body(),evidenceBytes);
    await screenshot(page,'workflow-report-evidence-uploaded');
    await clickAction(page,'action_file',true);
    await state(context,'mg.voyage.noon.report',fixture.report,'filed');
    const reportFields=['state','revision_number','reported_at','received_at','remarks',
        'source_uuid','payload_digest','filed_evidence'];
    const originalReport=await read(context,'mg.voyage.noon.report',fixture.report,reportFields);
    assert.equal(originalReport.revision_number,1);
    assert.ok(originalReport.source_uuid&&originalReport.payload_digest&&originalReport.received_at);
    assert.deepEqual(originalReport.filed_evidence,[{id:evidence.id,checksum:evidence.checksum,
        res_model:'mg.voyage.noon.report',res_id:fixture.report}]);
    await assertFiledFileWriteDenied(context,evidence.id);
    assert.deepEqual(await read(context,'ir.attachment',evidence.id,attachmentFields),evidence);
    await screenshot(page,'workflow-report-filed');
    await clickAction(page,'action_correction');
    dialog=page.locator('.modal-dialog');await dialog.waitFor();
    await dialog.locator('[name="reason"] textarea').fill('Synthetic SP05 browser correction with original retained');
    await dialog.locator('button[name="action_create"]').click();
    await dialog.waitFor({state:'hidden'});
    await page.locator('.o_mg_voyage_heading').waitFor();
    const corrections=await rpc(context,'mg.voyage.noon.report','search_read',[
        [['previous_report_id','=',fixture.report]]],{fields:['id','revision_number','state']});
    assert.equal(corrections.length,1);
    const correction=corrections[0];assert.equal(correction.revision_number,2);assert.equal(correction.state,'draft');
    await page.getByRole('tab',{name:'Condition and Remarks',exact:true}).click();
    await page.locator('[name="remarks"] textarea').fill('Corrected synthetic report; original remains immutable.');
    await page.locator('[name="remarks"] textarea').press('Tab');
    await clickAction(page,'action_file',true);
    await state(context,'mg.voyage.noon.report',correction.id,'filed');
    const correctionAfter=await read(context,'mg.voyage.noon.report',correction.id,reportFields);
    assert.notEqual(correctionAfter.source_uuid,originalReport.source_uuid);
    assert.notEqual(correctionAfter.payload_digest,originalReport.payload_digest);
    assert.equal(correctionAfter.reported_at,originalReport.reported_at);
    assert.deepEqual(await read(context,'mg.voyage.noon.report',fixture.report,reportFields),originalReport);
    const preservedEvidence=await rpc(context,'ir.attachment','read',[[evidence.id]],{
        fields:attachmentFields,context:{bin_size:false}});
    assert.equal(preservedEvidence.length,1);
    assert.deepEqual(preservedEvidence[0],evidence,'Correction must preserve original evidence binding and bytes');
    assert.ok(correctionAfter.filed_evidence===false||
        (Array.isArray(correctionAfter.filed_evidence)&&correctionAfter.filed_evidence.length===0),
        'A correction does not move original evidence files');
    assert.equal(await rpc(context,'ir.attachment','search_count',[
        [['res_model','=','mg.voyage.noon.report'],['res_id','=',correction.id]]]),0,
        'Original evidence must remain bound exclusively to its original revision');
    await screenshot(page,'workflow-report-correction-filed');

    await openForm(page,'voyage',fixture.voyage);
    await clickAction(page,'action_complete');
    await state(context,'mg.voyage',fixture.voyage,'completed');
    const completion=await read(context,'mg.voyage',fixture.voyage,['actual_start','actual_end','approval_snapshot_hash']);
    assert.equal(completion.actual_start,departure.actual_start);
    assert.ok(completion.actual_end&&completion.actual_end>=completion.actual_start);
    assert.equal(completion.approval_snapshot_hash,departure.approval_snapshot_hash);
    await clickAction(page,'action_financial_review');
    await state(context,'mg.voyage',fixture.voyage,'financial_review');
    await clickAction(page,'action_close');
    await state(context,'mg.voyage',fixture.voyage,'closed');
    const closeRows=await rpc(context,'mg.voyage.close','search_read',[
        [['voyage_id','=',fixture.voyage]]],{fields:['id','kind','snapshot','snapshot_hash']});
    assert.equal(closeRows.length,1);assert.equal(closeRows[0].kind,'administrative_close');
    const closing=closeRows[0];
    if(fixture.close_action) {
        await openForm(page,'close',closing.id);
        await screenshot(page,'workflow-administrative-close-evidence');
    }
    await openForm(page,'voyage',fixture.voyage);
    await clickAction(page,'action_reopen');
    await state(context,'mg.voyage',fixture.voyage,'financial_review');
    const reviews=await rpc(context,'mg.voyage.close','search_read',[
        [['voyage_id','=',fixture.voyage]]],{fields:['id','kind','snapshot','snapshot_hash']});
    assert.equal(reviews.length,2);
    assert.ok(reviews.some(row=>row.kind==='reopen'));
    assert.deepEqual(reviews.find(row=>row.id===closing.id),closing);
    assert.equal((await read(context,'mg.voyage',fixture.voyage,['actual_start'])).actual_start,departure.actual_start);
    await screenshot(page,'workflow-administrative-review-reopened');
    assert.deepEqual(workflowErrors,[]);
    result.workflow={independent_voyage_approval:'passed',fresh_ready_and_departure:'passed',
        independent_leg_execution:'passed',independent_port_execution:'passed',
        native_report_filing:'passed',native_report_correction:'passed',original_report_preserved:true,
        native_evidence_upload_and_download:'passed',filed_evidence_write_denied:true,
        original_evidence_bytes_preserved:true,evidence_byte_count:evidenceBytes.length,
        evidence_sha1:evidence.checksum,
        native_approved_estimate_forecast_capture:'passed',planning_revision:2,original_forecast_preserved:true,
        operational_completion:'passed',administrative_close_and_reopen:'passed',
        original_departure_and_authority_preserved:true,accounting_or_bank_effects:'none',page_errors:workflowErrors};
    await context.close();
    result.closing_scenarios=await closingFormMatrix(closing.id);
    result.passed=true;
    }
} finally {
    result.custom_source_sha256=await sourceFingerprint(fixture.custom_modules);
    result.source_unchanged=result.custom_source_sha256===sourceBefore;
    if(!result.source_unchanged)result.passed=false;
    result.completed_at_utc=new Date().toISOString();
    await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2)+'\n');
    await browser.close();
    assert.equal(result.custom_source_sha256,sourceBefore,'Custom addons changed during browser verification');
}
console.log(JSON.stringify(result,null,2));
