/** Native SP04 UI/workflow checks against isolated records and accounts. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
const {chromium} = require('playwright');
const fixture = JSON.parse(await fs.readFile(process.argv[2], 'utf8'));
assert.match(fixture.database, /^mg_.*test/);
const output = path.resolve(fixture.output);
await fs.mkdir(output, {recursive:true});
const browser = await chromium.launch({headless:true,
    executablePath:process.env.MMS_BROWSER_EXECUTABLE || '/usr/bin/chromium', args:['--no-sandbox']});
const result = {passed:false,
    scope:'Native SP04 fixture/estimate/Sales/CRM/Vessel360 screens in Chromium; independent approval, fixing and a sensitivity scenario. No Enterprise/UAT or full accessibility certification.',
    scenarios:[]};
async function session(account, viewport) {
    const context = await browser.newContext({viewport});
    const response = await context.request.post(fixture.base_url+'/web/session/authenticate', {
        data:{jsonrpc:'2.0',method:'call',params:{db:fixture.database,login:account.login,password:account.password}}});
    assert.ok((await response.json()).result?.uid);
    return context;
}
async function rpc(context,model,method,args,kwargs={}) {
    const response = await context.request.post(fixture.base_url+'/web/dataset/call_kw', {
        data:{jsonrpc:'2.0',method:'call',params:{model,method,args,
            kwargs:{context:{allowed_company_ids:[fixture.company]},...kwargs}}}});
    assert.equal(response.status(),200);
    const data=await response.json();assert.ok(!data.error,JSON.stringify(data.error));return data.result;
}
const route = (kind,id) => fixture.base_url+'/odoo/action-'+fixture[kind+'_action']+(id?'/'+id:'');
async function state(context,model,id,expected) {
    for(let i=0;i<60;i++) {
        const rows=await rpc(context,model,'read',[[id]],{fields:['state']});
        if(rows[0].state===expected)return;
        await new Promise(resolve=>setTimeout(resolve,250));
    }
    throw new Error(model+' did not reach '+expected);
}
try {
    for (const item of [
        {key:'desktop-en',language:'en_US',width:1440,height:1080},
        {key:'mobile-en',language:'en_US',width:390,height:844},
        {key:'desktop-ar',language:'ar_001',width:1440,height:1080},
        {key:'mobile-ar',language:'ar_001',width:390,height:844},
    ]) {
        const account=fixture.accounts.find(a=>a.language===item.language&&a.role==='manager');
        const context=await session(account,{width:item.width,height:item.height});
        const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
        const observed={scenario:item.key,forms:[]};
        for (const [kind,id] of [['fixture',fixture.fixture],['estimate',fixture.estimate],
                ['quote',fixture.quote],['lead',fixture.lead],['vessel',fixture.vessel]]) {
            await page.goto(route(kind,id));
            const form=page.locator('.o_form_view');await form.waitFor({timeout:120000});
            const own=kind==='fixture'||kind==='estimate';
            if(own)await page.locator('.o_mg_commercial_heading').waitFor();
            const direction=await form.evaluate(el=>getComputedStyle(el).direction);
            assert.equal(direction,item.language==='ar_001'?'rtl':'ltr');
            const layout=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth,viewport:innerWidth}));
            if(own)assert.ok(layout.scroll<=layout.client+1,kind+': '+JSON.stringify(layout));
            if(item.language==='ar_001') {
                assert.match(await form.innerText(),/[\u0600-\u06ff]/);
                if(own) {
                    assert.match(await page.locator('.o_mg_maritime_eyebrow').innerText(),/ماجيستك/);
                    const labels=await form.locator('.o_form_label').allTextContents();
                    assert.ok(labels.some(text=>text.trim()==='الشركة'),kind+': company field label must be translated');
                    const status=await form.locator('.o_statusbar_status').innerText();
                    assert.ok(!/Pending Approval|Approved|Draft/.test(status),kind+': workflow labels must be translated');
                    if(kind==='estimate') {
                        const metrics=await form.locator('.o_mg_commercial_summary_item').allTextContents();
                        assert.ok(metrics.some(text=>text.includes('إيرادات الرحلة')));
                        assert.ok(metrics.some(text=>text.includes('النتيجة التشغيلية')));
                        assert.ok(!metrics.some(text=>/Voyage Revenue|Operating Result/.test(text)));
                    }
                }
            }
            await page.screenshot({path:path.join(output,item.key+'-'+kind+'.png'),fullPage:true,animations:'disabled'});
            observed.forms.push({kind,direction,layout});
        }
        if(item.width>1000) {
            observed.kanbans=[];
            for(const kind of ['fixture','estimate']) {
                await page.goto(route(kind));
                const cards=page.locator('.o_mg_commercial_kanban .o_kanban_record');
                await cards.first().waitFor({timeout:30000});
                assert.ok(await cards.count()>0);
                await page.screenshot({path:path.join(output,item.key+'-'+kind+'-kanban.png'),fullPage:true,animations:'disabled'});
                observed.kanbans.push(kind);
            }
            observed.drilldowns=[];
            for(const action of ['action_mg_charter_fixtures','action_mg_voyage_estimates']) {
                await page.goto(route('vessel',fixture.vessel));
                await page.locator('.o_mg_vessel_360_heading').waitFor();
                const button=page.locator('button[name="'+action+'"]');
                if(!await button.isVisible())await page.locator('.o_button_more').click();
                await button.waitFor();await button.click();
                await page.locator('.o_kanban_view,.o_list_view').first().waitFor({timeout:30000});
                observed.drilldowns.push(action);
            }
        }
        assert.deepEqual(errors,[]);observed.page_errors=errors;
        result.scenarios.push(observed);await context.close();
    }
    const approver=fixture.accounts.find(a=>a.role==='approver');
    const context=await session(approver,{width:1440,height:1080});const page=await context.newPage();
    for(const [kind,id,model] of [['fixture',fixture.fixture,'mg.charter.fixture'],
            ['estimate',fixture.estimate,'mg.voyage.estimate']]) {
        await page.goto(route(kind,id));
        await page.locator('button[name="action_approve"]').click();
        await state(context,model,id,'approved');
    }
    await context.close();
    const manager=fixture.accounts.find(a=>a.role==='manager'&&a.language==='en_US');
    const ctx=await session(manager,{width:1440,height:1080});const pg=await ctx.newPage();
    await pg.goto(route('fixture',fixture.fixture));
    await pg.locator('button[name="action_fix"]').click();
    const confirmation=pg.locator('.modal-dialog');await confirmation.waitFor();
    await confirmation.locator('footer .btn-primary').click();
    await state(ctx,'mg.charter.fixture',fixture.fixture,'fixed');
    await state(ctx,'sale.order',fixture.quote,'sale');
    await pg.screenshot({path:path.join(output,'fixed-fixture.png'),fullPage:true,animations:'disabled'});
    const originalBefore=(await rpc(ctx,'mg.voyage.estimate','read',[[fixture.estimate]],
        {fields:['state','voyage_revenue','bunker_cost','total_expenses','operating_result','tce','approval_snapshot_hash']}))[0];
    assert.equal(originalBefore.voyage_revenue,50000);assert.equal(originalBefore.bunker_cost,12000);
    assert.equal(originalBefore.total_expenses,15000);assert.equal(originalBefore.operating_result,35000);
    assert.equal(originalBefore.tce,7000);
    await pg.goto(route('estimate',fixture.estimate));
    await pg.locator('button[name="action_create_revision"]').click();
    const dialog=pg.locator('.modal-dialog');await dialog.waitFor();
    await dialog.locator('[name="reason"] textarea').fill('Synthetic SP04 browser fuel sensitivity rehearsal');
    await dialog.locator('[name="fuel_price_factor"] input').fill('1.10');
    await dialog.locator('[name="fuel_price_factor"] input').press('Tab');
    await dialog.locator('button[name="action_create"]').click();
    await dialog.waitFor({state:'hidden'});
    await pg.locator('.o_mg_commercial_heading').waitFor();
    await pg.screenshot({path:path.join(output,'sensitivity-scenario.png'),fullPage:true,animations:'disabled'});
    const revised=await rpc(ctx,'mg.voyage.estimate','search_read',[[['previous_estimate_id','=',fixture.estimate]]],
        {fields:['revision_number','state','estimate_kind','bunker_cost','operating_result']});
    assert.equal(revised.length,1);assert.equal(revised[0].revision_number,2);
    assert.equal(revised[0].state,'draft');assert.equal(revised[0].estimate_kind,'scenario');
    assert.equal(revised[0].bunker_cost,13200);assert.equal(revised[0].operating_result,33800);
    const originalAfter=(await rpc(ctx,'mg.voyage.estimate','read',[[fixture.estimate]],
        {fields:['state','voyage_revenue','bunker_cost','total_expenses','operating_result','tce','approval_snapshot_hash']}))[0];
    assert.deepEqual(originalAfter,originalBefore);
    result.workflow={independent_fixture_approval:'passed',independent_estimate_approval:'passed',
        manager_fix_native_sale:'passed',native_sensitivity_wizard:'passed',new_revision:2,
        bunker_price_increase_percent:10,original_preserved:true};
    await ctx.close();result.passed=true;
} finally {
    result.completed_at_utc=new Date().toISOString();
    await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2)+'\n');
    await browser.close();
}
console.log(JSON.stringify(result,null,2));
