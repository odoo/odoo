import {
    animationFrame,
    beforeEach,
    describe,
    expect,
    runAllTimers,
    test,
    waitFor,
} from "@odoo/hoot";
import {
    contains,
    defineActions,
    defineMenus,
    defineModels,
    fields,
    getService,
    models,
    mountWebClient,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { Wysiwyg } from "@html_editor/wysiwyg";
import { router } from "@web/core/browser/router";
import { redirect } from "@web/core/utils/urls";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";

describe.current.tags("desktop");

class Partner extends models.Model {
    _name = "partner";
    name = fields.Char({ string: "Name" });

    _records = [{ id: 1, name: "Bob" }];

    _views = {
        list: `<list><field name="name"/></list>`,
        form: `<form><sheet><group><field name="name" required="1"/></group></sheet></form>`,
    };
}

class Tutorial extends models.Model {
    _name = "web_tutorial.tutorial";
    _rec_name = "title";
    title = fields.Char();

    _records = [
        { id: 3, title: "Partners" },
        { id: 4, title: "Partners" },
    ];

    _views = {
        list: `<list><field name="title"/></list>`,
        form: `<form><field name="title"/></form>`,
    };
}

defineModels([Partner, Tutorial]);
defineActions([
    {
        id: 2,
        xml_id: "web_tutorial.tutorial_action",
        name: "Tutorials",
        res_model: "web_tutorial.tutorial",
        views: [
            [false, "list"],
            [false, "form"],
        ],
    },
    {
        id: 1,
        name: "Partners",
        res_model: "partner",
        views: [
            [false, "list"],
            [false, "form"],
        ],
    },
]);
defineMenus([
    {
        id: 1,
        name: "Partners",
        children: [
            {
                id: 2,
                name: "Configuration",
                xmlid: "partner.menu_config",
                children: [
                    { id: 3, name: "Partners", xmlid: "partner.menu_partners", actionID: 1 },
                ],
            },
        ],
    },
    { id: 5, name: "Tutorials", actionID: 2 },
]);

let editorData;
let messageEditor;
let nextStepId;
let saves;

function getStep(values) {
    return {
        action_id: 1,
        action_name: "",
        label: values.name || "",
        menu_section: "",
        message: "",
        name: "",
        res_model: "partner",
        skippable: false,
        type: "dialog",
        view_types: ["list"],
        ...values,
    };
}

async function editTutorial() {
    editorData = {
        generic_buttons: [["New", "New"], ["Delete", "Delete"]],
        id: 4,
        starting_view: { action_id: 1, app_id: 1, menu_id: 3 },
        steps: [],
        title: "Partners",
    };
    redirect("/odoo?tutorial_editor=4");
    await mountWebClient();
    await getService("menu").selectMenu(5);
    await contains(".modal:contains(Leave the tutorial editor) button:contains(Back to the tutorial)").click();
    await waitFor(".o_list_view .o_data_cell:contains(Bob)");
    await waitFor(".o_tutorial_editor");
}

async function addStep() {
    await contains(".o_tutorial_editor_create:enabled").click();
    await animationFrame();
}

async function setKind(kind) {
    await contains(".o_tutorial_step_editor_kind").select(kind);
    await animationFrame();
}

async function writeMessage(text) {
    await waitFor(".o_tutorial_step_editor_message [contenteditable=true]");
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    messageEditor.editable.replaceChildren(paragraph);
    messageEditor.shared.history.commit();
    await animationFrame();
}

async function waitForSave() {
    await runAllTimers();
    await animationFrame();
    await animationFrame();
}

beforeEach(() => {
    nextStepId = 100;
    saves = [];
    onRpc("has_group", () => true);
    onRpc("lazy_session_info", () => ({ running_tutorials: [] }));
    onRpc("web_tutorial.step", "get_server_action_options", () => []);
    onRpc("web_tutorial.tutorial", "get_editor_data", () => editorData);
    onRpc("web_tutorial.tutorial", "save_editor_steps", ({ args }) => {
        saves.push(JSON.parse(JSON.stringify(args[1])).map(({ key: _key, ...step }) => step));
        return Object.fromEntries(args[1].map(({ id, key }) => [key, id || nextStepId++]));
    });
    patchWithCleanup(Wysiwyg.prototype, {
        setup() {
            super.setup();
            messageEditor = this.editor;
        },
    });
});

test("a tutorial reopened out of its app asks to go back to it, a first step added to it having none, anchored from the list of the elements (edited even behind a closed menu, an open menu kept open, or picked in the page as previewed on hover), each change is saved (the steps complete only), the order dragged too, a step in a dialog without action of its own chapter, until closed", async () => {
    const getValues = (values) => ({
        action_id: 1,
        id: false,
        res_model: "partner",
        skippable: false,
        view_types: [],
        ...values,
    });
    await editTutorial();
    await waitFor(".o_tutorial_editor_step.o_active");
    expect(".o_tutorial_editor_step").toHaveCount(1);
    await contains(".o_tutorial_step_editor_element_toggle").click();
    await contains(".o_tutorial_step_editor_option:contains(Delete)").click();
    await contains(".o_tutorial_step_editor_message [contenteditable=true]").click();
    await animationFrame();
    expect(".o_tutorial_pointer .o_tutorial_step_editor").toHaveCount(1);
    await contains(".o_data_row .o_list_record_selector input").click();
    await contains(".o_cp_action_menus button[data-hotkey='u']").click();
    await contains(".o_tutorial_step_editor_message [contenteditable=true]").click();
    await animationFrame();
    expect(".o-dropdown--menu .o-dropdown-item:contains(Delete)").toHaveCount(1);
    await contains(".o_data_row .o_list_record_selector input").click();
    await contains(".o_tutorial_editor_pick").click();
    expect(".o_tutorial_pointer").toHaveCount(0);
    await contains(".o_control_panel").click();
    expect(".o_tutorial_pointer").toHaveCount(1);
    await contains(".o_tutorial_editor_pick").click();
    expect(document.body).toHaveClass("o_tutorial_editor_picking");
    await contains(".o_list_button_add").hover();
    expect(".o_list_button_add").toHaveAttribute("data-o-tutorial-previewed");
    await contains(".o_list_button_add").click();
    await animationFrame();
    expect(".o_list_view").toHaveCount(1);
    expect("[data-o-tutorial-previewed]").toHaveCount(0);
    expect(document.body).not.toHaveClass("o_tutorial_editor_picking");
    expect(".o_tutorial_step_editor_element_toggle").toHaveAttribute("data-key", "generic_button:New");
    await waitForSave();
    expect(saves).toEqual([]);
    await contains(".o_tutorial_pointer .o_tutorial_next").click();
    expect(".o_notification:contains(its message is missing)").toHaveCount(1);
    expect(".o_tutorial_editor_step:eq(0)").toHaveClass("o_active");

    await writeMessage("Create one");
    await waitForSave();
    expect(saves).toEqual([
        [getValues({ message: "<p>Create one</p>", name: "New", type: "generic_button" })],
    ]);

    await writeMessage("Create a partner");
    await contains(".o_tutorial_step_editor_skippable").click();
    await addStep();
    await setKind("help");
    await writeMessage("Welcome");
    await waitForSave();
    expect(saves.at(-1)).toEqual([
        getValues({ id: 100, message: "<p>Create a partner</p>", name: "New", type: "generic_button", skippable: true }),
        getValues({ message: "<p>Welcome</p>", name: false, type: "dialog" }),
    ]);

    await contains(".o_tutorial_editor_step:eq(1) .o_tutorial_editor_step_handle").dragAndDrop(
        ".o_tutorial_editor_step:eq(0)",
        { position: "top" }
    );
    expect(".o_tutorial_editor_step:eq(0)").toHaveClass("o_active");
    await waitForSave();
    expect(saves.at(-1).map(({ id }) => id)).toEqual([101, 100]);

    await contains(".o_tutorial_editor_step:eq(1) .o_tutorial_editor_remove").click();
    await contains(".modal .btn-primary").click();
    await waitForSave();
    expect(saves.at(-1).map(({ id }) => id)).toEqual([101]);

    getService("dialog").add(FormViewDialog, { resModel: "partner", resId: 1 });
    await waitFor(".modal .o_form_view");
    await addStep();
    expect(".o_tutorial_editor_chapter").toHaveCount(2);
    await animationFrame();
    expect(".o_tutorial_pointer").toHaveCount(1);
    expect(".o_tutorial_editor_not_shown").toHaveCount(0);
    await writeMessage("Edit it");
    await waitForSave();
    expect(saves.at(-1)[1]).toMatchObject({ action_id: false, res_model: "partner", view_types: ["form"] });
    await contains(".modal .o_form_button_cancel").click();
    await addStep();

    await contains(".o_tutorial_editor_close").click();
    await waitFor(".modal:contains(Some steps aren't complete yet)");
    await contains(".modal .btn-secondary").click();
    expect(".o_tutorial_editor").toHaveCount(1);
    await contains(".o_tutorial_editor_close").click();
    await contains(".modal .btn-primary").click();
    await waitFor(".o_form_view .o_field_widget[name=title] input");
    expect(".o_breadcrumb").toHaveText(/Tutorials\s*Partners/);
    expect(".o_tutorial_editor").toHaveCount(0);
    expect(router.current.tutorial_editor).toBe(undefined);
});

test("a tutorial opened in the editor is saved once modified, Next doing its steps, a step selected replayed up to, its app left asking to close it, its menu hidden", async () => {
    await mountWebClient();
    editorData = {
        generic_buttons: [["New", "New"]],
        id: 4,
        starting_view: { action_id: 1, app_id: 1, menu_id: 99 },
        steps: [
            getStep({ id: 11, type: "generic_button", name: "New", message: "<p>Create a partner</p>" }),
            getStep({
                id: 12,
                type: "field",
                name: "name",
                message: "<p>Give it a name</p>",
                view_types: ["form"],
            }),
        ],
        title: "Partners",
    };
    await getService("action").doAction({
        type: "ir.actions.client",
        tag: "web_tutorial.open_editor",
        params: { tutorial_id: 4 },
    });
    await waitFor(".o_tutorial_editor");
    expect(".o_list_view").toHaveCount(1);
    await waitForSave();
    expect(saves).toEqual([]);

    await writeMessage("Create one");
    await waitForSave();
    expect(saves.map((steps) => steps.map(({ id, message }) => [id, message]))).toEqual([
        [
            [11, "<p>Create one</p>"],
            [12, "<p>Give it a name</p>"],
        ],
    ]);

    await contains(".o_tutorial_pointer .o_tutorial_next").click();
    await waitFor(".o_tutorial_progress:contains(Step 2/2)");
    expect(".o_form_view").toHaveCount(1);
    await contains(".o_tutorial_pointer .o_tutorial_next").click();
    expect(".o_field_widget[name=name] input").toBeFocused();

    await contains(".breadcrumb-item a").click();
    await waitFor(".o_list_view");
    await contains(".o_tutorial_editor_step:eq(1)").click();
    await waitFor(".o_form_view");
    await waitFor(".o_tutorial_progress:contains(Step 2/2)");
    expect(".o_tutorial_editor_step:eq(1)").toHaveClass("o_active");

    await getService("menu").selectMenu(5);
    await waitFor(".modal:contains(Leave the tutorial editor)");
});

test("Next fills in the required fields left empty, for its step to save the record", async () => {
    await mountWebClient();
    editorData = {
        generic_buttons: [["Save", "Save"]],
        id: 4,
        starting_view: { action_id: 1, app_id: 1, menu_id: 3 },
        steps: [
            getStep({
                id: 11,
                type: "generic_button",
                name: "Save",
                message: "<p>Save it</p>",
                view_types: ["form"],
            }),
        ],
        title: "Partners",
    };
    await getService("action").doAction({
        type: "ir.actions.client",
        tag: "web_tutorial.open_editor",
        params: { tutorial_id: 4 },
    });
    await contains(".o_list_button_add").click();
    await waitFor(".o_tutorial_pointer .o_tutorial_next");
    await contains(".o_tutorial_pointer .o_tutorial_next").click();
    await waitFor(".o_breadcrumb .active:contains(test)");
    expect(".o_field_widget[name=name] input").toHaveValue("test");
});
