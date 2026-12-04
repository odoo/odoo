// Run with the same EID_* test-server variables as browser_smoke.cjs.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

(async () => {
    const base = process.env.EID_BASE_URL;
    const out = process.env.EID_SCREENSHOTS || "/tmp/eid-reference";
    assert(base && process.env.EID_PASSWORD && process.env.EID_ACTION_ID);
    fs.mkdirSync(out, { recursive: true });
    const browser = await chromium.launch({ executablePath: process.env.EID_CHROMIUM || "/usr/bin/chromium", args: ["--no-sandbox"] });
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
    const rpc = async (url, params) => {
        const response = await context.request.post(base + url, { data: { jsonrpc: "2.0", method: "call", params } });
        const body = await response.json();
        assert(!body.error, JSON.stringify(body.error));
        return body.result;
    };
    const user = await rpc("/web/session/authenticate", { db: process.env.EID_DB, login: process.env.EID_LOGIN, password: process.env.EID_PASSWORD });
    const language = user.user_context.lang;
    const results = [];
    const ready = async () => {
        await page.locator(".o_eid_reference_board").waitFor();
        await page.waitForFunction(() => {
            const d = odoo.__WOWL_DEBUG__.root.env.services.spreadsheet_dashboard_loader.getActiveDashboard();
            return d?.model && !d.model.config.custom.odooDataProvider.pendingPromises.size;
        });
        await page.waitForTimeout(350);
    };
    try {
        await rpc("/web/dataset/call_kw/res.users/write", { model: "res.users", method: "write", args: [[user.uid], { lang: "ar_001" }], kwargs: {} });
        await page.goto(`${base}/odoo/action-${process.env.EID_ACTION_ID}?debug=assets`);
        await ready();
        for (const [key, index, top, secondary] of [["executive", 0, 9, 0], ["inventory", 3, 15, 0], ["warehouse", 4, 10, 7]]) {
            await page.locator(".eid_reference_sidebar [data-name]").nth(index).click();
            await ready();
            assert.equal(await page.locator(".eid_kpi_top .eid_ref_kpi").count(), top);
            assert.equal(await page.locator(".eid_kpi_secondary .eid_ref_kpi").count(), secondary);
            assert.equal(await page.locator(".eid_analytic_panel").count(), 6);
            const box = await page.evaluate(() => {
                const board = document.querySelector(".o_eid_reference_board");
                const rail = document.querySelector(".eid_exception_rail").getBoundingClientRect();
                const nav = document.querySelector(".eid_reference_sidebar").getBoundingClientRect();
                const plot = document.querySelector(".eid_analytic_grid").getBoundingClientRect();
                return { width: board.clientWidth, height: board.clientHeight, scrollWidth: board.scrollWidth,
                    scrollHeight: board.scrollHeight, railX: rail.x, navX: nav.x, plotX: plot.x };
            });
            assert(box.navX > 1100, "Arabic navigation must occupy the right edge");
            assert(box.railX < box.plotX, "Exceptions must occupy the left rail");
            assert(box.scrollWidth <= box.width + 2, "No horizontal overflow at the reference viewport");
            assert(box.scrollHeight <= box.height + 5, "KPI strips and analytic panels fit the reference viewport");
            results.push({ key, ...box });
            await page.screenshot({ path: path.join(out, `${key}-1280-ar.png`) });
        }
        await page.locator(".eid_source_toggle").click();
        await page.locator(".o_renderer .o-grid").waitFor();
        assert.equal(await page.locator(".o_eid_reference_board").count(), 0);
        await page.locator(".eid_source_toggle").click();
        await ready();
        await page.locator(".eid_apps_toggle").click();
        await page.locator(".eid_apps_menu button").first().waitFor();
        assert(await page.locator(".eid_apps_menu button").count() > 0, "Odoo app navigation is available");
        assert.deepEqual(errors, []);
        fs.writeFileSync(path.join(out, "reference-results.json"), JSON.stringify({ passed: true, viewport: "1280x720", results }, null, 2));
        console.log("PASS: all three reference layouts fit 1280×720; RTL navigation, left alerts, native Spreadsheet toggle and application menu work");
    } finally {
        await rpc("/web/dataset/call_kw/res.users/write", { model: "res.users", method: "write", args: [[user.uid], { lang: language }], kwargs: {} });
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
