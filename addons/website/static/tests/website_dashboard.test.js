import { expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import {
    contains,
    getService,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { utils } from "@web/core/ui/ui_utils";
import { WebClient } from "@web/webclient/webclient";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

defineMailModels();

const websiteBadges = ".o_control_panel .o_selection_badge[value]";

async function mountDashboard() {
    onRpc("/website/fetch_dashboard_data", async (request) => {
        const { params } = await request.json();
        const selectedId = params.website_id || 1;
        return {
            websites: [1, 2, 3, 4, 5, 6, 7].map((id) => ({
                id,
                name: `Site ${id}`,
                selected: id === selectedId,
            })),
        };
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction({ type: "ir.actions.client", tag: "backend_dashboard" });
    await animationFrame();
}

test("the first 5 websites are displayed, the others are in a dropdown", async () => {
    patchWithCleanup(utils, { isSmall: () => false });
    await mountDashboard();
    expect(queryAllTexts(websiteBadges)).toEqual(["Site 1", "Site 2", "Site 3", "Site 4", "Site 5"]);
    expect(".o_control_panel .o_selection_badge.o-dropdown-caret").toHaveText("+2");

    await contains(".o_control_panel .o_selection_badge.o-dropdown-caret").click();
    await contains(".o-dropdown-item:contains(Site 7)").click();
    await animationFrame();
    // The selected website is moved among the displayed ones.
    expect(queryAllTexts(websiteBadges)).toEqual(["Site 1", "Site 2", "Site 3", "Site 4", "Site 7"]);
    expect(`${websiteBadges}.active`).toHaveText("Site 7");
});

test("the first 2 websites are displayed on small screens", async () => {
    patchWithCleanup(utils, { isSmall: () => true });
    await mountDashboard();
    expect(queryAllTexts(websiteBadges)).toEqual(["Site 1", "Site 2"]);
    expect(".o_control_panel .o_selection_badge.o-dropdown-caret").toHaveText("+5");
});
