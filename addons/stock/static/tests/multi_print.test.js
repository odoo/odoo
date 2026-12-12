import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { runAllTimers } from "@odoo/hoot-mock";
import {
    defineModels,
    fields,
    getService,
    models,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";
import { WebClient } from "@web/webclient/webclient";

class StockPicking extends models.Model {
    _name = "stock.picking";

    name = fields.Char();

    _records = [{ id: 1, name: "WH/OUT/00001" }];
    _views = {
        list: `<list><field name="name"/></list>`,
    };
}

defineModels([StockPicking]);
defineMailModels();

test("do_multi_print without follow-up action reloads the view, not the page", async () => {
    patchWithCleanup(browser.location, {
        reload() {
            expect.step("page reload");
        },
    });
    onRpc("web_search_read", () => {
        expect.step("web_search_read");
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        type: "ir.actions.act_window",
        res_model: "stock.picking",
        views: [[false, "list"]],
    });
    expect.verifySteps(["web_search_read"]);

    await getService("action").doAction({
        type: "ir.actions.client",
        tag: "do_multi_print",
        params: { reports: [], anotherAction: false },
    });
    await runAllTimers();
    expect.verifySteps(["web_search_read"]);
});