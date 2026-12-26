/* Run against a disposable installed Odoo database, using an authorized EID user.
 * EID_BASE_URL, EID_DB, EID_LOGIN, EID_PASSWORD and EID_ACTION_ID are required.
 * Requires Playwright + Chromium. No business data is created. User language is
 * temporarily changed for Arabic checks and restored in finally.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

(async () => {
    for (const key of ["EID_BASE_URL", "EID_DB", "EID_LOGIN", "EID_PASSWORD", "EID_ACTION_ID"]) {
        assert(process.env[key], `${key} is required`);
    }
    const base = process.env.EID_BASE_URL;
    const out = process.env.EID_SCREENSHOTS || "/tmp/eid-screenshots";
    fs.mkdirSync(out, { recursive: true });
    const browser = await chromium.launch({
        executablePath: process.env.EID_CHROMIUM || "/usr/bin/chromium",
        headless: true, args: ["--no-sandbox"],
    });
    const context = await browser.newContext({ viewport: { width: 1680, height: 1100 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.stack));
    page.on("console", (message) => {
        if (message.type() === "error") errors.push(message.text());
    });
    async function rpc(url, params) {
        const response = await context.request.post(base + url, {
            data: { jsonrpc: "2.0", method: "call", params },
        });
        const body = await response.json();
        assert(!body.error, JSON.stringify(body.error));
        return body.result;
    }
    const session = await rpc("/web/session/authenticate", {
        db: process.env.EID_DB, login: process.env.EID_LOGIN, password: process.env.EID_PASSWORD,
    });
    const originalLang = session.user_context.lang;
    const route = `${base}/odoo/action-${process.env.EID_ACTION_ID}?debug=assets`;
    const results = [];
    async function setLang(lang) {
        await rpc("/web/dataset/call_kw/res.users/write", {
            model: "res.users", method: "write",
            args: [[session.uid], { lang }], kwargs: {},
        });
    }
    async function ready() {
        await page.locator(".o_eid_command_center").waitFor();
        await page.waitForFunction(() => {
            const d = odoo.__WOWL_DEBUG__?.root.env.services.spreadsheet_dashboard_loader.getActiveDashboard();
            return d?.model && !d.model.config.custom.odooDataProvider.pendingPromises.size;
        });
        await page.waitForTimeout(250);
        const check = await page.evaluate(() => {
            const model = odoo.__WOWL_DEBUG__.root.env.services.spreadsheet_dashboard_loader.getActiveDashboard().model;
            const invalid = [];
            const values = [];
            const rows = model.getters.getEidPresentation?.()?.metrics.map(m => m.row) || Array.from({length:19}, (_,i) => i + 2);
            for (const row of rows) {
                const cell = model.getters.getEvaluatedCell({ sheetId: "data", col: 1, row: row - 1 });
                if (cell.type === "error") invalid.push(cell.message);
                if (cell.type !== "empty") values.push(cell.formattedValue);
            }
            return { invalid, values, background: getComputedStyle(document.querySelector(".eid_header")).backgroundImage };
        });
        assert.deepEqual(check.invalid, [], "Spreadsheet KPI formula errors");
        assert(check.background.includes("linear-gradient"), "Command Center navy gradient skin is applied");
        assert(!(await page.locator(".o_notification_content").allTextContents()).some(t => /Style error|compilation failed/i.test(t)), "Asset styles compile successfully");
        return check;
    }
    try {
        await setLang("en_US");
        await page.goto(route);
        await ready();
        const names = ["Executive Command Center", "Sales Intelligence", "Collections & Receivables",
            "Inventory Intelligence", "Warehouse & Replenishment", "Procurement Intelligence", "Ledger Profitability"];
        for (const name of names) {
            await page.locator(`.o_spreadsheet_dashboard_search_panel [data-name="${name}"]`).click();
            results.push({ language: "en", name, ...(await ready()) });
        }
        await page.locator('[data-name="Executive Command Center"]').click();
        await ready();
        await page.screenshot({ path: path.join(out, "executive-en.png") });
        await page.locator(".eid_refresh").click();
        await ready();
        assert(await page.locator(".eid_refresh_note").isVisible());
        if (await page.locator("button.eid_ref_kpi").count()) {
            await page.locator("button.eid_ref_kpi").first().click();
        } else {
            await page.locator(".o-chart-container").first().click();
        }
        await page.locator(".o_list_view").waitFor();
        results.push({ drillThrough: "native list opened from executive KPI" });
        await setLang("ar_001");
        await page.goto(route);
        await ready();
        assert.equal(await page.locator(".o_eid_command_center").getAttribute("dir"), "rtl");
        const sidebar = await page.locator(".o_spreadsheet_dashboard_search_panel").boundingBox();
        assert(sidebar.x > 840, "Arabic navigation is on the right");
        const arNames = ["Executive Command Center", "Inventory Intelligence", "Warehouse & Replenishment"];
        const shotNames = ["executive-ar", "inventory-ar", "warehouse-ar"];
        // Native menu labels may be translated by the installed language pack.
        for (let i = 0; i < 3; i++) {
            const index = [0, 3, 4][i];
            await page.locator(".o_spreadsheet_dashboard_search_panel [data-name]").nth(index).click();
            results.push({ language: "ar", name: arNames[i], ...(await ready()) });
            await page.screenshot({ path: path.join(out, shotNames[i] + ".png") });
        }
        await page.setViewportSize({ width: 390, height: 844 });
        await page.reload();
        await ready();
        assert(await page.locator(".eid_refresh").isVisible());
        await page.screenshot({ path: path.join(out, "mobile-ar.png") });
        assert.deepEqual(errors, [], "Browser JavaScript errors");
        fs.writeFileSync(path.join(out, "browser-results.json"), JSON.stringify({ passed: true, results }, null, 2));
        console.log(`PASS: 7 English, 3 Arabic, mobile, refresh and native KPI drill-through; ${errors.length} JS errors`);
    } finally {
        await setLang(originalLang);
        await browser.close();
    }
})().catch((error) => { console.error(error); process.exitCode = 1; });
