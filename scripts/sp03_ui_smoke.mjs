/** Actual native Vessel360 and contract screens, using disposable accounts. */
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
const result = {passed:false, scope:'Native SP03 forms/workflows in Chromium; no Enterprise/UAT or complete accessibility certification.', scenarios:[]};
async function session(account, viewport) {
    const context = await browser.newContext({viewport});
    const response = await context.request.post(fixture.base_url+'/web/session/authenticate', {
        data:{jsonrpc:'2.0',method:'call',params:{db:fixture.database,login:account.login,password:account.password}}});
    assert.ok((await response.json()).result?.uid);
    return context;
}
const route = (kind,id) => fixture.base_url+'/odoo/action-'+fixture[kind+'_action']+'/'+id;
try {
    for (const item of [
        {key:'desktop-en',language:'en_US',width:1440,height:1080},
        {key:'mobile-en',language:'en_US',width:390,height:844},
        {key:'desktop-ar',language:'ar_001',width:1440,height:1080},
        {key:'mobile-ar',language:'ar_001',width:390,height:844},
    ]) {
        const account = fixture.accounts.find(a=>a.language===item.language && a.role==='manager');
        const context = await session(account,{width:item.width,height:item.height});
        const page = await context.newPage();
        const errors=[];page.on('pageerror',e=>errors.push(e.message));
        const observed={scenario:item.key,forms:[]};
        for (const [kind,id] of [['vessel',fixture.vessel],['agreement',fixture.agreement]]) {
            await page.goto(route(kind,id));
            const form=page.locator('.o_form_view');await form.waitFor({timeout:120000});
            if(kind==='vessel')await page.locator('.o_mg_vessel_360_heading').waitFor();
            const direction=await form.evaluate(el=>getComputedStyle(el).direction);
            assert.equal(direction,item.language==='ar_001'?'rtl':'ltr');
            const layout=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth,viewport:innerWidth}));
            assert.ok(layout.scroll<=layout.client+1,JSON.stringify(layout));
            if(item.language==='ar_001')assert.match(await form.innerText(),/[\u0600-\u06ff]/);
            await page.screenshot({path:path.join(output,item.key+'-'+kind+'.png'),fullPage:true,animations:'disabled'});
            observed.forms.push({kind,direction,layout});
        }
        if(item.width>1000){
            observed.drilldowns=[];
            for(const action of ['action_agreements','action_voyages','action_marine_equipment']){
                await page.goto(route('vessel',fixture.vessel));
                await page.locator('.o_mg_vessel_360_heading').waitFor();
                const button=page.locator('button[name="'+action+'"]');
                if(!await button.isVisible())await page.locator('.o_button_more').click();
                await button.waitFor();await button.click();
                await page.locator('.o_list_view').waitFor({timeout:30000});
                observed.drilldowns.push(action);
            }
        }
        assert.deepEqual(errors,[]);observed.page_errors=errors;
        result.scenarios.push(observed);await context.close();
    }
    const approver=fixture.accounts.find(a=>a.role==='approver');
    const context=await session(approver,{width:1440,height:1080});
    const page=await context.newPage();await page.goto(route('agreement',fixture.agreement));
    await page.locator('button[name="action_approve"]').click();
    await page.locator('.o_statusbar_status button[data-value="approved"]').waitFor({state:'attached'});
    await context.close();
    const manager=fixture.accounts.find(a=>a.role==='manager'&&a.language==='en_US');
    const ctx=await session(manager,{width:1440,height:1080});const pg=await ctx.newPage();
    await pg.goto(route('agreement',fixture.agreement));
    await pg.locator('button[name="action_activate"]').click();
    await pg.locator('.o_statusbar_status button[data-value="active"]').waitFor({state:'attached'});
    await pg.screenshot({path:path.join(output,'activated-agreement.png'),fullPage:true});
    await pg.locator('button[name="action_new_version"]').click();
    const dialog=pg.locator('.modal-dialog');await dialog.waitFor();
    const [year,month,day]=fixture.amendment_date.split('-');
    await dialog.locator('[name="effective_from"] input').fill(`${month}/${day}/${year}`);
    await dialog.locator('[name="effective_from"] input').press('Tab');
    await dialog.locator('[name="reason"] textarea').fill('Actual SP03 browser amendment rehearsal');
    await dialog.locator('button[name="action_create"]').click();
    await dialog.waitFor({state:'hidden'});
    await pg.locator('.o_form_view').waitFor();
    await pg.screenshot({path:path.join(output,'amendment-draft.png'),fullPage:true});
    const response=await ctx.request.post(fixture.base_url+'/web/dataset/call_kw',{
        data:{jsonrpc:'2.0',method:'call',params:{model:'mg.vessel.agreement',method:'search_read',
            args:[[['previous_version_id','=',fixture.agreement]]],
            kwargs:{fields:['version_number','state','amendment_reason'],context:{allowed_company_ids:[fixture.company]}}}}});
    const amended=(await response.json()).result;
    assert.equal(amended.length,1);assert.equal(amended[0].version_number,2);assert.equal(amended[0].state,'draft');
    result.workflow={independent_approve:'passed',manager_activate:'passed',native_amendment_wizard:'passed',new_version:2,original_preserved:true};
    await ctx.close();result.passed=true;
} finally {
    result.completed_at_utc=new Date().toISOString();
    await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2)+'\n');
    await browser.close();
}
console.log(JSON.stringify(result,null,2));
