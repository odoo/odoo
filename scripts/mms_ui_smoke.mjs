/** Native Odoo browser smoke test. Accounts are disposable test fixtures only. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const fixturePath = process.argv[2];
if (!fixturePath) throw new Error('Usage: node scripts/mms_ui_smoke.mjs /private/test-fixtures.json');
const fixture = JSON.parse(await fs.readFile(fixturePath, 'utf8'));
assert.match(fixture.database, /^mg_.*test/);
const output = path.resolve(fixture.output || '.runtime/mms-ui');
await fs.mkdir(output, { recursive: true });
const browser = await chromium.launch({ headless: true, executablePath: process.env.MMS_BROWSER_EXECUTABLE || undefined, args: ['--no-sandbox'] });
const results = [];
try {
    for (const scenario of [
        { language: 'en_US', width: 1440, height: 1080, key: 'desktop-en' },
        { language: 'en_US', width: 390, height: 844, key: 'mobile-en' },
        { language: 'ar_001', width: 1440, height: 1080, key: 'desktop-ar' },
        { language: 'ar_001', width: 390, height: 844, key: 'mobile-ar' },
    ]) {
        const account = fixture.accounts.find(item => item.language === scenario.language);
        assert.ok(account, 'A disposable account for each tested language is required.');
        const context = await browser.newContext({ viewport: { width: scenario.width, height: scenario.height } });
        const page = await context.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        const response = await context.request.post(fixture.base_url + '/web/session/authenticate', {
            data: { jsonrpc: '2.0', method: 'call', params: {
                db: fixture.database, login: account.login, password: account.password,
            } },
        });
        const authenticated = await response.json();
        assert.ok(authenticated.result?.uid, 'Disposable development user must authenticate.');
        await page.goto(fixture.base_url + '/odoo/action-' + fixture.action_id);
        const workspace = page.locator('.o_mg_maritime_workspace');
        await workspace.waitFor({ timeout: 120000 });
        await page.locator('.o_mg_maritime_metric').first().waitFor({ timeout: 60000 });
        assert.equal(await page.locator('.o_mg_maritime_metric').count(), 5);
        assert.equal(await page.locator('.o_mg_maritime_link').count(), 4);
        const direction = await workspace.evaluate(element => getComputedStyle(element).direction);
        assert.equal(direction, scenario.language === 'ar_001' ? 'rtl' : 'ltr');
        const title = await workspace.locator('h1').innerText();
        if (scenario.language === 'ar_001') assert.match(title, /[\u0600-\u06ff]/);
        const layout = await workspace.evaluate(element => ({
            viewport: innerWidth, width: element.getBoundingClientRect().width,
            scroll: element.scrollWidth, client: element.clientWidth,
        }));
        assert.ok(layout.scroll <= layout.client + 1, 'Workspace must not overflow horizontally.');
        await page.locator('.o_mg_maritime_refresh').click();
        await page.locator('.o_mg_maritime_metric').first().waitFor();
        await page.screenshot({ path: path.join(output, scenario.key + '.png'), fullPage: true });
        if (scenario.width < 600) {
            await page.locator('.o_mg_maritime_link').last().scrollIntoViewIfNeeded();
            await page.screenshot({ path: path.join(output, scenario.key + '-lower.png'), fullPage: true });
        }
        // Keyboard activation of a real metric opens the native vessel register.
        await page.locator('.o_mg_maritime_metric').first().focus();
        await page.keyboard.press('Enter');
        try {
            await page.locator('.o_list_view').waitFor({ timeout: 30000 });
        } catch (error) {
            console.error(JSON.stringify({ scenario: scenario.key, errors, observed_text: (await page.locator('body').innerText()).slice(-4000) }));
            await page.screenshot({ path: path.join(output, scenario.key + '-failure.png'), fullPage: true });
            throw error;
        }
        if (scenario.width > 1000) {
            for (let index = 0; index < 4; index++) {
                await page.goto(fixture.base_url + '/odoo/action-' + fixture.action_id);
                await page.locator('.o_mg_maritime_link').nth(index).waitFor();
                await page.locator('.o_mg_maritime_link').nth(index).click();
                await page.locator('.o_list_view').waitFor({ timeout: 30000 });
            }
        }
        assert.equal(errors.length, 0, JSON.stringify(errors));
        results.push({ scenario: scenario.key, title, direction,
            metric_buttons: 5, navigation_buttons: 4, layout,
            refresh: 'passed', keyboard_drilldown: 'native vessel list opened',
            navigation: scenario.width > 1000 ? 'all four native lists opened' : 'lower navigation scrolled into view',
            page_errors: errors, screenshot: scenario.key + '.png' });
        await context.close();
    }
} finally {
    await browser.close();
}
const result = { passed: true, scope: 'Foundation workspace only; not full cross-browser or accessibility certification.', results };
await fs.writeFile(path.join(output, 'results.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result, null, 2));
