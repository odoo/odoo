import { beforeEach, expect, test } from "@odoo/hoot";
import { drag, queryAllTexts } from "@odoo/hoot-dom";
import { advanceTime, animationFrame, runAllTimers } from "@odoo/hoot-mock";
import {
    contains,
    defineActions,
    defineModels,
    fields,
    getService,
    models,
    mountWebClient,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";

import { browser } from "@web/core/browser/browser";
import { user } from "@web/core/user";
import { redirect } from "@web/core/utils/urls";

class Partner extends models.Model {
    name = fields.Char();

    _records = [
        { id: 1, name: "First partner" },
        { id: 2, name: "Second partner" },
    ];
    _views = {
        form: `<form><field name="name"/></form>`,
        kanban: `<kanban><templates><t t-name="card"><field name="name"/></t></templates></kanban>`,
        list: `<list><field name="name"/></list>`,
        search: `<search/>`,
    };
}

defineModels([Partner]);

/** the items of the hub of the partners, as returned by web_get_hub */
const ITEMS = [
    {
        key: "object:action_open_form",
        type: "object",
        name: "action_open_form",
        string: "Form",
        context: { from_item: "form" },
    },
    {
        key: "action:10",
        type: "action",
        name: "10",
        string: "Partners",
        context: { from_item: "partners" },
    },
];

/** the context of an action opened for the partner 1 */
const ACTIVE_CONTEXT = { active_model: "partner", active_id: 1 };
/** the same, with the hub view of the partners */
const HUB_CONTEXT = { ...ACTIVE_CONTEXT, hub_view_ref: 3 };

/**
 * @returns {Object|undefined} the hub that the server adds to an action
 *  opening the item ``itemKey`` of the hub view given by ``context``
 */
function getHubInfo(context, itemKey) {
    const { hub_view_ref, active_id } = context || {};
    if (hub_view_ref === 3 && active_id && ITEMS.some((item) => item.key === itemKey)) {
        return { view_id: 3, active_model: "partner", active_id, item_key: itemKey };
    }
}

function setHubSetting(setting) {
    user.updateUserSettings("hub_config_ids", { "partner,1": setting });
}

/** open the partners, whose context gives their hub view */
async function openParent() {
    await getService("action").doAction(20);
}

/** open the item "Partners" for the partner 1, as a button would */
async function openPartners() {
    await openParent();
    await getService("action").doAction(10, { additionalContext: HUB_CONTEXT });
    await animationFrame(); // the hub is loaded
}

/** call the method of the item "Form" for the partner 1, as a stat button would */
async function callOpenForm() {
    await getService("action").doActionButton({
        type: "object",
        name: "action_open_form",
        resModel: "partner",
        resId: 1,
        context: { hub_view_ref: 3 },
    });
    await animationFrame(); // the hub is loaded
}

const ACTIONS = {
    10: {
        id: 10,
        name: "Partners",
        res_model: "partner",
        views: [
            [false, "list"],
            [false, "form"],
        ],
    },
    20: {
        id: 20,
        name: "All partners",
        res_model: "partner",
        views: [
            [false, "list"],
            [false, "form"],
        ],
        context: { hub_view_ref: 3 },
    },
};

beforeEach(() => {
    defineActions(Object.values(ACTIONS));
    onRpc("has_group", () => true);
    onRpc("web_get_hub", ({ args, kwargs }) => {
        const viewId = kwargs.view_id || kwargs.context.hub_view_ref;
        expect.step(["web_get_hub", args[0], viewId]);
        return { view_id: viewId, display_name: "First partner", items: ITEMS };
    });
    // the server adds the hub to the actions opened by its items (add_hub_info)
    onRpc("/web/action/load", async (request) => {
        const { action_id, context } = (await request.json()).params;
        const hub = getHubInfo(context, `action:${action_id}`);
        if (hub) {
            const action = { ...ACTIONS[action_id], type: "ir.actions.act_window", context };
            return { ...action, hub, display_name: `First partner - ${action.name}` };
        }
    });
    onRpc("action_open_form", ({ kwargs }) => ({
        type: "ir.actions.act_window",
        res_model: "partner",
        res_id: 1,
        views: [[false, "form"]],
        hub: getHubInfo({ ...kwargs.context, active_id: 1 }, "object:action_open_form"),
    }));
    onRpc("set_hub_setting", ({ args }) => {
        expect.step(["set_hub_setting", args[3]]);
        return true;
    });
    user.updateUserSettings("id", 1);
});

test.tags("desktop");
// the tabs are the pinned items of the hub of the active record, in their
// order, with the opened one active
test("tabs show the pinned items", async () => {
    setHubSetting({ pinned_item_keys: ["action:10", "object:action_open_form"], show_tabs: true });
    await mountWebClient();
    await openPartners();
    expect.verifySteps([["web_get_hub", [1], 3]]);
    expect(queryAllTexts(".o_hub_tab")).toEqual(["Partners", "Form"]);
    expect(".o_hub_tab .nav-link.active").toHaveText("Partners");
    expect(".o_breadcrumb .active").toHaveText("First partner - Partners");
});

test.tags("desktop");
// clicking a tab opens its item for the active record, with its context, in
// place of the current action, and keeps the hub of the record
test("clicking a tab opens its item", async () => {
    setHubSetting({ pinned_item_keys: ["object:action_open_form", "action:10"], show_tabs: true });
    onRpc("action_open_form", ({ args, kwargs }) => {
        expect.step(["call", args[0], kwargs.context.from_item]);
    });
    onRpc("/web/action/load", async (request) => {
        const { params } = await request.json();
        expect.step(["load", params.action_id, params.context.from_item]);
    });
    await mountWebClient();
    await openPartners();
    expect.verifySteps([
        ["load", 20, undefined],
        ["load", 10, undefined],
        ["web_get_hub", [1], 3],
    ]);
    await contains(".o_hub_tab .nav-link:contains(Form)").click();
    expect.verifySteps([["call", [1], "form"]]);
    expect(".o_form_view").toHaveCount(1);
    expect(".o_hub_tab .nav-link.active").toHaveText("Form");
    expect(queryAllTexts(".o_breadcrumb .breadcrumb-item")).toEqual(["All partners"]);
    await contains(".o_hub_tab .nav-link:contains(Partners)").click();
    expect.verifySteps([["load", "10", "partners"]]);
    expect(".o_list_view").toHaveCount(1);
});

test.tags("desktop");
// an item opened by another button of the record (e.g. a stat button) is active
test("item opened by a button of the record is active", async () => {
    setHubSetting({ pinned_item_keys: ["action:10", "object:action_open_form"], show_tabs: true });
    await mountWebClient();
    await openParent();
    await callOpenForm();
    expect.verifySteps([["web_get_hub", [1], 3]]);
    expect(".o_form_view").toHaveCount(1);
    expect(".o_hub_tab .nav-link.active").toHaveText("Form");
});

test.tags("desktop");
// switching the view of an item keeps it active
test("switching the view of an item keeps the tabs", async () => {
    setHubSetting({ pinned_item_keys: ["object:action_open_form"], show_tabs: true });
    onRpc("action_open_form", ({ kwargs }) => ({
        type: "ir.actions.act_window",
        res_model: "partner",
        views: [
            [false, "list"],
            [false, "kanban"],
        ],
        hub: getHubInfo({ ...kwargs.context, active_id: 1 }, "object:action_open_form"),
    }));
    await mountWebClient();
    await openParent();
    await callOpenForm();
    expect.verifySteps([["web_get_hub", [1], 3]]);
    expect(".o_hub_tab .nav-link.active").toHaveText("Form");
    await contains(".o_switch_view.o_kanban").click();
    expect(".o_kanban_view").toHaveCount(1);
    expect(".o_hub_tab .nav-link.active").toHaveText("Form");
    expect.verifySteps([]);
});

test.tags("desktop");
// the items depend on the values of the record: they are loaded again when a
// record of its model is saved
test("items are reloaded when the record is saved", async () => {
    setHubSetting({ pinned_item_keys: ["object:action_open_form"], show_tabs: true });
    await mountWebClient();
    await openPartners();
    await contains(".o_hub_tab .nav-link:contains(Form)").click();
    expect.verifySteps([["web_get_hub", [1], 3]]);
    await contains(".o_field_widget[name=name] input").edit("Renamed partner");
    await contains(".o_form_button_save").click();
    expect.verifySteps([["web_get_hub", [1], 3]]);
});

test.tags("desktop");
// an action opened for a record has no hub without hub view in its context
test("no hub without hub view", async () => {
    await mountWebClient();
    await getService("action").doAction(10, { additionalContext: ACTIVE_CONTEXT });
    await animationFrame();
    expect.verifySteps([]);
    expect("button[name=hub_tabs]").toHaveCount(0);
});

test.tags("desktop");
// an action opened for the record that isn't one of the items of its hub
// doesn't show it
test("no hub on an action that isn't an item", async () => {
    setHubSetting({ pinned_item_keys: ["action:10"], show_tabs: true });
    defineActions([{ id: 40, name: "Other", res_model: "partner", views: [[false, "list"]] }]);
    await mountWebClient();
    await openParent();
    await getService("action").doAction(40, { additionalContext: HUB_CONTEXT });
    await animationFrame();
    expect.verifySteps([]);
    expect(".o_list_view").toHaveCount(1);
    expect(".o_hub_tabs").toHaveCount(0);
    expect("button[name=hub_tabs]").toHaveCount(0);
});

test.tags("desktop");
// the tabs are only shown where the action is opened, not on a record opened
// from it, and the hub is kept for when going back
test("no tabs on a record opened from the action", async () => {
    setHubSetting({ pinned_item_keys: ["action:10"], show_tabs: true });
    await mountWebClient();
    await openPartners();
    expect.verifySteps([["web_get_hub", [1], 3]]);
    await contains(".o_data_row:first .o_data_cell").click();
    expect(".o_form_view").toHaveCount(1);
    expect(".o_hub_tabs").toHaveCount(0);
    expect("button[name=hub_tabs]").toHaveCount(0);
    await contains(".o_breadcrumb .breadcrumb-item:last a").click();
    expect(".o_hub_tab .nav-link.active").toHaveText("Partners");
    expect.verifySteps([]);
});

test.tags("desktop");
// on a reload, the action is restored from the session storage, with its hub
test("hub of a record after a reload", async () => {
    setHubSetting({ pinned_item_keys: ["action:10", "object:action_open_form"], show_tabs: true });
    browser.sessionStorage.setItem(
        "current_action",
        JSON.stringify({
            id: 10,
            type: "ir.actions.act_window",
            res_model: "partner",
            views: [[false, "list"]],
            context: ACTIVE_CONTEXT,
            // e.g. opened by a method returning the action 10
            hub: getHubInfo(HUB_CONTEXT, "object:action_open_form"),
        })
    );
    redirect("/odoo/action-20/1/action-10");
    await mountWebClient();
    await animationFrame();
    expect.verifySteps([["web_get_hub", [1], 3]]);
    expect(".o_hub_tab .nav-link.active").toHaveText("Form");
});

test.tags("desktop");
// an item opened in a new window keeps its hub: its action, stored for the new
// window, has it
test("item opened in a new window", async () => {
    setHubSetting({ pinned_item_keys: ["action:10", "object:action_open_form"], show_tabs: true });
    patchWithCleanup(browser, {
        open: () => {
            const action = JSON.parse(browser.sessionStorage.getItem("current_action"));
            expect.step(["open", action.hub]);
            return { closed: false };
        },
    });
    await mountWebClient();
    await openPartners();
    await contains(".o_hub_tab .nav-link:contains(Form)").click({ ctrlKey: true });
    expect.verifySteps([
        ["web_get_hub", [1], 3],
        ["open", getHubInfo(HUB_CONTEXT, "object:action_open_form")],
    ]);
    expect(".o_hub_tab .nav-link.active").toHaveText("Partners");
});

test.tags("desktop");
// showing the tabs the first time starts from the default setting of the server
test("first show of the tabs uses the default setting", async () => {
    onRpc("get_default_hub_setting", () => ({ pinned_item_keys: ["action:10"] }));
    await mountWebClient();
    await openPartners();
    expect(".o_hub_tabs").toHaveCount(0);
    await contains("button[name=hub_tabs]").click();
    expect.verifySteps([
        ["web_get_hub", [1], 3],
        ["set_hub_setting", { show_tabs: true, pinned_item_keys: ["action:10"] }],
    ]);
    expect(queryAllTexts(".o_hub_tab")).toEqual(["Partners"]);
});

test.tags("desktop");
// showing the tabs with no item pinned pins the first item
test("showing the tabs with no pin pins the first item", async () => {
    onRpc("get_default_hub_setting", () => ({}));
    await mountWebClient();
    await openPartners();
    await contains("button[name=hub_tabs]").click();
    expect.verifySteps([
        ["web_get_hub", [1], 3],
        ["set_hub_setting", { show_tabs: true, pinned_item_keys: ["object:action_open_form"] }],
    ]);
    expect(queryAllTexts(".o_hub_tab")).toEqual(["Form"]);
});

test.tags("desktop");
// hiding the tabs only saves their visibility
test("hiding the tabs", async () => {
    setHubSetting({ pinned_item_keys: ["action:10"], show_tabs: true });
    await mountWebClient();
    await openPartners();
    await contains("button[name=hub_tabs]").click();
    expect.verifySteps([["web_get_hub", [1], 3], ["set_hub_setting", { show_tabs: false }]]);
    await runAllTimers(); // the tabs fade out
    expect(".o_hub_tabs").toHaveCount(0);
});

test.tags("desktop");
// selecting an item in the dropdown pins it last, selecting it again unpins it
test("pin and unpin items from the dropdown", async () => {
    setHubSetting({ pinned_item_keys: ["action:10"], show_tabs: true });
    await mountWebClient();
    await openPartners();
    await contains(".o_hub_tabs_toggler").click();
    await contains(".o_hub_tabs_dropdown_menu .o-dropdown-item:contains(Form)").click();
    expect.verifySteps([
        ["web_get_hub", [1], 3],
        ["set_hub_setting", { pinned_item_keys: ["action:10", "object:action_open_form"] }],
    ]);
    expect(queryAllTexts(".o_hub_tab")).toEqual(["Partners", "Form"]);
    await contains(".o_hub_tabs_dropdown_menu .o-dropdown-item:contains(Form)").click();
    expect.verifySteps([["set_hub_setting", { pinned_item_keys: ["action:10"] }]]);
    expect(queryAllTexts(".o_hub_tab")).toEqual(["Partners"]);
});

test.tags("desktop");
// a save is only sent once the previous one is done, so the last one wins
test("saves of the pinned items are sent one after the other", async () => {
    setHubSetting({ pinned_item_keys: ["action:10"], show_tabs: true });
    const firstSave = Promise.withResolvers();
    let saveCount = 0;
    onRpc("set_hub_setting", async ({ args }) => {
        expect.step(["set_hub_setting", args[3]]);
        if (++saveCount === 1) {
            await firstSave.promise;
        }
        return true;
    });
    await mountWebClient();
    await openPartners();
    await contains(".o_hub_tabs_toggler").click();
    await contains(".o_hub_tabs_dropdown_menu .o-dropdown-item:contains(Form)").click();
    await contains(".o_hub_tabs_dropdown_menu .o-dropdown-item:contains(Form)").click();
    expect.verifySteps([
        ["web_get_hub", [1], 3],
        ["set_hub_setting", { pinned_item_keys: ["action:10", "object:action_open_form"] }],
    ]);
    firstSave.resolve();
    await animationFrame();
    expect.verifySteps([["set_hub_setting", { pinned_item_keys: ["action:10"] }]]);
});

test.tags("desktop");
// dragging a tab after another one saves the new order of the pinned items
test("reorder tabs with drag and drop", async () => {
    setHubSetting({ pinned_item_keys: ["object:action_open_form", "action:10"], show_tabs: true });
    await mountWebClient();
    await openPartners();
    // the drag starts after a delay, and a move within the tab: only then
    // does entering another tab move the dragged one
    const { drop, moveTo } = await drag(".o_hub_tab:contains(Form)");
    await advanceTime(200);
    await moveTo(".o_hub_tab:contains(Form)", { position: "right" });
    await moveTo(".o_hub_tab:contains(Partners)");
    await drop();
    await animationFrame();
    expect.verifySteps([
        ["web_get_hub", [1], 3],
        ["set_hub_setting", { pinned_item_keys: ["action:10", "object:action_open_form"] }],
    ]);
    expect(queryAllTexts(".o_hub_tab")).toEqual(["Partners", "Form"]);
});

test.tags("desktop");
// an action opened in a dialog doesn't display its hub
test("no hub in a dialog", async () => {
    setHubSetting({ pinned_item_keys: ["action:10"], show_tabs: true });
    await mountWebClient();
    await openParent();
    await getService("action").doAction(
        { type: "ir.actions.act_window", res_model: "partner", views: [[false, "list"]], target: "new" },
        { additionalContext: ACTIVE_CONTEXT }
    );
    expect(".modal .o_list_view").toHaveCount(1);
    expect.verifySteps([]);
    expect(".o_hub_tabs").toHaveCount(0);
});

test.tags("desktop");
// hub_default opens the first item pinned by the user, and the opened action
// reuses the hub it loaded
test("hub_default opens the first pinned item", async () => {
    setHubSetting({ pinned_item_keys: ["action:10", "object:action_open_form"], show_tabs: true });
    await mountWebClient();
    await openParent();
    await getService("action").doAction("hub_default", { additionalContext: ACTIVE_CONTEXT });
    expect.verifySteps([["web_get_hub", [1], 3]]);
    expect(".o_list_view").toHaveCount(1);
    expect(".o_hub_tab .nav-link.active").toHaveText("Partners");
});

test.tags("desktop");
// hub_default opens the first item of the hub when the user pinned none
test("hub_default opens the first item without pin", async () => {
    await mountWebClient();
    await openParent();
    await getService("action").doAction("hub_default", { additionalContext: ACTIVE_CONTEXT });
    expect.verifySteps([["web_get_hub", [1], 3]]);
    expect(".o_form_view").toHaveCount(1);
});

// on small screens, the items are listed in a dropdown of the control panel instead of tabs
test.tags("mobile");
test("mobile dropdown lists the items", async () => {
    await mountWebClient();
    await openPartners();
    expect(".o_hub_tabs").toHaveCount(0);
    expect("button[name=hub_tabs]").toHaveCount(0);
    await contains(".o_control_panel button[data-tooltip='View related documents']").click();
    expect(queryAllTexts(".o_bottom_sheet .o_hub_items_mobile_dropdown .o-dropdown-item")).toEqual([
        "Form",
        "Partners",
    ]);
    expect(".o_bottom_sheet .o_hub_items_mobile_dropdown .o-dropdown-item.selected").toHaveText(
        "Partners"
    );
    await contains(
        ".o_bottom_sheet .o_hub_items_mobile_dropdown .o-dropdown-item:contains(Form)"
    ).click();
    expect(".o_form_view").toHaveCount(1);
    expect.verifySteps([["web_get_hub", [1], 3]]);
});
