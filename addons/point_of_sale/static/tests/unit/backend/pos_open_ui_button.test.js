import { expect, test } from "@odoo/hoot";
import { click } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { mountView, onRpc } from "@web/../tests/web_test_helpers";
import { uuidv4 } from "@point_of_sale/utils";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

test("open register double click calls open_ui once", async () => {
    odoo.pos_session_id = 1;
    odoo.pos_config_id = 1;
    odoo.access_token = uuidv4();
    odoo.info = { db: `pos-${uuidv4()}`, isEnterprise: true, server_version: "1.0" };
    let def = Promise.withResolvers();
    onRpc("pos.config", "open_ui", () => {
        expect.step("open_ui");
        return def.promise;
    });
    await mountView({
        type: "form",
        resModel: "pos.config",
        resId: 1,
        arch: `
            <form>
                <field name="name"/>
                <widget name="pos_open_ui_button" action="open_ui"/>
            </form>`,
    });

    await click("button:contains(Open Register)");
    await click("button:contains(Open Register)");
    await animationFrame();
    expect.verifySteps(["open_ui"]);

    def.resolve(false);
    await animationFrame();
    def = Promise.withResolvers();
    await click("button:contains(Open Register)");
    await animationFrame();
    expect.verifySteps(["open_ui"]);
});
