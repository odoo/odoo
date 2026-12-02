/** Actual native SP02 forms, RTL/LTR and approval button smoke verification. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const fixture = JSON.parse(await fs.readFile(process.argv[2], 'utf8'));
assert.match(fixture.database, /^mg_.*test/);
const output = path.resolve(fixture.output);
await fs.mkdir(output, { recursive: true });
const browser = await chromium.launch({ headless: true,
    executablePath: process.env.MMS_BROWSER_EXECUTABLE || '/usr/bin/chromium', args: ['--no-sandbox'] });
const results = [];
async function authenticate(context, account) {
    const response = await context.request.post(fixture.base_url + '/web/session/authenticate', {
        data: { jsonrpc: '2.0', method: 'call', params: {
            db: fixture.database, login: account.login, password: account.password,
        } },
    });
    assert.ok((await response.json()).result?.uid);
}
async function openForm(page, key, expectedField) {
    await page.goto(`${fixture.base_url}/odoo/action-${fixture.actions[key]}/${fixture[key]}`);
    await page.locator('.o_form_view').waitFor({ timeout: 120000 });
    await page.locator(`.o_field_widget[name="${expectedField}"]`).first().waitFor();
}
async function clickWorkflow(page, action) {
    const responsePromise = page.waitForResponse(response => response.url().includes(
        '/web/dataset/call_button/mg.voyage/' + action));
    await page.locator(`button[name="${action}"]`).click();
    const body = await (await responsePromise).json();
    assert.ok(!body.error, 'The native workflow button must pass server authorization.');
}
async function readVoyage(context) {
    const response = await context.request.post(fixture.base_url + '/web/dataset/call_kw/mg.voyage/read', {
        data: { jsonrpc: '2.0', method: 'call', params: { model: 'mg.voyage', method: 'read',
            args: [[fixture.voyage], ['state', 'approval_valid', 'approval_resume_state']], kwargs: {} } },
    });
    const body = await response.json();
    assert.ok(!body.error);
    return body.result[0];
}
try {
    for (const scenario of [
        { language: 'en_US', width: 1440, height: 1080, key: 'desktop-en' },
        { language: 'en_US', width: 390, height: 844, key: 'mobile-en' },
        { language: 'ar_001', width: 1440, height: 1080, key: 'desktop-ar' },
        { language: 'ar_001', width: 390, height: 844, key: 'mobile-ar' },
    ]) {
        const context = await browser.newContext({ viewport: { width: scenario.width, height: scenario.height } });
        await authenticate(context, fixture.accounts.find(a => a.language === scenario.language && a.role === 'officer'));
        const page = await context.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        const forms = [];
        for (const [key, field] of [['policy', 'minimum_amount'], ['request', 'snapshot_hash'],
                ['delegation', 'principal_id'], ['voyage', 'vessel_id']]) {
            await openForm(page, key, field);
            const direction = await page.locator('.o_form_view').evaluate(el => getComputedStyle(el).direction);
            assert.equal(direction, scenario.language === 'ar_001' ? 'rtl' : 'ltr');
            const layout = await page.locator('.o_form_view').evaluate(el => ({
                viewport: innerWidth, client: el.clientWidth, scroll: el.scrollWidth,
            }));
            assert.ok(layout.scroll <= layout.client + 2, key + ' must not overflow horizontally');
            if (key === 'policy') {
                const tabs = page.locator('.o_notebook .nav-link');
                assert.equal(await tabs.count(), 3);
                if (scenario.language === 'ar_001') assert.match(await tabs.nth(0).innerText(), /[\u0600-\u06ff]/);
                await tabs.nth(2).click();
                await page.locator('.o_field_widget[name="governance_revision"]').waitFor();
                await tabs.nth(0).click();
                await page.locator('.o_field_widget[name="effective_from"]').waitFor();
            }
            if (key === 'request') {
                await page.locator('button[name="action_open_source"]').click();
                await page.locator('.o_field_widget[name="vessel_id"]').waitFor();
                await openForm(page, key, field);
            }
            await page.screenshot({ path: path.join(output, `${scenario.key}-${key}.png`), fullPage: true, animations: 'disabled' });
            forms.push({ form: key, direction, layout });
        }
        assert.deepEqual(errors, []);
        results.push({ scenario: scenario.key, forms, open_transaction_drilldown: 'passed', page_errors: errors });
        await context.close();
    }
    // A real independent user's visible native button produces an immutable vote.
    const voterContext = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
    await authenticate(voterContext, fixture.accounts.find(a => a.role === 'approver'));
    const voterPage = await voterContext.newPage();
    await openForm(voterPage, 'voyage', 'vessel_id');
    await clickWorkflow(voterPage, 'action_approve');
    await voterPage.locator('button[name="action_ready"]').waitFor();
    const approved = await readVoyage(voterContext);
    assert.equal(approved.state, 'approved');
    assert.equal(approved.approval_valid, true);
    await voterPage.screenshot({ path: path.join(output, 'independent-approval.png'), fullPage: true });
    const officerContext = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
    await authenticate(officerContext, fixture.accounts.find(a => a.language === 'en_US' && a.role === 'officer'));
    const officerPage = await officerContext.newPage();
    await openForm(officerPage, 'voyage', 'vessel_id');
    await clickWorkflow(officerPage, 'action_request_reapproval');
    await officerPage.locator('button[name="action_approve"]').waitFor();
    // Source operational state stays approved, while the new request is pending.
    await officerPage.locator('.o_statusbar_status button[data-value="approved"][aria-current="step"]').waitFor({ state: 'attached' });
    await officerPage.screenshot({ path: path.join(output, 'reapproval-preserved-state.png'), fullPage: true });
    const reapproved = await readVoyage(officerContext);
    assert.equal(reapproved.state, 'approved');
    assert.equal(reapproved.approval_valid, false);
    assert.equal(reapproved.approval_resume_state, 'approved');
    results.push({ scenario: 'workflow-buttons', independent_approval: 'native button reached approved',
        reapproval: 'native officer button retained approved state with approval_valid=false',
        approval_confirmation: approved, reapproval_confirmation: reapproved });
    await voterContext.close();
    await officerContext.close();
} catch (error) {
    await fs.writeFile(path.join(output, 'results.json'), JSON.stringify({ passed: false,
        error: String(error), results }, null, 2) + '\n');
    throw error;
} finally {
    await browser.close();
}
const result = { passed: true,
    completed_at_utc: new Date().toISOString(),
    scope: 'Actual native SP02 forms and workflow buttons in system Chromium; no full accessibility or cross-browser certification.', results };
await fs.writeFile(path.join(output, 'results.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result, null, 2));
