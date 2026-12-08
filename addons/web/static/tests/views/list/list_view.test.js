import {
    animationFrame,
    clear,
    click,
    edit,
    expect,
    getFixture,
    hover,
    keyDown,
    keyUp,
    middleClick,
    mockDate,
    mockSendBeacon,
    mockTimeZone,
    pointerDown,
    pointerUp,
    press,
    queryAll,
    queryAllProperties,
    queryAllTexts,
    queryFirst,
    queryOne,
    queryRect,
    queryText,
    runAllTimers,
    test,
    tick,
    unload,
    waitFor,
} from "@odoo/hoot";
import { Component, markup, onPatched, onWillStart, signal, t, useProps, xml } from "@odoo/owl";
import { buildSelector } from "@web/../tests/_framework/view_test_helpers";
import { getPickerCell } from "@web/../tests/core/datetime/datetime_test_helpers";
import {
    clickFieldDropdown,
    clickModalButton,
    clickSave,
    contains,
    defineActions,
    defineModels,
    defineParams,
    editFavoriteName,
    editSelectMenu,
    fields,
    getFacetTexts,
    getMenuItemTexts,
    getPagerLimit,
    getPagerValue,
    getService,
    installLanguages,
    isSmall,
    makeKwArgs,
    makeServerError,
    mockOffline,
    MockServer,
    mockService,
    models,
    mountView,
    mountViewInDialog,
    mountWithCleanup,
    onRpc,
    pagerNext,
    pagerPrevious,
    patchWithCleanup,
    removeFacet,
    saveFavorite,
    selectFieldDropdownItem,
    selectGroup,
    serverState,
    stepAllNetworkCalls,
    switchView,
    toggleActionMenu,
    toggleMenuItem,
    toggleSaveFavorite,
    toggleSearchBarMenu,
    validateSearch,
    webModels,
} from "@web/../tests/web_test_helpers";
import { currencies } from "@web/core/currency";
import { Domain } from "@web/core/domain";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { localization } from "@web/core/l10n/localization";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useBus } from "@web/core/utils/hooks";
import { omit } from "@web/core/utils/objects";
import { RelationalModel } from "@web/model/relational_model/relational_model";
import { session } from "@web/session";
import { floatField } from "@web/views/fields/float/float_field";
import { many2XAutocompleteProps } from "@web/views/fields/relational_utils";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { ListController } from "@web/views/list/list_controller";
import { WebClient } from "@web/webclient/webclient";

const { ResCompany, ResPartner, ResUsers } = webModels;

class Foo extends models.Model {
    foo = fields.Char();
    bar = fields.Boolean();
    date = fields.Date();
    datetime = fields.Datetime();
    int_field = fields.Integer();
    qux = fields.Float();
    m2o = fields.Many2one({ relation: "bar" });
    o2m = fields.One2many({ relation: "bar" });
    m2m = fields.Many2many({ relation: "bar" });
    text = fields.Text();
    amount = fields.Monetary({ currency_field: "currency_id" });
    currency_id = fields.Many2one({ relation: "res.currency", default: 1 });
    reference = fields.Reference({
        selection: [
            ["bar", "Bar"],
            ["res.currency", "Currency"],
        ],
    });
    properties = fields.Properties({
        definition_record: "m2o",
        definition_record_field: "definitions",
    });

    _records = [
        {
            id: 1,
            foo: "yop",
            bar: true,
            date: "2017-01-25",
            datetime: "2016-12-12 10:55:05",
            int_field: 10,
            qux: 0.4,
            m2o: 1,
            m2m: [1, 2],
            amount: 1200,
            currency_id: 2,
            reference: "bar,1",
        },
        {
            id: 2,
            foo: "blip",
            bar: true,
            int_field: 9,
            qux: 13,
            m2o: 2,
            m2m: [1, 2, 3],
            amount: 500,
            reference: "res.currency,1",
        },
        {
            id: 3,
            foo: "gnap",
            bar: true,
            int_field: 17,
            qux: -3,
            m2o: 1,
            m2m: [],
            amount: 300,
            reference: "res.currency,2",
        },
        {
            id: 4,
            foo: "blip",
            bar: false,
            int_field: -4,
            qux: 9,
            m2o: 1,
            m2m: [1],
            amount: 0,
        },
    ];
}

class Bar extends models.Model {
    name = fields.Char();
    definitions = fields.PropertiesDefinition();

    _records = [
        { id: 1, name: "Value 1", definitions: [] },
        { id: 2, name: "Value 2", definitions: [] },
        { id: 3, name: "Value 3", definitions: [] },
    ];
}

class Currency extends models.Model {
    _name = "res.currency";

    name = fields.Char();
    symbol = fields.Char();
    position = fields.Selection({
        selection: [
            ["after", "A"],
            ["before", "B"],
        ],
    });
    inverse_rate = fields.Float();
    rate_date = fields.Date();

    _records = [
        {
            id: 1,
            name: "USD",
            symbol: "$",
            position: "before",
            inverse_rate: 1,
            rate_date: "2017-01-08",
        },
        {
            id: 2,
            name: "EUR",
            symbol: "€",
            position: "after",
            inverse_rate: 0.5,
            rate_date: "2019-06-13",
        },
    ];
}

defineModels([Foo, Bar, Currency, ResCompany, ResPartner, ResUsers]);

async function clickControlPanelAction(buttonName) {
    if (isSmall()) {
        await contains(".o_cp_action_menus [data-icon='more_vert']").click();
        await contains(`.o-dropdown-item button[name="${buttonName}"]`).click();
    } else {
        await contains(`.o_control_panel_actions button[name="${buttonName}"]`).click();
    }
}

// Simulates a long press by starting a drag and immediately dropping without moving.
async function longPress(target) {
    const { drop } = await contains(target).drag();
    await drop();
}

async function clickRecordSelector(count = 1) {
    if (isSmall()) {
        const cells = queryAll(".o_data_row").slice(0, count);
        for (const cell of cells) {
            await longPress(cell);
        }
    } else {
        for (let i = 0; i < count; i++) {
            await contains(`.o_data_row:eq(${i}) .o_list_record_selector input`).click();
        }
    }
}

async function selectAllRecords() {
    if (isSmall()) {
        const cells = queryAll("tbody tr.o_data_row[data-id]:not(.o_data_row_selected)");
        for (const cell of cells) {
            await longPress(cell);
        }
    } else {
        await contains(`thead .o_list_record_selector input`).click();
    }
}
async function unselectAllRecords() {
    if (isSmall()) {
        const cells = queryAll("tbody tr.o_data_row.o_data_row_selected[data-id]");
        for (const cell of cells) {
            await longPress(cell);
        }
    } else {
        await contains(`thead .o_list_record_selector input`).click();
    }
}

async function selectMany2xItem(fieldName, value) {
    await contains(`.o_field_cell:has(>.o_field_widget[name="${fieldName}"])`).click();
    if (isSmall()) {
        await contains(`.o_selected_row .o_field_widget[name="${fieldName}"] input`).click();
        await contains(`.o_dialog .o_kanban_record:contains(${value})`).click();
    } else {
        await selectFieldDropdownItem(fieldName, value);
    }
}

async function toggleMultiCurrencyPopover(el) {
    if (isSmall()) {
        await contains(el).click();
    } else {
        await contains(el).hover();
    }
}

test(`simple readonly list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
    });

    expect(`th:not(.o_list_record_selector)`).toHaveCount(2, {
        message: "should have 1 th for checkbox (desktop only), 2 th for columns",
    });
    expect(`td:contains(gnap)`).toHaveCount(1, { message: "should contain gnap" });
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
    expect(`th.o_column_sortable`).toHaveCount(2, { message: "should have 2 sortable column" });
    expect(`thead th:not(.o_list_record_selector):eq(1) .o_list_number_th`).toHaveCount(1, {
        message: "header cells of integer fields should have o_list_number_th class",
    });
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(1)`).toHaveStyle(
        { "text-align": "right" },
        { message: "integer cells should be right aligned" }
    );
    expect(`.o_list_button_add`).toBeVisible();
    expect(`.o_form_button_save`).not.toHaveCount();
    expect(`.o_form_button_cancel`).not.toHaveCount();
});

test.tags("desktop");
test(`select record range with shift click`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
    });
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("1\nselected");
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(1);

    // shift click the 4th record to have 0-1-2-3 toggled
    await contains(`.o_data_row .o_list_record_selector input:eq(3)`).click({ shiftKey: true });
    expect(`.o_selection_box`).toHaveText("4\nselected");
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(4);

    // shift click the 3rd record to untoggle 2-3
    await contains(`.o_data_row .o_list_record_selector input:eq(2)`).click({ shiftKey: true });
    expect(`.o_selection_box`).toHaveText("2\nselected");
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(2);

    // shift click the 1st record to untoggle 0-1
    await contains(`.o_data_row .o_list_record_selector input:eq(0)`).click({ shiftKey: true });
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(0);
});

test.tags("desktop");
test(`select record range with shift+space`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
    });

    // Go to the first checkbox and check it
    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeFocused();

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeChecked();

    // Go to the fourth checkbox and shift+space
    await press("ArrowDown");
    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeFocused();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).not.toBeChecked();

    await press(["shift", "space"]);
    await animationFrame();
    // focus is on the input and not in the td cell
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeFocused();

    // Check that all checkbox is checked
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(2) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeChecked();
});

test.tags("desktop");
test(`expand range of checkbox with shift+arrow`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
    });

    // Go to the first checkbox and check it
    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeFocused();

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeChecked();

    // expand the checkbox with arrowdown
    await press(["shift", "ArrowDown"]);
    await press(["shift", "ArrowDown"]);
    await press(["shift", "ArrowDown"]);
    await press(["shift", "ArrowUp"]);
    await animationFrame();
    expect(`.o_data_row:eq(2) .o_list_record_selector input`).toBeFocused();
    expect(`.o_data_row:eq(2) .o_list_record_selector input`).toBeChecked();

    // Check that the three checkbox are checked
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(2) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeChecked();
});

test.tags("desktop");
test(`multiple interactions to change the range of checked boxes`, async () => {
    for (let i = 0; i < 5; i++) {
        Foo._records.push({ id: 5 + i, bar: true, foo: "foo" + i });
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
    });

    await press("down");
    await animationFrame();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).not.toBeFocused();

    await keyDown("shift");
    await press("down");
    await animationFrame();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeFocused();

    await press("down");
    await press("down");
    await press("down");
    await press("up");
    await keyUp("shift");
    await press("down");
    await press("down");
    await press(["shift", "down"]);
    await animationFrame();

    await contains(`.o_data_row:eq(7) .o_list_record_selector .o-checkbox`).click();
    await press(["shift", "down"]);
    await animationFrame();

    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(2) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).not.toBeChecked();
    expect(`.o_data_row:eq(4) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(5) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(6) .o_list_record_selector input`).not.toBeChecked();
    expect(`.o_data_row:eq(7) .o_list_record_selector input`).toBeChecked();
    expect(`.o_data_row:eq(8) .o_list_record_selector input`).toBeChecked();
});

test(`list with class and style attributes`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list class="myClass" style="border: 1px solid red;">
                <field name="foo"/>
            </list>
        `,
    });
    expect(
        `.o_view_controller[style*='border: 1px solid red;'], .o_view_controller [style*='border: 1px solid red;']`
    ).toHaveCount(0, { message: "style attribute should not be copied" });
    expect(`.o_view_controller.o_list_view.myClass`).toHaveCount(1, {
        message: "class attribute should be passed to the view controller",
    });
    expect(`.myClass`).toHaveCount(1, {
        message: "class attribute should ONLY be passed to the view controller",
    });
});

test(`list with integer field with human_readable option`, async () => {
    Foo._records[0].int_field = 5 * 1000 * 1000;
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="int_field" options="{'human_readable': true}"/>
            </list>`,
    });

    expect(queryAllTexts(".o_data_cell")).toEqual(["5M", "9", "17", "-4"]);
    expect(".o_field_widget").toHaveCount(0);
});

test(`list with create="0"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list create="0"><field name="foo"/></list>`,
    });
    expect(`.o_list_button_add`).toHaveCount(0, { message: "should not have the 'Create' button" });
});

test.tags("desktop");
test(`searchbar in listview doesn't take focus after unselected all items`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });
    expect(`.o_searchview_input`).toBeFocused({
        message: "The search input should be have the focus",
    });

    await contains(`tbody .o_data_row:eq(0) input[type="checkbox"]`).click();
    await contains(`tbody input[type="checkbox"]:checked`).click();
    expect(`.o_searchview_input`).not.toBeFocused({
        message: "The search input shouldn't have the focus",
    });
});

test.tags("desktop");
test(`basic list view and command palette`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });

    await press(["control", "k"]);
    await animationFrame();
    expect(queryAllTexts(`.o_command_hotkey`)).toEqual([
        "New\nALT + C",
        "Actions\nALT + U",
        "Search...\nALT + Q",
        "Toggle search panel\nALT + SHIFT + Q",
    ]);
});

test(`list with delete="0"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list delete="0"><field name="foo"/></list>`,
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4, { message: "should have 4 records" });

    await clickRecordSelector();
    await toggleActionMenu();
    expect(`.o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts(`.o-dropdown-item`)).toEqual(["Export", "Duplicate"]);
});

test.tags("desktop");
test(`editable list with edit="0"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" edit="0"><field name="foo"/></list>`,
        selectRecord(resId, options) {
            expect.step(`switch to form - resId: ${resId} activeIds: ${options.activeIds}`);
        },
    });
    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4);

    await contains(`.o_data_cell`).click();
    expect(`tbody tr.o_selected_row`).toHaveCount(0, { message: "should not have editable row" });
    expect.verifySteps(["switch to form - resId: 1 activeIds: 1,2,3,4"]);
});

test.tags("desktop");
test(`[Offline] editable list (create)`, async () => {
    expect.errors(2); // 2x ConnectionLostError
    onRpc("web_save_offline", () => expect.step(`web_save_offline`));
    Foo._views = {
        "list,false": `<list editable="top"><field name="foo"/></list>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4);
    expect(queryAllTexts(".o_data_cell")).toEqual(["yop", "blip", "gnap", "blip"]);

    await contains(`.o_list_button_add`).click();
    expect(`tbody tr.o_selected_row`).toHaveCount(1, { message: "should have editable row" });
    await contains(`.o_list_renderer`).click();

    await setOffline(true);

    expect("button.o_list_button_add").not.toHaveClass("o_disabled_offline");
    await contains(`.o_list_button_add`).click();

    expect(`tbody tr.o_selected_row`).toHaveCount(1, { message: "should have editable row" });
    await contains(`.o_field_widget[name=foo] input`).edit("Offline");

    await contains(`.o_control_panel`).click();
    expect(queryAllTexts(".o_data_cell")).toEqual(["Offline", "yop", "blip", "gnap", "blip"]);

    // The edited record will be save the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts(`.o-dropdown--menu .o_offline_systray_content div`)).toEqual([
        "ACTION 1",
        "Record",
        "Created",
        "",
    ]);

    expect.verifyErrors([
        `Error: Connection to "/web/dataset/call_kw/foo/onchange" couldn't be established or was interrupted`,
        `Error: Connection to "/web/dataset/call_kw/foo/onchange" couldn't be established or was interrupted`,
    ]);
    expect.verifySteps([
        "offline: /web/dataset/call_kw/foo/onchange",
        "offline: /web/dataset/call_kw/foo/web_save",
        "offline: /web/dataset/call_kw/foo/onchange",
    ]);

    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps(["web_save_offline"]);
});

test.tags("desktop");
test(`[Offline] editable list (edit)`, async () => {
    onRpc("web_save_offline", () => expect.step(`web_save_offline`));
    Foo._views = {
        "list,false": `<list editable="top"><field name="foo"/></list>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4);
    expect(queryAllTexts(".o_data_cell")).toEqual(["yop", "blip", "gnap", "blip"]);

    await contains(`.o_data_cell`).click();
    expect(`tbody tr.o_selected_row`).toHaveCount(1, { message: "should have editable row" });

    await setOffline(true);
    await contains(`.o_data_cell`).click();
    expect(`tbody tr.o_selected_row`).toHaveCount(1, { message: "should have editable row" });

    await contains(`.o_field_widget[name='foo'] input`).edit("Offline");
    await contains(`.o_control_panel`).click();
    expect(queryAllTexts(".o_data_cell")).toEqual(["Offline", "blip", "gnap", "blip"]);

    // The edited record will be save the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts(`.o-dropdown--menu .o_offline_systray_content div`)).toEqual([
        "ACTION 1",
        "Record",
        "Edited",
        "",
    ]);

    expect.verifySteps(["offline: /web/dataset/call_kw/foo/web_save"]);

    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps(["web_save_offline"]);
});

test.tags("desktop");
test(`[Offline] edited row isn't saved offline when clicking on an action button`, async () => {
    expect.errors(1);
    let offline = false;
    onRpc("/*", () => {
        if (offline) {
            return new Response("", { status: 502 });
        }
    });
    onRpc("web_save", ({ args }) => {
        expect.step(["web_save", args[1]]);
    });
    onRpc("web_save_offline", () => {
        expect.step("web_save_offline");
    });
    onRpc("foo", "do_something", () => {
        expect.step("do_something");
        return false;
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <button name="do_something" type="object" string="Do something" class="do_something"/>
            </list>`,
    });

    await contains(`.o_data_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("changed", { confirm: false });

    offline = true;
    await contains(`.o_selected_row .do_something`).click();
    await animationFrame();
    expect.verifyErrors([/Connection to .* couldn't be established/]);

    offline = false;
    await runAllTimers(); // execute checkConnection
    await contains(`.o_selected_row .do_something`).click();
    await expect.waitForSteps([["web_save", { foo: "changed" }], "do_something"]);
});

test.tags("desktop");
test(`[Offline] editable list (edit): the skipped onchange is made when replaying the save`, async () => {
    onRpc("web_save_offline", ({ kwargs }) => {
        expect.step(`web_save_offline ${kwargs.onchange_fields}`);
    });
    Foo._onChanges = {
        foo(record) {
            if (record.foo === "Offline") {
                record.int_field = 7;
            }
        },
    };
    Foo._views = {
        "list,false": `<list editable="top"><field name="foo" on_change="1"/><field name="int_field"/></list>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    await contains(`.o_data_cell`).click();
    await setOffline(true);
    await contains(`.o_field_widget[name='foo'] input`).edit("Offline");
    await contains(`.o_control_panel`).click();
    expect.verifySteps([
        "offline: /web/dataset/call_kw/foo/onchange",
        "offline: /web/dataset/call_kw/foo/web_save",
    ]);

    await setOffline(false);
    await expect.waitForSteps(["web_save_offline foo"]);
    await animationFrame();
    expect(MockServer.env["foo"].find((record) => record.foo === "Offline").int_field).toBe(7);
});

test(`[Offline] disable new button if not previously visited`, async () => {
    Foo._views = {
        "list,false": `<list><field name="foo"/></list>`,
        "form,false": `<form><field name="foo"/></form>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    await setOffline(true);

    expect("button.o_list_button_add").toHaveClass("o_disabled_offline");
});

test(`[Offline] create record when offline`, async () => {
    expect.errors(4); // 4x ConnectionLostError
    onRpc("web_save_offline", () => expect.step(`web_save_offline`));
    Foo._views = {
        "list,false": `<list><field name="foo"/></list>`,
        "form,false": `<form><field name="foo"/></form>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`tbody tr`).toHaveCount(4);

    // Put in cache the on_change
    await contains(`button.o_list_button_add`).click();
    await contains(`.o_back_button`).click();

    await setOffline(true);
    expect("button.o_list_button_add").not.toHaveClass("o_disabled_offline");

    //Open the new record offline
    await contains(`button.o_list_button_add`).click();
    await contains(`.o_field_widget[name='foo'] input`).edit("test");
    //Go Back to the list, this will save the record
    await contains(`.o_back_button`).click();

    // The edited record will be save the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "ACTION 1",
        "Record",
        "Created",
        "",
    ]);

    expect.verifyErrors([
        `Error: Connection to "/web/dataset/call_kw/foo/onchange" couldn't be established or was interrupted`,
        `Error: Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established or was interrupted`,
    ]);

    // Open the created record !
    await contains(`.o_offline_systray_content .o-dropdown-item`).click();
    await animationFrame();
    expect(`.o_field_widget[name='foo'] input`).toHaveValue("test");

    //Came back to the list
    await getService("action").doAction(1);
    await animationFrame();
    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/onchange" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
    ]);

    // go online and save the record.
    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps([
        "offline: /web/dataset/call_kw/foo/onchange",
        "offline: /web/dataset/call_kw/foo/web_save",
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "offline: /web/dataset/call_kw/foo/onchange",
        "offline: /web/dataset/call_kw/foo/web_save",
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "web_save_offline",
    ]);
    //The current view is not updated when the offline is sync.
    //In this case we don't see the newly created record, until the view is reloaded.
    expect(`tbody tr`).toHaveCount(4, { message: "The new record is not showed in the list." });

    //Reload the view
    //The offline create record is there
    await getService("action").doAction(1);
    expect(`tbody tr`).toHaveCount(5);
});

test(`[Offline] edit record when offline`, async () => {
    expect.errors(6); // 6x ConnectionLostError
    onRpc("web_save_offline", () => expect.step(`web_save_offline`));
    Foo._views = {
        "list,false": `<list><field name="foo"/></list>`,
        "form,false": `<form><field name="foo"/></form>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);

    // Put in cache the on_change
    await contains(".o_data_cell").click();
    expect(`.o_field_widget[name='foo'] input`).toHaveValue("yop");
    await contains(`.o_back_button`).click();

    await setOffline(true);

    //Open the record offline
    await contains(".o_data_cell").click();
    await contains(`.o_field_widget[name='foo'] input`).edit("test");
    //Go Back to the list, this will save the record
    await contains(`.o_back_button`).click();

    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/web_read" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
    ]);

    // The edited record will be save the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "ACTION 1",
        "foo,1",
        "Edited",
        "",
    ]);

    // Open the created record from the Offline Dropdown!
    await contains(`.o_offline_systray_content .o-dropdown-item`).click();
    await animationFrame();
    expect(`.o_field_widget[name='foo'] input`).toHaveValue("test");
    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/web_read" couldn't be established`,
    ]);

    //Came back to the list
    await getService("action").doAction(1);

    // Open the create record from the List
    await contains(".o_data_cell").click();
    expect(`.o_field_widget[name='foo'] input`).toHaveValue("test");
    await contains(`.o_back_button`).click();
    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_read" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
    ]);

    // go online and save the record.
    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps([
        "offline: /web/dataset/call_kw/foo/web_read",
        "offline: /web/dataset/call_kw/foo/web_save",
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "offline: /web/dataset/call_kw/foo/web_read",
        "offline: /web/dataset/call_kw/foo/web_save",
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "offline: /web/dataset/call_kw/foo/web_read",
        "offline: /web/dataset/call_kw/foo/web_save",
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "web_save_offline",
    ]);
    //The current view is not updated when the offline is sync.
    //In this case we don't see the newly created record, until the view is reloaded.
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);

    //Reload the view
    //The offline create record is there
    await getService("action").doAction(1);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["test", "blip", "gnap", "blip"]);
});

test.tags("desktop");
test(`[Offline] list with priority widget`, async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    Foo._fields.priority = fields.Selection({
        selection: [
            [0, "Not Prioritary"],
            [1, "Prioritary"],
        ],
        default: 0,
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="priority" widget="priority"/>
                <field name="foo"/>
            </list>`,
    });

    expect(".o_field_widget[name=priority] .o_priority_star").not.toHaveClass("o_disabled");

    await setOffline(true);
    expect(".o_field_widget[name=priority] .o_priority_star").not.toHaveClass("o_disabled");

    await setOffline(false);
    expect(".o_field_widget[name=priority] .o_priority_star").not.toHaveClass("o_disabled");
});

test.tags("desktop");
test(`[Offline] disable unavailable records when offline`, async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    patchWithCleanup(OfflinePlugin.prototype, {
        isAvailableOffline(actionId, viewType, resId) {
            if (actionId === 234 && viewType === "form") {
                return [2, 3].includes(resId);
            }
            return actionId === 123;
        },
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        config: { actionId: 234 },
    });

    expect(".o_data_row").toHaveCount(4);

    await setOffline(true);
    expect(".o_data_row").toHaveCount(4);
    expect(".o_data_row:eq(0)").toHaveClass("o_disabled_offline");
    expect(".o_data_row:eq(1)").not.toHaveClass("o_disabled_offline");
    expect(".o_data_row:eq(2)").not.toHaveClass("o_disabled_offline");
    expect(".o_data_row:eq(3)").toHaveClass("o_disabled_offline");
});

test(`non-editable list with open_form_view`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list open_form_view="1"><field name="foo"/></list>`,
    });
    expect(".o_optional_columns").toHaveCount(0);
    expect(`td.o_list_record_open_form_view`).toHaveCount(0, {
        message: "button to open form view should not be present on non-editable list",
    });
});

test.tags("desktop");
test(`editable list with open_form_view not set`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    expect(`td.o_list_record_open_form_view`).toHaveCount(0, {
        message: "button to open form view should not be present",
    });
});

test.tags("desktop");
test(`editable list with open_form_view`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" open_form_view="1"><field name="foo"/></list>`,
        selectRecord(resId, options) {
            expect.step(`switch to form - resId: ${resId} activeIds: ${options.activeIds}`);
        },
    });
    expect(".o_optional_columns").toHaveCount(0);
    expect(`td.o_list_record_open_form_view`).toHaveCount(4, {
        message: "button to open form view should be present on each rows",
    });

    await contains(`td.o_list_record_open_form_view`).click();
    expect.verifySteps(["switch to form - resId: 1 activeIds: 1,2,3,4"]);
});

test.tags("desktop");
test(`editable list with open_form_view in debug`, async () => {
    serverState.debug = "1";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" open_form_view="1"><field name="foo"/></list>`,
    });
    expect(".o_optional_columns").toHaveCount(0);
    expect(`td.o_list_record_open_form_view`).toHaveCount(4, {
        message: "button to open form view should be present on each rows",
    });
});

test.tags("desktop");
test(`editable list without open_form_view in debug`, async () => {
    patchWithCleanup(localStorage, {
        getItem(key) {
            const value = super.getItem(...arguments);
            if (key.startsWith("debug_open_view")) {
                expect.step(["getItem", key, value]);
            }
            return value;
        },
        setItem(key, value) {
            if (key.startsWith("debug_open_view")) {
                expect.step(["setItem", key, value]);
            }
            super.setItem(...arguments);
        },
    });
    serverState.debug = "1";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        viewId: 1,
        selectRecord(resId, options) {
            expect.step(`switch to form - resId: ${resId} activeIds: ${options.activeIds}`);
        },
    });
    const localStorageKey = "debug_open_view,foo,list,1,foo";
    expect.verifySteps([["getItem", localStorageKey, null]]);
    expect(`td.o_list_record_open_form_view`).toHaveCount(0);
    expect(".o_optional_columns").toHaveCount(1);
    await contains(".o_optional_columns button").click();
    expect(".o-dropdown-item:contains('View Button')").toHaveCount(1);
    await contains(".o-dropdown-item:contains('View Button')").click();
    expect.verifySteps([
        ["setItem", localStorageKey, true],
        ["getItem", localStorageKey, "true"],
    ]);

    expect(`td.o_list_record_open_form_view`).toHaveCount(4, {
        message: "button to open form view should be present on each rows",
    });

    await contains(`td.o_list_record_open_form_view`).click();
    expect.verifySteps(["switch to form - resId: 1 activeIds: 1,2,3,4"]);

    await contains(".o_optional_columns button").click();
    await contains(".o-dropdown-item:contains('View Button')").click();
    expect.verifySteps([
        ["setItem", localStorageKey, false],
        ["getItem", localStorageKey, "false"],
    ]);
    expect(`td.o_list_record_open_form_view`).toHaveCount(0, {
        message: "button to open form view should no longer be present",
    });
});

test(`non-editable list in debug`, async () => {
    serverState.debug = "1";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });
    expect(".o_optional_columns").toHaveCount(0);
});

test(`editable readonly list with open_form_view`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });
    Foo._records.push({ id: 5, bar: true, foo: "xxx" }, { id: 6, bar: true, foo: "yyy" });
    Foo._records[0].foo_o2m = [5, 6];

    await mountView({
        resModel: "foo",
        type: "form",
        resId: 1,
        arch: `
            <form>
                <sheet>
                    <field name="foo_o2m" readonly="1">
                        <list editable="top" open_form_view="1">
                            <field name="foo"/>
                            <field name="bar"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
    });
    expect(`td.o_list_record_open_form_view`).toHaveCount(2, {
        message: "button to open form view should be present on each rows",
    });
});

test(`export feature in list for users not in base.group_allow_export`, async () => {
    onRpc("has_group", ({ args }) => args[1] !== "base.group_allow_export");
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(4);
    expect(`div.o_control_panel .o_cp_buttons .o_list_export_xlsx`).toHaveCount(0);

    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    expect(queryAllTexts(`.o-dropdown--menu .o_menu_item`)).toEqual(["Duplicate", "Delete"], {
        message: "action menu should not contain the Export button",
    });
});

test(`list with export button`, async () => {
    onRpc("has_group", ({ args }) => args[1] === "base.group_allow_export");
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);

    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    expect(queryAllTexts(`.o-dropdown--menu .o_menu_item`)).toEqual(
        ["Export", "Duplicate", "Delete"],
        { message: "action menu should have Export button" }
    );
    expect(`[data-icon='download']`).toHaveCount(1);
});

test(`Direct export button invisible`, async () => {
    onRpc("has_group", ({ args }) => args[1] === "base.group_allow_export");
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list export_xlsx="0"><field name="foo"/></list>`,
    });
    expect(`.o_list_export_xlsx`).toHaveCount(0);
});

test(`list view with adjacent buttons`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <button name="a" type="object" icon="directions_car"/>
                <field name="foo"/>
                <button name="x" type="object" icon="star" icon_class="oi-filled"/>
                <button name="y" type="object" icon="refresh"/>
                <button name="z" type="object" icon="priority_high"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "adjacent buttons in the arch must be grouped in a single column",
    });
    expect(`.o_data_row:eq(0) td.o_list_button`).toHaveCount(2);
});

test(`list view with adjacent buttons and invisible field and button`, async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <button name="a" type="object" icon="directions_car"/>
                <field name="foo" column_invisible="1"/>
                <!--Here the column_invisible=1 is used to simulate a group on the case that the user
                    don't have the rights to see the button.-->
                <button name="b" type="object" icon="directions_car" column_invisible="1"/>
                <button name="x" type="object" icon="star" icon_class="oi-filled"/>
                <button name="y" type="object" icon="refresh"/>
                <button name="z" type="object" icon="priority_high"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2, {
        message: "adjacent buttons in the arch must be grouped in a single column",
    });
    expect(`tr:first-child button`).toHaveCount(4, { message: "Only 4 buttons should be visible" });
    expect(`.o_data_row:first-child td.o_list_button`).toHaveCount(2);
});

test(`list view with adjacent buttons and invisible field (modifier)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <button name="a" type="object" icon="directions_car"/>
                <field name="foo" invisible="foo == 'blip'"/>
                <button name="x" type="object" icon="star" icon_class="oi-filled"/>
                <button name="y" type="object" icon="refresh"/>
                <button name="z" type="object" icon="priority_high"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "adjacent buttons in the arch must be grouped in a single column",
    });
    expect(`.o_data_row:eq(0) td.o_list_button`).toHaveCount(2);
});

test(`list view with adjacent buttons and optional field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <button name="a" type="object" icon="directions_car"/>
                <field name="foo" optional="hide"/>
                <button name="x" type="object" icon="star" icon_class="oi-filled"/>
                <button name="y" type="object" icon="refresh"/>
                <button name="z" type="object" icon="priority_high"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "adjacent buttons in the arch must be grouped in a single column",
    });
    expect(`.o_data_row:eq(0) td.o_list_button`).toHaveCount(2);
});

test(`wait the view reload before closing the dialog (save)`, async () => {
    let searchReadDef;
    onRpc("web_search_read", () => searchReadDef?.promise);
    Foo._views = {
        form: `<form><field name="foo"/></form>`,
    };
    onRpc("/web/dataset/call_button/foo/a", () => ({
        type: "ir.actions.act_window",
        name: "Archive Action",
        res_model: "foo",
        res_id: 1,
        view_mode: "form",
        target: "new",
        views: [[false, "form"]],
    }));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <button name="a" type="object" icon="directions_car"/>
            </list>
        `,
    });
    searchReadDef = Promise.withResolvers();
    await contains(`tbody .o_list_button button:eq(0)`).click();
    expect(`.o_dialog`).toHaveCount(1);
    await contains(`.o_form_renderer .o_field_widget[name='foo'] input`).edit("plop");
    await contains(`.o_dialog .o_form_button_save`).click();

    await animationFrame(); // not needed but to be sure that the dialog is not closed.
    expect(`.o_dialog`).toHaveCount(1);
    searchReadDef.resolve();

    await animationFrame();
    expect(`.o_dialog`).toHaveCount(0);
    expect(`tbody .o_list_char:eq(0)`).toHaveText("plop");
});

test(`wait the view reload before closing the dialog (cancel)`, async () => {
    let searchReadDef;
    onRpc("web_search_read", () => searchReadDef?.promise);
    Foo._views = {
        form: `<form><field name="foo"/></form>`,
    };
    onRpc("/web/dataset/call_button/foo/a", () => ({
        type: "ir.actions.act_window",
        name: "Archive Action",
        res_model: "foo",
        res_id: 1,
        view_mode: "form",
        target: "new",
        views: [[false, "form"]],
    }));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <button name="a" type="object" icon="directions_car"/>
            </list>
        `,
    });
    searchReadDef = Promise.withResolvers();
    await contains(`tbody .o_list_button button:eq(0)`).click();
    expect(`.o_dialog`).toHaveCount(1);
    await contains(`.o_form_renderer .o_field_widget[name='foo'] input`).edit("plop");
    await contains(`.o_dialog .o_form_button_cancel`).click();

    await animationFrame(); // not needed but to be sure that the dialog is not closed.
    expect(`.o_dialog`).toHaveCount(1);
    searchReadDef.resolve();

    await animationFrame();
    expect(`.o_dialog`).toHaveCount(0);
    expect(`tbody .o_list_char:eq(0)`).toHaveText("yop");
});

test(`list view with adjacent buttons with invisible modifier`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <button name="x" type="object" icon="star" icon_class="oi-filled" invisible="foo == 'blip'"/>
                <button name="y" type="object" icon="refresh" invisible="foo == 'yop'"/>
                <button name="z" type="object" icon="priority_high" invisible="foo == 'gnap'"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2, {
        message: "adjacent buttons in the arch must be grouped in a single column",
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row td.o_list_button`).toHaveCount(4);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "", "blip", "", "gnap", "", "blip", ""]);
    expect(`td button i[data-icon='star'].oi-filled`).toHaveCount(2);
    expect(`td button i[data-icon='refresh']`).toHaveCount(3);
    expect(`td button i[data-icon='priority_high']`).toHaveCount(3);
});

test(`list view with adjacent buttons with width attribute`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <button icon="play_arrow"/>
                <button icon="favorite" icon_class="oi-filled" width="25px"/>
                <button icon="settings" icon_class="oi-filled"/>
                <button icon="format_list_bulleted"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(4, {
        message: "adjacent buttons with no width in the arch must be grouped in a single column",
    });
    expect(
        ".o_data_row td:not(.o_list_record_selector):eq(1) [data-icon='play_arrow']"
    ).toHaveCount(1);
    expect(".o_data_row td:not(.o_list_record_selector):eq(2) [data-icon='favorite']").toHaveCount(
        1
    );
    expect(".o_data_row td:not(.o_list_record_selector):eq(3) [data-icon='settings']").toHaveCount(
        1
    );
    expect(
        ".o_data_row td:not(.o_list_record_selector):eq(3) [data-icon='format_list_bulleted']"
    ).toHaveCount(1);
});

test(`list view with icon buttons`, async () => {
    Foo._records.splice(1);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <button name="x" type="object" icon="emergency"/>
                <button name="x" type="object" icon="star" icon_class="oi-filled" class="o_yeah"/>
                <button name="x" type="object" icon="refresh" string="Refresh" class="o_yeah"/>
                <button name="x" type="object" icon="priority_high" string="Danger" class="o_yeah btn-danger"/>
            </list>
        `,
    });
    expect(`button.btn.btn-link i[data-icon='emergency']`).toHaveCount(1);
    expect(`button.btn.btn-link.o_yeah i[data-icon='star'].oi-filled`).toHaveCount(1);
    expect(`button.btn.btn-link.o_yeah:contains(Refresh) i[data-icon='refresh']`).toHaveCount(1);
    expect(
        `button.btn.btn-danger.o_yeah:contains(Danger) i[data-icon='priority_high']`
    ).toHaveCount(1);
    expect(`button.btn.btn-link.btn-danger`).toHaveCount(0);
});

test(`list view with disabled button`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <button name="a" icon="coffee"/>
                <button name="b" icon="directions_car" disabled="disabled"/>
            </list>
        `,
    });
    expect(queryAll(`button[name='a']`).every((btn) => !btn.disabled)).toBe(true);
    expect(queryAll(`button[name='b']`).every((btn) => btn.disabled)).toBe(true);
});

test.tags("desktop");
test(`list view: action button in controlPanel basic rendering on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="x" type="object" class="plaf" string="plaf"/>
                    <button name="y" type="object" class="plouf" string="plouf" invisible="not context.get('bim')"/>
                </header>
                <field name="foo"/>
            </list>
        `,
    });
    expect(`.o_control_panel_actions button[name=x]`).toHaveCount(0);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    expect(`.o_control_panel_actions button[name="y"]`).toHaveCount(0);

    await contains(`.o_data_row .o_list_record_selector input[type="checkbox"]`).click();
    expect(`.o_control_panel_actions button[name=x]`).toHaveCount(1);
    expect(`.o_control_panel_actions button[name=x]`).toHaveClass("btn btn-secondary plaf");
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(queryFirst(`.o_control_panel_actions button[name=x]`).previousElementSibling).toBe(
        queryFirst(`.o_control_panel_actions .o_selection_box`)
    );
    expect(`.o_control_panel_actions button[name=y]`).toHaveCount(0);

    await contains(`.o_data_row .o_list_record_selector input[type="checkbox"]`).click();
    expect(`.o_control_panel_actions button[name=x]`).toHaveCount(0);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    expect(`.o_control_panel_actions button[name="y"]`).toHaveCount(0);
});

test.tags("mobile");
test(`list view: action button in controlPanel basic rendering on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="x" type="object" class="plaf" string="plaf"/>
                    <button name="y" type="object" class="plouf" string="plouf" invisible="not context.get('bim')"/>
                </header>
                <field name="foo"/>
            </list>
        `,
    });
    expect(`.o_control_panel_actions > *`).toHaveCount(0);
    await contains(".o_cp_action_menus [data-icon='more_vert']").click();
    expect(queryAllTexts(`.o-dropdown--menu .o-dropdown-item`)).toEqual(["Export"]);
    await clickRecordSelector();
    await contains(".o_cp_action_menus [data-icon='more_vert']").click();
    expect(queryAllTexts(`.o-dropdown--menu .o-dropdown-item`)).toEqual([
        "plaf",
        "Export",
        "Duplicate",
        "Delete",
    ]);
    await clickRecordSelector();
    await contains(".o_cp_action_menus [data-icon='more_vert']").click();
    expect(queryAllTexts(`.o-dropdown--menu .o-dropdown-item`)).toEqual(["Export"]);
});

test.tags("desktop");
test(`list view: action button in controlPanel with display='always' on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
        <list>
            <header>
                <button name="display" type="object" class="display" string="display" display="always"/>
                <button name="display" type="object" class="display_invisible" string="invisible 1" display="always" invisible="1"/>
                <button name="display" type="object" class="display_invisible" string="invisible context" display="always" invisible="context.get('a')"/>
                <button name="default-selection" type="object" class="default-selection" string="default-selection"/>
            </header>
            <field name="foo"/>
        </list>
    `,
        context: {
            a: true,
        },
    });
    expect(
        queryAllTexts(`div.o_control_panel_breadcrumbs button, div.o_control_panel_actions button`)
    ).toEqual([
        "New",
        "display",
        "", // magnifying glass btn
        "", // cog dropdown
    ]);

    await contains(`.o_data_row .o_list_record_selector input[type="checkbox"]`).click();
    expect(
        queryAllTexts(`div.o_control_panel_breadcrumbs button, div.o_control_panel_actions button`)
    ).toEqual(["New", "display", "" /* unselect all btn */, "default-selection"]);

    await contains(`.o_data_row .o_list_record_selector input[type="checkbox"]`).click();
    expect(
        queryAllTexts(`div.o_control_panel_breadcrumbs button, div.o_control_panel_actions button`)
    ).toEqual([
        "New",
        "display",
        "", // magnifying glass btn
        "", // cog dropdown
    ]);
});

test.tags("mobile");
test(`list view: action button in controlPanel with display='always' on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
        <list>
            <header>
                <button name="display" type="object" class="display" string="display" display="always"/>
                <button name="display" type="object" class="display_invisible" string="invisible 1" display="always" invisible="1"/>
                <button name="display" type="object" class="display_invisible" string="invisible context" display="always" invisible="context.get('a')"/>
                <button name="default-selection" type="object" class="default-selection" string="default-selection"/>
            </header>
            <field name="foo"/>
        </list>
    `,
        context: {
            a: true,
        },
    });
    expect(
        queryAllTexts(`div.o_control_panel_breadcrumbs button, div.o_control_panel_actions button`)
    ).toEqual([
        "New",
        "display",
        "", // the caret of the split button
    ]);

    await clickRecordSelector();
    await contains(".o_cp_action_menus [data-icon='more_vert']").click();
    expect(queryAllTexts(`.o-dropdown--menu .o-dropdown-item`)).toEqual([
        "",
        "default-selection",
        "Export",
        "Duplicate",
        "Delete",
    ]);

    await clickRecordSelector();
    expect(
        queryAllTexts(`div.o_control_panel_breadcrumbs button, div.o_control_panel_actions button`)
    ).toEqual([
        "New",
        "display",
        "", // the caret of the split button
    ]);
});

test(`list view: give a context dependent on the current context to a header button`, async () => {
    mockService("action", {
        doActionButton(action) {
            expect.step("doActionButton");
            expect(action.buttonContext).toEqual({
                active_domain: [],
                active_ids: [],
                active_model: "foo",
                b: "yop",
            });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="toDo" type="object" string="toDo" display="always" context="{'b': context.get('a')}"/>
                </header>
                <field name="foo"/>
            </list>
        `,
        context: {
            a: "yop",
        },
    });
    if (isSmall()) {
        await contains(".btn.dropdown-toggle").click();
    }
    await contains(`button[name=toDo]`).click();
    expect.verifySteps(["doActionButton"]);
});

test(`list view: action button executes action on click: buttons are disabled and re-enabled`, async () => {
    const executeActionDef = Promise.withResolvers();
    mockService("action", {
        async doActionButton() {
            await executeActionDef?.promise;
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="x" type="object" class="plaf" string="plaf"/>
                </header>
                <field name="foo"/>
            </list>
        `,
    });
    await clickRecordSelector();
    const cpButtons = queryAll`div.o_control_panel_breadcrumbs button, div.o_control_panel_actions button`;
    expect(cpButtons.every((btn) => !btn.disabled)).toBe(true);

    await clickControlPanelAction("x");
    expect(cpButtons.every((btn) => btn.disabled)).toBe(true);

    executeActionDef.resolve();
    await animationFrame();
    expect(cpButtons.every((btn) => !btn.disabled)).toBe(true);
});

test(`list view: buttons handler is called once on double click`, async () => {
    const executeActionDef = Promise.withResolvers();
    mockService("action", {
        async doActionButton() {
            expect.step("execute_action");
            await executeActionDef?.promise;
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <button name="x" type="object" class="do_something" string="Do Something"/>
            </list>
        `,
    });
    await contains(`tbody .o_list_button button:eq(0)`).click();
    expect(`tbody .o_list_button button:eq(0)`).toHaveProperty("disabled", true);

    executeActionDef.resolve();
    await animationFrame();
    expect(`tbody .o_list_button button:eq(0)`).toHaveProperty("disabled", false);
    expect.verifySteps(["execute_action"]);
});

test(`list view: click on an action button saves the record before executing the action`, async () => {
    onRpc("/web/dataset/call_button/*", () => true);
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <button name="toDo" type="object" class="do_something" string="Do Something"/>
            </list>
        `,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_row [name='foo'] input`).edit("plop", { confirm: false });
    expect(`.o_data_row [name='foo'] input`).toHaveValue("plop");

    await contains(`.o_data_row button`).click();
    expect(queryFirst(`.o_data_row [name='foo']`)).toHaveText("plop");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "web_save",
        "toDo",
        "web_search_read",
    ]);
});

test(`list view: action button executes action on click: correct parameters`, async () => {
    mockService("action", {
        async doActionButton(params) {
            expect.step("doActionButton");

            const { buttonContext, context, name, resModel, resIds, type } = params;
            // Action's own properties
            expect(name).toBe("x");
            expect(type).toBe("object");

            // The action's execution context
            expect(buttonContext).toEqual({
                active_domain: [],
                // active_id: 1, //FGE TODO
                active_ids: [1],
                active_model: "foo",
                plouf: "plif",
            });

            expect(resModel).toBe("foo");
            expect([...resIds]).toEqual([1]);
            expect(context).toEqual({
                lang: "en",
                paf: "pif",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
            });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                        <button name="x" type="object" class="plaf" string="plaf" context="{'plouf': 'plif'}"/>
                </header>
                <field name="foo"/>
            </list>
        `,
        context: {
            paf: "pif",
        },
    });
    await clickRecordSelector();
    await clickControlPanelAction("x");
    expect.verifySteps(["doActionButton"]);
});

test(`list view: action button executes action on click with domain selected: correct parameters`, async () => {
    mockService("action", {
        async doActionButton(params) {
            expect.step("doActionButton");

            const { buttonContext, context, name, resModel, resIds, type } = params;
            expect.step("execute_action");
            // Action's own properties
            expect(name).toBe("x");
            expect(type).toBe("object");

            // The action's execution context
            expect(buttonContext).toEqual({
                active_domain: [],
                // active_id: 1, // FGE TODO
                active_ids: [1, 2, 3, 4],
                active_model: "foo",
            });

            expect(context).toEqual({
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
            });
            expect(resModel).toBe("foo");
            expect(resIds).toEqual([1, 2, 3, 4]);
        },
    });

    onRpc("search", ({ args, model }) => {
        expect.step("search");
        expect(model).toBe("foo");
        expect(args).toEqual([[]]); // empty domain since no domain in searchView
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list limit="1">
                <header>
                        <button name="x" type="object" class="plaf" string="plaf"/>
                </header>
                <field name="foo"/>
            </list>
        `,
    });
    await clickRecordSelector();
    await contains(`.o_select_domain`).click();
    expect.verifySteps([]);

    await clickControlPanelAction("x");
    expect.verifySteps(["search", "doActionButton", "execute_action"]);
});

test.tags("desktop");
test(`list view: press "hotkey" to execute header button action`, async () => {
    mockService("action", {
        doActionButton(params) {
            const { name } = params;
            expect.step(`execute_action: ${name}`);
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="toDo" type="object" string="toDo" display="always" data-hotkey="a"/>
                </header>
                <field name="foo"/>
            </list>
        `,
    });
    await press(["alt", "a"]);
    await tick();
    expect.verifySteps(["execute_action: toDo"]);
});

test(`column names (noLabel, label, string and default)`, async () => {
    const charField = registry.category("fields").get("char");

    class NoLabelCharField extends charField.component {}
    registry.category("fields").add("nolabel_char", {
        ...charField,
        component: NoLabelCharField,
        label: false,
    });

    class LabelCharField extends charField.component {}
    registry.category("fields").add("label_char", {
        ...charField,
        component: LabelCharField,
        label: "Some static label",
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="display_name" widget="nolabel_char" optional="show"/>
                <field name="foo" widget="label_char" optional="show"/>
                <field name="int_field" string="My custom label" optional="show"/>
                <field name="text" optional="show"/>
            </list>
        `,
    });
    expect(queryAllTexts(`thead th:not(.o_list_record_selector)`)).toEqual([
        "",
        "Some static label",
        "My custom label",
        "Text",
        "",
    ]);

    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    expect(queryAllTexts(`.o-dropdown--menu .dropdown-item`)).toEqual([
        "Display name",
        "Some static label",
        "My custom label",
        "Text",
    ]);
});

test.tags("desktop");
test(`simple editable rendering`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`th`).toHaveCount(3);
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);
    expect(`td:contains(yop)`).toHaveCount(1);
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_form_button_save`).toHaveCount(0);
    expect(`.o_form_button_cancel`).toHaveCount(0);

    await contains(`.o_field_cell`).click();
    expect(`.o_form_button_save`).toHaveCount(1);
    expect(`.o_form_button_cancel`).toHaveCount(1);
    expect(`.o_list_record_selector input:enabled`).toHaveCount(0);

    await contains(`.o_selected_row [name=foo] input`).edit("plop", { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_form_button_save`).toHaveCount(0);
    expect(`.o_form_button_cancel`).toHaveCount(0);
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);
});

test(`invisible columns are not displayed`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar" column_invisible="1"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(1, {
        message: "should have 1 th for checkbox (desktop only), 1 th for visible column",
    });
});

test(`invisible column based on the context are correctly displayed`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
                <list>
                    <field name="date" column_invisible="True"/>
                    <field name="foo" column_invisible="context.get('notInvisible')"/>
                    <field name="bar" column_invisible="context.get('invisible')"/>
                </list>
            `,
        context: {
            invisible: true,
            notInvisible: false,
        },
    });

    expect(`th:not(.o_list_record_selector)`).toHaveCount(1, {
        message: "should have 1 th for checkbox, 1 th for foo",
    });
    expect(`th:not(.o_list_record_selector)`).toHaveAttribute("data-name", "foo");
});

test(`invisible column based on the context are correctly displayed in o2m`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="foo_o2m">
                        <list>
                            <field name="foo" column_invisible="context.get('notInvisible')"/>
                            <field name="bar" column_invisible="context.get('invisible')"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
        context: {
            invisible: true,
            notInvisible: false,
        },
    });

    // 1 for 1 visible column (foo), 1 th for delete button
    expect(`th`).toHaveCount(2, { message: "should have 2 th" });
    expect(`th:eq(0)`).toHaveAttribute("data-name", "foo");
});

test(`invisible column based on the parent are correctly displayed in o2m`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="int_field"/>
                    <field name="m2m" invisible="True"/>
                    <field name="properties" invisible="True"/>
                    <field name="foo_o2m">
                        <list>
                            <field name="date" column_invisible="True"/>
                            <field name="foo" column_invisible="parent.int_field == 3"/>
                            <field name="bar" column_invisible="parent.int_field == 10"/>
                            <field name="qux" column_invisible="parent.m2m"/>
                            <field name="amount" column_invisible="parent.properties"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });

    // 1 for 2 visible column (foo, properties), 1 th for delete button
    expect(`th`).toHaveCount(3, { message: "should have 3 th" });
    expect(`th:eq(0)`).toHaveAttribute("data-name", "foo");
    expect(`th:eq(1)`).toHaveAttribute("data-name", "amount");
});

test(`save a record with an invisible required field`, async () => {
    Foo._fields.foo = fields.Char({ required: true });

    stepAllNetworkCalls();
    onRpc("web_save", ({ args }) => {
        expect(args[1]).toEqual({ int_field: 1, foo: false });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" column_invisible="1"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_list_button_add`).click();
    await contains(`[name='int_field'] input`).edit("1", { confirm: false });
    await contains(`.o_list_view`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(0) [name='int_field']`).toHaveText("1");
    expect.verifySteps(["onchange", "web_save"]);
});

test.tags("desktop");
test("multi_edit: edit a required field with invalid value", async () => {
    Foo._fields.foo.required = true;

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });

    expect(`.o_data_row`).toHaveCount(4);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell[name='foo']`).click();
    await contains(`.o_field_widget[name=foo] input`).clear();

    expect(`.o_notification`).toHaveCount(1);
    expect(`.o_notification`).toHaveText("Missing required fields");
    expect(`.o_data_row:eq(0) .o_data_cell[name='foo']`).toHaveText("");
    expect(`.o_data_row:eq(0)`).toHaveClass("o_data_row_selected");
    expect.verifySteps([]);
});

test.tags("desktop");
test(`multi_edit: clicking on a readonly field switches the focus to the next editable field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="int_field" readonly="1"/>
                <field name="foo"/>
            </list>
        `,
    });
    await contains(`.o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_field_widget[name=foo] input`).toBeFocused();

    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_field_widget[name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`save a record with an required field computed by another`, async () => {
    Foo._onChanges = {
        foo(record) {
            if (record.foo) {
                record.text = "plop";
            }
        },
    };

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="int_field"/>
                <field name="text" required="1"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.o_list_button_add`).click();
    await contains(`[name='int_field'] input`).edit("1");
    await contains(`.o_list_view`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_field_invalid`).toHaveCount(1);
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`[name=foo] input`).edit("hello");
    expect(`.o_field_invalid`).toHaveCount(0);
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_list_view`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(0);
});

test(`field with nolabel has no title`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo" nolabel="1"/></list>`,
    });
    expect(`thead tr:eq(0) th:not(.o_list_record_selector)`).toHaveText("");
});

test(`field titles are not escaped`, async () => {
    Foo._records[0].foo = "<div>Hello</div>";

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });
    expect(`tbody tr:eq(0) .o_data_cell`).toHaveText("<div>Hello</div>");
});

test(`record-depending invisible lines are correctly aligned`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar" invisible="id == 1"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row td:not(.o_list_record_selector)`).toHaveCount(12); // 3 cells per row (td checkboxes selector excluded)
    expect(`.o_data_row td:not(.o_list_record_selector):eq(1)`).toHaveInnerHTML("");
});

test(`do not perform extra RPC to read invisible many2one fields`, async () => {
    Foo._fields.m2o = fields.Many2one({ relation: "bar", default: 2 });

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="m2o" column_invisible="1"/>
            </list>
        `,
    });

    await contains(`.o_list_button_add`).click();
    // no nameget should be done
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "onchange",
    ]);
});

test.tags("desktop");
test(`editable list datepicker destroy widget (edition)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="date"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_field_date input`).click();
    expect(`.o_datetime_picker`).toHaveCount(1);

    await press("Escape");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(4);
});

test.tags("desktop");
test(`editable list datepicker destroy widget (new line)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="date"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4, { message: "There should be 4 rows" });

    await contains(`.o_list_button_add`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_field_date input`).click();
    expect(`.o_datetime_picker`).toHaveCount(1, { message: "datepicker should be opened" });

    await press("escape");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(0, { message: "the row is no longer in edition" });
    expect(`.o_data_row`).toHaveCount(4, { message: "There should still be 4 rows" });
});

test(`at least 4 rows are rendered, even if less data`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="bar"/></list>`,
        domain: [["bar", "=", true]],
    });
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
});

test(`discard a new record in editable="top" list with less than 4 records`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="bar"/></list>`,
        domain: [["bar", "=", true]],
    });
    expect(`.o_data_row`).toHaveCount(3);
    expect(`tbody tr`).toHaveCount(4);

    await contains(`.o_list_button_add`).click();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`tbody tr:eq(0)`).toHaveClass("o_selected_row");

    if (isSmall()) {
        await contains(`.o_form_status_indicator .o_form_button_cancel`).click();
        expect(`.o_form_status_indicator .o_form_button_cancel`).toHaveCount(0);
        expect(`.o_control_panel .o_list_button_add`).toHaveCount(1);
    } else {
        await contains(`.o_form_button_cancel`).click();
    }

    expect(`.o_data_row`).toHaveCount(3);
    expect(`tbody tr`).toHaveCount(4);
    expect(`tbody tr:eq(0)`).toHaveClass("o_data_row");
});

test(`basic grouped list rendering`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
    });
    expect(`th:contains(Foo)`).toHaveCount(1, { message: "should contain Foo" });
    expect(`th:contains(Bar)`).toHaveCount(1, { message: "should contain Bar" });
    expect(`tr.o_group_header`).toHaveCount(2, { message: "should have 2 .o_group_header" });
    expect(`th.o_group_name`).toHaveCount(2, { message: "should have 2 .o_group_name" });
});

test(`removing the default group by facet reloads the list without groups`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list default_group_by="bar"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`tr.o_group_header`).toHaveCount(2);

    await removeFacet("Bar");
    expect(`tr.o_group_header`).toHaveCount(0);
    expect(`tr.o_data_row`).toHaveCount(4);
});

test(`basic grouped list rendering with widget="handle" col`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
        <list>
            <field name="int_field" widget="handle"/>
            <field name="foo"/>
            <field name="bar"/>
        </list>
    `,
        groupBy: ["bar"],
    });
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(4, {
        message:
            "should have 1 th for checkbox (desktop only), 1 th for handle, 1 th for Foo, 1 th for Bar and 1 for eventual cog",
    });
    expect(`thead th[data-name=foo]`).toHaveCount(1);
    expect(`thead th[data-name=bar]`).toHaveCount(1);
    expect(`thead th[data-name=int_field]`).toHaveCount(1);
    expect(`tr.o_group_header`).toHaveCount(2);
    expect(`th.o_group_name`).toHaveCount(2);
    expect(`.o_group_header:eq(0) th`).toHaveCount(2); // group name + cog placeholder
    expect(`.o_group_header:eq(0) .o_list_number`).toHaveCount(0);
});

test(`basic grouped list rendering with a date field between two fields with a aggregator`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field"/>
                <field name="date"/>
                <field name="int_field"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(4, {
        message:
            "should have 1 th for checkbox (desktop only), 1 th for Foo, 1 Int, 1 Date, 1 Int, 1 cog placeholder",
    });
    expect(queryAllTexts(`thead th:not(.o_list_record_selector)`)).toEqual([
        "Int field",
        "Date",
        "Int field",
        "",
    ]);
    expect(`tr.o_group_header`).toHaveCount(2);
    expect(`th.o_group_name`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header:eq(0) td`)).toEqual(["-4", "", "-4"]);
});

test(`basic grouped list rendering 1 col without selector and with optional field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar" optional="hidden"/></list>`,
        groupBy: ["bar"],
        allowSelectors: false,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "1");
});

test(`basic grouped list rendering 1 col without selector`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["bar"],
        allowSelectors: false,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "1");
});

test.tags("desktop");
test(`basic grouped list rendering 1 col with selector on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
});

test.tags("mobile");
test(`basic grouped list rendering 1 col with selector on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "1");
});

test(`basic grouped list rendering 2 cols without selector`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
        allowSelectors: false,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
});

test(`basic grouped list rendering 3 cols without selector`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/><field name="text"/></list>`,
        groupBy: ["bar"],
        allowSelectors: false,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "3");
});

test(`basic grouped list rendering 3 cols without selector and with optional fields`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar"/>
                <field name="text"/>
                <field name="date" optional="hidden"/>
            </list>
        `,
        groupBy: ["bar"],
        allowSelectors: false,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "3");
});

test.tags("desktop");
test(`basic grouped list rendering 2 col with selector on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
        allowSelectors: true,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "3");
});

test.tags("mobile");
test(`basic grouped list rendering 2 col with selector on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
        allowSelectors: true,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
});

test.tags("desktop");
test(`basic grouped list rendering 3 cols with selector on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/><field name="text"/></list>`,
        groupBy: ["bar"],
        allowSelectors: true,
    });

    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "4");
});

test.tags("mobile");
test(`basic grouped list rendering 3 cols with selector on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/><field name="text"/></list>`,
        groupBy: ["bar"],
        allowSelectors: true,
    });

    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "3");
});

test.tags("desktop");
test(`basic grouped list rendering 7 cols with aggregates and selector on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="datetime"/>
                <field name="foo"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="qux" sum="Sum2"/>
                <field name="date"/>
                <field name="text"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0) th, .o_group_header:eq(0) td`).toHaveCount(6);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "3");
    expect(`.o_group_header:eq(0) td`).toHaveCount(3, {
        message: "there should be 3 tds (aggregates + fields in between)",
    });
    expect(`.o_group_header th:eq(4)`).toHaveAttribute("colspan", "2", {
        message: "pager cell in the group header should span on the two last fields (colspan 2)",
    });
});

test.tags("mobile");
test(`basic grouped list rendering 7 cols with aggregates and selector on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="datetime"/>
                <field name="foo"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="qux" sum="Sum2"/>
                <field name="date"/>
                <field name="text"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0) th, .o_group_header:eq(0) td`).toHaveCount(6);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
    expect(`.o_group_header:eq(0) td`).toHaveCount(3, {
        message: "there should be 3 tds (aggregates + fields in between)",
    });
    expect(`.o_group_header th:eq(-2)`).toHaveAttribute("colspan", "2", {
        message: "pager cell in the group header should span on the two last fields (colspan 2)",
    });
});

test.tags("desktop");
test(`basic grouped list rendering 7 cols with aggregates, selector and optional on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="datetime"/>
                <field name="foo"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="qux" sum="Sum2"/>
                <field name="date"/>
                <field name="text" optional="show"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0) th, .o_group_header:eq(0) td`).toHaveCount(6);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "3");
    expect(`.o_group_header:eq(0) td`).toHaveCount(3, {
        message: "there should be 3 tds (aggregates + fields in between)",
    });
    expect(`.o_group_header th:eq(-2)`).toHaveAttribute("colspan", "2", {
        message: "pager cell in the group header should span on the two last fields (colspan 2)",
    });
});

test.tags("mobile");
test(`basic grouped list rendering 7 cols with aggregates, selector and optional on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="datetime"/>
                <field name="foo"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="qux" sum="Sum2"/>
                <field name="date"/>
                <field name="text" optional="show"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0) th, .o_group_header:eq(0) td`).toHaveCount(6);
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
    expect(`.o_group_header:eq(0) td`).toHaveCount(3, {
        message: "there should be 3 tds (aggregates + fields in between)",
    });
    expect(`.o_group_header th:eq(-2)`).toHaveAttribute("colspan", "2", {
        message: "pager cell in the group header should span on the two last fields (colspan 2)",
    });
});

test.tags("desktop");
test(`basic grouped list rendering 4 cols with aggregates, selector and openFormView on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list open_form_view="True">
                <field name="datetime"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="m2o"/>
                <field name="qux" sum="Sum2" optional="hide"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
    expect(`.o_group_header th:eq(-2)`).toHaveAttribute("colspan", "2");
});

test.tags("mobile");
test(`basic grouped list rendering 4 cols with aggregates, selector and openFormView on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list open_form_view="True">
                <field name="datetime"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="m2o"/>
                <field name="qux" sum="Sum2" optional="hide"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "1");
    expect(`.o_group_header th:eq(-2)`).toHaveAttribute("colspan", "2");
});

test.tags("desktop");
test(`basic grouped list rendering 4 cols with aggregates, selector, optional and openFormView on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list open_form_view="True">
                <field name="datetime"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="qux" sum="Sum2" optional="show"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "2");
    expect(`.o_group_header th:eq(-1)`).not.toHaveAttribute("colspan");
});

test.tags("mobile");
test(`basic grouped list rendering 4 cols with aggregates, selector, optional and openFormView on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list open_form_view="True">
                <field name="datetime"/>
                <field name="int_field" sum="Sum1"/>
                <field name="bar"/>
                <field name="qux" sum="Sum2" optional="show"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header th:eq(0)`).toHaveAttribute("colspan", "1");
    expect(`.o_group_header th:eq(-2)`).toHaveAttribute("colspan", "1");
});

test(`group a list view with the aggregable field 'value'`, async () => {
    Foo._fields.value = fields.Integer();
    for (const record of Foo._records) {
        record.value = 1;
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="bar"/>
                <field name="value" sum="Sum1"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "No 1 record 1",
        "Yes 3 records 3",
    ]);
});

test(`basic grouped list rendering with groupby m2m field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
    });
    expect(`.o_group_header`).toHaveCount(4, { message: "should contain 4 open groups" });
    expect(`.o_group_open`).toHaveCount(0, { message: "no group is open" });
    expect(queryAllTexts(`.o_group_header .o_group_name`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 2 records",
        "Value 3 1 record",
        "None 1 record",
    ]);

    // Open all groups
    await contains(`.o_group_name`).click();
    await contains(`.o_group_name:eq(1)`).click();
    await contains(`.o_group_name:eq(2)`).click();
    await contains(`.o_group_name:eq(3)`).click();
    expect(`.o_group_open`).toHaveCount(4, { message: "all groups are open" });
    expect(queryAllTexts(`.o_list_view tbody > tr`, { inline: true })).toEqual([
        "Value 1 3 records",
        "yop Value 1 Value 2",
        "blip Value 1 Value 2 Value 3",
        "blip Value 1",
        "Value 2 2 records",
        "yop Value 1 Value 2",
        "blip Value 1 Value 2 Value 3",
        "Value 3 1 record",
        "blip Value 1 Value 2 Value 3",
        "None 1 record",
        "gnap",
    ]);
});

test(`group aggregate cells have the same widget class as record cells`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Total"/>
            </list>
        `,
        groupBy: ["bar"],
    });

    expect(".o_group_header td.o_monetary_cell").toHaveCount(2);
    await contains(".o_group_name").click();
    expect(".o_data_row td.o_monetary_cell").toHaveCount(1);
});

test(`grouped list rendering with groupby m2o and m2m field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2o", "m2m"],
    });
    expect(`.o_list_footer td > button`).toHaveCount(0, {
        message: "no quick create since no default groupby",
    });
    expect(queryAllTexts(`tbody > tr`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
    ]);

    await contains(`th.o_group_name`).click();
    expect(queryAllTexts(`tbody > tr`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 1 2 records",
        "Value 2 1 record",
        "None 1 record",
        "Value 2 1 record",
    ]);

    await contains(`tbody th.o_group_name:eq(4)`).click();
    expect(queryAllTexts(`.o_list_view tbody > tr`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 1 2 records",
        "Value 2 1 record",
        "None 1 record",
        "Value 2 1 record",
        "Value 1 1 record",
        "Value 2 1 record",
        "Value 3 1 record",
    ]);
});

test(`grouped list rendering with default_group_by m2o field: add group`, async () => {
    onRpc("name_create", ({ args }) => {
        expect(args[0]).toBe("New group");
        expect.step("name_create");
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list default_group_by="m2o"><field name="foo"/></list>`,
    });
    expect(`.o_group_header:eq(0) th`).toHaveCount(2);
    expect(queryAllTexts(".o_group_name", { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
    ]);
    expect(`.o_list_footer td > button`).toHaveText("Add a M2o");
    await contains(`.o_list_footer td > button`).click();
    expect(`.o_list_footer td > button`).toHaveCount(0);
    expect(`.o_list_footer td input`).toHaveCount(1);
    await contains(`.o_list_footer td input`).edit("New group", { confirm: false });
    await contains(`.o_list_footer .o_list_group_confirm`).click();
    expect.verifySteps(["name_create"]);
    expect(queryAllTexts(".o_group_name", { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
        "New group 0 record",
    ]);
});

test(`grouped list rendering with default_group_by m2o: add group`, async () => {
    Foo._fields.value = fields.Integer();

    onRpc("name_create", ({ args }) => {
        expect(args[0]).toBe("New group");
        expect.step("name_create");
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list default_group_by="m2o"><field name="foo"/></list>`,
    });
    expect(queryAllTexts(".o_group_name")).toEqual(["Value 1 3 records", "Value 2 1 record"]);
    expect(`.o_list_footer td > button`).toHaveText("Add a M2o");
    await contains(`.o_list_footer td > button`).click();
    expect(`.o_list_footer td > button`).toHaveCount(0);
    expect(`.o_list_footer td input`).toHaveCount(1);
    await contains(`.o_list_footer td input`).edit("New group", { confirm: false });
    await contains(`.o_list_footer .o_list_group_confirm`).click();
    expect.verifySteps(["name_create"]);
    expect(queryAllTexts(".o_group_name")).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
        "New group 0 record",
    ]);
});

test(`grouped list rendering with groupby m2o field: group_create = false`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list group_create="false"><field name="foo"/></list>`,
        groupBy: ["m2o"],
    });
    expect(`.o_list_footer td > button`).toHaveCount(0);
});

test(`grouped list rendering with groupby m2o field: edit group`, async () => {
    Bar._views = {
        form: `<form><field name="name"/></form>`,
    };
    Foo._views = {
        "list,1": `<list default_group_by="m2o"><field name="foo"/></list>`,
        "search,1": `<search/>`,
    };
    onRpc("bar", "web_save", ({ args }) => {
        expect(args).toEqual([[1], { name: "Value edit" }]);
        expect.step("web_save");
    });
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[1, "list"]],
            search_view_id: [1, "search"],
        },
    ]);
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
    ]);
    expect(`.o_group_header:first th:last .o_group_config`).toHaveCount(1);
    await contains(`.o_group_header:first .o_group_config button`, { visible: false }).click();
    expect(`.o-dropdown--group-config-menu`).toHaveCount(1);
    await contains(`.o-dropdown--group-config-menu .o_group_edit`).click();
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.o_dialog .o_form_renderer .o_field_char[name="name"]`).toHaveCount(1);
    await contains(`.o_dialog .o_form_renderer .o_field_char[name="name"] input`).edit(
        "Value edit"
    );
    await contains(`.o_dialog .o_form_button_save`).click();
    expect(`.o_dialog`).toHaveCount(0);
    expect.verifySteps(["web_save"]);
    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "Value edit 3 records",
        "Value 2 1 record",
    ]);
    await contains(`.o_group_header:first .o_group_config button`, { visible: false }).click();
    if (isSmall()) {
        await contains(".o_bottom_sheet_backdrop").click();
    } else {
        await contains(getFixture()).click();
    }
    expect(`.o-dropdown--group-config-menu`).toHaveCount(0, {
        message: "Close on click away should occur properly",
    });
});

test(`grouped list rendering with groupby m2o field: delete group`, async () => {
    onRpc("bar", "unlink", ({ args }) => {
        expect.step("unlink");
        expect(args[0][0]).toBe(1);
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["m2o"],
    });

    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
    ]);
    expect(`.o_group_header:first .o_group_config`).toHaveCount(1);
    await contains(`.o_group_header:first .o_group_config button`, { visible: false }).click();
    expect(`.o-dropdown--group-config-menu`).toHaveCount(1);
    await contains(`.o-dropdown--group-config-menu .o_group_delete`).click();
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.o_dialog .modal-body`).toHaveText("Are you sure you want to delete this column?");
    await contains(`.o_dialog footer button:contains(Delete)`).click();
    expect.verifySteps(["unlink"]);
    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "Value 2 1 record",
        "None 3 records",
    ]);
});

test(`grouped list rendering with groupby non m2o field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list group_create="false"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    expect(`.o_list_footer td > button`).toHaveCount(0);
});

test.tags("desktop");
test(`grouped list with (disabled) pager inside group`, async () => {
    let def;
    onRpc("web_search_read", () => def?.promise);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list limit="2">
                <field name="foo"/>
            </list>
        `,
        groupBy: ["m2o"],
    });

    expect(".o_group_header").toHaveCount(2);

    await contains(".o_group_header:first").click();

    expect(".o_data_row").toHaveCount(2);
    expect(".o_group_header .o_pager").toHaveCount(1);

    def = Promise.withResolvers();

    await click(".o_group_header .o_pager_next:enabled");
    await animationFrame();

    expect(".o_group_header .o_pager_next").toHaveAttribute("disabled");

    await click(".o_group_header .o_pager_next");
    await click(".o_group_header .o_pager_next");
    await animationFrame();

    expect(".o_data_row").toHaveCount(2);
});

test(`list view with multiple groupbys`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar", "foo"],
        noContentHelp: "<p>should not be displayed</p>",
    });
    expect(`.o_view_nocontent`).toHaveCount(0);
    expect(`.o_group_has_content`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_has_content`, { inline: true })).toEqual([
        "No 1 record",
        "Yes 3 records",
    ]);
});

test(`enabling archive in list when groupby m2m field`, async () => {
    onRpc("has_group", () => false);
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
    });
    await contains(`.o_group_name:eq(0)`).click(); // open group "Value 1"
    await contains(`.o_group_name:eq(1)`).click(); // open group "Value 2"
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(5, { message: "Checking initial number of records" });
    await clickRecordSelector(); // select first task
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    // check that all the options are available
    expect(`.o-dropdown--menu .o_menu_item`).toHaveCount(4, {
        message: "archive, unarchive, duplicate and delete option should be present",
    });

    await toggleMenuItem("Archive"); // toggle archive action
    await contains(`.modal-footer .btn-primary`).click(); // confirm the archive action
    // check that after archive the record is removed from both 2nd and 3rd groups
    expect(`.o_data_row`).toHaveCount(3, {
        message: "record should be archived from both the groups",
    });
});

test.tags("desktop");
test(`enabling archive in list when groupby m2m field and multi selecting the same record`, async () => {
    onRpc("has_group", () => false);
    onRpc("action_archive", ({ args }) => {
        expect.step("action_archive");
        expect(args[0]).toEqual([1], {
            message: "the archive action rpc should only contain unique ids in arguments",
        });
    });
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
    });
    await contains(`.o_group_name:eq(0)`).click(); // open group "Value 1"
    await contains(`.o_group_name:eq(1)`).click(); // open group "Value 2"
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(5, { message: "Checking initial number of records" });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click(); // select first record
    await contains(`.o_data_row:eq(3) .o_list_record_selector input`).click(); // select the same record in another group
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions

    await toggleMenuItem("Archive"); // toggle archive action
    await contains(`.modal-footer .btn-primary`).click(); // confirm the archive action
    // check that after archive the record is removed from both 2nd and 3rd groups
    expect(`.o_data_row`).toHaveCount(3, {
        message: "record should be archived from both the groups",
    });
    expect.verifySteps(["action_archive"]);
});

test(`enabling duplicate in list when groupby m2m field`, async () => {
    onRpc("has_group", () => false);
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
    });
    await contains(`.o_group_name:eq(0)`).click(); // open group "Value 1"
    await contains(`.o_group_name:eq(1)`).click(); // open group "Value 2"
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(5, { message: "Checking initial number of records" });

    await clickRecordSelector(); // select first task
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    // check that all the options are available
    expect(`.o-dropdown--menu .o_menu_item`).toHaveCount(4, {
        message: "archive, unarchive, duplicate and delete option should be present",
    });

    await toggleMenuItem("Duplicate"); // toggle duplicate action
    // check that after duplicate the record is duplicated in both 2nd and 3rd groups
    expect(`.o_data_row`).toHaveCount(7, {
        message: "record should be duplicated in both the groups",
    });
});

test.tags("desktop");
test(`enabling duplicate in list when groupby m2m field and multi selecting the same record`, async () => {
    onRpc("has_group", () => false);
    onRpc("copy", ({ args }) => {
        expect.step("copy");
        expect(args[0]).toEqual([1], {
            message: "the copy rpc should only contain unique ids in arguments",
        });
    });
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
    });
    await contains(`.o_group_name:eq(0)`).click(); // open group "Value 1"
    await contains(`.o_group_name:eq(1)`).click(); // open group "Value 2"
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(5, { message: "Checking initial number of records" });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click(); // select first record
    await contains(`.o_data_row:eq(3) .o_list_record_selector input`).click(); // select the same record in another group
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions

    await toggleMenuItem("Duplicate"); // toggle duplicate action
    // check that after duplicate the record is duplicated in both 2nd and 3rd groups
    expect(`.o_data_row`).toHaveCount(7, {
        message: "record should be duplicated in both the groups",
    });
    expect.verifySteps(["copy"]);
});

test(`enabling delete in list when groupby m2m field`, async () => {
    onRpc("has_group", () => false);
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
    });
    await contains(`.o_group_name:eq(0)`).click(); // open group "Value 1"
    await contains(`.o_group_name:eq(1)`).click(); // open group "Value 2"
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(5, { message: "Checking initial number of records" });

    await clickRecordSelector(); // select first task
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    // check that all the options are available
    expect(`.o-dropdown--menu .o_menu_item`).toHaveCount(4, {
        message: "archive, unarchive, duplicate and delete option should be present",
    });

    await toggleMenuItem("Delete"); // toggle delete action
    await contains(`.modal-footer .btn-danger`).click(); // confirm the delete action
    // check that after delete the record is deleted in both 2nd and 3rd groups
    expect(`.o_data_row`).toHaveCount(3, {
        message: "record should be deleted from both the groups",
    });
});

test.tags("desktop");
test(`enabling delete in list when groupby m2m field and multi selecting the same record`, async () => {
    onRpc("has_group", () => false);
    onRpc("web_unlink", ({ args }) => {
        expect.step("web_unlink");
        expect(args[0]).toEqual([1], {
            message: "the unlink rpc should only contain unique ids in arguments",
        });
    });
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
    });
    await contains(`.o_group_name:eq(0)`).click(); // open group "Value 1"
    await contains(`.o_group_name:eq(1)`).click(); // open group "Value 2"
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(5, { message: "Checking initial number of records" });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click(); // select first record
    await contains(`.o_data_row:eq(3) .o_list_record_selector input`).click(); // select the same record in another group
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions

    await toggleMenuItem("Delete"); // toggle delete action
    await contains(`.modal-footer .btn-danger`).click(); // confirm the delete action
    // check that after delete the record is deleted in both 2nd and 3rd groups
    expect(`.o_data_row`).toHaveCount(3, {
        message: "record should be deleted from both the groups",
    });
    expect.verifySteps(["web_unlink"]);
});

test(`enabling unarchive in list when groupby m2m field`, async () => {
    onRpc("has_group", () => false);
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });
    // creating archived records
    Foo._records = [
        { id: 1, foo: "First record", m2m: [1, 2], active: false },
        { id: 2, foo: "Second record", m2m: [1, 2], active: false },
    ];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
        // apply the filter to show only records with active = false
        domain: [["active", "=", false]],
    });

    await contains(`.o_group_name:eq(0)`).click(); // open first group
    await contains(`.o_group_name:eq(1)`).click(); // open second group
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(4, { message: "Checking initial number of records" });

    await clickRecordSelector(); // select first task
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    // check that all the options are available
    expect(`.o-dropdown--menu .o_menu_item`).toHaveCount(4, {
        message: "archive, unarchive, duplicate and delete option should be present",
    });

    await toggleMenuItem("Unarchive"); // toggle unarchive action
    // check that after unarchive the record is unarchived in both 1st and 2nd groups
    expect(`.o_data_row`).toHaveCount(2, {
        message: "record should be unarchived from both the groups",
    });
});

test.tags("desktop");
test(`enabling unarchive in list when groupby m2m field and multi selecting the same record`, async () => {
    onRpc("has_group", () => false);
    onRpc("action_unarchive", ({ args }) => {
        expect.step("action_unarchive");
        expect(args[0]).toEqual([1], {
            message: "the unarchive action rpc should only contain unique ids in arguments",
        });
    });
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });
    // creating archived records
    Foo._records = [
        { id: 1, foo: "First record", m2m: [1, 2], active: false },
        { id: 2, foo: "Second record", m2m: [1, 2], active: false },
    ];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2m"],
        // apply the filter to show only records with active = false
        domain: [["active", "=", false]],
    });

    await contains(`.o_group_name:eq(0)`).click(); // open first group
    await contains(`.o_group_name:eq(1)`).click(); // open second group
    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(4, { message: "Checking initial number of records" });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click(); // select first record
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click(); // select the same record in another group
    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions

    await toggleMenuItem("Unarchive"); // toggle unarchive action
    // check that after unarchive the record is unarchived in both 1st and 2nd groups
    expect(`.o_data_row`).toHaveCount(2, {
        message: "record should be unarchived from both the groups",
    });
    expect.verifySteps(["action_unarchive"]);
});

test(`add record in list grouped by m2m`, async () => {
    onRpc("onchange", ({ kwargs }) => {
        expect.step("onchange");
        expect(kwargs.context.default_m2m).toEqual([1]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
    });

    expect(`.o_group_header`).toHaveCount(4);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "Value 1 3 records",
        "Value 2 2 records",
        "Value 3 1 record",
        "None 1 record",
    ]);

    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(3);

    await contains(`.o_group_field_row_add a`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row .o_field_tags .o_tag`).toHaveCount(1);
    expect(`.o_selected_row .o_field_tags .o_tag`).toHaveText("Value 1");
    expect.verifySteps(["onchange"]);
});

test.tags("desktop");
test(`editing a record should change same record in other groups when grouped by m2m field on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
    });
    await contains(`.o_group_header`).click(); // open Value 1 group
    await contains(`.o_group_header:eq(1)`).click(); // open Value 2 group
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "blip", "yop", "blip"]);

    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_data_row .o_list_char input`).edit("xyz");
    await contains(`.o_list_view`).click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["xyz", "blip", "blip", "xyz", "blip"]);
});

test.tags("mobile");
test(`editing a record should change same record in other groups when grouped by m2m field on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
    });
    await contains(`.o_group_header`).click(); // open Value 1 group
    await contains(`.o_group_header:eq(1)`).click(); // open Value 2 group
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "blip", "yop", "blip"]);

    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_data_row .o_list_char input`).edit("xyz");
    await contains(`.o_list_view`).click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["xyz", "blip", "blip", "xyz", "blip"]);
});

test.tags("desktop");
test(`selecting the same record on different groups and editing it when grouping by m2m field`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[0]).toEqual([1], {
            message: "the web_save rpc should only contain unique ids in arguments",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
    });

    await contains(`.o_group_header`).click(); // open Value 1 group
    await contains(`.o_group_header:eq(1)`).click(); // open Value 2 group
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "blip", "yop", "blip"]);

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click(); // select first record
    await contains(`.o_data_row:eq(3) .o_list_record_selector input`).click(); // select the same record in another group
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_data_row .o_list_char input`).edit("xyz");
    await contains(`.o_list_view`).click();
    expect(`.modal`).toHaveCount(1);

    await contains(`.modal .modal-footer .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["xyz", "blip", "blip", "xyz", "blip"]);
    expect.verifySteps(["web_save"]);
});

test(`change a record field in readonly should change same record in other groups when grouped by m2m field`, async () => {
    Foo._fields.priority = fields.Selection({
        selection: [
            [0, "Not Prioritary"],
            [1, "Prioritary"],
        ],
        default: 0,
    });

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[0]).toEqual([1], { message: "should write on the correct record" });
        expect(args[1]).toEqual({
            priority: 1,
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="priority" widget="priority"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
        domain: [["m2o", "=", 1]],
    });
    await contains(`.o_group_header`).click(); // open Value 1 group
    await contains(`.o_group_header:eq(1)`).click(); // open Value 2 group
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "yop"]);
    expect(`.o_priority_star[data-icon='star'].oi-filled`).toHaveCount(0, {
        message: "should not have any starred records",
    });

    await contains(`.o_priority_star`).click();
    expect(`.o_priority_star[data-icon='star'].oi-filled`).toHaveCount(2, {
        message: "both 'yop' records should have been starred",
    });
    expect.verifySteps(["web_save"]);
});

test(`ordered target, sort attribute in context`, async () => {
    onRpc("create_filter", ({ args }) => {
        const favorite = args[0];
        expect.step(favorite.sort);
        return [7];
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="date"/></list>`,
    });

    // Descending order on Foo
    await contains(`th.o_column_sortable[data-name=foo]`).click();
    await contains(`th.o_column_sortable[data-name=foo]`).click();

    // Ascending order on Date
    await contains(`th.o_column_sortable[data-name=date]`).click();
    await toggleSearchBarMenu();
    await toggleSaveFavorite();
    await editFavoriteName("My favorite");
    await saveFavorite();
    expect.verifySteps([`["date","foo desc"]`]);
});

test(`Loading a filter with a sort attribute`, async () => {
    Foo._filters = [
        {
            context: "{}",
            domain: "[]",
            id: 7,
            is_default: true,
            name: "My favorite",
            sort: '["date asc", "foo desc"]',
            user_ids: [2],
        },
        {
            context: "{}",
            domain: "[]",
            id: 8,
            is_default: false,
            name: "My second favorite",
            sort: '["date desc", "foo asc"]',
            user_ids: [2],
        },
    ];

    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="date"/>
            </list>
        `,
        loadIrFilters: true,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("My second favorite");
    expect.verifySteps(["date ASC, foo DESC", "date DESC, foo ASC"]);
});

test(`restore local sort after returning from a form with a filter`, async () => {
    Foo._filters = [
        {
            context: "{}",
            domain: "[]",
            id: 7,
            is_default: false,
            name: "My favorite",
            sort: '["foo asc"]',
            user_ids: [2],
        },
    ];
    Foo._views = {
        list: `
            <list>
                <field name="foo"/>
                <field name="amount"/>
            </list>
        `,
        form: `<form><field name="foo"/></form>`,
        search: `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Foo",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
        },
    ]);

    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    await toggleSearchBarMenu();
    await toggleMenuItem("My favorite");
    await contains(`th.o_column_sortable[data-name=amount]`).click();
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.breadcrumb-item, .o_back_button`).click();

    expect(`th.o_column_sortable.table-active[data-name=amount]`).toHaveCount(1);
    expect.verifySteps(["", "foo ASC", "amount ASC, foo ASC", "amount ASC, foo ASC"]);
});

test(`removing a favorite clears its sort`, async () => {
    Foo._filters = [
        {
            context: "{}",
            domain: "[]",
            id: 7,
            is_default: false,
            name: "My favorite",
            sort: '["date asc", "foo desc"]',
            user_ids: [2],
        },
    ];

    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="date"/>
            </list>
        `,
        loadIrFilters: true,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("My favorite");
    await removeFacet("My favorite");

    expect(`th.o_column_sortable.table-active`).toHaveCount(0);
    expect.verifySteps(["", "date ASC, foo DESC", ""]);
});

test(`removing a favorite resets a local sort to the default order`, async () => {
    Foo._filters = [
        {
            context: "{}",
            domain: "[]",
            id: 7,
            is_default: false,
            name: "My favorite",
            sort: '["date asc", "foo desc"]',
            user_ids: [2],
        },
    ];

    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_order="foo">
                <field name="foo"/>
                <field name="date"/>
                <field name="amount"/>
            </list>
        `,
        loadIrFilters: true,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("My favorite");
    await contains(`th.o_column_sortable[data-name=amount]`).click();
    await removeFacet("My favorite");

    expect(`th.o_column_sortable.table-active[data-name=foo]`).toHaveCount(1);
    expect.verifySteps([
        "foo ASC",
        "date ASC, foo DESC",
        "amount ASC, date ASC, foo DESC",
        "foo ASC",
    ]);
});

test(`applying search preserves a local sort after a favorite sort`, async () => {
    Foo._filters = [
        {
            context: "{}",
            domain: "[]",
            id: 7,
            is_default: false,
            name: "My favorite",
            sort: '["date asc", "foo desc"]',
            user_ids: [2],
        },
    ];

    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_order="foo">
                <field name="foo"/>
                <field name="date"/>
                <field name="amount"/>
            </list>
        `,
        searchViewArch: `
            <search>
                <filter name="extra_filter" string="Extra filter" domain="[('bar', '=', True)]"/>
            </search>
        `,
        loadIrFilters: true,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("My favorite");
    await contains(`th.o_column_sortable[data-name=amount]`).click();
    await toggleSearchBarMenu();
    await toggleMenuItem("Extra filter");

    expect(`th.o_column_sortable.table-active[data-name=amount]`).toHaveCount(1);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual(["gnap", "blip", "yop"]);
    expect.verifySteps([
        "foo ASC",
        "date ASC, foo DESC",
        "amount ASC, date ASC, foo DESC",
        "amount ASC, date ASC, foo DESC",
    ]);
});

test(`many2one field rendering`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="m2o"/></list>`,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["Value 1", "Value 2", "Value 1", "Value 1"]);
});

test(`many2one field rendering with many2one widget`, async () => {
    Bar._records[0].name = false;
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="m2o" widget="many2one"/></list>`,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["Unnamed", "Value 2", "Unnamed", "Unnamed"]);
});

test(`many2one field rendering when display_name is falsy`, async () => {
    Bar._records[0].name = false;

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="m2o"/></list>`,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["Unnamed", "Value 2", "Unnamed", "Unnamed"]);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
});

test(`grouped list view, with 1 open group`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
        groupBy: ["foo"],
    });
    expect(`tr.o_group_header`).toHaveCount(3);
    expect(`tr.o_data_row`).toHaveCount(0);

    await contains(`th.o_group_name`).click();
    expect(`tr.o_group_header`).toHaveCount(3);
    expect(`tr.o_data_row`).toHaveCount(2);
    expect(`td:contains(9)`).toHaveCount(1, { message: "should contain 9" });
    expect(`td:contains(-4)`).toHaveCount(1, { message: "should contain -4" });
    expect(`td:contains(10)`).toHaveCount(1, { message: "should contain 10" }); // FIXME: missing aggregates
    expect(`tr.o_group_header td:contains(10)`).toHaveCount(1, {
        message: "but 10 should be in a header",
    });
});

test(`opening records when clicking on record`, async () => {
    const listView = registry.category("views").get("list");
    class CustomListController extends listView.Controller {
        openRecord(record) {
            expect.step("openRecord");
            expect(record.resId).toBe(2);
        }
    }
    registry.category("views").add("custom_list", {
        ...listView,
        Controller: CustomListController,
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list js_class="custom_list"><field name="foo"/></list>`,
    });
    await contains(`tr:nth-child(2) td:not(.o_list_record_selector)`).click();
    await selectGroup("foo");
    expect(`tr.o_group_header`).toHaveCount(3, { message: "list should be grouped" });

    await contains(`th.o_group_name`).click();
    await contains(`tr:not(.o_group_header) td:not(.o_list_record_selector)`).click();
    expect.verifySteps(["openRecord", "openRecord"]);
});

test(`execute an action before and after each valid save in a list view`, async () => {
    const listView = registry.category("views").get("list");
    class CustomListController extends listView.Controller {
        async onRecordSaved(record) {
            expect.step(`onRecordSaved ${record.resId}`);
        }

        async onWillSaveRecord(record) {
            expect.step(`onWillSaveRecord ${record.resId}`);
        }
    }
    registry.category("views").add(
        "custom_list",
        {
            ...listView,
            Controller: CustomListController,
        },
        { force: true }
    );

    onRpc("web_save", ({ args }) => expect.step(`web_save ${args[0]}`));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list js_class="custom_list" editable="top"><field name="foo" required="1"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`[name=foo] input`).edit("");
    await contains(`.o_list_view`).click();
    expect.verifySteps([]);

    await contains(`[name=foo] input`).edit("YOLO");
    await contains(`.o_list_view`).click();
    expect.verifySteps(["onWillSaveRecord 1", "web_save 1", "onRecordSaved 1"]);
});

test(`execute an action before and after each valid save in a grouped list view`, async () => {
    const listView = registry.category("views").get("list");
    class CustomListController extends listView.Controller {
        async onRecordSaved(record) {
            expect.step(`onRecordSaved ${record.resId}`);
        }

        async onWillSaveRecord(record) {
            expect.step(`onWillSaveRecord ${record.resId}`);
        }
    }
    registry.category("views").add("custom_list", {
        ...listView,
        Controller: CustomListController,
    });

    onRpc("web_save", ({ args }) => expect.step(`web_save ${args[0]}`));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list js_class="custom_list" editable="top" expand="1"><field name="foo" required="1"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_data_cell[name='foo']`).click();
    await contains(`[name=foo] input`).edit("");
    await contains(`.o_list_view`).click();
    expect.verifySteps([]);

    await contains(`[name=foo] input`).edit("YOLO");
    await contains(`.o_list_view`).click();
    expect.verifySteps(["onWillSaveRecord 4", "web_save 4", "onRecordSaved 4"]);
});

test(`don't exec a valid save with onWillSaveRecord in a list view`, async () => {
    const listView = registry.category("views").get("list");
    class ListViewCustom extends listView.Controller {
        async onRecordSaved(record) {
            throw new Error("should not execute onRecordSaved");
        }

        async onWillSaveRecord(record) {
            expect.step(`onWillSaveRecord ${record.resId}`);
            return false;
        }
    }
    registry.category("views").add(
        "list",
        {
            ...listView,
            Controller: ListViewCustom,
        },
        { force: true }
    );

    onRpc("web_save", () => {
        throw new Error("should not save the record");
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`[name=foo] input`).edit("");
    await contains(`.o_list_view`).click();
    expect.verifySteps([]);

    await contains(`.o_data_cell`).click();
    await contains(`[name=foo] input`).edit("YOLO", { confirm: false });
    await contains(`.o_list_view`).click();
    expect.verifySteps(["onWillSaveRecord 1"]);
});

test(`action/type attributes on tree arch, type='object'`, async () => {
    mockService("action", {
        doActionButton(params) {
            expect.step(`doActionButton type ${params.type} name ${params.name}`);
            params.onClose();
        },
    });

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list action="a1" type="object"><field name="foo"/></list>`,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_data_cell`).click();
    expect.verifySteps(["doActionButton type object name a1", "web_search_read"]);
});

test(`action/type attributes on tree arch, type='action'`, async () => {
    mockService("action", {
        doActionButton(params) {
            expect.step(`doActionButton type ${params.type} name ${params.name}`);
            params.onClose();
        },
    });

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list action="a1" type="action"><field name="foo"/></list>`,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_data_cell`).click();
    expect.verifySteps(["doActionButton type action name a1", "web_search_read"]);
});

test(`on_create attribute on list arch`, async () => {
    Foo._views = {
        list: `<list editable="bottom" on_create="some.action"><field name="foo"/></list>`,
        form: `<form><field name="foo"/></form>`,
    };
    defineActions([
        {
            id: 1,
            res_model: "foo",
            type: "ir.actions.act_window",
            views: [[false, "list"]],
        },
        {
            id: 2,
            xml_id: "some.action",
            res_model: "foo",
            type: "ir.actions.act_window",
            target: "new",
            views: [[false, "form"]],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_list_button_add`).click();
    expect(`.modal .o_form_view`).toHaveCount(1);
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.modal [name=foo] input`).edit("new");
    await contains(`.modal .o_form_button_save`).click();
    expect(`.modal`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(5);
    expect(queryAllTexts(`.o_data_row .o_data_cell`)).toInclude("new");
});

test.tags("desktop");
test(`editable list view: readonly fields cannot be edited`, async () => {
    Foo._fields.foo = fields.Char({ readonly: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field" readonly="1"/>
            </list>
        `,
    });
    await contains(`.o_field_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row", {
        message: "row should be in edit mode",
    });
    expect(`.o_field_widget[name=foo]`).toHaveClass("o_readonly_modifier", {
        message: "foo field should be readonly in edit mode",
    });
    expect(`.o_field_widget[name=bar]`).not.toHaveClass("o_readonly_modifier", {
        message: "bar field should be editable",
    });
    expect(`.o_field_widget[name=int_field]`).toHaveClass("o_readonly_modifier", {
        message: "int_field field should be readonly in edit mode",
    });
    expect(`.o_data_cell:eq(0)`).toHaveClass("o_readonly_modifier");
});

test.tags("desktop");
test(`editable list view: line with no active element`, async () => {
    Bar._fields.titi = fields.Char();
    Bar._fields.grosminet = fields.Boolean();
    Bar._records = [
        { id: 1, titi: "cui", grosminet: true },
        { id: 2, titi: "cuicui", grosminet: false },
        { id: 3, titi: "cuicuicui", grosminet: false },
    ];
    Foo._records[0].o2m = [1, 2];

    onRpc("web_save", () => expect.step("web_save"));
    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="o2m">
                    <list editable="top">
                        <field name="titi" readonly="1"/>
                        <field name="grosminet" widget="boolean_toggle"/>
                    </list>
                </field>
            </form>
        `,
        resId: 1,
    });
    expect(`.o_data_cell:eq(1) .o_field_widget`).toHaveClass("o_boolean_interactive");

    await contains(`.o_data_cell:eq(1)`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_cell:eq(0)`).toHaveClass("o_readonly_modifier");

    await contains(`.o_data_cell:eq(1) .o_boolean_toggle input`).click();
    expect.verifySteps([]);
});

test.tags("desktop");
test(`editable list view: click on last element after creation empty new line`, async () => {
    Bar._fields.titi = fields.Char({ required: true });
    Bar._fields.int_field = fields.Integer({ required: true });
    Bar._records = [
        { id: 1, titi: "cui", int_field: 2 },
        { id: 2, titi: "cuicui", int_field: 4 },
        { id: 3, titi: "cuicuicui", int_field: 1 },
    ];
    Foo._records[0].o2m = [1, 2];

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="o2m">
                    <list editable="top">
                        <field name="int_field" widget="handle"/>
                        <field name="titi"/>
                    </list>
                </field>
            </form>
        `,
        resId: 1,
    });
    await contains(`.o_field_x2many_list_row_add button`).click();
    await contains(`.o_data_row:last td.o_list_char`).click();
    // This test ensure that they aren't traceback when clicking on the last row.
    expect(`.o_data_row`).toHaveCount(2, { message: "list should have exactly 2 rows" });
});

test(`edit field in editable field without editing the row`, async () => {
    // some widgets are editable in readonly (e.g. priority, boolean_toggle...) and they
    // thus don't require the row to be switched in edition to be edited

    onRpc("web_save", ({ args }) => expect.step("web_save: " + args[1].bar));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="bar" widget="boolean_toggle"/>
            </list>
        `,
    });

    // toggle the boolean value of the first row without editing the row
    expect(`.o_data_row:eq(0) .o_boolean_toggle input`).toBeChecked();
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.o_data_row .o_boolean_toggle input`).click();
    expect(`.o_data_row:eq(0) .o_boolean_toggle input`).not.toBeChecked();
    expect(`.o_selected_row`).toHaveCount(0);
    expect.verifySteps(["web_save: false"]);

    const cellRect = queryFirst(`.o_boolean_toggle_cell`);
    const inputRect = queryFirst(`.o_data_row .o_field_boolean_toggle .form-check`);
    const { paddingRight, paddingLeft } = getComputedStyle(cellRect);
    const expectedSelectedWidth =
        cellRect.clientWidth - parseFloat(paddingRight) - parseFloat(paddingLeft);
    expect(inputRect.clientWidth).not.toEqual(expectedSelectedWidth);
    // toggle the boolean value after switching the row in edition
    expect(`.o_selected_row`).toHaveCount(0);
    await contains(`.o_data_row .o_data_cell .o_field_boolean_toggle`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(inputRect.clientWidth).not.toEqual(expectedSelectedWidth);
    expect.verifySteps([]);
});

test(`basic operations for editable list renderer`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row .o_selected_row`).toHaveCount(0);

    await contains(`.o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`editable list: add a line and discard`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
        domain: [["foo", "=", "yop"]],
    });
    expect(`tbody tr`).toHaveCount(4, { message: "list should contain 4 rows" });
    expect(`.o_data_row`).toHaveCount(1, {
        message: "list should contain one record (and thus 3 empty rows)",
    });
    expect(`.o_pager_value`).toHaveText("1-1", { message: "pager should be correct" });

    await contains(`.o_list_button_add`).click();
    expect(`tbody tr`).toHaveCount(4, { message: "list should still contain 4 rows" });
    expect(`.o_data_row`).toHaveCount(2, {
        message: "list should contain two record (and thus 2 empty rows)",
    });
    expect(`.o_pager_value`).toHaveText("1-2", { message: "pager should be correct" });

    await contains(`.o_form_button_cancel:not(.dropdown-item)`).click();
    expect(`tbody tr`).toHaveCount(4, { message: "list should still contain 4 rows" });
    expect(`.o_data_row`).toHaveCount(1, {
        message: "list should contain one record (and thus 3 empty rows)",
    });
    expect(`.o_pager_value`).toHaveText("1-1", { message: "pager should be correct" });
});

test(`grouped editable list: edit a record and click on "Add a line"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo" required="1"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });

    expect(".o_group_header").toHaveCount(3);
    expect(".o_data_row").toHaveCount(0);

    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(2);

    // edit an existing row and click on "Add a line" => edited record should not be discarded
    await contains(".o_data_row .o_data_cell").click();
    await contains(".o_data_row .o_data_cell .o_field_widget[name=foo] input").edit("coucou");
    await contains(".o_group_field_row_add a").click();
    expect(".o_data_row .o_data_cell:first").toHaveText("coucou");
    expect(".o_data_row").toHaveCount(3);

    // edit the new line, and click again on "Add a line" => created record should not be discarded
    await contains(".o_data_row .o_data_cell .o_field_widget[name=foo] input").edit("new line");
    await contains(".o_group_field_row_add a").click();
    expect(".o_data_row").toHaveCount(4);
});

test(`field changes are triggered correctly`, async () => {
    Foo._onChanges = {
        foo() {
            expect.step("onchange");
        },
    };

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await contains(`.o_field_widget[name=foo] input`).edit("abc");
    expect.verifySteps(["onchange"]);

    await contains(`.o_data_cell:eq(2)`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect.verifySteps([]);
});

test.tags("desktop");
test(`editable list view: basic char field edition`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
    });
    await contains(`.o_field_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await contains(`.o_field_char input`).edit("abc", { confirm: false });
    expect(`.o_field_char input`).toHaveValue("abc", {
        message: "char field has been edited correctly",
    });

    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_field_cell:eq(0)`).toHaveText("abc", {
        message: "changes should be saved correctly",
    });
    expect(`.o_data_row:eq(0)`).not.toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(MockServer.env["foo"].browse(1)[0].foo).toBe("abc", {
        message: "the edition should have been properly saved",
    });
});

test.tags("desktop");
test(`editable list view: edit an invalid row`, async () => {
    Foo._records[0].foo = "";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo" required="1"/>
                <field name="int_field"/>
            </list>`,
    });

    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "",
        "10",
        "blip",
        "9",
        "gnap",
        "17",
        "blip",
        "-4",
    ]);

    // switch first row on edition, then click out
    await contains(`.o_field_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row .o_invalid_cell`).toHaveCount(1);

    await contains(`.o_control_panel`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    // switch again first row on edition, edit, and click out
    await contains(`.o_field_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row .o_invalid_cell`).toHaveCount(1);

    await contains(`.o_field_widget[name=int_field] input`).edit("14");
    await contains(`.o_control_panel`).click();
    expect(`.o_selected_row`).toHaveCount(1);
});

test.tags("desktop");
test(`editable list view: save data when list sorting in edit mode`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { foo: "xyz" }], {
            message: "should correctly save the edited record",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("xyz");
    await contains(`.o_column_sortable`).click();
    expect(`.o_selected_row`).toHaveCount(0);
    expect.verifySteps(["web_save"]);
});

test(`editable list view: the record disappears when it is no longer readable after save`, async () => {
    onRpc("web_save", () => {
        expect.step("web_save");
        // the user lost read access to the record with the save
        MockServer.env["foo"].unlink([1]);
        return [];
    });
    onRpc("web_search_read", () => expect.step("web_search_read"));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect.verifySteps(["web_search_read"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("xyz");
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_selected_row`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell`)).not.toInclude("xyz");
    expect(`.o_notification`).toHaveCount(0);
    expect.verifySteps(["web_save", "web_search_read"]);
});

test.tags("desktop");
test(`editable list view: check that controlpanel buttons are updating when groupby applied`, async () => {
    Foo._fields.foo = fields.Char({ required: true });
    Foo._views = {
        "list,3": `<list editable="top"><field name="display_name"/><field name="foo"/></list>`,
        "search,9": `
            <search>
                <filter string="candle" name="itsName" context="{'group_by': 'foo'}"/>
            </search>
        `,
    };

    defineActions([
        {
            id: 11,
            name: "Partners Action 11",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [9, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(11);
    await contains(`.o_list_button_add`).click();
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_form_button_save`).toHaveCount(1, {
        message: "Should have 2 save button (small and xl screens)",
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("candle");
    expect(`.o_list_button_add`).toHaveCount(1, {
        message: "Create available as list is grouped",
    });
    expect(`.o_form_button_save`).toHaveCount(0, {
        message: "Save not available as no row in edition",
    });
});

test.tags("desktop");
test(`editable list view: check that add button is present when groupby applied`, async () => {
    Foo._fields.foo = fields.Char({ required: true });
    Foo._views = {
        "list,3": `<list editable="top"><field name="display_name"/><field name="foo"/></list>`,
        "form,4": `<form><field name="display_name"/><field name="foo"/></form>`,
        "search,9": `
            <search>
                <filter string="candle" name="itsName" context="{'group_by': 'foo'}"/>
            </search>
        `,
    };

    defineActions([
        {
            id: 11,
            name: "Partners Action 11",
            res_model: "foo",
            views: [
                [3, "list"],
                [4, "form"],
            ],
            search_view_id: [9, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(11);
    expect(`.o_list_button_add`).toHaveCount(1);

    await contains(`.o_searchview_input`).click();
    await contains(`.o_menu_item:contains(candle)`).click();
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_list_view`).toHaveCount(1);

    await contains(`.o_list_button_add`).click();
    expect(`.o_form_view`).toHaveCount(1);
});

test(`list view not groupable`, async () => {
    Foo._views = {
        search: `
            <search>
                <filter context="{'group_by': 'foo'}" name="foo"/>
            </search>
        `,
    };

    onRpc("formatted_read_group", () => {
        throw new Error("Should not do a formatted_read_group RPC");
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="display_name"/>
                <field name="foo"/>
            </list>
        `,
        searchMenuTypes: ["filter", "favorite"],
        context: { search_default_foo: 1 },
    });
    expect(`.o_control_panel div.o_search_options div.o_group_by_menu`).toHaveCount(0, {
        message: "there should not be groupby menu",
    });
    expect(getFacetTexts()).toEqual([]);
});

test("group order by count", async () => {
    let readGroupCount = 0;
    onRpc("foo", "web_read_group", ({ kwargs, method }) => {
        if (readGroupCount < 2) {
            readGroupCount++;
        } else {
            expect.step(`${method} ${kwargs.groupby} order by ${kwargs.order}`);
        }
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list>
                    <field name="foo"/>
                    <field name="bar"/>
                </list>`,
    });
    await toggleSearchBarMenu();
    await selectGroup("foo");
    await selectGroup("currency_id");
    expect("tr.o_group_header").toHaveCount(3, { message: "list should be grouped" });
    await contains(".o_searchview_facet_label").click();
    expect.verifySteps(["web_read_group foo,currency_id order by __count DESC"]);
    await contains("tr.o_group_header:eq(0)").click();
    expect.verifySteps(["web_read_group currency_id order by __count DESC"]);
    await contains(".o_searchview_facet_label").click();
    expect.verifySteps(["web_read_group foo,currency_id order by __count ASC"]);
    await contains(".o_searchview_facet_label").click();
    expect.verifySteps(["web_read_group foo,currency_id order by __count DESC"]);
});

test("order by count reset", async () => {
    let readGroupCount = 0;
    onRpc("foo", "web_read_group", ({ kwargs, method }) => {
        if (readGroupCount < 2) {
            readGroupCount++;
        } else {
            expect.step(`${method} ${kwargs.groupby} order by ${kwargs.order}`);
        }
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list>
                    <field name="foo"/>
                    <field name="bar"/>
                </list>`,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '=', 0)]"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await selectGroup("foo");
    await selectGroup("currency_id");
    await toggleMenuItem("My Filter");
    await contains(".o_searchview_facet_label").click();
    expect.verifySteps([
        "web_read_group foo,currency_id order by ",
        "web_read_group foo,currency_id order by __count DESC",
    ]);
    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");
    expect.verifySteps(["web_read_group foo,currency_id order by __count DESC"]);
    await toggleMenuItem("My Filter");
    expect.verifySteps(["web_read_group foo,currency_id order by __count DESC"]);
    await toggleMenuItem("Currency");
    expect.verifySteps(["web_read_group foo order by __count DESC"]);
    await toggleMenuItem("Foo");
    await toggleMenuItem("Foo");
    expect.verifySteps(["web_read_group foo order by "]);
});

test.tags("desktop");
test(`selection changes are triggered correctly on desktop`, async () => {
    patchWithCleanup(ListController.prototype, {
        setup() {
            super.setup();

            onPatched(() => expect.step("patched"));
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no record should be selected",
    });
    expect.verifySteps([]);

    // tbody checkbox click
    await contains(`tbody .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(1, {
        message: "only 1 record should be selected",
    });
    expect.verifySteps(["patched"]);

    await contains(`tbody .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no record should be selected",
    });
    expect.verifySteps(["patched"]);

    // head checkbox click
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(4, {
        message: "all records should be selected",
    });
    expect.verifySteps(["patched"]);

    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no records should be selected",
    });
    expect.verifySteps(["patched"]);
});

test.tags("mobile");
test(`selection changes are triggered correctly on mobile`, async () => {
    patchWithCleanup(ListController.prototype, {
        setup() {
            super.setup();

            onPatched(() => expect.step("patched"));
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(0, {
        message: "no record should be selected",
    });
    expect.verifySteps([]);

    // tbody checkbox click
    await clickRecordSelector();
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(1, {
        message: "only 1 record should be selected",
    });
    expect.verifySteps(["patched"]);

    await clickRecordSelector();
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(0, {
        message: "no record should be selected",
    });
    expect.verifySteps(["patched"]);
});

test.tags("desktop");
test(`Row selection checkbox can be toggled by clicking on the cell`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no record should be selected",
    });

    await contains(`tbody .o_list_record_selector`).click();
    expect(`tbody .o_list_record_selector input:checked`).toHaveCount(1);
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(1, {
        message: "only 1 record should be selected",
    });

    await contains(`tbody .o_list_record_selector`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(0);
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no record should be selected",
    });

    await contains(`thead .o_list_record_selector`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(5);
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(4, {
        message: "all records should be selected",
    });

    await contains(`thead .o_list_record_selector`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(0);
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no record should be selected",
    });
});

test.tags("desktop");
test(`head selector is toggled by the other selectors`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
    });
    expect(`thead .o_list_record_selector input`).not.toBeChecked({
        message: "Head selector should be unchecked",
    });

    await contains(`.o_group_header:nth-child(2)`).click();
    await contains(`thead .o_list_record_selector input`).click();
    expect(`tbody .o_list_record_selector input:checked`).toHaveCount(3, {
        message: "All visible checkboxes should be checked",
    });

    await contains(`.o_group_header:eq(0)`).click();
    expect(`thead .o_list_record_selector input`).not.toBeChecked({
        message: "Head selector should be unchecked",
    });

    await contains(`tbody:nth-child(2) .o_list_record_selector input`).click();
    expect(`thead .o_list_record_selector input`).toBeChecked({
        message: "Head selector should be checked",
    });

    await contains(`tbody .o_list_record_selector input`).click();
    expect(`thead .o_list_record_selector input`).not.toBeChecked({
        message: "Head selector should be unchecked",
    });

    await contains(`.o_group_header`).click();
    expect(`thead .o_list_record_selector input`).toBeChecked({
        message: "Head selector should be checked",
    });
});

test.tags("desktop");
test(`header checkbox is indeterminate when only some records are selected`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });
    const headerInput = () => queryFirst(`thead .o_list_record_selector input`);

    // No selection: unchecked, not indeterminate
    expect(`thead .o_list_record_selector input`).not.toBeChecked();
    expect(headerInput().indeterminate).toBe(false);

    // One out of four records selected: indeterminate
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`thead .o_list_record_selector input`).toBeChecked({ indeterminate: true });
    expect(headerInput().indeterminate).toBe(true);

    // Clicking the header checkbox while indeterminate clears the selection
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0);
    expect(`thead .o_list_record_selector input`).not.toBeChecked();
    expect(headerInput().indeterminate).toBe(false);

    // Select all: fully checked, not indeterminate
    await contains(`thead .o_list_record_selector input`).click();
    expect(`thead .o_list_record_selector input`).toBeChecked();
    expect(headerInput().indeterminate).toBe(false);

    // Deselect one record: indeterminate again
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`thead .o_list_record_selector input`).toBeChecked({ indeterminate: true });
    expect(headerInput().indeterminate).toBe(true);
});

test.tags("desktop");
test(`clicking the indeterminate header checkbox unselects all records`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });

    // select 2 records out of 4 => header checkbox is indeterminate
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(2);
    expect(`thead .o_list_record_selector input`).toBeChecked({ indeterminate: true });

    // clicking the header checkbox clears the selection instead of selecting all
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0);
    expect(`thead .o_list_record_selector input`).not.toBeChecked();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
});

test.tags("desktop");
test(`clicking the indeterminate header checkbox unselects all records (grouped)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });

    // open first group (2 records) and select one of them => header is indeterminate
    await contains(`.o_group_header`).click();
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`thead .o_list_record_selector input`).toBeChecked({ indeterminate: true });

    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0);
    expect(`thead .o_list_record_selector input`).not.toBeChecked();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
});

test.tags("desktop");
test(`pressing Escape in a readonly list clears the selection`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });

    // Press escape with focus in cells
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(1);
    expect(`thead .o_list_record_selector input`).toBeChecked({ indeterminate: true });
    await press("Escape");
    await animationFrame();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "all records should be deselected after pressing Escape",
    });

    // Press escape without focus in cells
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(1);
    expect(`thead .o_list_record_selector input`).toBeChecked({ indeterminate: true });
    getFixture().focus();
    await press("Escape");
    await animationFrame();
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "all records should be deselected after pressing Escape",
    });
});

test.tags("desktop");
test(`selection box is properly displayed (single page)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    // select a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("1\nselected");

    // select all records of first page (the header checkbox first clears the
    // partial selection, then selects everything)
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("4\nselected");

    // unselect a record
    await contains(`.o_data_row .o_list_record_selector input:eq(1)`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("3\nselected");

    await contains(`.o_unselect_all`).click();
    expect(`.o_selection_box`).toHaveCount(0, {
        message: "selection options are no longer visible",
    });
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no records should be selected",
    });
});

test.tags("desktop");
test(`selection box is properly displayed (multi pages) on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="3"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    // select a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("1\nselected");

    // select all records of first page (the header checkbox first clears the
    // partial selection, then selects everything)
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);
    expect(`.o_selection_box`).toHaveText("3\nselected\n Select all 4");

    // select all domain
    await contains(`.o_selection_box .o_select_domain`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    await contains(`.o_unselect_all`).click();
    expect(`.o_selection_box`).toHaveCount(0, {
        message: "selection options are no longer visible",
    });
});

test.tags("mobile");
test("selection box is properly displayed (multi pages) on mobile", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list limit="3">
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
        loadActionMenus: true,
    });

    expect(".o_data_row").toHaveCount(3);
    expect(".o_selection_box").toHaveCount(0);

    // select a record
    await longPress(".o_data_row:nth-child(1)");
    await animationFrame();

    expect(".o_selection_box").toHaveCount(1);
    expect(".o_selection_box .o_select_domain").toHaveCount(1);
    expect(".o_selection_box").toHaveText("1\nselected\nAll");
    expect(".o_selection_box").toHaveCount(1);
    expect("div.o_control_panel .o_cp_action_menus").toHaveCount(1);

    await toggleActionMenu();

    expect(getMenuItemTexts()).toEqual(["Export", "Duplicate", "Delete"]);
    // select all records of first page
    await longPress(".o_data_row:nth-child(2)");
    await longPress(".o_data_row:nth-child(3)");
    await animationFrame();

    expect(".o_selection_box").toHaveCount(1);
    expect(".o_selection_box .o_select_domain").toHaveCount(1);
    expect(".o_selection_box").toHaveText("3\nselected\nAll");

    expect(".o_select_domain").toHaveCount(1);

    // select all domain
    await contains(".o_selection_box .o_select_domain").click();
    expect(".o_selection_box").toHaveCount(1);
    expect(".o_selection_box").toHaveText("All 4 selected");
});

test.tags("desktop");
test(`selection box shows '+' suffix on selection count beyond count_limit`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2" count_limit="3"><field name="foo"/><field name="bar"/></list>`,
    });
    // select all records of first page
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_selection_box`).toHaveText("2\nselected\n Select all 3+");
    // select all domain
    await contains(`.o_selection_box .o_select_domain`).click();
    expect(`.o_selection_box`).toHaveText("All 3+ selected");
});

test.tags("desktop");
test(`selection box is properly displayed (group list)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    // open first group
    await contains(`.o_group_header`).click();

    // select a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("1\nselected");

    // select all records of first page (the header checkbox first clears the
    // partial selection, then selects everything)
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);
    expect(`.o_selection_box`).toHaveText("2\nselected\n Select all 4");

    // select all domain
    await contains(`.o_selection_box .o_select_domain`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    await contains(`.o_unselect_all`).click();
    expect(`.o_selection_box`).toHaveCount(0, {
        message: "selection options are no longer visible",
    });
});

test.tags("desktop");
test(`selection box: grouped list, all groups folded`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_searchview`).toHaveCount(1);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    expect(`.o_cp_action_menus`).toHaveCount(1);

    // click on the checkbox in the thead
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_cp_action_menus`).toHaveCount(0);
    expect(`.o_searchview`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // remove selection by clicking on the cross in the selection box
    await contains(`.o_unselect_all`).click();
    expect(`.o_selection_box`).toHaveCount(0);

    // click again on the checkbox in the thead
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // remove selection by clicking on the checkbox in the thead
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_searchview`).toHaveCount(1);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
});

test.tags("desktop");
test(`selection box in grouped list, multi pages`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list groups_limit="2"><field name="foo"/><field name="bar"/></list>',
        groupBy: ["int_field"],
    });

    expect(".o_group_header").toHaveCount(2);
    expect(".o_selection_box").toHaveCount(0);
    expect(".o_pager_value").toHaveText("1-2");
    expect(".o_pager_limit").toHaveText("4");

    // open first group and select all records of first page
    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(1);
    await contains("thead .o_list_record_selector input").click();
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(1);
    expect(".o_selection_box .o_select_domain").toHaveCount(1);
    expect(queryOne(".o_selection_box").innerText.replace(/\s+/g, " ").trim()).toBe(
        "1 selected Select all" // we don't know the total count, so we don't display it
    );

    // select all domain
    await contains(".o_selection_box .o_select_domain").click();
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(1);
    expect(".o_selection_box").toHaveText("All 4 selected");
});

test.tags("desktop");
test(`selection box: grouped list, select domain, open group`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list><field name="foo"/><field name="bar"/></list>',
        groupBy: ["foo"],
    });

    expect(".o_group_header").toHaveCount(3);
    expect(".o_data_row").toHaveCount(0);
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(0);

    // select all domain by ticking the thead checkbox
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // open first group
    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(2);
    expect(".o_data_row .o_list_record_selector input:checked").toHaveCount(2);

    // open another group
    await contains(queryAll(".o_group_header")[1]).click();
    expect(".o_data_row").toHaveCount(3);
    expect(".o_data_row .o_list_record_selector input:checked").toHaveCount(3);
});

test.tags("desktop");
test(`selection box: grouped list, select domain, use pager (inside group)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list limit="2"><field name="foo"/><field name="bar"/></list>',
        groupBy: ["bar"],
    });

    expect(".o_group_header").toHaveCount(2);
    expect(".o_data_row").toHaveCount(0);
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(0);

    // open second group and select all domain
    await contains(queryAll(".o_group_header")[1]).click();
    await contains("thead .o_list_record_selector input").click();
    await contains(".o_selection_box .o_select_domain").click();
    expect(".o_data_row").toHaveCount(2);
    expect(".o_group_header .o_pager_value").toHaveText("1-2");
    expect(".o_group_header .o_pager_limit").toHaveText("3");
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(1);
    expect(".o_selection_box").toHaveText("All 4 selected");

    // click pager next in the opened group
    await contains(".o_group_header .o_pager_next").click();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row .o_list_record_selector input:checked").toHaveCount(1);
    expect(".o_selection_box").toHaveText("All 4 selected");
});

test.tags("desktop");
test(`selection box: grouped list, select domain, use main pager`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list groups_limit="2"><field name="foo"/><field name="bar"/></list>',
        groupBy: ["foo"],
    });

    expect(".o_group_header").toHaveCount(2);
    expect(".o_data_row").toHaveCount(0);
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(0);

    // select all domain by ticking the thead checkbox
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // go to second page
    await contains(".o_pager_next").click();
    expect(".o_group_header").toHaveCount(1);
    expect(".o_data_row").toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // open a group
    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row .o_list_record_selector input:checked").toHaveCount(1);

    // go to previous page and come back, to check that selection is still ok
    await contains(".o_pager_previous").click();
    await contains(".o_pager_next").click();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row .o_list_record_selector input:checked").toHaveCount(1);
    expect(`.o_selection_box`).toHaveText("All 4 selected");
});

test.tags("desktop");
test(`selection box: grouped list, select domain, reduce limit`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list><field name="foo"/><field name="bar"/></list>',
        groupBy: ["foo"],
    });

    expect(".o_group_header").toHaveCount(3);
    expect(".o_data_row").toHaveCount(0);
    expect(".o_control_panel_actions .o_selection_box").toHaveCount(0);

    // select all domain by ticking the thead checkbox
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // reduce limit to 2
    await contains(".o_pager_value").click();
    await contains("input.o_pager_value").edit("1-2");
    expect(".o_group_header").toHaveCount(2);
    expect(`.o_selection_box`).toHaveText("All 4 selected");
});

test.tags("desktop");
test(`selection box is displayed as first action button`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="x" type="object" class="plaf" string="plaf"/>
                    <button name="y" type="object" class="plouf" string="plouf"/>
                </header>
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    // select a record
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    const firstElement = queryFirst(`.o_control_panel_actions > div`).firstElementChild;
    expect(firstElement).toBe(queryFirst(`.o_control_panel_actions .o_selection_box`), {
        message: "last element should selection box",
    });
    expect(`.o_selection_box`).toHaveText("1\nselected");
});

test.tags("desktop");
test(`selection box: select domain, then untick a record`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    // select all records of first page
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);
    expect(queryOne(".o_selection_box").innerText.replace(/\s+/g, " ").trim()).toBe(
        "2 selected Select all 4"
    );

    // select domain
    await contains(`.o_selection_box .o_select_domain`).click();
    expect(`.o_selection_box`).toHaveText("All 4 selected");

    // untick a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(queryOne(`.o_selection_box`).innerText.replace(/\s+/g, " ").trim()).toBe("1 selected");
    expect(`thead .o_list_record_selector input`).not.toBeChecked();
});

test.tags("desktop");
test(`selection box is not removed after multi record edition`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4, { message: "there should be 4 records" });
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0, {
        message: "list selection box should not be displayed",
    });

    // select all records
    await contains(`.o_list_record_selector input`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1, {
        message: "list selection box should be displayed",
    });
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(4, {
        message: "all 4 records should be selected",
    });

    // edit selected records
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_data_row [name=foo] input`).edit("legion");
    await contains(`.modal-dialog button.btn-primary`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1, {
        message: "list selection box should still be displayed",
    });
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(4, {
        message: "same records should be selected",
    });
});

test.tags("desktop");
test(`selection is reset on reload`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
            </list>
        `,
    });
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    expect(`tfoot .o_list_number`).toHaveText("32", {
        message: "total should be 32 (no record selected)",
    });

    // select first record
    await contains(`tbody .o_list_record_selector input`).click();
    expect(`tbody .o_list_record_selector input:eq(0)`).toBeChecked({
        message: "first row should be selected",
    });
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
    expect(`tfoot .o_list_number`).toHaveText("10", {
        message: "total should be 10 (first record selected)",
    });

    await contains(`.o_pager_value`).click();
    await contains(`input.o_pager_value`).edit("1-4");
    expect(`tbody .o_list_record_selector input:eq(0)`).not.toBeChecked({
        message: "first row should be selected",
    });
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
    expect(`tfoot .o_list_number`).toHaveText("32", {
        message: "total should be 10 (first record selected)",
    });
});

test.tags("desktop");
test(`selection is kept on render without reload`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
            </list>
        `,
        groupBy: ["foo"],
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    // open blip grouping and check all lines
    await contains(`.o_group_header:contains(blip)`).click();
    await contains(`.o_data_row input`).click();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);

    // open yop grouping and verify blip are still checked
    await contains(`.o_group_header:contains(yop)`).click();
    expect(`.o_data_row input:checked`).toHaveCount(1, {
        message: "opening a grouping does not uncheck others",
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);

    // close and open blip grouping and verify blip are unchecked
    await contains(`.o_group_header:contains(blip)`).click();
    await contains(`.o_group_header:contains(blip)`).click();
    expect(`.o_data_row input:checked`).toHaveCount(0, {
        message: "opening and closing a grouping uncheck its elements",
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);
});

test.tags("desktop");
test(`select a record in list grouped by date with granularity`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["date:year"],
        // keep the actionMenus, it is relevant as it computes isM2MGrouped which crashes if we
        // don't correctly extract the fieldName/granularity from the groupBy
        actionMenus: {},
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(0);

    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(1);

    await contains(`.o_data_row .o_list_record_selector`).click();
    expect(`.o_control_panel_actions .o_selection_box`).toHaveCount(1);
});

test.tags("desktop");
test(`aggregates are computed correctly on desktop`, async () => {
    // map: foo record id -> qux value
    const quxVals = { 1: 1.0, 2: 2.0, 3: 3.0, 4: 0 };

    Foo._records = Foo._records.map((r) => ({
        ...r,
        qux: quxVals[r.id],
    }));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
                <field name="qux" avg="Average"/>
            </list>
        `,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '=', 0)]"/>
            </search>
        `,
    });
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32", "1.50"]);

    await contains(`tbody .o_list_record_selector input:eq(0)`).click();
    await contains(`tbody .o_list_record_selector input:eq(3)`).click();
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "6", "0.50"]);

    // the header checkbox first clears the partial selection, then selects
    // everything: in both cases the aggregates cover all the records
    await contains(`thead .o_list_record_selector input`).click();
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32", "1.50"]);
    await contains(`thead .o_list_record_selector input`).click();
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32", "1.50"]);

    // Let's update the view to dislay NO records
    await contains(`.o_unselect_all`).click();
    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");
    expect(queryAllTexts(`tfoot td`)).toEqual([""]);
});

test.tags("mobile");
test(`aggregates are computed correctly on mobile`, async () => {
    // map: foo record id -> qux value
    const quxVals = { 1: 1.0, 2: 2.0, 3: 3.0, 4: 0 };

    Foo._records = Foo._records.map((r) => ({
        ...r,
        qux: quxVals[r.id],
    }));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
                <field name="qux" avg="Average"/>
            </list>
        `,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '=', 0)]"/>
            </search>
        `,
    });
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32", "1.50"]);

    await longPress("tbody td.o_data_cell:eq(0)");
    await longPress("tbody td.o_data_cell:eq(9)");
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "6", "0.50"]);

    await contains(`thead th`).click();
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32", "1.50"]);

    // Let's update the view to dislay NO records
    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");
    expect(queryAllTexts(`tfoot td`)).toEqual([""]);
});

test(`aggregates are computed correctly in grouped lists`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["m2o"],
        arch: `<list editable="bottom"><field name="foo"/><field name="int_field" sum="Sum"/></list>`,
    });
    expect(`.o_group_header:eq(0) td:eq(-1)`).toHaveText("23", {
        message: "first group total should be 23",
    });
    expect(`.o_group_header:eq(1) td:eq(-1)`).toHaveText("9", {
        message: "second group total should be 9",
    });
    expect(`tfoot td:eq(-1)`).toHaveText("32", { message: "total should be 32" });
    await contains(`.o_group_header:eq(0)`).click();
    await clickRecordSelector();
    expect(`tfoot td:eq(-1)`).toHaveText("10", {
        message: "total should be 10 as first record of first group is selected",
    });
});

test(`aggregates are formatted correctly in grouped lists`, async () => {
    // in this scenario, there is a widget on an aggregated field, and this widget has no
    // associated formatter, so we fallback on the formatter corresponding to the field type
    registry.category("fields").add("my_float", floatField);
    Foo._records[0].qux = 5.1654846456;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="qux" widget="my_float" sum="Sum"/>
            </list>
        `,
        groupBy: ["int_field"],
    });
    expect(queryAllTexts(`.o_group_header .o_list_number`)).toEqual([
        "9.00",
        "13.00",
        "5.17",
        "-3.00",
    ]);
});

test(`monetary aggregates in grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="amount" sum="Sum"/>
                <field name="qux" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:first`).click();
    await contains(`.o_group_header:last`).click();
    // Don't handle currencies in aggregates for non monetary fields even with the widget:
    // it is bad practice and the server won't send the information anyway
    expect(`.o_group_header:first`).toHaveText("USD 3 records $ 800.00 19.00", { inline: true });
    expect(`.o_group_header:last`).toHaveText("EUR 1 record 1,200.00 € 0.40", { inline: true });
    expect(`.o_list_footer .o_list_number span:first`).toHaveText("$ 1,400.00?");
    await toggleMultiCurrencyPopover(".o_list_footer .o_list_number span:first sup");
    expect(".o_multi_currency_popover").toHaveCount(1);
    expect(".o_multi_currency_popover").toHaveText("2,800.00 € at $ 0.50 on Jun 13");
});

test(`monetary aggregates in grouped list (!= currencies in same group)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:first`).click();
    await contains(`.o_group_header:last`).click();
    expect(`.o_group_header:first`).toHaveText("No 1 record $ 0.00", { inline: true });
    expect(`.o_group_header:last`).toHaveText("Yes 3 records $ 2,000.00?", { inline: true });
    expect(`.o_list_footer .o_list_number span`).toHaveText("$ 2,000.00?");
});

test(`monetary aggregates in grouped list (aggregate that is not a sum)`, async () => {
    Foo._fields.amount = fields.Monetary({ currency_field: "currency_id", aggregator: "max" });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="amount" max="Max"/>
                <field name="currency_id"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_group_header:first`).toHaveText("No 1 record $ 0.00", { inline: true });
    expect(`.o_group_header:last`).toHaveText("Yes 3 records 1,200.00", { inline: true });
    // the maximum of the "Yes" group can't be converted, so the total has no currency
    expect(`.o_list_footer .o_list_number span`).toHaveText("1,200.00");
});

test(`monetary aggregates in grouped list (sum_currency aggregator)`, async () => {
    Foo._fields.amount = fields.Monetary({
        currency_field: "currency_id",
        aggregator: "sum_currency",
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="amount" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    // aggregates are already in the company currency, the total doesn't convert them again
    expect(`.o_group_header:first`).toHaveText("USD 3 records $ 800.00", { inline: true });
    expect(`.o_group_header:last`).toHaveText("EUR 1 record $ 1,200.00", { inline: true });
    expect(`.o_list_footer .o_list_number span`).toHaveText("$ 2,000.00?");
});

test(`monetary aggregates in grouped list (!= currencies in same group, delete)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
        groupBy: ["bar"],
        actionMenus: {},
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_group_header:last`).toHaveText("Yes 3 records $ 2,000.00?", { inline: true });
    await contains(`.o_group_header:last`).click();
    expect(`.o_data_row`).toHaveCount(3);
    await selectAllRecords();
    expect(`.o_data_row_selected`).toHaveCount(3);
    await toggleActionMenu();
    await toggleMenuItem("Delete");
    await contains(`.o_dialog footer .btn-danger`).click(); // confirm
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header:last`).toHaveText("No 1 record $ 0.00", { inline: true });
});

test(`monetary aggregates in grouped list: add a new group`, async () => {
    onRpc("name_create", () => {
        expect.step("name_create");
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_group_by="m2o">
                <field name="foo"/>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(".o_group_name")).toEqual(["Value 1 3 records", "Value 2 1 record"]);
    expect(`.o_list_footer td > button`).toHaveText("Add a M2o");
    await contains(`.o_list_footer td > button`).click();
    await contains(`.o_list_footer td input`).edit("New group", { confirm: false });
    await contains(`.o_list_footer .o_list_group_confirm`).click();
    expect.verifySteps(["name_create"]);
    expect(queryAllTexts(".o_group_name")).toEqual([
        "Value 1 3 records",
        "Value 2 1 record",
        "New group 0 record",
    ]);
});

test(`list with monetary field with attribute column_invisible="1"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="qux" widget="monetary" sum="Sum" column_invisible="1"/>
                <field name="currency_id"/>
            </list>
        `,
    });

    expect(`.o_data_row`).toHaveCount(4);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "EUR",
        "blip",
        "USD",
        "gnap",
        "USD",
        "blip",
        "USD",
    ]);
});

test(`handle false values in aggregates`, async () => {
    Foo._fields.false_amount = fields.Monetary({ currency_field: "currency_test" });
    Foo._fields.currency_test = fields.Many2one({ relation: "res.currency", default: 1 });
    onRpc("web_read_group", ({ parent }) => {
        expect.step("web_read_group");
        const res = parent();
        res.groups[1]["qux:sum"] = false;
        res.groups[1]["false_amount:sum"] = false;
        return res;
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="qux" sum="Sum"/>
                <field name="amount"/>
                <field name="false_amount"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect.verifySteps(["web_read_group"]);
    expect(`.o_group_header:first`).toHaveText("No 1 record 9.00 $ 0.00 $ 0.00", { inline: true });
    expect(`.o_group_header:last`).toHaveText("Yes 3 records $ 2,000.00?", {
        inline: true,
        message: "false values are just hidden except for monetary field with multiple currencies",
    });
});

test(`aggregates in grouped lists with buttons`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["m2o"],
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
                <button name="a" type="object"/>
                <field name="qux" sum="Sum"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_list_number`)).toEqual(["23", "6.40", "9", "13.00", "32", "19.40"]);
});

test(`date field aggregates in grouped lists`, async () => {
    // this test simulates a scenario where a date field has a aggregator
    // and the web_read_group thus return a value for that field for each group

    onRpc("web_read_group", ({ parent }) => {
        const res = parent();
        res.groups[0].date = "2021-03-15";
        res.groups[1].date = "2021-02-11";
        return res;
    });
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["m2o"],
        arch: `
            <list>
                <field name="foo"/>
                <field name="date"/>
            </list>
        `,
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        `Value 1 3 records`,
        `Value 2 1 record`,
    ]);
});

test(`hide aggregated value in grouped lists when no data provided by RPC call`, async () => {
    onRpc("web_read_group", ({ parent }) => {
        const res = parent();
        for (const group of res.groups) {
            delete group["qux:sum"];
        }
        return res;
    });
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["bar"],
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="qux" widget="float_time" sum="Sum"/>
            </list>
        `,
    });
    expect(`tfoot`).toHaveText("", { message: "There isn't any aggregated value" });
});

test(`aggregates are updated when a line is edited`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="int_field" sum="Sum"/></list>`,
    });
    expect(`span[data-tooltip="Sum"]`).toHaveText("32", { message: "current total should be 32" });

    await contains(`tr.o_data_row td.o_data_cell`).click();
    await contains(`td.o_data_cell input`).edit("15");
    expect(`span[data-tooltip="Sum"]`).toHaveText("37", { message: "current total should be 37" });
});

test(`aggregates are formatted according to field widget`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="qux" widget="float_time" sum="Sum"/>
            </list>
        `,
    });
    expect(`tfoot`).toHaveText("19h 24m", {
        message: "total should be formatted as a float_time",
    });
});

test(`aggregates are formatted according to field widget with options`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="qux" widget="float_time" sum="Sum" options="{'unit': 'minutes', 'show_seconds': true}"/>
            </list>
        `,
    });
    expect(`tfoot`).toHaveText("19m 24s", {
        message: "total should be formatted as a float_time",
    });
});

test(`aggregates of monetary widget with no currency data in grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["bar"],
        arch: `
            <list>
                <field name="qux" widget="monetary" options="{'currency_field': 'currency_id'}" sum="Sum"/>
                <field name="currency_id" column_invisible="True"/>
            </list>`,
    });
    expect(`tfoot`).toHaveText("19.40", {
        message: "aggregates monetary should still be displayed without currency",
    });
});

test(`aggregates of monetary field with no currency field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="amount" widget="monetary" sum="Sum"/></list>`,
    });
    expect(`.o_data_row td:not(.o_list_record_selector):eq(0)`).toHaveText("1,200.00", {
        message: "field should still be formatted based on currency",
    });
    expect(`tfoot`).toHaveText("2,000.00", {
        message: "aggregates monetary should still be displayed without currency",
    });
});

test(`aggregates monetary (same currency)`, async () => {
    Foo._records[0].currency_id = 1;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "$ 1,200.00",
        "$ 500.00",
        "$ 300.00",
        "$ 0.00",
    ]);
    expect(`tfoot`).toHaveText("$ 2,000.00");
});

test(`aggregates monetary (different currencies)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "1,200.00 €",
        "$ 500.00",
        "$ 300.00",
        "$ 0.00",
    ]);
    expect(`tfoot`).toHaveText("$ 1,400.00?");
    await toggleMultiCurrencyPopover("tfoot span sup");
    expect(".o_multi_currency_popover").toHaveCount(1);
    expect(".o_multi_currency_popover").toHaveText("2,800.00 € at $ 0.50 on Jun 13");
});

test(`aggregates monetary (different currencies and empty rate)`, async () => {
    Currency._records[1].rate_date = false;
    Currency._records[1].inverse_rate = 1;
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "1,200.00 €",
        "$ 500.00",
        "$ 300.00",
        "$ 0.00",
    ]);
    expect(`tfoot`).toHaveText("$ 2,000.00?");
    await toggleMultiCurrencyPopover("tfoot span sup");
    expect(".o_multi_currency_popover").toHaveCount(1);
    expect(".o_multi_currency_popover").toHaveText("2,000.00 € at $ 1.00");
});

test(`aggregates monetary (currency field not in view)`, async () => {
    Foo._fields.currency_test = fields.Many2one({ relation: "res.currency", default: 1 });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum" options="{'currency_field': 'currency_test'}"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "1,200.00",
        "500.00",
        "300.00",
        "0.00",
    ]);
    expect(`tfoot`).toHaveText("2,000.00");
});

test(`aggregates monetary (currency field in view)`, async () => {
    Foo._fields.amount = fields.Monetary({ currency_field: "currency_test" });
    Foo._fields.currency_test = fields.Many2one({ relation: "res.currency", default: 1 });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_test"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "$ 1,200.00",
        "$ 500.00",
        "$ 300.00",
        "$ 0.00",
    ]);
    expect(`tfoot`).toHaveText("$ 2,000.00");
});

test(`aggregates monetary (currency field not set)`, async () => {
    Foo._fields.amount = fields.Monetary({ currency_field: "currency_test" });
    Foo._fields.currency_test = fields.Many2one({ relation: "res.currency" });
    Foo._records[0].currency_test = 1;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_test"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "$ 1,200.00",
        "500.00",
        "300.00",
        "0.00",
    ]);
    expect(`tfoot`).toHaveText("$ 2,000.00?");
    await toggleMultiCurrencyPopover("tfoot span sup");
    expect(".o_multi_currency_popover").toHaveCount(1);
    expect(".o_multi_currency_popover").toHaveText("2,000.00 without currency");
});

test(`aggregates monetary (currency field not set on first record)`, async () => {
    Foo._fields.amount = fields.Monetary({ currency_field: "currency_test" });
    Foo._fields.currency_test = fields.Many2one({ relation: "res.currency" });
    Foo._records[1].currency_test = 1;
    Foo._records[2].currency_test = 2;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" widget="monetary" sum="Sum"/>
                <field name="currency_test"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "1,200.00",
        "$ 500.00",
        "300.00 €",
        "0.00",
    ]);
    expect(`tfoot`).toHaveText("$ 1,850.00?");
    await toggleMultiCurrencyPopover("tfoot span sup");
    expect(".o_multi_currency_popover").toHaveCount(1);
    expect(".o_multi_currency_popover").toHaveText(
        "3,700.00 € at $ 0.50 on Jun 13\n1,850.00 without currency"
    );
});

test(`aggregates monetary with custom digits (same currency)`, async () => {
    Foo._records = Foo._records.map((record) => ({
        ...record,
        currency_id: 1,
    }));

    patchWithCleanup(currencies[1], { digits: [42, 4] });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="amount" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody [name='amount']`)).toEqual([
        "$ 1,200.0000",
        "$ 500.0000",
        "$ 300.0000",
        "$ 0.0000",
    ]);
    expect(`tfoot`).toHaveText("$ 2,000.0000");
});

test(`aggregates float with monetary widget and custom digits (same currency)`, async () => {
    Foo._records = Foo._records.map((record) => ({
        ...record,
        currency_id: 1,
    }));

    patchWithCleanup(currencies[1], { digits: [42, 4] });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="qux" widget="monetary" sum="Sum"/>
                <field name="currency_id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_monetary_cell`)).toEqual([
        "$ 0.4000",
        "$ 13.0000",
        "$ -3.0000",
        "$ 9.0000",
    ]);
    expect(`tfoot`).toHaveText("$ 19.4000");
});

test(`currency_field is taken into account when formatting monetary values`, async () => {
    Foo._fields.company_currency_id = fields.Many2one({ relation: "res.currency", default: 2 });
    Foo._fields.amount_currency = fields.Monetary({ currency_field: "company_currency_id" });
    Foo._records[0].amount_currency = 1100;
    Foo._records[0].company_currency_id = 1;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="company_currency_id" column_invisible="1"/>
                <field name="currency_id" column_invisible="1"/>
                <field name="amount" sum="Sum"/>
                <field name="amount_currency"/>
            </list>
        `,
    });
    expect(`.o_data_row:eq(0) td[name=amount]`).toHaveText("1,200.00 €", {
        message: "field should be formatted based on currency_id",
    });
    expect(`.o_data_row:eq(0) td[name=amount_currency]`).toHaveText("$ 1,100.00", {
        message: "field should be formatted based on company_currency_id",
    });
    expect(`tfoot td.o_list_number`).toHaveText("$ 1,400.00?", {
        message: "aggregates monetary should indicate when different currencies are used",
    });
    expect(`tfoot td.o_list_number ~ td`).toHaveCount(0, {
        message:
            "monetary aggregation should only be attempted with an active aggregation function when using different currencies",
    });
});

test(`groups can be sorted on the first field of the groupBy`, async () => {
    onRpc("web_read_group", ({ kwargs }) => {
        expect.step("web_read_group");
        expect(kwargs.order).toEqual("bar DESC");
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list default_order="bar desc"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
    });
    expect(`.o_group_header:eq(0)`).toHaveText("Yes 3 records", { inline: true });
    expect(`.o_group_header:eq(-1)`).toHaveText("No 1 record", { inline: true });
    expect.verifySteps(["web_read_group"]);
});

test(`groups can be sorted on aggregates`, async () => {
    onRpc("web_read_group", ({ kwargs }) => {
        expect.step(kwargs.order);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["foo"],
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody .o_list_number`)).toEqual(["5", "17", "10"], {
        message: "initial order should be 5, 17, 10",
    });
    expect(`tfoot td:eq(-1)`).toHaveText("32", { message: "total should be 32" });

    await contains(`.o_column_sortable[data-name=int_field]`).click();
    expect(queryAllTexts(`tbody .o_list_number`)).toEqual(["5", "10", "17"], {
        message: "order should be 5, 10, 17",
    });
    expect(`tfoot td:eq(-1)`).toHaveText("32", { message: "total should still be 32" });

    await contains(`.o_column_sortable[data-name=int_field]`).click();
    expect(queryAllTexts(`tbody .o_list_number`)).toEqual(["17", "10", "5"], {
        message: "initial order should be 17, 10, 5",
    });
    expect(`tfoot td:eq(-1)`).toHaveText("32", { message: "total should still be 32" });
    expect.verifySteps(["", "int_field ASC", "int_field DESC"]);
});

test(`groups cannot be sorted on non-aggregable fields if every group is folded`, async () => {
    Foo._fields.sort_field = fields.Char({ default: "value" });
    Foo._records.forEach((elem) => {
        elem.sort_field = "value" + elem.id;
    });

    onRpc("web_read_group", ({ kwargs }) => {
        expect.step(kwargs.order);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["foo"],
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
                <field name="sort_field"/>
            </list>
        `,
    });
    expect.verifySteps([""]);

    // we cannot sort by sort_field since it doesn't have a aggregator
    await contains(`.o_column_sortable[data-name='sort_field']`).click();
    expect.verifySteps([]);

    // we can sort by int_field since it has a aggregator
    await contains(`.o_column_sortable[data-name='int_field']`).click();
    expect.verifySteps(["int_field ASC"]);

    // we keep previous order
    await contains(`.o_column_sortable[data-name='sort_field']`).click();
    expect.verifySteps([]);

    // we can sort on foo since we are groupped by foo + previous order
    await contains(`.o_column_sortable[data-name='foo']`).click();
    expect.verifySteps(["foo ASC, int_field ASC"]);
});

test(`groups can be sorted on non-aggregable fields if a group isn't folded`, async () => {
    onRpc("web_read_group", ({ kwargs }) => {
        const order = kwargs.order || "default order";
        expect.step(`web_read_group: ${order}`);
    });
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step(`web_search_read: ${kwargs.order || "default order"}`);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header:eq(1)`).click();
    expect(queryAllTexts(`.o_data_cell[name='foo']`)).toEqual(["yop", "blip", "gnap"]);
    expect.verifySteps(["web_read_group: default order", "web_search_read: default order"]);

    await contains(`.o_column_sortable[data-name='foo']`).click();
    expect(queryAllTexts(`.o_data_cell[name='foo']`)).toEqual(["blip", "gnap", "yop"]);
    expect.verifySteps(["web_read_group: foo ASC"]);
});

test(`groups can be sorted on non-aggregable fields if a group isn't folded with expand='1'`, async () => {
    onRpc("web_read_group", ({ kwargs }) => {
        const order = kwargs.order || "default order";
        expect.step(`web_read_group: ${order}`);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom" expand="1"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    expect(queryAllTexts(`.o_data_cell[name='foo']`)).toEqual(["blip", "yop", "blip", "gnap"]);
    expect.verifySteps(["web_read_group: default order"]);

    await contains(`.o_column_sortable[data-name='foo']`).click();
    expect(queryAllTexts(`.o_data_cell[name='foo']`)).toEqual(["blip", "blip", "gnap", "yop"]);
    expect.verifySteps(["web_read_group: foo ASC"]);
});

test(`groups are formatted according to field widget with options`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["foo"],
        arch: `
            <list>
                <field name="foo"/>
                <field name="qux" widget="float_time" sum="Sum" options="{'unit': 'minutes', 'show_seconds': true}"/>
            </list>
        `,
    });
    expect(`.o_list_number:eq(0)`).toHaveText("22m 0s", {
        message: "total should be formatted as a float_time",
    });
});

test(`properly apply onchange in simple case`, async () => {
    Foo._onChanges = {
        foo(record) {
            record.int_field = record.foo.length + 1000;
        },
    };

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="int_field"/></list>`,
    });
    await contains(`.o_field_cell`).click();
    expect(`.o_field_widget[name=int_field] input`).toHaveValue("10", {
        message: "should contain initial value",
    });

    await contains(`.o_field_widget[name=foo] input`).edit("tralala", { confirm: "tab" });
    expect(`.o_field_widget[name=int_field] input`).toHaveValue("1,007", {
        message: "should contain input with onchange applied",
    });
});

test(`colspan of empty lines is correct in readonly`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form edit="0">
                <sheet>
                    <field name="foo_o2m">
                        <list editable="bottom">
                            <field name="int_field"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    // in readonly mode, the delete action is not available
    expect(`tbody td:eq(0)`).toHaveAttribute("colspan", "1");
});

test.tags("desktop");
test(`editable list New button stays available when an inline record is invalid`, async () => {
    mockService("notification", {
        add(message, { type }) {
            expect.step(`${type}:${message}`);
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
    });

    await contains(`.o_list_button_add`).click();
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_list_button_add`).click();
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row .o_field_widget[name=foo].o_field_invalid`).toHaveCount(1);

    expect.verifySteps(["danger:Missing required fields"]);
});

test(`colspan of empty lines is correct in edit`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="foo_o2m">
                        <list editable="bottom">
                            <field name="int_field"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    // in edit mode, the delete action is available and the empty lines should cover that col
    expect(`tbody td:eq(0)`).toHaveAttribute("colspan", "2");
});

test(`colspan of empty lines is correct in readonly with optional fields`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form edit="0">
                <sheet>
                    <field name="foo_o2m">
                        <list editable="bottom">
                            <field name="int_field"/>
                            <field name="foo" optional="hidden"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    // in readonly mode, the delete action is not available but the optional fields is and the empty lines should cover that col
    expect(`tbody td:eq(0)`).toHaveAttribute("colspan", "2");
});

test(`colspan of empty lines is correct in edit with optional fields`, async () => {
    Foo._fields.foo_o2m = fields.One2many({ relation: "foo" });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="foo_o2m">
                        <list editable="bottom">
                            <field name="int_field"/>
                            <field name="foo" optional="hidden"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    // in edit mode, both the delete action and the optional fields are available and the empty lines should cover that col
    expect(`tbody td:eq(0)`).toHaveAttribute("colspan", "2");
});

test.tags("desktop");
test(`editable list: updating list state while invisible`, async () => {
    Foo._onChanges = {
        bar(record) {
            record.o2m = [[5], [0, null, { display_name: "Whatever" }]];
        },
    };

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="bar"/>
                    <notebook>
                        <page string="Page 1"></page>
                        <page string="Page 2">
                            <field name="o2m">
                                <list editable="bottom">
                                    <field name="display_name"/>
                                </list>
                            </field>
                        </page>
                    </notebook>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    expect(`.o_field_one2many`).toHaveCount(0);

    await contains(`.o_field_boolean input`).click();
    expect(`.o_field_one2many`).toHaveCount(0);

    await contains(`.nav-item:eq(-1) .nav-link`).click();
    expect(`.o_field_one2many`).toHaveCount(1);
    expect(`.o_field_one2many .o_data_row:eq(0)`).toHaveText("Whatever");
});

test.tags("desktop");
test(`editable list view, click on m2o dropdown does not close editable row`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="m2o"/></list>`,
    });
    await contains(`.o_list_button_add`).click();
    expect(`.o_selected_row .o_field_many2one input`).toHaveValue("");

    await contains(`.o_selected_row .o_field_many2one input`).click();
    expect(`.o-autocomplete--dropdown-menu`).toHaveCount(1);

    await contains(`.o-autocomplete--dropdown-menu .dropdown-item`).click();
    expect(`.o_selected_row .o_field_many2one input`).toHaveValue("Value 1");
    expect(`.o_selected_row`).toHaveCount(1, { message: "should still have editable row" });
});

test(`fields are translatable in list view`, async () => {
    serverState.multiLang = true;
    Foo._fields.foo = fields.Char({ translate: true });

    installLanguages({
        en: "En",
        fr_BE: "Frenglish",
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
    });
    await contains(`.o_data_row .o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await contains(`button.o_field_translate`).click();
    expect(`.o_translation_dialog`).toHaveCount(1);
    expect(`.o_translation_dialog .translation > input.o_field_char`).toHaveCount(2, {
        message: "modal should have 2 languages to translate",
    });
});

test.tags("desktop");
test(`long words in text cells should break into smaller lines`, async () => {
    // The first row is skipped on purpose: its top border is not collapsed with a
    // preceding row's, which makes it half a pixel shorter than the other ones.
    Foo._records[1].text = "a";
    Foo._records[2].text = "pneumonoultramicroscopicsilicovolcanoconiosis"; // longest english word I could find

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="text"/></list>`,
    });

    // Intentionally set the table width to a small size
    queryOne("table").style.width = "100px";
    queryOne("th:eq(-1)").style.width = "100px";
    const shortText = queryRect(".o_data_row:eq(1) td:eq(-1)").height;
    const longText = queryRect(".o_data_row:eq(2) td:eq(-1)").height;
    const emptyText = queryRect(".o_data_row:eq(3) td:eq(-1)").height;

    expect(shortText).toBe(emptyText, {
        message: "Short word should not change the height of the cell",
    });
    expect(longText).toBeGreaterThan(emptyText, {
        message: "Long word should change the height of the cell",
    });
});

test(`deleting one record and verify context key`, async () => {
    onRpc("web_unlink", ({ kwargs }) => {
        expect.step("web_unlink");
        expect(kwargs.context.ctx_key).toBe("ctx_val");
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        actionMenus: {},
        context: {
            ctx_key: "ctx_val",
        },
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody td.o_field_cell`).toHaveCount(4, { message: "should have 4 records" });

    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Delete");
    expect(document.body).toHaveClass("modal-open", {
        message: "body should have modal-open class",
    });

    await contains(`.modal footer button.btn-danger`).click();
    expect.verifySteps(["web_unlink"]);
    expect(`tbody td.o_field_cell`).toHaveCount(3, { message: "should have 3 records" });
});

test(`custom delete confirmation dialog`, async () => {
    const listView = registry.category("views").get("list");
    class CautiousController extends listView.Controller {
        get deleteConfirmationDialogProps() {
            const props = super.deleteConfirmationDialogProps;
            props.body = markup`<span class="text-danger">These are the consequences</span>`;
            return props;
        }
    }
    registry.category("views").add("caution", {
        ...listView,
        Controller: CautiousController,
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list js_class="caution"><field name="foo"/></list>`,
        actionMenus: {},
    });
    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    await toggleMenuItem("Delete");
    expect(`.modal .text-danger:contains(consequences)`).toHaveCount(1, {
        message: "confirmation dialog should have markup and more",
    });

    await contains(`.modal footer button.btn-secondary`).click();
    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4, {
        message: "nothing deleted, 4 records remain",
    });
});

test(`deleting record which throws UserError should close confirmation dialog`, async () => {
    onRpc("web_unlink", () => {
        throw makeServerError({ message: "Odoo Server Error" });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        actionMenus: {},
        arch: `<list><field name="foo"/></list>`,
    });
    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    await toggleMenuItem("Delete");
    expect(`.modal`).toHaveCount(1, { message: "should have open the confirmation dialog" });

    expect.errors(1);

    await contains(`.modal footer button.btn-danger`).click();
    await waitFor(".modal .modal-title:contains(Invalid Operation)");

    expect.verifyErrors(["Odoo Server Error"]);
});

test(`deleting a record blocked by a foreign key: the view reloads once archived`, async () => {
    Foo._fields.active = fields.Boolean({ default: true });
    Foo._views = {
        "list,false": `<list><field name="foo"/></list>`,
        "search,false": `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Foos",
            res_model: "foo",
            views: [[false, "list"]],
        },
    ]);
    onRpc("web_unlink", () => {
        expect.step("web_unlink");
        throw makeServerError({
            errorName: "odoo.addons.web.models.models.UnlinkBlockedError",
            context: {
                archivable: true,
                model_name: "Bar",
                res_model: "foo",
                res_ids: [1],
                blocked_ids: [1],
            },
        });
    });
    onRpc("action_archive", () => expect.step("action_archive"));
    onRpc("web_search_read", () => expect.step("web_search_read"));

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`tbody td.o_field_cell`).toHaveCount(4);

    await clickRecordSelector();
    await toggleActionMenu();
    await toggleMenuItem("Delete");

    expect.errors(1);
    await contains(`.modal footer button.btn-danger`).click();
    await waitFor(`.modal .modal-title:contains(Oops)`);
    expect.verifyErrors(["Odoo Server Error"]);

    await contains(`.modal-footer .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect(`tbody td.o_field_cell`).toHaveCount(3, {
        message: "the archived record is gone from the reloaded list",
    });
    expect.verifySteps(["web_search_read", "web_unlink", "action_archive", "web_search_read"]);
});

test.tags("desktop");
test(`delete all records matching the domain`, async () => {
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });

    mockService("notification", {
        add() {
            expect.step("should not display a notification");
        },
    });

    onRpc("web_unlink", ({ args }) => {
        expect.step("web_unlink");
        expect(args[0]).toEqual([1, 2, 3, 5]);
    });

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `<list limit="2"><field name="foo"/></list>`,
        domain: [["bar", "=", true]],
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody td.o_list_record_selector`).toHaveCount(2, { message: "should have 2 records" });

    await contains(`thead .o_list_record_selector input`).click();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);

    await contains(`.o_selection_box .o_select_domain`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Delete");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal footer button.btn-danger`).click();
    expect.verifySteps(["web_unlink"]);
});

test.tags("desktop");
test(`delete all records matching the domain (limit reached)`, async () => {
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });
    Foo._records.push({ id: 6, bar: true, foo: "yyy" });

    mockService("notification", {
        add() {
            expect.step("notify");
        },
    });

    patchWithCleanup(session, {
        active_ids_limit: 4,
    });

    onRpc("web_unlink", ({ args }) => {
        expect.step("web_unlink");
        expect(args[0]).toEqual([1, 2, 3, 5]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
        domain: [["bar", "=", true]],
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody td.o_list_record_selector`).toHaveCount(2, { message: "should have 2 records" });

    await contains(`thead .o_list_record_selector input`).click();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);

    await contains(`.o_selection_box .o_select_domain`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Delete");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal footer button.btn-danger`).click();
    expect.verifySteps(["web_unlink", "notify"]);
});

test(`duplicate one record`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        actionMenus: {},
    });

    // Initial state: there should be 4 records
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });

    // Duplicate one record
    await clickRecordSelector();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Duplicate");

    // Final state: there should be 5 records
    expect(`tbody tr`).toHaveCount(5, { message: "should have 5 rows" });
});

test(`duplicate all records`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        actionMenus: {},
    });

    // Initial state: there should be 4 records
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });

    // Duplicate all records
    await selectAllRecords();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Duplicate");

    // A confirmation dialog should appear when duplicating multiple records.
    expect(`.modal`).toHaveCount(1);
    expect(`.modal-body`).toHaveText(
        "You are about to create a copy of every selected record.\nAre you sure you want to proceed?"
    );
    await contains(`.modal footer button.btn-primary`).click();

    // Final state: there should be 8 records
    expect(`tbody tr`).toHaveCount(8, { message: "should have 8 rows" });
});

test(`archiving one record`, async () => {
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        actionMenus: {},
        arch: `<list><field name="foo"/></list>`,
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4, { message: "should have 4 records" });

    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await toggleActionMenu();
    await toggleMenuItem("Archive");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal-footer .btn-secondary`).click();
    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4, {
        message: "still should have 4 records",
    });

    await toggleActionMenu();
    await toggleMenuItem("Archive");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal-footer .btn-primary`).click();
    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(3, { message: "should have 3 records" });
    expect.verifySteps(["action_archive", "web_search_read"]);
});

test.tags("desktop");
test(`archive all records matching the domain`, async () => {
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });

    mockService("notification", {
        add() {
            expect.step("should not display a notification");
        },
    });

    onRpc("action_archive", ({ args }) => {
        expect.step("action_archive");
        expect(args[0]).toEqual([1, 2, 3, 5]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
        domain: [["bar", "=", true]],
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody td.o_list_record_selector`).toHaveCount(2, { message: "should have 2 records" });

    await contains(`thead .o_list_record_selector input`).click();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);

    await contains(`.o_selection_box .o_select_domain`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Archive");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal-footer .btn-primary`).click();
    expect.verifySteps(["action_archive"]);
});

test.tags("desktop");
test(`archive all records matching the domain (limit reached)`, async () => {
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });
    Foo._records.push({ id: 6, bar: true, foo: "yyy" });

    mockService("notification", {
        add() {
            expect.step("notify");
        },
    });

    patchWithCleanup(session, {
        active_ids_limit: 4,
    });

    onRpc("action_archive", ({ args }) => {
        expect.step("action_archive");
        expect(args[0]).toEqual([1, 2, 3, 5]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
        domain: [["bar", "=", true]],
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`tbody td.o_list_record_selector`).toHaveCount(2, { message: "should have 2 records" });

    await contains(`thead .o_list_record_selector input`).click();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);

    await contains(`.o_selection_box .o_select_domain`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Archive");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal-footer .btn-primary`).click();
    expect.verifySteps(["action_archive", "notify"]);
});

test(`archive/unarchive handles returned action`, async () => {
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    Foo._views = {
        "list,3": `<list><field name="foo"/></list>`,
        "search,9": `
            <search>
                <filter string="Not Bar" name="not bar" domain="[['bar','=',False]]"/>
            </search>
        `,
    };
    Bar._views = {
        form: `<form><field name="display_name"/></form>`,
    };

    defineActions([
        {
            id: 11,
            name: "Action 11",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [9, "search"],
        },
    ]);

    onRpc("foo", "action_archive", ({ parent }) => {
        parent();
        return {
            type: "ir.actions.act_window",
            name: "Archive Action",
            res_model: "bar",
            view_mode: "form",
            target: "new",
            views: [[false, "form"]],
        };
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction(11);

    expect(`tbody tr.o_data_row[data-id]`).toHaveCount(4, { message: "should have 4 records" });

    await clickRecordSelector();
    expect(`.o_cp_action_menus`).toHaveCount(1, { message: "sidebar should be visible" });

    await toggleActionMenu();
    await contains(`.o-dropdown--menu .o_menu_item:contains(Archive)`).click();
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal .modal-footer .btn-primary`).click();
    expect(`.modal`).toHaveCount(1, { message: "archive action dialog should be displayed" });
    expect(`.modal .modal-title`).toHaveText("Archive Action", {
        message: "action wizard should have been opened",
    });
});

test(`apply custom static action menu (archive)`, async () => {
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    const listView = registry.category("views").get("list");
    class CustomListController extends listView.Controller {
        getStaticActionMenuItems() {
            const menuItems = super.getStaticActionMenuItems();
            menuItems.archive.callback = () => {
                expect.step("customArchive");
            };
            return menuItems;
        }
    }
    registry.category("views").add("custom_list", {
        ...listView,
        Controller: CustomListController,
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list js_class="custom_list"><field name="foo"/></list>`,
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    await toggleMenuItem("Archive");
    expect.verifySteps(["customArchive"]);
});

test(`add custom static action menu`, async () => {
    const listView = registry.category("views").get("list");
    class CustomListController extends listView.Controller {
        getStaticActionMenuItems() {
            const menuItems = super.getStaticActionMenuItems();
            menuItems.customAvailable = {
                isAvailable: () => true,
                description: "Custom Available",
                sequence: 35,
                callback: () => {
                    expect.step("Custom Available");
                },
            };
            menuItems.customNotAvailable = {
                isAvailable: () => false,
                description: "Custom Not Available",
                callback: () => {
                    expect.step("Custom Not Available");
                },
            };
            menuItems.customDefaultAvailable = {
                description: "Custom Default Available",
                callback: () => {
                    expect.step("Custom Default Available");
                },
            };
            return menuItems;
        }
    }
    registry.category("views").add("custom_list", {
        ...listView,
        Controller: CustomListController,
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list js_class="custom_list"><field name="foo"/></list>`,
        actionMenus: {},
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await clickRecordSelector();
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    expect(queryAllTexts(`.o-dropdown--menu .dropdown-item`)).toEqual([
        "Custom Default Available",
        "Export",
        "Duplicate",
        "Custom Available",
        "Delete",
    ]);

    await toggleMenuItem("Custom Available");
    expect.verifySteps(["Custom Available"]);

    await toggleActionMenu();
    await toggleMenuItem("Custom Default Available");
    expect.verifySteps(["Custom Default Available"]);
});

test(`grouped, update the count of the group (and ancestors) when a record is deleted`, async () => {
    Foo._records = [
        { id: 121, foo: "blip", bar: true },
        { id: 122, foo: "blip", bar: true },
        { id: 123, foo: "blip", bar: true },
        { id: 124, foo: "blip", bar: true },
        { id: 125, foo: "blip", bar: false },
        { id: 126, foo: "blip", bar: false },
    ];
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="1"><field name="foo"/></list>`,
        groupBy: ["foo", "bar"],
        actionMenus: {},
    });
    expect(`.o_group_header:eq(0)`).toHaveText("blip 6 records", { inline: true });
    expect(`.o_group_header:eq(1)`).toHaveText("No 2 records", { inline: true });
    expect(`.o_group_header:eq(2)`).toHaveText("Yes 4 records", { inline: true });

    await contains(`.o_group_header:eq(2)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    await clickRecordSelector();
    await toggleActionMenu();
    await toggleMenuItem("Delete");
    await contains(`.modal .btn-danger`).click();
    expect(`.o_group_header:eq(0)`).toHaveText("blip 5 records", { inline: true });
    expect(`.o_group_header:eq(2)`).toHaveText("Yes 3 records", { inline: true });
});

test(`grouped list, reload aggregates when a record is deleted`, async () => {
    Foo._records = [
        { id: 121, foo: "blip", int_field: 100 },
        { id: 122, foo: "blip", int_field: 300 },
        { id: 123, foo: "blip", int_field: 700 },
    ];
    await mountView({
        type: "list",
        resModel: "foo",
        arch: /*xml*/ `
            <list expand="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>`,
        groupBy: ["foo"],
        actionMenus: {},
    });

    expect(".o_group_header .o_list_number").toHaveText("1,100");

    await clickRecordSelector();
    await toggleActionMenu();
    await toggleMenuItem("Delete");
    await contains(`.modal-footer .btn-danger`).click();
    expect(".o_group_header .o_list_number").toHaveText("1,000");
});

test.tags("desktop");
test(`pager (ungrouped and grouped mode), default limit`, async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step("web_search_read");
        expect(kwargs.limit).toBe(80, {
            message: "default limit should be 80 in List",
        });
    });
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        searchViewArch: `
            <search>
                <filter name="bar" string="bar" context="{'group_by': 'bar'}"/>
            </search>
        `,
    });
    expect.verifySteps(["web_search_read"]);
    expect(`div.o_control_panel .o_cp_pager .o_pager`).toHaveCount(1);
    expect(`.o_pager_limit`).toHaveText("4");

    await toggleSearchBarMenu();
    await toggleMenuItem("Bar");
    expect(`.o_pager_limit`).toHaveText("2");
});

test.tags("desktop");
test(`pager, ungrouped, with count limit reached`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });

    let expectedCountLimit = 4;
    stepAllNetworkCalls();
    onRpc("web_search_read", ({ kwargs }) => {
        expect(kwargs.count_limit).toBe(expectedCountLimit);
    });
    onRpc("search_count", ({ kwargs }) => {
        expect(kwargs.context.xyz).toBe("abc");
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
        context: { xyz: "abc" },
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_pager_limit`).click();
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("4");
    expect.verifySteps(["search_count"]);

    expectedCountLimit = undefined;
    await contains(`.o_pager_next`).click();
    expect.verifySteps(["web_search_read"]);
});

test.tags("desktop");
test(`pager, ungrouped, with count limit reached, click next`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });

    stepAllNetworkCalls();
    let expectedCountLimit = 4;
    onRpc("web_search_read", ({ kwargs }) => {
        expect(kwargs.count_limit).toBe(expectedCountLimit);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    expectedCountLimit = 5;
    await contains(`.o_pager_next`).click();
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("3-4");
    expect(`.o_pager_limit`).toHaveText("4");
    expect.verifySteps(["web_search_read"]);
});

test.tags("desktop");
test(`pager, ungrouped, with count limit reached, click next (2)`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });

    stepAllNetworkCalls();
    let expectedCountLimit = 4;
    onRpc("web_search_read", ({ kwargs }) => {
        expect(kwargs.count_limit).toBe(expectedCountLimit);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    expectedCountLimit = 5;
    await contains(`.o_pager_next`).click();
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("3-4");
    expect(`.o_pager_limit`).toHaveText("4+");
    expect.verifySteps(["web_search_read"]);

    expectedCountLimit = 7;
    await contains(`.o_pager_next`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_pager_value`).toHaveText("5-5");
    expect(`.o_pager_limit`).toHaveText("5");
    expect.verifySteps(["web_search_read"]);
});

test.tags("desktop");
test(`pager, ungrouped, with count limit reached, click previous`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });

    stepAllNetworkCalls();
    let expectedCountLimit = 4;
    onRpc("web_search_read", ({ kwargs }) => {
        expect(kwargs.count_limit).toBe(expectedCountLimit);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    expectedCountLimit = undefined;
    await contains(`.o_pager_previous`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_pager_value`).toHaveText("5-5");
    expect(`.o_pager_limit`).toHaveText("5");
    expect.verifySteps(["search_count", "web_search_read"]);
});

test.tags("desktop");
test(`pager, ungrouped, with count limit reached, edit pager`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });
    Foo._records.push({ id: 5, bar: true, foo: "xxx" });

    stepAllNetworkCalls();
    let expectedCountLimit = 4;
    onRpc("web_search_read", ({ kwargs }) => {
        expect(kwargs.count_limit).toBe(expectedCountLimit);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    expectedCountLimit = 5;
    await contains(`.o_pager_value`).click();
    // FIXME: we have to click out instead of confirming, because somehow if the
    // web_search_read calls come back too fast when pressing "Enter", another
    // RPC is triggered right after.
    await contains(`input.o_pager_value`).edit("2-4", { confirm: "blur" });
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_pager_value`).toHaveText("2-4");
    expect(`.o_pager_limit`).toHaveText("4+");
    expect.verifySteps(["web_search_read"]);

    expectedCountLimit = 15;
    await contains(`.o_pager_value`).click();
    await contains(`input.o_pager_value`).edit("2-14", { confirm: "blur" });
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_pager_value`).toHaveText("2-5");
    expect(`.o_pager_limit`).toHaveText("5");
    expect.verifySteps(["web_search_read"]);
});

test.tags("desktop");
test(`pager, ungrouped, with count equals count limit`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 4 });

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("4");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
});

test.tags("desktop");
test(`pager, ungrouped, reload while fetching count`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });

    stepAllNetworkCalls();
    const deferred = Promise.withResolvers();
    onRpc("search_count", () => deferred?.promise);

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_pager_limit`).click();
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps(["search_count"]);

    await contains(`.o_searchview_input`).press("enter");
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps(["web_search_read"]);

    deferred.resolve();
    await animationFrame();
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([]);
});

test.tags("desktop");
test(`pager, ungrouped, next and fetch count simultaneously`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 5 });
    Foo._records.push({ id: 11, foo: "r11", bar: true });
    Foo._records.push({ id: 12, foo: "r12", bar: true });
    Foo._records.push({ id: 13, foo: "r13", bar: true });

    stepAllNetworkCalls();
    let deferred;
    onRpc("web_search_read", () => deferred?.promise);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("5+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    deferred = Promise.withResolvers();
    await contains(`.o_pager_next`).click(); // this request will be pending
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("5+");
    // can't fetch count simultaneously as it is temporarily disabled while updating
    expect(`.o_pager_limit`).toHaveClass("disabled");
    expect.verifySteps(["web_search_read"]);

    deferred.resolve();
    await animationFrame();
    expect(`.o_pager_limit`).not.toHaveClass("disabled");
});

test.tags("desktop");
test(`pager, grouped, with groups count limit reached`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });
    Foo._records.push({ id: 398, foo: "ozfijz" }); // to have 4 groups

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list groups_limit="2"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("4");
});

test.tags("desktop");
test(`pager, grouped, with count limit reached`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="1"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });
    expect(`.o_group_header`).toHaveCount(3, { message: "should have 3 groups" });
    expect(`.o_group_header:first-of-type .o_group_name`).toHaveCount(1, {
        message: "first group should have a name",
    });
    expect(`.o_group_header:first-of-type .o_pager`).toHaveCount(0, {
        message: "pager shouldn't be present until unfolded",
    });

    // unfold
    await contains(`.o_group_header:first-of-type`).click();
    expect(`.o_group_header:first-of-type .o_group_name .o_pager`).toHaveCount(1, {
        message: "first group should have a pager",
    });
    expect(`.o_group_header:first-of-type .o_pager_value`).toHaveText("1");
    expect(`.o_group_header:first-of-type .o_pager_limit`).toHaveText("2");
});

test.tags("desktop");
test(`pager, grouped, with count limit reached and total above countLimit`, async () => {
    Foo._records.push({ id: 398, foo: "blip" });
    Foo._records.push({ id: 399, foo: "blip" });
    Foo._records.push({ id: 400, foo: "blip" });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2" count_limit="3"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });
    expect(`.o_group_header`).toHaveCount(3, { message: "should have 3 groups" });

    await contains(`.o_group_header:first-of-type`).click();
    expect(`.o_group_header:first-of-type .o_pager:eq(0)`).toHaveCount(1, {
        message: "first group should have a pager",
    });
    expect(`.o_group_header:first-of-type .o_pager_value`).toHaveText("1-2");
    expect(`.o_group_header:first-of-type .o_pager_limit`).toHaveText("5", {
        message:
            "The true count being already computed, we can display it instead of the countLimit",
    });
    await pagerNext(queryFirst(`.o_group_header`));
    expect(`.o_group_header:first-of-type .o_pager_value`).toHaveText("3-4");
    expect(`.o_group_header:first-of-type .o_pager_limit`).toHaveText("5", {
        message:
            "The true count being already computed, we can display it instead of the countLimit",
    });
});

test.tags("desktop");
test(`multi-level grouped list, pager inside a group`, async () => {
    for (const record of Foo._records) {
        record.bar = true;
    }

    Foo._records.forEach((r) => (r.bar = true));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2" groups_limit="3"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar", "foo"],
    });
    expect(`.o_group_header`).toHaveCount(1);

    await contains(`.o_group_header`).click();
    expect(`.o_group_header`).toHaveCount(4);
    expect(`.o_group_header:first-of-type .o_group_name .o_pager`).toHaveCount(0);
});

test.tags("desktop");
test(`multi-level grouped list, pager inside a group, reload`, async () => {
    for (const record of Foo._records) {
        record.bar = true;
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list groups_limit="2">
                <field name="foo"/>
                <field name="int_field"/>
                <field name="bar"/>
            </list>
        `,
        groupBy: ["bar", "foo"],
    });
    expect(`.o_group_header`).toHaveCount(1);

    await contains(`.o_group_header`).click();
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_group_header .o_group_name .o_pager`).toHaveCount(1);
    expect(getPagerValue(queryFirst(`.o_group_header`))).toEqual([1, 2]);
    expect(getPagerLimit(queryFirst(`.o_group_header`))).toBe(3);
    expect(queryAllTexts`td.o_list_number`).toEqual(["32", "5", "17"]);

    await contains(`.o_list_table thead th[data-name=int_field]`).click();
    expect(getPagerValue(queryFirst(`.o_group_header`))).toEqual([1, 2]);
    expect(getPagerLimit(queryFirst(`.o_group_header`))).toBe(3);
    expect(queryAllTexts`td.o_list_number`).toEqual(["32", "5", "10"]);
});

test.tags("desktop");
test(`count_limit attrs set in arch`, async () => {
    stepAllNetworkCalls();
    let expectedCountLimit = 4;
    onRpc("web_search_read", ({ kwargs }) => {
        expect(kwargs.count_limit).toBe(expectedCountLimit);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2" count_limit="3"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("3+");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await contains(`.o_pager_limit`).click();
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_pager_value`).toHaveText("1-2");
    expect(`.o_pager_limit`).toHaveText("4");
    expect.verifySteps(["search_count"]);

    expectedCountLimit = undefined;
    await contains(`.o_pager_next`).click();
    expect.verifySteps(["web_search_read"]);
});

test.tags("desktop");
test(`pager, grouped, pager limit should be based on the group's count`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });
    Foo._records = [
        { id: 121, foo: "blip" },
        { id: 122, foo: "blip" },
        { id: 123, foo: "blip" },
        { id: 124, foo: "blip" },
        { id: 125, foo: "blip" },
        { id: 126, foo: "blip" },
    ];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["foo"],
    });

    // unfold
    await contains(`.o_group_header:first-of-type`).click();
    expect(`.o_group_header:first-of-type .o_pager_limit`).toHaveText("6");
});

test.tags("desktop");
test(`pager, grouped, group pager should update after removing a filter`, async () => {
    patchWithCleanup(RelationalModel, { DEFAULT_COUNT_LIMIT: 3 });
    Foo._records = [
        { id: 121, foo: "aaa" },
        { id: 122, foo: "blip" },
        { id: 123, foo: "blip" },
        { id: 124, foo: "blip" },
        { id: 125, foo: "blip" },
        { id: 126, foo: "blip" },
    ];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/><field name="bar"/></list>`,
        searchViewArch: `
            <search>
                <filter name="foo" domain="[('foo','=','aaa')]"/>
                <filter name="groupby_foo" context="{'group_by': 'bar'}"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");
    await toggleMenuItem("Bar");

    // expand group
    await contains(`th.o_group_name`).click();
    expect(`th.o_group_name .o_pager_counter`).toHaveCount(0);

    // remove filter
    await removeFacet("Foo");
    expect(`th.o_group_name:eq(0) .o_pager_counter`).toHaveText("1-2 / 6");
});

test(`grouped, show only limited records when the list view is initially expanded`, async () => {
    const forcedDefaultLimit = 3;
    patchWithCleanup(RelationalModel, { DEFAULT_LIMIT: forcedDefaultLimit });
    Foo._records = [
        { id: 121, foo: "blip" },
        { id: 122, foo: "blip" },
        { id: 123, foo: "blip" },
        { id: 124, foo: "blip" },
        { id: 125, foo: "blip" },
        { id: 126, foo: "blip" },
    ];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="1"><field name="foo"/></list>`,
        groupBy: ["foo"],
    });
    expect(`.o_data_row`).toHaveCount(forcedDefaultLimit);
});

test(`list keeps offset on switchView`, async () => {
    Foo._views = {
        "list,99": `<list limit="1"><field name="display_name"/></list>`,
        "form,100": `<form><field name="display_name"/></form>`,
    };

    const offsets = [0, 1, 1];
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step("web_search_read");
        expect(kwargs.offset).toBe(offsets.shift());
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [99, "list"],
            [100, "form"],
        ],
    });
    expect.verifySteps(["web_search_read"]);

    await contains(`.o_pager_next`).click();
    expect.verifySteps(["web_search_read"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_back_button`).click();
    expect.verifySteps(["web_search_read"]);
});

test.tags("desktop");
test(`Navigate between the list and kanban view using the command palette`, async () => {
    Foo._views = {
        list: `<list><field name="display_name"/></list>`,
        kanban: `
            <kanban class="o_kanban_test">
                <templates><t t-name="card">
                    <field name="foo"/>
                </t></templates>
            </kanban>
        `,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "kanban"],
        ],
    });
    expect(`.o_cp_switch_buttons`).toHaveCount(1);
    expect(`.o_switch_view`).toHaveCount(2);
    expect(`.o_list_view`).toHaveCount(1);

    await press("control+k");
    await animationFrame();
    expect(`.o_command_category .o_command:contains(Show Kanban view)`).toHaveCount(1);

    await contains(`.o_command:contains(Show Kanban view)`).click();
    expect(`.o_kanban_view`).toHaveCount(1);

    await press("control+k");
    await animationFrame();
    expect(`.o_command_category .o_command:contains(Show List view)`).toHaveCount(1);

    await contains(`.o_command:contains(Show List view)`).click();
    expect(`.o_list_view`).toHaveCount(1);
});

test(`grouped list keeps offset on switchView`, async () => {
    Foo._views = {
        search: `
            <search>
                <filter string="IntField" name="groupby" domain="[]" context="{'group_by': 'int_field'}"/>
            </search>
        `,
        "list,99": `<list groups_limit="1"><field name="display_name"/></list>`,
        "form,100": `<form><field name="display_name"/></form>`,
    };

    const offsets = [0, 1, 1];
    onRpc("web_read_group", ({ kwargs }) => {
        expect.step("web_read_group");
        expect(kwargs.offset).toBe(offsets.shift());
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [99, "list"],
            [100, "form"],
        ],
        context: {
            search_default_groupby: true,
        },
    });
    expect(`.o_list_view`).toHaveCount(1);
    expect.verifySteps(["web_read_group"]);

    await contains(`.o_pager_next`).click();
    expect(`.o_data_row`).toHaveCount(0);
    expect.verifySteps(["web_read_group"]);

    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(1);

    await contains(`.o_data_cell`).click();
    expect(`.o_form_view`).toHaveCount(1);

    await contains(`.o_back_button`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect.verifySteps(["web_read_group"]);
});

test(`can sort records when clicking on header`, async () => {
    onRpc("web_search_read", () => expect.step("web_search_read"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
    });
    expect.verifySteps(["web_search_read"]);
    expect(`.o_column_sortable.table-active`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    await contains(`thead th:contains(Foo)`).click();
    expect(`.o_column_sortable.table-active`).toHaveCount(1);
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["blip", "blip", "gnap", "yop"]);

    await contains(`thead th:contains(Foo)`).click();
    expect(`.o_column_sortable.table-active`).toHaveCount(1);
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["yop", "gnap", "blip", "blip"]);

    // Clicking on a header with a descending order resets the sort to the default from server
    await contains(`thead th:contains(Foo)`).click();
    expect(`.o_column_sortable.table-active`).toHaveCount(0);
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);
});

test(`do not sort records when clicking on header with nolabel`, async () => {
    onRpc("web_search_read", () => expect.step("web_search_read"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo" nolabel="1"/><field name="int_field"/></list>`,
    });
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "10",
        "blip",
        "9",
        "gnap",
        "17",
        "blip",
        "-4",
    ]);

    await contains(`thead th:not(.o_list_record_selector):eq(1)`).click();
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "blip",
        "-4",
        "blip",
        "9",
        "yop",
        "10",
        "gnap",
        "17",
    ]);

    await contains(`thead th:not(.o_list_record_selector):eq(0)`).click();
    expect.verifySteps([]);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "blip",
        "-4",
        "blip",
        "9",
        "yop",
        "10",
        "gnap",
        "17",
    ]);
});

test(`use default_order`, async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step("web_search_read");
        expect(kwargs.order).toBe("foo ASC", {
            message: "should correctly set the sort attribute",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list default_order="foo"><field name="foo"/><field name="bar"/></list>`,
    });
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["blip", "blip", "gnap", "yop"]);
});

test(`use more complex default_order`, async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step("web_search_read");
        expect(kwargs.order).toBe("foo ASC, bar DESC, int_field ASC", {
            message: "should correctly set the sort attribute",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_order="foo, bar desc, int_field">
                <field name="foo"/><field name="bar"/>
            </list>
        `,
    });
    expect.verifySteps(["web_search_read"]);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["blip", "blip", "gnap", "yop"]);
});

test(`use default_order on editable tree: sort on save`, async () => {
    Foo._records[0].o2m = [1, 3];

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="o2m">
                        <list editable="bottom" default_order="name">
                            <field name="name"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual(["Value 1", "Value 3"]);

    await contains(`.o_field_x2many_list_row_add button`).click();
    await contains(`.o_field_widget[name=o2m] .o_field_widget input`).edit("Value 2");
    await contains(`.o_form_view`).click();
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual([
        "Value 1",
        "Value 3",
        "Value 2",
    ]);

    await clickSave();
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual([
        "Value 1",
        "Value 2",
        "Value 3",
    ]);
});

test(`use default_order on editable tree: sort on demand`, async () => {
    Foo._records[0].o2m = [1, 3];
    Bar._fields.name = fields.Char();
    Bar._records[0].name = "Value 1";
    Bar._records[2].name = "Value 3";

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="o2m">
                        <list editable="bottom" default_order="name">
                            <field name="name"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual(["Value 1", "Value 3"]);

    await contains(`.o_field_x2many_list_row_add button`).click();
    await contains(`.o_field_widget[name=o2m] .o_field_widget input`).edit("Value 2");
    await contains(`.o_form_view`).click();
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual([
        "Value 1",
        "Value 3",
        "Value 2",
    ]);

    await contains(`.o_field_widget[name=o2m] .o_column_sortable`).click();
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual([
        "Value 1",
        "Value 2",
        "Value 3",
    ]);

    await contains(`.o_field_widget[name=o2m] .o_column_sortable`).click();
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual([
        "Value 3",
        "Value 2",
        "Value 1",
    ]);
});

test(`use default_order on editable tree: sort on demand in page`, async () => {
    Bar._fields.name = fields.Char();

    const ids = [];
    for (let i = 0; i < 45; i++) {
        const id = 4 + i;
        ids.push(id);
        Bar._records.push({
            id: id,
            name: "Value " + (id < 10 ? "0" : "") + id,
        });
    }
    Foo._records[0].o2m = ids;

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="o2m">
                        <list editable="bottom" default_order="name">
                            <field name="name"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    await contains(`.o_field_widget .o_pager button.o_pager_next`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "Value 44",
        "Value 45",
        "Value 46",
        "Value 47",
        "Value 48",
    ]);

    await contains(`.o_column_sortable`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "Value 08",
        "Value 07",
        "Value 06",
        "Value 05",
        "Value 04",
    ]);
});

test(`can display button in edit mode`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <button name="notafield" type="object" icon="emergency" class="o_yeah"/>
            </list>
        `,
    });
    expect(`tbody button[name=notafield]`).toHaveCount(4);
    expect(`tbody button[name=notafield].o_yeah`).toHaveCount(4, {
        message: "class o_yeah should be set on the four button",
    });

    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row button[name=notafield]`).toHaveCount(1);
});

test(`can display a list with a many2many field`, async () => {
    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="m2m"/></list>`,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "2 records",
        "3 records",
        "No records",
        "1 record",
    ]);
});

test.tags("desktop");
test(`display a tooltip on a field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar" widget="boolean_favorite"/>
            </list>
        `,
    });

    await hover(`th[data-name="foo"] div`);
    await runAllTimers();
    // the label is entirely displayed, so the tooltip would only repeat it
    expect(`.o-tooltip`).toHaveCount(0);

    serverState.debug = "1";

    // it is necessary to rerender the list so tooltips can be properly created
    await validateSearch(); // reload view
    await hover(`th[data-name="bar"] div`);
    await runAllTimers();
    expect(`.o-tooltip .o-tooltip--technical`).toHaveCount(1);
    expect(`.o-tooltip--technical > li[data-item="widget"]`).toHaveCount(1);
    expect(`.o-tooltip--technical > li[data-item="widget"]`).toHaveText(
        "Widget:Favorite (boolean_favorite)"
    );
    expect(`.o-tooltip--technical > li[data-item="label"]`).toHaveCount(1);
    expect(`.o-tooltip--technical > li[data-item="label"]`).toHaveText("Label:Bar");
});

test.tags("desktop");
test("field (with help) tooltip in non debug mode", async function () {
    Foo._fields.foo.help = "This is a foo field";
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `<list><field name="foo"/></list>`,
    });
    await hover(`th[data-name="foo"] div`);
    await runAllTimers();
    expect(`.o-tooltip`).toHaveCount(1);
    expect(`.o-tooltip`).toHaveText("Foo\nThis is a foo field");
});

test.tags("desktop");
test("field (with help) tooltip displays the label of the arch", async function () {
    Foo._fields.foo.help = "This is a foo field";
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `<list><field name="foo" string="Custom"/></list>`,
    });
    await hover(`th[data-name="foo"] div`);
    await runAllTimers();
    expect(`.o-tooltip`).toHaveCount(1);
    expect(`.o-tooltip`).toHaveText("Custom\nThis is a foo field");
});

test.tags("desktop");
test(`no tooltip on a column header if its label is entirely displayed`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });

    const labelEl = queryOne(`th[data-name="foo"] div span`);
    expect(labelEl.scrollWidth).toBe(labelEl.clientWidth); // the label isn't truncated

    await hover(`th[data-name="foo"] div`);
    await runAllTimers();
    expect(`.o-tooltip`).toHaveCount(0);
});

test.tags("desktop");
test(`tooltip on a column header if its label is truncated`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo" string="A very long column label that certainly does not fit in the space available for that column"/>
                <field name="bar"/>
                <field name="int_field"/>
                <field name="m2o"/>
                <field name="qux"/>
                <field name="date"/>
                <field name="datetime"/>
                <field name="amount"/>
                <field name="currency_id"/>
            </list>`,
    });

    const labelEl = queryOne(`th[data-name="foo"] div span`);
    expect(labelEl.scrollWidth).toBeGreaterThan(labelEl.clientWidth); // the label is truncated

    await hover(`th[data-name="foo"] div`);
    await runAllTimers();
    expect(`.o-tooltip`).toHaveCount(1);
    expect(`.o-tooltip`).toHaveText(
        "A very long column label that certainly does not fit in the space available for that column"
    );
});

test(`support row decoration`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list decoration-info="int_field > 5">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr.text-info`).toHaveCount(3, {
        message: "should have 3 columns with text-info class",
    });
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
});

test(`support row decoration (with unset numeric values)`, async () => {
    Foo._records = [];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" decoration-danger="int_field &lt; 0">
                <field name="int_field"/>
            </list>
        `,
    });

    await contains(`.o_list_button_add`).click();
    expect(`tr.o_data_row.text-danger`).toHaveCount(0, {
        message: "the data row should not have .text-danger decoration (int_field is unset)",
    });

    await contains(`[name="int_field"] input`).edit("-3");
    expect(`tr.o_data_row.text-danger`).toHaveCount(1, {
        message: "the data row should have .text-danger decoration (int_field is negative)",
    });
});

test(`support row decoration with date`, async () => {
    Foo._records[0].datetime = "2017-02-27 12:51:35";

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list decoration-info="datetime == '2017-02-27 12:51:35'" decoration-danger="datetime &gt; '2017-02-27 12:51:35' and datetime &lt; '2017-02-27 10:51:35'">
                <field name="datetime"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr.text-info`).toHaveCount(1, {
        message: "should have 1 columns with text-info class with good datetime",
    });
    expect(`tbody tr.text-danger`).toHaveCount(0, {
        message: "should have 0 columns with text-danger class with wrong timezone datetime",
    });
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
});

test(`support row decoration (decoration-bf)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list decoration-bf="int_field > 5">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr.fw-bold`).toHaveCount(3, {
        message: "should have 3 columns with fw-bold class",
    });
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
});

test(`support row decoration (decoration-it)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list decoration-it="int_field > 5">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr.fst-italic`).toHaveCount(3, {
        message: "should have 3 columns with fst-italic class",
    });
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
});

test(`support field decoration`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo" decoration-danger="int_field > 5"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr`).toHaveCount(4);
    expect(`tbody td.o_list_char`).toHaveCount(4);
    expect(`tbody td.text-danger`).toHaveCount(3);
    expect(`tbody td.o_list_number`).toHaveCount(4);
    expect(`tbody td.o_list_number.text-danger`).toHaveCount(0);
});

test(`support field decoration (decoration-bf)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo" decoration-bf="int_field > 5"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr`).toHaveCount(4);
    expect(`tbody td.o_list_char`).toHaveCount(4);
    expect(`tbody td.fw-bold`).toHaveCount(3);
    expect(`tbody td.o_list_number`).toHaveCount(4);
    expect(`tbody td.o_list_number.fw-bold`).toHaveCount(0);
});

test(`support field decoration (decoration-it)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo" decoration-it="int_field > 5"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`tbody tr`).toHaveCount(4);
    expect(`tbody td.o_list_char`).toHaveCount(4);
    expect(`tbody td.fst-italic`).toHaveCount(3);
    expect(`tbody td.o_list_number`).toHaveCount(4);
    expect(`tbody td.o_list_number.fst-italic`).toHaveCount(0);
});

test(`bounce create button when no data and click on empty area`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        noContentHelp: "click to add a record",
        searchViewArch: `
            <search>
                <filter name="Empty List" domain="[('id', '&lt;', 0)]"/>
            </search>
        `,
    });
    expect(`.o_view_nocontent`).toHaveCount(0);

    await contains(`.o_list_view`).click();
    expect(`.o_list_button_add`).not.toHaveClass("o_catch_attention");

    await toggleSearchBarMenu();
    await toggleMenuItem("Empty List");
    expect(`.o_view_nocontent`).toHaveCount(1);

    await contains(`.o_list_renderer`).click();
    expect(`.o_list_button_add`).toHaveClass("o_catch_attention");
});

test(`no content helper when no data`, async () => {
    const records = Foo._records.map((record) => omit(record, "id"));
    Foo._records = [];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        noContentHelp: "click to add a partner",
    });
    expect(`.o_view_nocontent`).toHaveCount(1, { message: "should display the no content helper" });
    expect(`.o_list_view table`).toHaveCount(1, { message: "should have a table in the dom" });
    expect(`.o_view_nocontent`).toHaveText("click to add a partner");

    MockServer.env["foo"].create(records);
    await validateSearch();
    expect(`.o_view_nocontent`).toHaveCount(0, {
        message: "should not display the no content helper",
    });
});

test(`no nocontent helper when no data and no help`, async () => {
    Foo._records = [];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });
    expect(`.o_view_nocontent`).toHaveCount(0, {
        message: "should not display the no content helper",
    });
    expect(`tr.o_data_row`).toHaveCount(0, { message: "should not have any data row" });
    expect(`.o_list_view table`).toHaveCount(1, { message: "should have a table in the dom" });
});

test(`empty list with sample data`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
                <field name="m2o"/>
                <field name="m2m" widget="many2many_tags"/>
                <field name="date" options="{'numeric': true}"/>
                <field name="datetime" options="{'numeric': true}"/>
            </list>
        `,
        context: { search_default_empty: true },
        noContentHelp: "click to add a partner",
        searchViewArch: `
            <search>
                <filter name="empty" domain="[('id', '&lt;', 0)]"/>
                <filter name="True Domain" domain="[(1,'=',1)]"/>
                <filter name="False Domain" domain="[(1,'=',0)]"/>
            </search>
        `,
    });
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);
    expect(`.o_nocontent_help`).toHaveCount(1);

    // Check list sample data
    expect(`.o_data_row .o_data_cell:eq(0)`).toHaveText("", {
        message: "Char field should yield an empty element",
    });
    expect(`.o_data_row .o_data_cell:eq(1) .o-checkbox`).toHaveCount(1, {
        message: "Boolean field has been instantiated",
    });

    const cells = queryAllTexts(`.o_data_row:eq(0) > .o_data_cell`);
    expect(isNaN(cells[2])).toBe(false, { message: "Integer value is a number" });
    expect(!!cells[3]).toBe(true, { message: "Many2one field is a string" });
    expect(cells[4]).not.toHaveLength(0, {
        message: "Many2many contains at least one string tag",
    });
    expect(cells[5]).toMatch(/\d{2}\/\d{2}\/\d{4}/, {
        message: "Date field should have the right format",
    });
    expect(cells[6]).toMatch(/\d{2}\/\d{2}\/\d{4} \d{2}:\d{2}/, {
        message: "Datetime field should have the right format",
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("empty");
    await toggleMenuItem("False Domain");
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_nocontent_help`).toHaveCount(1);

    await toggleMenuItem("False Domain");
    await toggleMenuItem("True Domain");
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_nocontent_help`).toHaveCount(0);
});

test(`refresh empty list with sample data`, async () => {
    Foo._views = {
        search: `
            <search>
                <filter name="empty" domain="[('id', '&lt;', 0)]"/>
            </search>
        `,
        list: `
            <list sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
                <field name="m2o"/>
                <field name="m2m" widget="many2many_tags"/>
                <field name="date"/>
                <field name="datetime"/>
            </list>
        `,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "kanban"],
        ],
        context: { search_default_empty: true },
        help: '<p class="hello">click to add a partner</p>',
    });
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);
    expect(`.o_nocontent_help`).toHaveCount(1);

    const textContent = queryText`.o_list_view table`;
    await getService("action").switchView("list");
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);
    expect(`.o_nocontent_help`).toHaveCount(1);
    expect(`.o_list_view table`).toHaveText(textContent);
});

test(`empty list with sample data: toggle optional field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
            </list>
        `,
        domain: Domain.FALSE.toList(),
    });
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_data_row`).toHaveCount();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2, {
        message:
            "should have 1 th for selector (desktop only), 1 th for foo and 1 th for optional columns",
    });
    expect(`table .o_optional_columns`).toHaveCount(1);

    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    await contains(`.o-dropdown--menu span.dropdown-item:eq(0) label`).click();
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_data_row`).toHaveCount();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3);
});

test.tags("desktop");
test(`empty list with sample data: keyboard navigation`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>`,
        domain: Domain.FALSE.toList(),
    });

    // Check keynav is disabled
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");

    // From search bar
    expect(`.o_searchview_input`).toBeFocused();

    await press("arrowdown");
    await animationFrame();
    expect(`.o_searchview_input`).toBeFocused();

    // From 'Create' button
    await pointerDown(".o_list_button_add");
    await animationFrame();
    expect(`.o_list_button_add`).toBeFocused();

    await press("arrowdown");
    await animationFrame();
    expect(`.o_list_button_add`).toBeFocused();

    await press("tab");
    await animationFrame();
    expect(`.o-tooltip--string`).toHaveCount(0);
});

test(`empty list with sample data: group by date`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="date"/>
            </list>`,
        domain: Domain.FALSE.toList(),
        groupBy: ["date:day"],
    });
    expect(`.o_list_view .o_view_sample_data`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount();
});

test(`non empty list with sample data`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        domain: Domain.TRUE.toList(),
        context: { search_default_true_domain: true },
        searchViewArch: `
            <search>
                <filter name="true_domain" domain="[(1,'=',1)]"/>
                <filter name="false_domain" domain="[(1,'=',0)]"/>
            </search>
        `,
    });
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");

    await toggleSearchBarMenu();
    await toggleMenuItem("true_domain");
    await toggleMenuItem("false_domain");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
});

test(`click on header in empty list with sample data`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        domain: Domain.FALSE.toList(),
    });
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);

    const content = queryText`.o_list_view`;
    await contains(`tr .o_column_sortable`).click();
    expect(`.o_list_view`).toHaveText(content, {
        message: "the content should still be the same",
    });
});

test(`list grouped by m2o with sample data with more than 5 real groups`, async () => {
    Foo._records = [];
    onRpc("web_read_group", () => ({
        // simulate 6, empty, real groups
        groups: [1, 2, 3, 4, 5, 6].map((id) => ({
            __count: 0,
            __records: [],
            m2o: [id, `Value ${id}`],
            __extra_domain: [["m2o", "=", id]],
        })),
        length: 6,
    }));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list sample="1"><field name="foo"/></list>`,
        groupBy: ["m2o"],
    });
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(6);
    expect(queryAllTexts(`.o_group_header`)).toEqual([
        "Value 1 3 records",
        "Value 2 3 records",
        "Value 3 3 records",
        "Value 4 3 records",
        "Value 5 2 records",
        "Value 6 2 records",
    ]);
});

test.tags("desktop");
test(`non empty editable list with sample data: delete all records`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        domain: Domain.TRUE.toList(),
        noContentHelp: "click to add a partner",
        actionMenus: {},
    });

    // Initial state: all records displayed
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_nocontent_help`).toHaveCount(0);

    // Delete all records
    await contains(`thead .o_list_record_selector input`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Delete");
    await contains(`.modal-footer .btn-danger`).click();

    // Final state: no more sample data, but nocontent helper displayed
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_nocontent_help`).toHaveCount(1);
});

test.tags("desktop");
test(`empty editable list with sample data: start create record and cancel`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        domain: Domain.FALSE.toList(),
        noContentHelp: "click to add a partner",
    });

    // Initial state: sample data and nocontent helper displayed
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);
    expect(`.o_nocontent_help`).toHaveCount(1);

    // Start creating a record
    await contains(`.o_list_button_add`).click();
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_data_row`).toHaveCount(1);

    // Discard temporary record
    await contains(`.o_form_button_cancel`).click();

    // Final state: there should be no table, but the no content helper
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_nocontent_help`).toHaveCount(1);
});

test.tags("desktop");
test(`empty editable list with sample data: create and delete record`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        domain: Domain.FALSE.toList(),
        noContentHelp: "click to add a partner",
        actionMenus: {},
    });

    // Initial state: sample data and nocontent helper displayed
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);
    expect(`.o_nocontent_help`).toHaveCount(1);

    // Start creating a record
    await contains(`.o_list_button_add`).click();
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_data_row`).toHaveCount(1);

    // Save temporary record
    await contains(`.o_form_button_save`).click();
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_nocontent_help`).toHaveCount(0);

    // Delete newly created record
    await contains(`.o_data_row input`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Delete");
    await contains(`.modal-footer .btn-danger`).click();

    // Final state: there should be no table, but the no content helper
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_nocontent_help`).toHaveCount(1);
});

test.tags("desktop");
test(`empty editable list with sample data: create and duplicate record`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        domain: [["int_field", "=", 0]],
        noContentHelp: "click to add a partner",
        actionMenus: {},
    });

    // Initial state: sample data and nocontent helper displayed
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(10);
    expect(`.o_nocontent_help`).toHaveCount(1);

    // Start creating a record
    await contains(`.o_list_button_add`).click();
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_data_row`).toHaveCount(1);

    // Save temporary record
    await contains(`.o_form_button_save`).click();
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_list_table`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_nocontent_help`).toHaveCount(0);

    // Duplicate newly created record
    await contains(`.o_data_row input`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Duplicate");

    // Final state: there should be 2 records
    expect(`.o_list_view .o_content .o_data_row`).toHaveCount(2, {
        message: "there should be 2 records",
    });
});

test(`groupby node with a button`, async () => {
    stepAllNetworkCalls();

    mockService("action", {
        doActionButton(params) {
            expect.step(params.name);
            expect(params.resId).toBe(1, { message: "should call with correct id" });
            expect(params.resModel).toBe("res.currency", {
                message: "should call with correct model",
            });
            expect(params.name).toBe("button_method", {
                message: "should call correct method",
            });
            expect(params.type).toBe("object", { message: "should have correct type" });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <groupby name="currency_id">
                    <button string="Button 1" type="object" name="button_method"/>
                </groupby>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(1, {
        message: "there should be only one column",
    });

    await selectGroup("currency_id");
    expect.verifySteps(["web_read_group"]);
    expect(`.o_group_header`).toHaveCount(2, { message: "there should be 2 group headers" });
    expect(`.o_group_header:eq(0) .o_group_buttons`).toHaveCount(0, {
        message: "there should be no group button in the header",
    });

    await contains(`.o_group_header:eq(0)`).click();
    expect.verifySteps(["web_search_read"]);
    expect(`.o_group_header:eq(0) .o_group_buttons button`).toHaveCount(1);

    await contains(`.o_group_header:eq(0) button`).click();
    expect.verifySteps(["button_method"]);
});

test(`groupby node with a button when many2one is None`, async () => {
    for (const record of Foo._records) {
        record.currency_id = false;
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_group_by="currency_id">
                <field name="foo"/>
                <groupby name="currency_id">
                    <field name="display_name"/>
                    <button string="Button 1" type="object" name="button_method"/>
                </groupby>
            </list>
        `,
    });
    expect(`.o_list_table_grouped`).toHaveCount(1);
    expect(`.o_group_header.o_group_open button`).toHaveCount(0);

    await contains(`.o_group_header:first-child`).click();
    expect(`.o_group_header.o_group_open`).toHaveCount(1);
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(0);
});

test(`groupby node with a button in inner groupbys`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <groupby name="currency_id">
                    <button string="Button 1" type="object" name="button_method"/>
                </groupby>
            </list>
        `,
        groupBy: ["bar", "currency_id"],
    });
    expect(`.o_group_header`).toHaveCount(2, { message: "there should be 2 group headers" });
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(0);

    await contains(`.o_group_header:eq(0)`).click();
    expect(`.o_list_view .o_group_header`).toHaveCount(3);
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(0);

    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(1);
});

test(`groupby node with a button with modifiers`, async () => {
    stepAllNetworkCalls();

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <groupby name="currency_id">
                    <field name="position"/>
                    <button string="Button 1" type="object" name="button_method" invisible="position == 'after'"/>
                </groupby>
            </list>`,
        groupBy: ["currency_id"],
    });

    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(0);

    await contains(`.o_group_header:eq(1)`).click();
    expect.verifySteps(["web_search_read"]);
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(1);

    await contains(`.o_group_header:eq(0)`).click();
    expect.verifySteps(["web_search_read"]);
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);
});

test(`groupby node with a button with modifiers using a many2one`, async () => {
    Currency._fields.m2o = fields.Many2one({ relation: "bar" });
    Currency._records[0].m2o = 1;

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list expand="1">
                <field name="foo"/>
                <groupby name="currency_id">
                    <field name="m2o"/>
                    <button string="Button 1" type="object" name="button_method" invisible="not m2o"/>
                </groupby>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    expect(`.o_group_header:eq(0) .o_group_buttons button`).toHaveCount(1);
    expect(`.o_group_header:eq(1) .o_group_buttons button`).toHaveCount(0);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);
});

test(`reload list view with groupby node`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list expand="1">
                <field name="foo"/>
                <groupby name="currency_id">
                    <field name="position"/>
                    <button string="Button 1" type="object" name="button_method" invisible="position == 'after'"/>
                </groupby>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(1);

    await validateSearch();
    expect(`.o_group_header .o_group_buttons button`).toHaveCount(1);
});

test.tags("desktop");
test(`editable list view with groupby node and modifiers`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list expand="1" editable="bottom">
                <field name="foo"/>
                <groupby name="currency_id">
                    <field name="position"/>
                    <button string="Button 1" type="object" name="button_method" invisible="position == 'after'"/>
                </groupby>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    expect(`.o_data_row:eq(0)`).not.toHaveClass("o_selected_row", {
        message: "first row should be in readonly mode",
    });

    await contains(`.o_data_row .o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row", {
        message: "the row should be in edit mode",
    });

    await contains(`.o_data_cell input`).press("escape");
    expect(`.o_data_row:eq(0)`).not.toHaveClass("o_selected_row", {
        message: "the row should be back in readonly mode",
    });
});

test(`groupby node with edit button`, async () => {
    mockService("action", {
        doAction(action) {
            expect.step("doAction");
            expect(action).toEqual({
                context: { create: false },
                res_id: 2,
                res_model: "res.currency",
                type: "ir.actions.act_window",
                views: [[false, "form"]],
            });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list expand="1">
                <field name="foo"/>
                <groupby name="currency_id">
                    <button string="Button 1" type="edit" name="edit"/>
                </groupby>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    await contains(`.o_group_header .o_group_buttons button:eq(1)`).click();
    expect.verifySteps(["doAction"]);
});

test(`edit button does not trigger fold group`, async () => {
    mockService("action", {
        doAction(action) {
            expect.step("doAction");
            expect(action).toEqual({
                context: { create: false },
                res_id: 1,
                res_model: "res.currency",
                type: "ir.actions.act_window",
                views: [[false, "form"]],
            });
        },
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <groupby name="currency_id">
                    <button name="edit" type="edit" icon="edit" icon_class="oi-filled" title="Edit"/>
                </groupby>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    expect(`.o_group_open`).toHaveCount(0);
    await contains(`.o_group_header:eq(0)`).click();
    expect(`.o_group_open`).toHaveCount(1);
    await contains(`.o_group_header .o_group_buttons button:eq(0)`).click();
    expect(`.o_group_open`).toHaveCount(1);
    expect.verifySteps(["doAction"]);
});

test(`groupby node with subfields, and onchange`, async () => {
    Foo._onChanges = {
        foo() {},
    };

    onRpc("onchange", ({ args }) => {
        expect.step("onchange");
        expect(args[3]).toEqual(
            {
                currency_id: {
                    fields: {
                        display_name: {},
                    },
                },
                foo: {},
            },
            { message: "onchange spec should not follow relation of many2one fields" }
        );
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" expand="1">
                <field name="foo"/>
                <field name="currency_id"/>
                <groupby name="currency_id">
                    <field name="position" column_invisible="1"/>
                </groupby>
            </list>
        `,
        groupBy: ["currency_id"],
    });
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("new value");
    expect.verifySteps(["onchange"]);
});

test.tags("desktop");
test(`alt click to toggle multiple groups (1 level of groupby)`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
        groupBy: ["m2o"],
    });

    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);

    expect(".o_group_header").toHaveCount(2);
    expect(".o_data_row").toHaveCount(0);

    await keyDown("alt");
    await animationFrame();
    expect(".o_group_header").toHaveClass("o_multi_group_expand_available");
    expect(`.o_multi_group_expand_available`).toHaveCount(2);
    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(4);
    expect.verifySteps(["web_read_group"]);

    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(0);
    expect.verifySteps([]);
});

test.tags("desktop");
test(`alt click to toggle multiple groups (2 levels of groupby)`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="int_field"/></list>`,
        groupBy: ["m2o", "int_field"],
    });

    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);

    expect(".o_group_header").toHaveCount(2);
    expect(".o_group_header.o_group_open").toHaveCount(0);
    expect(".o_data_row").toHaveCount(0);

    await keyDown("alt");
    await animationFrame();
    expect(".o_group_header").toHaveClass("o_multi_group_expand_available");
    expect(`.o_multi_group_expand_available`).toHaveCount(2);
    await contains(".o_group_header").click();
    expect(".o_group_header").toHaveCount(6);
    expect(".o_group_header.o_group_open").toHaveCount(2);
    expect(".o_data_row").toHaveCount(0);
    expect.verifySteps(["web_read_group"]);

    await contains(".o_group_header:eq(1)").click();
    expect(".o_group_header").toHaveCount(6);
    expect(".o_group_header.o_group_open").toHaveCount(5);
    expect(".o_data_row").toHaveCount(3);
    expect.verifySteps(["web_read_group"]);
});

test.tags("desktop");
test(`list view, editable, without data`, async () => {
    Foo._records = [];
    Foo._fields.date = fields.Date({ default: "2017-02-10" });

    onRpc("web_save", () => {
        expect.step("web_save");
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="date"/>
                <field name="m2o"/>
                <button type="object" icon="add_box" icon_class="oi-filled" name="method"/>
            </list>
        `,
        noContentHelp: "click to add a partner",
    });

    expect(`.o_view_nocontent`).toHaveCount(1, {
        message: "should have a no content helper displayed",
    });
    expect(`div.table-responsive`).toHaveCount(1, {
        message: "should have a div.table-responsive",
    });
    expect(`table`).toHaveCount(1, { message: "should have rendered a table" });

    await contains(`.o_list_button_add`).click();
    expect(`.o_view_nocontent`).toHaveCount(0, {
        message: "should not have a no content helper displayed",
    });
    expect(`tbody tr:eq(0)`).toHaveClass("o_selected_row", {
        message: "the date field td should be in edit mode",
    });
    expect(`tbody tr:eq(0) td:eq(2)`).toHaveText("Feb 10, 2017", {
        message: "the date field td should have the default value",
    });
    expect(`tr.o_selected_row .o_list_record_selector input`).toHaveProperty("disabled", true, {
        message: "record selector checkbox should be disabled while the record is not yet created",
    });
    expect(`.o_list_button button:eq(0)`).toHaveProperty("disabled", false, {
        message: "buttons should not be disabled while the record is not yet created",
    });

    await contains(`.o_form_button_save`).click();
    expect(`tbody tr .o_list_record_selector input`).toHaveProperty("disabled", false, {
        message: "record selector checkbox should not be disabled once the record is created",
    });
    expect(`.o_list_button button:eq(0)`).toHaveProperty("disabled", false, {
        message: "buttons should not be disabled once the record is created",
    });
    expect.verifySteps(["web_save"]);
});

test(`list view, editable, with a button`, async () => {
    Foo._records = [];

    onRpc("web_save", () => {
        expect.step("web_save");
    });
    onRpc("/web/dataset/call_button/*", () => {
        expect.step("call_button");
        return true;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <button string="abc" icon="phone" icon_class="oi-filled" type="object" name="schedule_another_phonecall"/>
            </list>
        `,
    });
    await contains(`.o_list_button_add`).click();
    expect(`table button i.o_button_icon[data-icon='phone']`).toHaveCount(1, {
        message: "should have rendered a button",
    });
    expect(`table button:eq(0)`).toHaveProperty("disabled", false, {
        message: "button should not be disabled when creating the record",
    });

    await contains(`table button`).click();
    // clicking the button should save the record and then execute the action
    expect.verifySteps(["web_save", "call_button"]);
});

test(`list view with a button without icon`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <button string="abc" type="object" name="schedule_another_phonecall"/>
            </list>
        `,
    });
    expect(`table button:eq(0)`).toHaveText("abc", {
        message: "should have rendered a button with string attribute as label",
    });
});

test.tags("desktop");
test(`list view, editable, can discard`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    expect(`td:not(.o_list_record_selector) input`).toHaveCount(0, {
        message: "no input should be in the table",
    });
    expect(`.o_form_button_cancel`).toHaveCount(0);

    await contains(`.o_data_cell`).click();
    expect(`td:not(.o_list_record_selector) input`).toHaveCount(1, {
        message: "first cell should be editable",
    });
    expect(`.o_form_button_cancel`).toHaveCount(1);

    await contains(`.o_selected_row [name=foo] input`).edit("plop", { confirm: false });
    await contains(`.o_form_button_cancel:not(.dropdown-item)`).click();
    expect(`td:not(.o_list_record_selector) input`).toHaveCount(0, {
        message: "no input should be in the table",
    });
    expect(`.o_form_button_cancel`).toHaveCount(0);
});

test.tags("desktop");
test(`editable list view, click on the list to save`, async () => {
    Foo._records = [];
    Foo._fields.date = fields.Date({ default: "2017-02-10" });

    onRpc("web_save", () => expect.step("web_save"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="int_field" sum="Sum"/>
            </list>
        `,
    });
    await contains(`.o_list_button_add`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("new value");
    await contains(`.o_list_renderer`).click();
    expect.verifySteps(["web_save"]);

    await contains(`.o_list_button_add`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("new value");
    await contains(`tfoot`).click();
    expect.verifySteps(["web_save"]);

    await contains(`.o_list_button_add`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("new value");
    await contains(`tbody tr:eq(2) .o_data_cell`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`editable list view, should refocus date field`, async () => {
    mockDate("2017-02-10 12:00:00");

    Foo._records = [];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="date"/>
            </list>
        `,
    });
    await contains(`.o_list_button_add`).click();
    expect(`.o_field_widget[name=foo] input`).toBeFocused();

    await contains(`.o_field_widget[name=date] input`).click();
    expect(`.o_field_widget[name=date] input`).toBeFocused();
    expect(`.o_datetime_picker`).toHaveCount(1);

    await contains(getPickerCell("15")).click();
    expect(`.o_datetime_picker`).toHaveCount(0);

    // the datetime field is rendered multiple times before `picker.activeInput`
    // is reset, and so before the field displays a button instead of the input
    await waitFor(`.o_field_widget[name=date] button`);
    expect(`.o_field_widget[name=date] button`).toHaveValue("02/15/2017");
    expect(`.o_field_widget[name=date] button`).toBeFocused();
});

test(`click on a button cell in a list view`, async () => {
    Foo._records[0].foo = "bar";

    mockService("action", {
        doActionButton(action) {
            expect.step("doActionButton");
            action.onClose();
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" limit="1">
                <field name="foo"/>
                <button name="action_do_something" type="object" string="Action"/>
            </list>
        `,
    });
    await contains(`.o_data_cell.o_list_button`).click();
    expect(document.activeElement).toHaveValue("bar", {
        message: "Focus should have returned to the editable cell without throwing an error",
    });
    expect(`.o_selected_row`).toHaveCount(1);
    expect.verifySteps([]);
});

test(`click on a button in a list view`, async () => {
    mockService("action", {
        doActionButton(action) {
            expect.step("doActionButton");
            expect(action.resId).toBe(1, { message: "should call with correct id" });
            expect(action.resModel).toBe("foo", { message: "should call with correct model" });
            expect(action.name).toBe("button_action", {
                message: "should call correct method",
            });
            expect(action.type).toBe("object", { message: "should have correct type" });
            action.onClose();
        },
    });

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <button string="a button" name="button_action" icon="directions_car" type="object"/>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
    expect(`tbody .o_list_button`).toHaveCount(4, {
        message: "there should be one button per row",
    });
    expect(`.o_data_row .o_list_button .o_button_icon[data-icon='directions_car']`).toHaveCount(4);

    await contains(`.o_data_row .o_list_button button`).click();
    // should have reloaded the view (after the action is complete)
    expect.verifySteps(["doActionButton", "web_search_read"]);
});

test("click on a button in a list view on second page", async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step(`web_search_read (offset: ${kwargs.offset})`);
    });
    mockService("action", {
        doActionButton: (action) => {
            expect.step("doActionButton");
            action.onClose();
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list limit="3">
                <field name="foo"/>
                <button string="a button" name="button_action" icon="directions_car" type="object"/>
            </list>
        `,
    });

    expect(".o_data_row").toHaveCount(3);

    await pagerNext();
    expect(".o_data_row").toHaveCount(1);

    await contains(".o_data_row .o_list_button button").click();
    expect(".o_data_row").toHaveCount(1);

    expect.verifySteps([
        "web_search_read (offset: 0)",
        "web_search_read (offset: 3)",
        "doActionButton",
        "web_search_read (offset: 3)",
    ]);
});

test.tags("desktop");
test(`invisible attrs in readonly and editable list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <button string="a button" name="button_action" icon="directions_car" type="object" invisible="id == 1"/>
                <field name="int_field"/>
                <field name="qux"/>
                <field name="foo" invisible="id == 1"/>
            </list>
        `,
    });
    expect(`.o_field_cell:eq(2)`).toHaveInnerHTML("");
    expect(`.o_data_cell.o_list_button:eq(0)`).toHaveInnerHTML(
        `<div class="d-flex flex-wrap gap-1"></div>`
    );

    // edit first row
    await contains(`.o_field_cell`).click();
    expect(`.o_field_cell:eq(2)`).toHaveInnerHTML("");
    expect(`.o_data_cell.o_list_button:eq(0)`).toHaveInnerHTML(
        `<div class="d-flex flex-wrap gap-1"></div>`
    );

    await contains(`.o_selected_row [name=int_field] input`).edit("42", { confirm: false });
    await contains(`.o_form_button_cancel:not(.dropdown-item)`).click();
    // click on the invisible field's cell to edit first row
    await contains(`.o_field_cell[name=foo]`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`monetary fields are properly rendered on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="id"/>
                <field name="amount"/>
                <field name="currency_id" column_invisible="1"/>
            </list>
        `,
    });
    expect(`tbody tr:eq(0) td`).toHaveCount(3, {
        message: "currency_id column should not be in the table",
    });
    expect(`tbody .o_data_row:eq(0) .o_data_cell:nth-child(3)`).toHaveText("1,200.00 €", {
        message: "currency_id column should not be in the table",
    });
    expect(`tbody .o_data_row:eq(1) .o_data_cell:nth-child(3)`).toHaveText("$ 500.00", {
        message: "currency_id column should not be in the table",
    });
});

test.tags("mobile");
test(`monetary fields are properly rendered on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="id"/>
                <field name="amount"/>
                <field name="currency_id" column_invisible="1"/>
            </list>
        `,
    });
    expect(`tbody tr:eq(0) td`).toHaveCount(2, {
        message: "currency_id column should not be in the table",
    });
    expect(`tbody .o_data_row:eq(0) .o_data_cell:nth-child(2)`).toHaveText("1,200.00 €", {
        message: "currency_id column should not be in the table",
    });
    expect(`tbody .o_data_row:eq(1) .o_data_cell:nth-child(2)`).toHaveText("$ 500.00", {
        message: "currency_id column should not be in the table",
    });
});

test(`simple list with date and datetime`, async () => {
    mockTimeZone(+2);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="date"/><field name="datetime"/></list>`,
    });
    expect(`.o_data_row .o_data_cell:eq(0)`).toHaveText("Jan 25, 2017", {
        message: "should have formatted the date",
    });
    expect(`.o_data_row .o_data_cell:eq(1)`).toHaveText("Dec 12, 2016, 12:55 PM", {
        message: "should have formatted the datetime",
    });
});

test(`edit a row by clicking on a readonly field`, async () => {
    Foo._fields.foo = fields.Char({ readonly: true });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="int_field"/></list>`,
    });

    // edit the first row
    await contains(`.o_field_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row", {
        message: "first row should be selected",
    });
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row .o_field_widget[name=foo] span`).toHaveText("yop", {
        message: "a widget should have been rendered for readonly fields",
    });
    expect(`.o_selected_row .o_field_widget[name=int_field] input`).toHaveCount(1, {
        message: "'int_field' should be editable",
    });

    // click again on readonly cell of first line: nothing should have changed
    await contains(`.o_field_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row .o_field_widget[name=int_field] input`).toHaveCount(1, {
        message: "'int_field' should be editable",
    });
});

test(`list view with nested groups`, async () => {
    Foo._records.push({ id: 5, foo: "blip", int_field: -7, m2o: 1 });
    Foo._records.push({ id: 6, foo: "blip", int_field: 5, m2o: 2 });

    onRpc("web_read_group", ({ kwargs }) => {
        if (kwargs.groupby[0] === "foo") {
            // nested web_read_group
            // called twice (once when opening the group, once when sorting)
            expect(kwargs.domain).toEqual([["m2o", "=", 1]], {
                message: "nested web_read_group should be called with correct domain",
            });
        }
        expect.step("web_read_group");
    });
    onRpc("web_search_read", ({ kwargs }) => {
        // called twice (once when opening the group, once when sorting)
        expect(kwargs.domain).toEqual(["&", ["m2o", "=", 1], ["foo", "=", "blip"]], {
            message: "nested web_search_read should be called with correct domain",
        });
        expect.step("web_search_read");
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="id"/><field name="int_field"/></list>`,
        groupBy: ["m2o", "foo"],
        selectRecord(resId, options) {
            expect.step(`switch to form - resId: ${resId}`);
        },
    });
    expect.verifySteps(["web_read_group"]);

    // basic rendering tests
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "Value 1 4 records",
        "Value 2 2 records",
    ]);
    expect(`.o_group_name .oi[data-icon='arrow_right']`).toHaveCount(2);
    expect(`.o_group_header:eq(0) span:first`).toHaveStyle({ "--o-list-group-level": "0" });
    expect(queryAllTexts(`.o_group_header .o_list_number`)).toEqual(["16", "14"]);

    // open the first group
    await contains(`.o_group_header:eq(0)`).click();
    expect.verifySteps(["web_read_group"]);
    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "Value 1 4 records",
        "blip 2 records",
        "gnap 1 record",
        "yop 1 record",
        "Value 2 2 records",
    ]);
    expect(`.o_group_name .oi[data-icon='arrow_drop_down']`).toHaveCount(1);
    expect(`.o_group_header:eq(1) span:first`).toHaveStyle({ "--o-list-group-level": "1" });
    expect(queryAllTexts(`.o_group_header .o_list_number`)).toEqual([
        "16",
        "-11",
        "17",
        "10",
        "14",
    ]);

    // open subgroup
    await contains(`.o_group_header:eq(1)`).click();
    expect.verifySteps(["web_search_read"]);
    expect(`.o_group_header`).toHaveCount(5);
    expect(`.o_data_row`).toHaveCount(2);
    expect(queryAllTexts(`.o_data_row .o_data_cell`)).toEqual(["4", "-4", "5", "-7"]);

    // open a record (should trigger event 'open_record')
    await contains(`.o_data_row .o_data_cell`).click();
    expect.verifySteps([`switch to form - resId: 4`]);

    // sort by int_field (ASC) and check that open groups are still open
    await contains(`.o_list_view thead [data-name='int_field']`).click();
    expect.verifySteps(["web_read_group"]);
    expect(`.o_group_header`).toHaveCount(5);
    expect(`.o_data_row`).toHaveCount(2);
    expect(queryAllTexts(`.o_data_row .o_data_cell`)).toEqual(["5", "-7", "4", "-4"]);

    // close first level group
    await contains(`.o_group_header:eq(1)`).click();
    expect.verifySteps([]);
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_group_name .oi[data-icon='arrow_right']`).toHaveCount(2);
    expect(`.o_data_row`).toHaveCount(0);
});

test(`grouped list on selection field at level 2`, async () => {
    Foo._fields.priority = fields.Selection({
        selection: [
            [1, "Low"],
            [2, "Medium"],
            [3, "High"],
        ],
        default: 1,
    });
    Foo._records.push({
        id: 5,
        foo: "blip",
        int_field: -7,
        m2o: 1,
        priority: 2,
    });
    Foo._records.push({
        id: 6,
        foo: "blip",
        int_field: 5,
        m2o: 1,
        priority: 3,
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="id"/><field name="int_field"/></list>`,
        groupBy: ["m2o", "priority"],
    });
    expect(`.o_group_header`).toHaveCount(2, { message: "should contain 2 groups at first level" });

    // open the first group
    await contains(`.o_group_header`).click();
    expect(`.o_group_header`).toHaveCount(5, {
        message: "should contain 2 groups at first level and 3 groups at second level",
    });
    expect(queryAllTexts(`.o_group_header .o_group_name`, { inline: true })).toEqual([
        "Value 1 5 records",
        "Low 3 records",
        "Medium 1 record",
        "High 1 record",
        "Value 2 1 record",
    ]);
});

test.tags("desktop");
test(`grouped list with a pager in a group`, async () => {
    Foo._records[3].bar = true;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
        limit: 3,
    });
    const headerHeight = queryFirst(`.o_group_header`).offsetHeight;
    // basic rendering checks
    await contains(`.o_group_header`).click();
    expect(queryFirst(`.o_group_header`).offsetHeight).toBe(headerHeight, {
        message: "height of group header shouldn't have changed",
    });
    expect(`.o_group_header th nav`).toHaveClass("o_pager", {
        message: "last cell of open group header should have classname 'o_pager'",
    });
    expect(`.o_group_header .o_pager .o_pager_value`).toHaveText("1-3");
    expect(`.o_data_row`).toHaveCount(3);

    // go to next page
    await contains(`.o_group_header .o_pager button.o_pager_next`).click();
    expect(`.o_group_header .o_pager .o_pager_value`).toHaveText("4-4");
    expect(`.o_data_row`).toHaveCount(1);
});

test.tags("desktop");
test(`edition: create new line, then discard`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
    });
    expect(`tr.o_data_row`).toHaveCount(4, { message: "should have 4 records" });
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_form_button_cancel`).toHaveCount(0);
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);

    await contains(`.o_list_button_add`).click();
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_form_button_cancel`).toHaveCount(1);
    expect(`.o_list_record_selector input:enabled`).toHaveCount(0);

    await contains(`.o_form_button_cancel:not(.dropdown-item)`).click();
    expect(`tr.o_data_row`).toHaveCount(4, { message: "should still have 4 records" });
    expect(`.o_list_button_add`).toHaveCount(1);
    expect(`.o_form_button_cancel`).toHaveCount(0);
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);
});

test.tags("desktop");
test(`invisible attrs on fields are re-evaluated on field change on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" invisible="bar"/>
                <field name="bar"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["", "", "", "blip"]);

    // Make first line editable
    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row .o_list_char .o_field_widget[name=foo]`).toHaveCount(0);

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_list_char .o_field_widget[name=foo]`).toHaveCount(1);
    expect(`.o_list_char input`).toHaveValue("yop");
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["", "", "", "blip"]);

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_list_char .o_field_widget[name=foo]`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["", "", "", "blip"]);

    // Reswitch the field to visible and save the row
    await contains(`.o_field_widget[name=bar] input`).click();
    await contains(`.o_form_button_save`).click();
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["yop", "", "", "blip"]);
});

test.tags("mobile");
test(`invisible attrs on fields are re-evaluated on field change on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" invisible="bar"/>
                <field name="bar"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["", "", "", "blip"]);

    // Make first line editable
    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row .o_list_char .o_field_widget[name=foo]`).toHaveCount(0);

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_list_char .o_field_widget[name=foo]`).toHaveCount(1);
    expect(`.o_list_char input`).toHaveValue("yop");
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["", "", "", "blip"]);

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_list_char .o_field_widget[name=foo]`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["", "", "", "blip"]);

    // Reswitch the field to visible and save the row
    await contains(`.o_field_widget[name=bar] input`).click();
    await contains(`.o_form_button_save`).click();
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["yop", "", "", "blip"]);
});

test(`readonly attrs on fields are re-evaluated on field change`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" readonly="bar"/>
                <field name="int_field"/>
                <field name="bar"/>
            </list>
        `,
    });

    // Make first line editable
    await contains(`.o_field_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo] span`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_readonly_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo] input`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_readonly_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo] span`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_readonly_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo] input`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_readonly_modifier");

    // Click outside to leave edition mode and make first line editable again
    await contains(`.o_control_panel`).click();
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.o_field_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo] input`).toHaveCount(1);
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_readonly_modifier");
});

test.tags("desktop");
test(`required attrs on fields are re-evaluated on field change on desktop`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" required="bar"/>
                <field name="bar"/>
            </list>
        `,
    });

    // Make first line editable
    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_required_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_required_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_required_modifier");

    // Reswitch the field to required and save the row and make first line editable again
    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_required_modifier");

    await contains(`.o_form_button_save`).click();
    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_required_modifier");
});

test.tags("mobile");
test(`required attrs on fields are re-evaluated on field change on mobile`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" required="bar"/>
                <field name="bar"/>
            </list>
        `,
    });

    // Make first line editable
    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_required_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_required_modifier");

    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_required_modifier");

    // Reswitch the field to required and save the row and make first line editable again
    await contains(`.o_field_widget[name=bar] input`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_required_modifier");

    await contains(`.o_form_button_save`).click();
    await contains(`.o_field_cell`).click();
    expect(`.o_selected_row .o_field_widget[name=foo]`).not.toHaveClass("o_required_modifier");
});

test(`modifiers of other x2many rows a re-evaluated when a subrecord is updated`, async () => {
    // In an x2many, a change on a subrecord might trigger an onchange on the x2many that
    // updates other sub-records than the edited one. For that reason, modifiers must be
    // re-evaluated.
    Foo._onChanges = {
        o2m(record) {
            record.o2m = [
                [1, 1, { display_name: "Value 1", stage: "open" }],
                [1, 2, { display_name: "Value 2", stage: "draft" }],
            ];
        },
    };
    Foo._records[0].o2m = [1, 2];
    Bar._fields.stage = fields.Selection({
        selection: [
            ["draft", "Draft"],
            ["open", "Open"],
        ],
    });
    Bar._records[0].stage = "draft";
    Bar._records[1].stage = "open";

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="o2m">
                    <list editable="top">
                        <field name="display_name" invisible="stage == 'open'"/>
                        <field name="stage"/>
                    </list>
                </field>
            </form>
        `,
        resId: 1,
    });
    expect(queryAllTexts(`.o_field_widget[name=o2m] .o_data_row .o_data_cell:first-child`)).toEqual(
        ["Value 1", ""]
    );

    // Make a change in the list to trigger the onchange
    await contains(`.o_field_widget[name=o2m] .o_data_row .o_data_cell:eq(1)`).click();
    await editSelectMenu(".o_field_widget[name=o2m] .o_data_row [name=stage] input", {
        value: "Open",
    });
    expect(queryAllTexts(`.o_field_widget[name=o2m] .o_data_row .o_data_cell:first-child`)).toEqual(
        ["", "Value 2"]
    );
    expect(`.o_data_row:eq(1)`).toHaveText("Value 2 Draft", {
        message: "the onchange should have been applied",
    });
});

test(`leaving unvalid rows in edition`, async () => {
    let warnings = 0;
    mockService("notification", {
        add(message, { type }) {
            if (type === "danger") {
                warnings++;
            }
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo" required="1"/>
                <field name="bar"/>
            </list>
        `,
    });

    // Start first line edition
    await contains(`.o_data_cell`).click();

    // Remove required foo field value
    await contains(`.o_selected_row .o_field_widget[name=foo] input`).edit("", { confirm: false });

    // Try starting other line edition
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row", {
        message: "first line should still be in edition as invalid",
    });
    expect(`.o_selected_row`).toHaveCount(1, { message: "no other line should be in edition" });
    expect(`.o_data_row:eq(0) .o_field_invalid input`).toHaveCount(1, {
        message: "the required field should be marked as invalid",
    });
    expect(warnings).toBe(1, { message: "a warning should have been displayed" });
});

test.tags("desktop");
test(`pressing enter on last line of editable list view`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
    expect(`tr.o_data_row`).toHaveCount(4);

    // click on 3rd line
    await contains(`tr.o_data_row:eq(2) .o_field_cell[name=foo]`).click();
    expect(`tr.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row [name=foo] input`).toBeFocused();

    // press enter in input
    await press("Enter");
    await animationFrame();
    expect(`tr.o_data_row:eq(3)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row [name=foo] input`).toBeFocused();

    // press enter on last row
    await press("Enter");
    await animationFrame();
    expect(`tr.o_data_row`).toHaveCount(5);
    expect(`tr.o_data_row:eq(4)`).toHaveClass("o_selected_row");
    expect.verifySteps(["onchange"]);
});

test.tags("desktop");
test(`pressing tab on last cell of editable list view`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="int_field"/></list>`,
    });
    await contains(`.o_data_row:eq(3) .o_data_cell`).click();
    expect(`[name=foo] input`).toBeFocused();

    //it will not create a new line unless a modification is made
    await contains(`[name=foo] input`).edit("blip-changed", { confirm: "tab" });
    expect(`[name=int_field] input`).toBeFocused();
    await press("Tab");
    await animationFrame();
    expect(`tr.o_data_row:eq(4)`).toHaveClass("o_selected_row", {
        message: "5th row should be selected",
    });

    await contains(`[name=foo] input`).edit("blip-changed", { confirm: false });
    expect(`[name=foo] input`).toBeFocused();
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "web_save",
        "onchange",
    ]);
});

test.tags("desktop");
test(`navigation with tab and read completes after default_get`, async () => {
    stepAllNetworkCalls();
    const onchangePromise = Promise.withResolvers();
    const readPromise = Promise.withResolvers();
    onRpc("onchange", () => onchangePromise?.promise);
    onRpc("web_save", () => readPromise?.promise);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="int_field"/></list>`,
    });
    await contains(`.o_data_row:eq(3) .o_data_cell`).click();
    await contains(`.o_selected_row [name='int_field'] input`).edit("1234");

    onchangePromise.resolve();
    await animationFrame();
    expect(`tbody tr.o_data_row`).toHaveCount(4, { message: "should have 4 data rows" });

    readPromise.resolve();
    await animationFrame();
    expect(`tbody tr.o_data_row`).toHaveCount(5, { message: "should have 5 data rows" });
    expect(`td:contains(1,234)`).toHaveCount(1, { message: "should have a cell with new value" });

    // we trigger a tab to move to the second cell in the current row. this
    // operation requires that this.currentRow is properly set in the
    // list editable renderer.
    await press("Tab");
    await animationFrame();
    expect(`tr.o_data_row:eq(4)`).toHaveClass("o_selected_row", {
        message: "5th row should be selected",
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "web_save",
        "onchange",
    ]);
});

test(`display toolbar`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        info: {
            actionMenus: {
                action: [
                    {
                        id: 29,
                        name: "Action event",
                    },
                ],
            },
        },
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await clickRecordSelector();
    await toggleActionMenu();
    expect(queryAllTexts(`.o-dropdown--menu .dropdown-item`)).toEqual([
        "Export",
        "Duplicate",
        "Delete",
        "Action event",
    ]);
});

test.tags("desktop");
test(`execute ActionMenus actions on desktop`, async () => {
    stepAllNetworkCalls();

    mockService("action", {
        doAction(id, { additionalContext, onClose }) {
            expect.step({ action_id: id, context: additionalContext });
            onClose(); // simulate closing of target new action's dialog
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        info: {
            actionMenus: {
                action: [
                    {
                        id: 44,
                        name: "Custom Action",
                        target: "new",
                    },
                ],
                print: [],
            },
        },
        actionMenus: {},
    });

    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);
    // select all records
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(5);
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");

    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        "web_search_read",
    ]);
});

test.tags("mobile");
test(`execute ActionMenus actions on mobile`, async () => {
    stepAllNetworkCalls();

    mockService("action", {
        doAction(id, { additionalContext, onClose }) {
            expect.step({ action_id: id, context: additionalContext });
            onClose(); // simulate closing of target new action's dialog
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        info: {
            actionMenus: {
                action: [
                    {
                        id: 44,
                        name: "Custom Action",
                        type: "ir.actions.act_window",
                        target: "new",
                    },
                ],
                print: [],
            },
        },
        actionMenus: {},
    });

    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);
    // select all records
    await selectAllRecords();
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(4);
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    await toggleMenuItem("Custom Action");

    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        "web_search_read",
    ]);
});

test.tags("desktop");
test(`execute ActionMenus actions with correct params (single page) on desktop`, async () => {
    mockService("action", {
        doAction(id, { additionalContext }) {
            expect.step({ action_id: id, context: additionalContext });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        info: {
            actionMenus: {
                action: [
                    {
                        id: 44,
                        name: "Custom Action",
                        type: "ir.actions.server",
                    },
                ],
                print: [],
            },
        },
        actionMenus: {},
        searchViewArch: `
            <search>
                <filter name="bar" domain="[('bar', '=', true)]"/>
            </search>
        `,
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);

    // select all records
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(5);
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");

    // unselect first record (will unselect the thead checkbox as well)
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(3);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");

    // add a domain and select first two records (need to unselect records first)
    await contains(`thead .o_list_record_selector input`).click(); // unselect all
    expect(`.o_list_record_selector input:checked`).toHaveCount(0);
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_list_record_selector input:checked`).toHaveCount(0);

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(2);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");
    expect.verifySteps([
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 2,
                active_ids: [2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2],
                active_model: "foo",
                active_domain: [["bar", "=", true]],
            },
        },
    ]);
});

test.tags("mobile");
test(`execute ActionMenus actions with correct params (single page) on mobile`, async () => {
    mockService("action", {
        doAction(id, { additionalContext }) {
            expect.step({ action_id: id, context: additionalContext });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        info: {
            actionMenus: {
                action: [
                    {
                        id: 44,
                        name: "Custom Action",
                        type: "ir.actions.server",
                    },
                ],
                print: [],
            },
        },
        actionMenus: {},
        searchViewArch: `
            <search>
                <filter name="bar" domain="[('bar', '=', true)]"/>
            </search>
        `,
    });

    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(4);

    // select all records
    await selectAllRecords();
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(4);
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await toggleActionMenu();
    await toggleMenuItem("Custom Action");

    // unselect first record (will unselect the thead checkbox as well)
    await clickRecordSelector();
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(3);

    await toggleActionMenu();
    await toggleMenuItem("Custom Action");

    // add a domain and select first two records (need to unselect records first)
    await selectAllRecords(); // select all
    await unselectAllRecords(); // unselect all
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");
    await toggleSearchBarMenu();
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(0);
    await longPress(`.o_data_row:eq(0)`);
    await longPress(`.o_data_row:eq(1)`);
    expect(`.o_data_row.o_data_row_selected`).toHaveCount(2);

    await toggleActionMenu();
    await toggleMenuItem("Custom Action");
    expect.verifySteps([
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 2,
                active_ids: [2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2],
                active_model: "foo",
                active_domain: [["bar", "=", true]],
            },
        },
    ]);
});

test.tags("desktop");
test(`execute ActionMenus actions with correct params (multi pages)`, async () => {
    mockService("action", {
        doAction(id, { additionalContext }) {
            expect.step({ action_id: id, context: additionalContext });
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
        info: {
            actionMenus: {
                action: [
                    {
                        id: 44,
                        name: "Custom Action",
                        type: "ir.actions.server",
                    },
                ],
                print: [],
            },
        },
        actionMenus: {},
        searchViewArch: `
            <search>
                <filter name="bar" domain="[('bar', '=', true)]"/>
            </search>
        `,
    });
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(2);

    // select all records
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(3);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(1);
    expect(`div.o_control_panel .o_cp_action_menus`).toHaveCount(1);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");

    // select all domain
    await contains(`.o_selection_box .o_select_domain`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(3);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");

    // add a domain (need to unselect records first)
    await contains(`thead .o_list_record_selector input`).click();
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);

    // select all domain
    await contains(`thead .o_list_record_selector input`).click();
    await contains(`.o_selection_box .o_select_domain`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(3);
    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Custom Action");
    expect.verifySteps([
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2],
                active_model: "foo",
                active_domain: [],
            },
        },
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2, 3, 4],
                active_model: "foo",
                active_domain: [],
            },
        },
        {
            action_id: 44,
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                active_id: 1,
                active_ids: [1, 2, 3],
                active_model: "foo",
                active_domain: [["bar", "=", true]],
            },
        },
    ]);
});

test.tags("desktop");
test(`edit list line after line deletion`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="int_field"/></list>`,
    });
    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    await contains(`.o_selected_row [name=foo] input`).edit("plop", { confirm: false });
    await contains(`.o_form_button_cancel`).click();
    await contains(`.o_list_button_add`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await contains(`.o_form_button_cancel`).click();
    expect(`.o_selected_row`).toHaveCount(0, { message: "no row should be selected" });

    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row`).toHaveCount(1, { message: "no other row should be selected" });
});

test.tags("desktop");
test(`pressing TAB in editable list with several fields`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) .o_data_cell:eq(0) input`).toBeFocused();

    // Press 'Tab' -> should go to next cell (still in first row)
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) .o_data_cell:eq(1) input`).toBeFocused();

    // Press 'Tab' -> should go to next line (first cell)
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) .o_data_cell:eq(0) input`).toBeFocused();
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable list with several fields`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) .o_data_cell:eq(0) input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) .o_data_cell:eq(1) input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) .o_data_cell:eq(0) input`).toBeFocused();
});

test.tags("desktop");
test(`navigation with tab and readonly field (no modification)`, async () => {
    // This test makes sure that if we have 2 cells in a row, the first in
    // edit mode, and the second one readonly, then if we press TAB when the
    // focus is on the first, then the focus skip the readonly cells and
    // directly goes to the next line instead.
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" readonly="1"/>
            </list>
        `,
    });

    // Pass the first row in edition.
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Pressing Tab should skip the readonly field and directly go to the next row.
    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // We do it again.
    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`navigation with tab and readonly field (with modification)`, async () => {
    // This test makes sure that if we have 2 cells in a row, the first in
    // edit mode, and the second one readonly, then if we press TAB when the
    // focus is on the first, then the focus skips the readonly cells and
    // directly goes to the next line instead.
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" readonly="1"/>
            </list>
        `,
    });

    // Pass the first row in edition.
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Modity the cell content, validate with tab
    await contains(`.o_data_row:eq(0) [name=foo] input`).edit("blip-changed", { confirm: "tab" });
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // Press tab again.
    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`navigation with tab on a list with create="0"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" create="0">
                <field name="foo"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4, { message: "the list should contain 4 rows" });

    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row", {
        message: "third row should be in edition",
    });

    // Fill the cell and press tab
    await contains(`.o_selected_row .o_data_cell input`).edit("11", { confirm: "tab" });
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row", {
        message: "fourth row should be in edition",
    });

    // Press 'Tab' -> should go back to first line as the create action isn't available
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row", {
        message: "first row should be in edition",
    });
});

test.tags("desktop");
test(`navigation with tab on a one2many list with create="0"`, async () => {
    Foo._records[0].o2m = [1, 2];
    Bar._fields.name = fields.Char();

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="o2m">
                        <list editable="bottom" create="0">
                            <field name="name"/>
                        </list>
                    </field>
                    <field name="int_field"/>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    expect(`.o_field_widget[name=o2m] .o_data_row`).toHaveCount(2);

    await contains(`.o_field_widget[name=o2m] .o_data_row:eq(0) .o_data_cell[name=name]`).click();
    expect(`.o_field_widget[name=o2m] .o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row [name=name] input`).toBeFocused();

    // Press 'Tab' -> should go to next line
    await press("Tab");
    await animationFrame();
    expect(`.o_field_widget[name=o2m] .o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row [name=name] input`).toBeFocused();

    // Pressing 'Tab' -> should use default behavior and thus get out of
    // the one to many and go to the next field of the form
    await press("Tab");
    await animationFrame();
    expect(`.o_field_widget[name=int_field] input`).toBeFocused();
});

test.tags("desktop");
test(`edition, then navigation with tab (with a readonly field)`, async () => {
    // This test makes sure that if we have 2 cells in a row, the first in
    // edit mode, and the second one readonly, then if we edit and press TAB,
    // (before debounce), the save operation is properly done (before
    // selecting the next row)
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" readonly="1"/>
            </list>
        `,
    });

    // click on first dataRow and press TAB
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_selected_row [name='foo'] input`).edit("new value");
    await press("Tab");
    await animationFrame();
    expect(`tbody tr:eq(0) td:contains(new value)`).toHaveCount(1, {
        message: "should have the new value visible in dom",
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "web_save",
    ]);
});

test(`edition, then navigation with tab (with a readonly field and onchange)`, async () => {
    // This test makes sure that if we have a read-only cell in a row, in
    // case the keyboard navigation move over it and there a unsaved changes
    // (which will trigger an onchange), the focus of the next activable
    // field will not crash
    Bar._fields.o2m = fields.One2many({
        relation: "foo",
    });
    Bar._onChanges = {
        o2m() {},
    };
    Bar._records[0].o2m = [1, 4];

    onRpc("onchange", ({ model }) => {
        expect.step(`onchange:${model}`);
    });

    await mountView({
        resModel: "bar",
        type: "form",
        arch: `
            <form>
                <group>
                    <field name="display_name"/>
                    <field name="o2m">
                        <list editable="bottom">
                            <field name="foo"/>
                            <field name="date" readonly="1"/>
                            <field name="int_field"/>
                        </list>
                    </field>
                </group>
            </form>
        `,
        resId: 1,
    });
    await contains(`.o_data_cell`).click();
    expect(`.o_data_cell[name=foo] input`).toBeFocused();

    await contains(`.o_data_cell[name=foo] input`).edit("new value", { confirm: "tab" });
    expect(`.o_data_cell[name=int_field] input`).toBeFocused();
    expect.verifySteps(["onchange:bar"]);
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable list with a readonly field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" readonly="1"/>
                <field name="qux"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(1) [name=qux]`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=qux] input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable list with a readonly field in first column`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="int_field" readonly="1"/>
                <field name="foo"/>
                <field name="qux"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(1) .o_data_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row [name=qux] input`).toBeFocused();
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable list with a readonly field in last column`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="int_field"/>
                <field name="foo"/>
                <field name="qux" readonly="1"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=int_field] input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`skip invisible fields when navigating list view with TAB`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="bar" column_invisible="1"/>
                <field name="int_field"/>
            </list>
        `,
        resId: 1,
    });
    await contains(`.o_data_row:eq(0) .o_field_cell[name=foo]`).click();
    expect(`.o_data_row:eq(0) .o_field_cell[name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) .o_field_cell[name=int_field] input`).toBeFocused();
});

test.tags("desktop");
test(`skip buttons when navigating list view with TAB (end)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <button name="kikou" string="Kikou" type="object"/>
            </list>
        `,
        resId: 1,
    });
    await contains(`.o_data_row:eq(2) [name=foo]`).click();
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(3) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`skip buttons when navigating list view with TAB (middle)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <button name="kikou" string="Kikou" type="object"/>
                <field name="foo"/>
                <button name="kikou" string="Kikou" type="object"/>
                <field name="int_field"/>
            </list>
        `,
        resId: 1,
    });
    await contains(`.o_data_row:eq(2) [name=foo]`).click();
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(2) [name=int_field] input`).toBeFocused();
});

test.tags("desktop");
test(`navigation: not moving down with keydown`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
    });
    await contains(`.o_field_cell[name=foo]`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await press("arrowdown");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
});

test(`o2m list editable="top" displays "Add a line" button at the top`, async () => {
    Foo._records[0].o2m = [1, 2];

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="o2m">
                    <list editable="top">
                        <field name="name"/>
                    </list>
                </field>
            </form>
        `,
        resId: 1,
    });

    expect(".o_field_x2many_list tbody tr:eq(0) td").toHaveText("Add a line");
    expect(".o_field_x2many_list tbody tr:eq(1) td:first").toHaveClass("o_data_cell");
    expect(".o_field_x2many_list tbody tr:eq(2) td:first").toHaveClass("o_data_cell");
});

test.tags("desktop");
test(`grouped editable="top" list displays "Add a line" button at the top`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });

    await contains(`.o_group_header`).click();
    expect(`.o_group_header + tr td.o_group_field_row_add`).toHaveCount(1);
    expect(`.o_group_header + tr td.o_group_field_row_add a`).toHaveText("Add a line");
    expect(`.o_group_header + tr + tr .o_data_cell`).toHaveCount(1);
});

test.tags("desktop");
test(`no crash when keydown on x2many "Add a line" cell while record is in edit mode`, async () => {
    Foo._records[0].o2m = [];

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="o2m">
                    <list editable="bottom">
                        <field name="name"/>
                    </list>
                </field>
            </form>
        `,
        resId: 1,
    });

    await contains(`.o_field_x2many_list_row_add button`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(".o_field_x2many_list_row_add button").keyDown("ArrowRight");

    expect(`.o_form_view`).toHaveCount(1);
});

test.tags("desktop");
test(`navigation: moving right with keydown from text field does not move the focus`, async () => {
    Foo._fields.foo = fields.Text();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
    });
    await contains(`.o_field_cell[name=foo]`).click();
    expect(`.o_field_widget[name=foo] textarea`).toBeFocused();
    const textarea = queryOne(".o_field_widget[name=foo] textarea");
    expect(textarea.selectionStart).toBe(3);
    expect(textarea.selectionEnd).toBe(3);

    await press("arrowright");
    await animationFrame();
    expect(`.o_field_widget[name=foo] textarea`).toBeFocused();
    expect(textarea.selectionStart).toBe(3);
    expect(textarea.selectionEnd).toBe(3);

    await press("arrowright");
    await animationFrame();
    expect(`.o_field_widget[name=foo] textarea`).toBeFocused();
    expect(textarea.selectionStart).toBe(3);
    expect(textarea.selectionEnd).toBe(3);
});

test.tags("desktop");
test(`discarding changes in a row properly updates the rendering`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    expect(`.o_field_cell:eq(0)`).toHaveText("yop", { message: "first cell should contain 'yop'" });

    await contains(`.o_field_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("hello", { confirm: false });
    await contains(`.o_form_button_cancel:not(.dropdown-item)`).click();
    expect(`.modal`).toHaveCount(0, { message: "should be no modal to ask for discard" });
    expect(`.o_field_cell:eq(0)`).toHaveText("yop", {
        message: "first cell should still contain 'yop'",
    });
});

test(`numbers in list are right-aligned`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="qux"/>
                <field name="amount" widget="monetary"/>
                <field name="currency_id" column_invisible="1"/>
            </list>
        `,
    });

    const nbCellRight = queryAll(`.o_data_row:eq(0) > .o_data_cell`).filter(
        (el) => window.getComputedStyle(el).textAlign === "right"
    ).length;
    expect(nbCellRight).toBe(2, { message: "there should be two right-aligned cells" });

    await contains(`.o_data_cell`).click();
    const nbInputRight = queryAll(`.o_data_row:eq(0) > .o_data_cell input`).filter(
        (el) => window.getComputedStyle(el).textAlign === "right"
    ).length;
    expect(nbInputRight).toBe(2, { message: "there should be two right-aligned input" });
});

test.tags("desktop");
test(`grouped list with another grouped list parent, click unfold`, async () => {
    Bar._fields.cornichon = fields.Char();
    const rec = Bar._records[0];
    // create records to have the search more button
    const newRecs = [];
    for (let i = 0; i < 8; i++) {
        newRecs.push({ ...rec, id: i + 1, cornichon: "extra fin" });
    }
    Bar._records = newRecs;
    Bar._views = {
        list: `<list><field name="cornichon"/></list>`,
        search: `
            <search>
                <filter context="{'group_by': 'cornichon'}" string="cornichon"/>
            </search>
        `,
    };

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="m2o"/></list>`,
        searchViewArch: `
            <search>
                <filter name="bar" string="bar" context="{'group_by': 'bar'}"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");
    await toggleMenuItem("bar");

    await contains(`.o_data_cell`).click();
    await contains(`.o_field_widget[name=m2o] input`).click();
    await contains(`.o-autocomplete--dropdown-item:contains(Search more...)`).click();
    expect(`.modal-content`).toHaveCount(1);
    expect(`.modal-content .o_group_name`).toHaveCount(0, { message: "list in modal not grouped" });

    await contains(`.modal .o_searchview_input`).click();
    await toggleMenuItem("cornichon");
    await contains(`.o_group_header`).click();
    expect(`.modal-content .o_group_open`).toHaveCount(1);
});

test(`field values are escaped`, async () => {
    const value = "<script>throw Error();</script>";

    Foo._records[0].foo = value;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    expect(`.o_data_cell:eq(0)`).toHaveText(value, {
        message: "value should have been escaped",
    });
});

test.tags("desktop");
test(`pressing ESC discard the current line changes`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    await contains(`.o_list_button_add`).click();
    expect(`tr.o_data_row`).toHaveCount(5, { message: "should currently adding a 5th data row" });

    await press("escape");
    await animationFrame();
    expect(`tr.o_data_row`).toHaveCount(4, { message: "should have only 4 data row after escape" });
    expect(`tr.o_data_row.o_selected_row`).toHaveCount(0, {
        message: "no rows should be selected",
    });
    expect(`.o_form_button_save`).toHaveCount(0, { message: "should not have a save button" });
});

test.tags("desktop");
test(`pressing ESC discard the current line changes (with required)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
    });
    await contains(`.o_list_button_add`).click();
    expect(`tr.o_data_row`).toHaveCount(5, { message: "should currently adding a 5th data row" });

    await press("escape");
    await animationFrame();
    expect(`tr.o_data_row`).toHaveCount(4, { message: "should have only 4 data row after escape" });
    expect(`tr.o_data_row.o_selected_row`).toHaveCount(0, {
        message: "no rows should be selected",
    });
    expect(`.o_form_button_save`).toHaveCount(0, { message: "should not have a save button" });
});

test(`field with password attribute`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo" password="True"/></list>`,
    });
    expect(queryAllTexts(`.o_data_row .o_data_cell`)).toEqual(["***", "****", "****", "****"]);
});

test(`list with handle widget`, async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step(`web_search_read: order: ${kwargs.order}`);
    });
    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
    });
    expect.verifySteps(["web_search_read: order: int_field ASC, id ASC"]);
    expect(`.o_data_row:eq(0) [name='amount']`).toHaveText("0", {
        message: "default fourth record should have amount 0",
    });
    expect(`.o_data_row:eq(1) [name='amount']`).toHaveText("500", {
        message: "default second record should have amount 500",
    });
    expect(`.o_data_row:eq(2) [name='amount']`).toHaveText("1,200", {
        message: "default first record should have amount 1,200",
    });
    expect(`.o_data_row:eq(3) [name='amount']`).toHaveText("300", {
        message: "default third record should have amount 300",
    });

    // Drag and drop the fourth line in second position
    await contains(`tbody tr:eq(3) .o_handle_cell`).dragAndDrop(queryFirst(`tbody tr:eq(1)`));
    expect.verifySteps([["web_resequence", [3, 2, 1], "int_field", 9]]);
    expect(`.o_data_row:eq(0) [name='amount']`).toHaveText("0", {
        message: "new second record should have amount 0",
    });
    expect(`.o_data_row:eq(1) [name='amount']`).toHaveText("300", {
        message: "new fourth record should have amount 300",
    });
    expect(`.o_data_row:eq(2) [name='amount']`).toHaveText("500", {
        message: "new third record should have amount 500",
    });
    expect(`.o_data_row:eq(3) [name='amount']`).toHaveText("1,200", {
        message: "new first record should have amount 1,200",
    });
});

test(`list with handle widget on a readonly field`, async () => {
    Foo._fields.int_field = fields.Integer({ readonly: true });
    onRpc("web_resequence", () => {
        expect.step("web_resequence");
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
    });
    expect(`.o_row_draggable`).toHaveCount(0);
    expect(`.o_field_handle:first span`).not.toBeEnabled();
    expect(queryAllTexts(`.o_data_cell[name='amount']`)).toEqual(["0", "500", "1,200", "300"]);

    await contains(`tbody tr:eq(3) .o_handle_cell`).dragAndDrop(queryFirst(`tbody tr:eq(1)`));
    expect.verifySteps([]);
    expect(queryAllTexts(`.o_data_cell[name='amount']`)).toEqual(["0", "500", "1,200", "300"]);
});

test.tags("desktop");
test(`list with handle widget: drag and drop multiple selected records`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
        { id: 4, int_field: 3, foo: "delta" },
    ];

    const resequenceDef = Promise.withResolvers();
    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
        return resequenceDef.promise;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "alpha",
        "bravo",
        "charlie",
        "delta",
    ]);

    // select records "bravo" and "delta"
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(3) .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(2);

    // drag "delta" and drop it before "alpha": "bravo" and "delta" move together, in that order
    const { drop, moveTo } = await contains(`.o_data_row:eq(3) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(0)`);
    expect(`.o_data_row.o_dragged .o_multi_drag_placeholder`).toHaveText("Move 2 records");
    expect(`.o_data_row.o_multi_drag_hidden`).toHaveCount(1);
    expect(`.o_data_row.o_multi_drag_hidden`).not.toBeVisible();
    // the selector and the handle stay, the field cells give way to the placeholder
    expect(`.o_data_row.o_dragged .o_list_record_selector`).toBeVisible();
    expect(`.o_data_row.o_dragged .o_handle_cell`).toBeVisible();
    expect(`.o_data_row.o_dragged td[name='foo']`).not.toBeVisible();
    await drop(document.body);

    // the rows reappear at their new position before the resequence rpc resolves
    expect(`.o_multi_drag_placeholder`).toHaveCount(0);
    expect(`.o_data_row.o_multi_drag_hidden`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_row td[name='foo']:visible`)).toEqual([
        "bravo",
        "delta",
        "alpha",
        "charlie",
    ]);
    resequenceDef.resolve();
    await animationFrame();

    expect.verifySteps([["web_resequence", [2, 4, 1, 3], "int_field", 0]]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "bravo",
        "delta",
        "alpha",
        "charlie",
    ]);
    expect(`.o_list_record_selector input:checked`).toHaveCount(2, {
        message: "the moved records should still be selected after the move",
    });
});

test.tags("desktop");
test(`list with handle widget: multi drag with the handle in a later column`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
    ];

    onRpc("web_resequence", () => []);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" widget="handle"/>
            </list>
        `,
    });
    expect(`.o_data_row:eq(0) td:eq(1)`).toHaveAttribute("name", "foo");

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    const { drop, moveTo } = await contains(`.o_data_row:eq(1) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(2)`);
    // the handle doesn't lead the row here, so it gives way to the placeholder like a
    // field cell would, and the placeholder still starts on "foo"
    expect(`.o_data_row.o_dragged .o_list_record_selector`).toBeVisible();
    expect(`.o_data_row.o_dragged .o_handle_cell`).not.toBeVisible();
    await drop(document.body);
});

test.tags("desktop");
test(`list with handle widget: drag and drop multiple selected records resequences the sole affected rows`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
        { id: 4, int_field: 3, foo: "delta" },
        { id: 5, int_field: 4, foo: "echo" },
        { id: 6, int_field: 5, foo: "foxtrot" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });

    // select records "bravo" and "charlie"
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();

    // drop "charlie" after "delta": only those three rows need a new sequence
    const { drop, moveTo } = await contains(`.o_data_row:eq(2) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(4)`);
    await drop(document.body);

    expect.verifySteps([["web_resequence", [4, 2, 3], "int_field", 1]]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "alpha",
        "delta",
        "bravo",
        "charlie",
        "echo",
        "foxtrot",
    ]);
});

test.tags("desktop");
test(`list with handle widget: drag and drop a record outside of the selection`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
        { id: 4, int_field: 3, foo: "delta" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });

    // select "alpha" and "bravo"
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // drag "delta", which isn't part of the selection: it moves on its own
    const { drop, moveTo } = await contains(`.o_data_row:eq(3) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(0)`);
    expect(`.o_multi_drag_placeholder`).toHaveCount(0);
    expect(`.o_data_row.o_multi_drag_hidden`).toHaveCount(0);
    await drop(document.body);

    expect.verifySteps([["web_resequence", [4, 1, 2, 3], "int_field", 0]]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "delta",
        "alpha",
        "bravo",
        "charlie",
    ]);
    expect(`.o_list_record_selector input:checked`).toHaveCount(2, {
        message: "the selection is kept when dragging a record outside of it",
    });
});

test.tags("desktop");
test(`list with handle widget: drag and drop a single selected record is unaffected`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
        { id: 4, int_field: 3, foo: "delta" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });

    // a single selected record behaves like a normal drag
    await contains(`.o_data_row:eq(3) .o_list_record_selector input`).click();
    const { drop, moveTo } = await contains(`.o_data_row:eq(3) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(0)`);
    expect(`.o_multi_drag_placeholder`).toHaveCount(0);
    await drop(document.body);

    expect.verifySteps([["web_resequence", [4, 1, 2, 3], "int_field", 0]]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "delta",
        "alpha",
        "bravo",
        "charlie",
    ]);
});

test.tags("desktop");
test(`list with handle widget: drag and drop selected records while one is in edition`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" multi_edit="1">
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });

    // select "bravo" and "charlie", and edit "bravo"
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) td[name='foo']`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    // drag "charlie" before "alpha": "bravo" leaves the edition and both move
    const { drop, moveTo } = await contains(`.o_data_row:eq(2) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(0)`);
    expect(`.o_selected_row`).toHaveCount(0);
    expect(`.o_data_row.o_dragged .o_multi_drag_placeholder`).toHaveText("Move 2 records");
    await drop(document.body);

    expect.verifySteps([["web_resequence", [2, 3, 1], "int_field", 0]]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual(["bravo", "charlie", "alpha"]);
});

test.tags("desktop");
test(`list with handle widget: drag and drop the record in edition among the selected ones`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" multi_edit="1">
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });

    // select "bravo" and "charlie", and edit the record to drag, "charlie"
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) td[name='foo']`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    // the record in edition is the dragged one: it doesn't move on its own
    const { drop, moveTo } = await contains(`.o_data_row:eq(2) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(0)`);
    // the placeholder is a snapshot of the row taken before the edition was left
    expect(`.o_data_row.o_dragged`).not.toHaveClass("o_selected_row");
    expect(`.o_data_row.o_dragged .o_multi_drag_placeholder`).toHaveText("Move 2 records");
    await drop(document.body);

    expect.verifySteps([["web_resequence", [2, 3, 1], "int_field", 0]]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual(["bravo", "charlie", "alpha"]);
});

test.tags("desktop");
test(`list with handle widget: multi drag is prevented by pending changes`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, foo: "alpha" },
        { id: 2, int_field: 1, foo: "bravo" },
        { id: 3, int_field: 2, foo: "charlie" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" multi_edit="1">
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });

    // select "bravo" and "charlie", and type in "bravo" without confirming
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) td[name='foo']`).click();
    await contains(`.o_selected_row [name='foo'] input`).edit("bravo!", { confirm: false });

    // dragging would save "bravo" behind the user's back: it doesn't start at all
    const { drop, moveTo } = await contains(`.o_data_row:eq(2) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:eq(0)`);
    expect(`.o_dragged`).toHaveCount(0);
    await drop(document.body);

    expect.verifySteps([]);
});

test(`result of consecutive resequences is correctly sorted`, async () => {
    // we want the data to be minimal to have a minimal test
    class MyFoo extends models.Model {
        int_field = fields.Integer();

        _records = [
            { id: 1, int_field: 11 },
            { id: 2, int_field: 12 },
            { id: 3, int_field: 13 },
            { id: 4, int_field: 14 },
        ];
    }
    defineModels([MyFoo]);

    const kwargs = makeKwArgs({
        context: {
            lang: "en",
            tz: "taht",
            uid: 7,
            allowed_company_ids: [1],
        },
        specification: { int_field: {} },
        field_name: "int_field",
    });

    onRpc("my.foo", "web_resequence", ({ args, kwargs }) => {
        expect.step({ args, kwargs });
    });

    await mountView({
        resModel: "my.foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="id"/>
            </list>
        `,
    });
    expect(queryAllTexts(`tbody tr td[name=id]`)).toEqual(["1", "2", "3", "4"], {
        message: "default should be sorted by id",
    });

    await contains(`.o_list_view tbody tr:eq(3) .o_handle_cell`).dragAndDrop(
        ".o_list_view tbody tr:eq(2)"
    );
    expect.verifySteps([{ args: [[4, 3]], kwargs: { ...kwargs, offset: 13 } }]);
    expect(queryAllTexts(`tbody tr td[name=id]`)).toEqual(["1", "2", "4", "3"], {
        message: "the int_field (sequence) should have been correctly updated",
    });

    await contains(`.o_list_view tbody tr:eq(2) .o_handle_cell`).dragAndDrop(
        ".o_list_view tbody tr:eq(1)"
    );
    expect.verifySteps([{ args: [[4, 2]], kwargs: { ...kwargs, offset: 12 } }]);
    expect(queryAllTexts(`tbody tr td[name=id]`)).toEqual(["1", "4", "2", "3"], {
        message: "the int_field (sequence) should have been correctly updated",
    });

    await contains(`.o_list_view tbody tr:eq(1) .o_handle_cell`).dragAndDrop(
        ".o_list_view tbody tr:eq(2)"
    );
    expect.verifySteps([{ args: [[2, 4]], kwargs: { ...kwargs, offset: 12 } }]);
    expect(queryAllTexts(`tbody tr td[name=id]`)).toEqual(["1", "2", "4", "3"], {
        message: "the int_field (sequence) should have been correctly updated",
    });

    await contains(`.o_list_view tbody tr:eq(2) .o_handle_cell`).dragAndDrop(
        ".o_list_view tbody tr:eq(1)"
    );
    expect.verifySteps([{ args: [[4, 2]], kwargs: { ...kwargs, offset: 12 } }]);
    expect(queryAllTexts(`tbody tr td[name=id]`)).toEqual(["1", "4", "2", "3"], {
        message: "the int_field (sequence) should have been correctly updated",
    });
});

test("resequence with NULL values", async () => {
    mockService("action", {
        doActionButton(params) {
            params.onClose();
        },
    });
    // we want the data to be minimal to have a minimal test
    class MyFoo extends models.Model {
        int_field = fields.Integer();

        _records = [
            { id: 1, int_field: 1 },
            { id: 2 },
            { id: 3, int_field: 3 },
            { id: 4, int_field: 2 },
        ];
    }
    defineModels([MyFoo]);

    const serverValues = {
        1: 1,
        2: false,
        3: 3,
        4: 2,
    };

    onRpc("web_search_read", function ({ parent }) {
        const res = parent();
        const getServerValue = (record) =>
            serverValues[record.id] === false ? Number.MAX_SAFE_INTEGER : serverValues[record.id];

        // when sorted, NULL values are last
        res.records.sort((a, b) => getServerValue(a) - getServerValue(b));
        return res;
    });

    onRpc("web_resequence", ({ args }) => {
        for (let i = 0; i < args[0].length; i++) {
            serverValues[args[0][i]] = i;
        }
    });

    await mountView({
        type: "list",
        resModel: "my.foo",
        arch: `<list default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="id"/>
                <button name="reload" class="reload" string="Confirm" type="object"/>
            </list>`,
    });

    expect(queryAllTexts(".o_field_cell[name=id]")).toEqual(["1", "4", "3", "2"]);

    await contains("tbody tr:nth-child(4) .o_handle_cell").dragAndDrop("tbody tr:nth-child(3)");
    expect(queryAllTexts(".o_field_cell[name=id]")).toEqual(["1", "4", "2", "3"]);

    await contains("button.reload").click();
    expect(queryAllTexts(".o_field_cell[name=id]")).toEqual(["1", "4", "2", "3"]);
});

test("resequence with only NULL values", async () => {
    mockService("action", {
        doActionButton(params) {
            params.onClose();
        },
    });
    // we want the data to be minimal to have a minimal test
    class MyFoo extends models.Model {
        int_field = fields.Integer();

        _records = [{ id: 1 }, { id: 2 }, { id: 3 }];
    }
    defineModels([MyFoo]);

    const serverValues = {
        1: false,
        2: false,
        3: false,
    };

    onRpc("web_search_read", function ({ parent }) {
        const res = parent();
        const getServerValue = (record) =>
            serverValues[record.id] === false ? Number.MAX_SAFE_INTEGER : serverValues[record.id];

        // when sorted, NULL values are last
        res.records.sort((a, b) => getServerValue(a) - getServerValue(b));
        return res;
    });

    onRpc("web_resequence", ({ args }) => {
        for (let i = 0; i < args[0].length; i++) {
            serverValues[args[0][i]] = i;
        }
    });

    await mountView({
        type: "list",
        resModel: "my.foo",
        arch: `<list default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="id"/>
                <button name="reload" class="reload" string="Confirm" type="object"/>
            </list>`,
    });

    expect(queryAllTexts(".o_field_cell[name=id]")).toEqual(["1", "2", "3"]);

    await contains("tbody tr:nth-child(3) .o_handle_cell").dragAndDrop("tbody tr:nth-child(2)");
    expect(queryAllTexts(".o_field_cell[name=id]")).toEqual(["1", "3", "2"]);

    await contains("button.reload").click();
    expect(queryAllTexts(".o_field_cell[name=id]")).toEqual(["1", "3", "2"]);
});

test.tags("desktop");
test(`editable list with handle widget`, async () => {
    // resequence makes sense on a sequence field, not on arbitrary fields
    Foo._records[0].int_field = 0;
    Foo._records[1].int_field = 1;
    Foo._records[2].int_field = 2;
    Foo._records[3].int_field = 3;

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
    });
    expect(`tbody tr:eq(0) td:last`).toHaveText("1,200", {
        message: "default first record should have amount 1,200",
    });
    expect(`tbody tr:eq(1) td:last`).toHaveText("500", {
        message: "default second record should have amount 500",
    });
    expect(`tbody tr:eq(2) td:last`).toHaveText("300", {
        message: "default third record should have amount 300",
    });
    expect(`tbody tr:eq(3) td:last`).toHaveText("0", {
        message: "default fourth record should have amount 0",
    });

    await contains(`tbody tr:eq(1) div[name='amount']`).click();
    await contains(`tbody tr:eq(1) div[name='amount'] input`).edit(600, { confirm: false });
    // Drag and drop the fourth line in second position
    // TODO JUM: PRHOOT the events
    const { drop, moveTo } = await contains(`tbody tr:eq(3) .o_handle_cell`).drag();
    await moveTo(`tbody tr:eq(1)`);
    await drop(document.body);
    expect.verifySteps([["web_resequence", [4, 2, 3], "int_field", 1]]);
    expect(`tbody tr:eq(0) td:last`).toHaveText("1,200", {
        message: "new first record should have amount 1,200",
    });
    expect(`tbody tr:eq(1) td:last`).toHaveText("0", {
        message: "new second record should have amount 0",
    });
    expect(`tbody tr:eq(2) td:last`).toHaveText("600", {
        message: "new third record should have amount 500",
    });
    expect(`tbody tr:eq(3) td:last`).toHaveText("300", {
        message: "new fourth record should have amount 300",
    });

    await contains(`tbody tr:eq(1) div[name='amount']`).click();
    expect(`tbody tr:eq(1) td:last input`).toHaveValue("0", {
        message: "the edited record should be the good one",
    });
});

test.tags("desktop");
test(`editable grouped list with handle widget`, async () => {
    // resequence makes sense on a sequence field, not on arbitrary fields
    Foo._records[0].int_field = 0;
    Foo._records[0].currency_id = 1;
    Foo._records[1].int_field = 1;
    Foo._records[2].int_field = 2;
    Foo._records[3].int_field = 3;

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });
    onRpc("web_save", ({ args }) => {
        expect.step(["web_save", args[0]]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:first`).click();
    await contains(`.o_group_header:last`).click();
    expect(`.o_group_header:first`).toHaveText("No 1 record 0", { inline: true });
    expect(`.o_group_header:last`).toHaveText("Yes 3 records 2,000", { inline: true });
    expect(`tbody .o_data_row:eq(0) td:eq(-2)`).toHaveText("0", {
        message: "default fourth record should have amount 0",
    });
    expect(`tbody .o_data_row:eq(1) td:eq(-2)`).toHaveText("1,200", {
        message: "default first record should have amount 1,200",
    });
    expect(`tbody .o_data_row:eq(2) td:eq(-2)`).toHaveText("500", {
        message: "default second record should have amount 500",
    });
    expect(`tbody .o_data_row:eq(3) td:eq(-2)`).toHaveText("300", {
        message: "default third record should have amount 300",
    });

    // Drag and drop the fourth line in second position
    await contains(`tbody .o_data_row:eq(3) .o_handle_cell`).dragAndDrop(
        queryFirst(`tbody tr:eq(1)`)
    );
    expect.verifySteps([
        ["web_save", [3]],
        ["web_resequence", [3], "int_field", 2],
    ]);
    // Aggregates are not updated, todo later?
    expect(`.o_group_header:first`).toHaveText("No 2 records 0", { inline: true });
    expect(`.o_group_header:last`).toHaveText("Yes 2 records 2,000", { inline: true });
    expect(`tbody .o_data_row:eq(0) td:eq(-2)`).toHaveText("300", {
        message: "new first record should have amount 300",
    });
    expect(`tbody .o_data_row:eq(1) td:eq(-2)`).toHaveText("0", {
        message: "new second record should have amount 0",
    });
    expect(`tbody .o_data_row:eq(2) td:eq(-2)`).toHaveText("1,200", {
        message: "new third record should have amount 1,200",
    });
    expect(`tbody .o_data_row:eq(3) td:eq(-2)`).toHaveText("500", {
        message: "new fourth record should have amount 500",
    });

    await contains(`tbody .o_data_row:eq(0) div[name='amount']`).click();
    expect(`tbody .o_data_row:eq(0) td:eq(-2) input`).toHaveValue("300", {
        message: "the edited record should be the good one",
    });
});

test.tags("desktop");
test(`grouped list with handle widget: drag and drop multiple selected records across groups`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, bar: true, foo: "alpha" },
        { id: 2, int_field: 1, bar: true, foo: "bravo" },
        { id: 3, int_field: 2, bar: true, foo: "echo" },
        { id: 4, int_field: 0, bar: false, foo: "charlie" },
        { id: 5, int_field: 1, bar: false, foo: "delta" },
    ];

    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });
    onRpc("web_save", ({ args }) => {
        expect.step(["web_save", args[0]]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();

    // select "alpha" and "bravo", in the group that also contains "echo" (which stays behind)
    await contains(`.o_data_row:contains(alpha) .o_list_record_selector input`).click();
    await contains(`.o_data_row:contains(bravo) .o_list_record_selector input`).click();

    // drag "bravo" into "charlie"'s group: "alpha" and "bravo" move there together, in that order,
    // and both get their group-by field updated in a single web_save
    const { drop, moveTo } = await contains(`.o_data_row:contains(bravo) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:contains(charlie)`);
    await drop(document.body);

    expect.verifySteps([
        ["web_save", [1, 2]],
        ["web_resequence", [1, 2, 4, 5], "int_field", 0],
    ]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "alpha",
        "bravo",
        "charlie",
        "delta",
        "echo",
    ]);
    expect(`.o_list_record_selector input:checked`).toHaveCount(2, {
        message: "the moved records should still be selected after the move",
    });
});

test.tags("desktop");
test(`grouped list with handle widget: drag and drop selected records lumped across different groups`, async () => {
    Foo._records = [
        { id: 1, int_field: 0, bar: true, foo: "alpha" },
        { id: 2, int_field: 1, bar: true, foo: "bravo" },
        { id: 3, int_field: 2, bar: true, foo: "echo" },
        { id: 4, int_field: 0, bar: false, foo: "charlie" },
        { id: 5, int_field: 1, bar: false, foo: "delta" },
    ];

    const saveDef = Promise.withResolvers();
    onRpc("web_resequence", ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
    });
    onRpc("web_save", async ({ args }) => {
        expect.step(["web_save", args[0]]);
        await saveDef.promise;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();
    // groups are displayed with the "bar: false" group ("charlie", "delta") on top
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "charlie",
        "delta",
        "alpha",
        "bravo",
        "echo",
    ]);

    // select "delta" and "bravo", which belong to two different groups
    await contains(`.o_data_row:contains(delta) .o_list_record_selector input`).click();
    await contains(`.o_data_row:contains(bravo) .o_list_record_selector input`).click();

    // drop "bravo" at the top of its own group: "delta" comes along and changes group,
    // while "bravo" stays in its group and needs no update
    const { drop, moveTo } = await contains(`.o_data_row:contains(bravo) .o_handle_cell`).drag();
    await moveTo(`.o_data_row:contains(alpha)`);
    await drop(document.body);

    // saving a single record must not ask to apply the change on the whole selection
    expect(`.modal`).toHaveCount(0);
    // both reappear at their new position at once, before the web_save resolves
    expect(`.o_multi_drag_placeholder`).toHaveCount(0);
    expect(`.o_data_row.o_multi_drag_hidden`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_row td[name='foo']:visible`)).toEqual([
        "charlie",
        "delta",
        "bravo",
        "alpha",
        "echo",
    ]);
    saveDef.resolve();
    await animationFrame();

    expect.verifySteps([
        ["web_save", [5]],
        ["web_resequence", [5, 2, 1, 3], "int_field", 0],
    ]);
    expect(queryAllTexts(`.o_data_row td[name='foo']`)).toEqual([
        "charlie",
        "delta",
        "bravo",
        "alpha",
        "echo",
    ]);
    expect(`.o_list_record_selector input:checked`).toHaveCount(2, {
        message: "the moved records should still be selected after the move",
    });
});

test(`editable grouped list with handle widget (group by date)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
        groupBy: ["date"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:first`).click();
    await contains(`.o_group_header:last`).click();
    expect(`.o_group_header:first`).toHaveText("January 2017 1 record 1,200", { inline: true });
    expect(`.o_group_header:last`).toHaveText("None 3 records 800", { inline: true });
    expect(`.o_field_handle:first span`).not.toBeEnabled();
});

test.tags("desktop");
test(`editable grouped list: drag a row onto group's add-line area`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
        groupBy: ["bar"],
    });

    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();

    await contains(`tbody .o_data_row:eq(0) .o_handle_cell`).dragAndDrop(
        queryFirst(`tbody .o_data_row:eq(3) .o_handle_cell`)
    );
    expect(`.o_group_header:eq(0)`).toHaveText("No 0 record", { inline: true });
    expect(`.o_group_header:eq(1)`).toHaveText("Yes 4 records", { inline: true });
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`tbody .o_data_row:eq(2) .o_handle_cell`).dragAndDrop(
        queryFirst(`.o_group_field_row_add:eq(0)`)
    );
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record", { inline: true });
    expect(`.o_group_header:eq(1)`).toHaveText("Yes 3 records", { inline: true });
});

test(`editable grouped list with handle widget (multiple group by)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
        groupBy: ["bar", "foo"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:first`).click();
    await contains(`.o_group_header:eq(1)`).click(); // sub group
    expect(`.o_group_header:first`).toHaveText("No 1 record 0", { inline: true });
    expect(`.o_group_header:eq(1)`).toHaveText("blip 1 record 0", { inline: true });
    expect(`.o_field_handle:first span`).not.toBeEnabled();
});

test(`editable list with handle widget: resequence whatever the orderBy`, async () => {
    Foo._records[0].int_field = 0;
    Foo._records[1].int_field = 1;
    Foo._records[2].int_field = 2;
    Foo._records[3].int_field = 3;
    onRpc("web_resequence", ({ args }) => {
        expect.step(["web_resequence", args[0]]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float"/>
            </list>
        `,
    });
    expect(`.o_row_handle.o_disabled`).toHaveCount(0);
    expect(queryAllTexts(`tbody div[name=amount]`)).toEqual([
        "1,200.00",
        "500.00",
        "300.00",
        "0.00",
    ]);

    // Sorting by another field doesn't prevent resequencing
    await contains(`.o_column_sortable:eq(1)`).click();
    expect(queryAllTexts(`tbody div[name=amount]`)).toEqual([
        "0.00",
        "300.00",
        "500.00",
        "1,200.00",
    ]);
    expect(`.o_row_handle.o_disabled`).toHaveCount(0);
    expect(`.o_data_row.o_row_draggable`).toHaveCount(4);

    // Drag and drop the fourth line in second position
    await contains(`tbody tr:eq(3) .o_row_handle`).dragAndDrop(`tbody tr:eq(1)`);
    expect(queryAllTexts(`tbody div[name=amount]`)).toEqual([
        "0.00",
        "1,200.00",
        "300.00",
        "500.00",
    ]);
    expect.verifySteps([["web_resequence", [4, 1, 3, 2]]]);
});

test.tags("desktop");
test(`editable list with handle widget with slow network`, async () => {
    // resequence makes sense on a sequence field, not on arbitrary fields
    Foo._records[0].int_field = 0;
    Foo._records[1].int_field = 1;
    Foo._records[2].int_field = 2;
    Foo._records[3].int_field = 3;

    const deferred = Promise.withResolvers();
    onRpc("web_resequence", async ({ args, kwargs }) => {
        expect.step(["web_resequence", args[0], kwargs.field_name, kwargs.offset]);
        await deferred?.promise;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="int_field" widget="handle"/>
                <field name="amount" widget="float" digits="[5,0]"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_cell[name=amount]`)).toEqual(["1,200", "500", "300", "0"]);

    // drag and drop the fourth line in second position
    await contains(`tbody tr:eq(3) .o_handle_cell`).dragAndDrop(`tbody tr:eq(1)`);
    expect.verifySteps([["web_resequence", [4, 2, 3], "int_field", 1]]);

    // edit moved row before the end of resequence
    await contains(`tbody tr:eq(3) .o_field_widget[name='amount']`).click();
    await animationFrame();
    expect(`tbody tr:eq(3) td:eq(2) input`).toHaveCount(0, {
        message: "shouldn't edit the line before resequence",
    });

    deferred.resolve();
    await animationFrame();
    expect(`tbody tr:eq(3) td:eq(2) input`).toHaveCount(1, {
        message: "should edit the line after resequence",
    });
    expect(`tbody tr:eq(3) td:eq(2) input`).toHaveValue("300", {
        message: "fourth record should have amount 300",
    });

    await contains(`.o_data_row [name='amount'] input`).edit("301", { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect(queryAllTexts(`.o_data_cell[name=amount]`)).toEqual(["1,200", "0", "500", "301"]);

    await contains(`tbody tr:eq(3) .o_field_widget[name='amount']`).click();
    expect(`tbody tr:eq(3) td:eq(2) input`).toHaveValue("301", {
        message: "fourth record should have amount 301",
    });
});

test(`multiple clicks on Add do not create invalid rows`, async () => {
    Foo._onChanges = {
        m2o() {},
    };

    const deferred = Promise.withResolvers();
    onRpc("onchange", () => deferred?.promise);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="m2o" required="1"/></list>`,
    });
    expect(`.o_data_row`).toHaveCount(4, { message: "should contain 4 records" });

    // click on Add and delay the onchange (check that the button is correctly disabled)
    await contains(`.o_list_button_add`).click();
    expect(`.o_list_button_add`).toHaveProperty("disabled", true);

    deferred.resolve();
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5, { message: "only one record should have been created" });
});

test(`reference field rendering`, async () => {
    Foo._records.push({
        id: 5,
        reference: "res.currency,2",
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="reference"/></list>`,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["Value 1", "USD", "EUR", "", "EUR"]);
});

test(`reference field batched in grouped list`, async () => {
    Foo._records = [
        // group 1
        { id: 1, foo: "1", reference: "bar,1" },
        { id: 2, foo: "1", reference: "bar,2" },
        { id: 3, foo: "1", reference: "res.currency,1" },
        //group 2
        { id: 4, foo: "2", reference: "bar,2" },
        { id: 5, foo: "2", reference: "bar,3" },
    ];

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list expand="1">
                <field name="foo" column_invisible="1"/>
                <field name="reference"/>
            </list>
        `,
        groupBy: ["foo"],
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "Value 1",
        "Value 2",
        "USD",
        "Value 2",
        "Value 3",
    ]);
});

test.tags("desktop");
test(`multi edit in view grouped by field not in view`, async () => {
    Foo._records = [
        // group 1
        { id: 1, foo: "1", m2o: 1 },
        { id: 3, foo: "2", m2o: 1 },
        //group 2
        { id: 2, foo: "1", m2o: 2 },
        { id: 4, foo: "2", m2o: 2 },
        // group 3
        { id: 5, foo: "2", m2o: 3 },
    ];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="1" multi_edit="1"><field name="foo"/></list>`,
        groupBy: ["m2o"],
    });

    // Select items from the first group
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_list_char`).click();
    await contains(`.o_data_row [name=foo] input`).edit("test");
    expect(`.modal`).toHaveCount(1);

    await contains(`.modal .modal-footer .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["test", "test", "1", "2", "2"]);
});

test.tags("desktop");
test(`multi edit reference field batched in grouped list`, async () => {
    Foo._records = [
        // group 1
        { id: 1, foo: "1", reference: "bar,1" },
        { id: 2, foo: "1", reference: "bar,2" },
        //group 2
        { id: 3, foo: "2", reference: "res.currency,1" },
        { id: 4, foo: "2", reference: "bar,2" },
        { id: 5, foo: "2", reference: "bar,3" },
    ];

    stepAllNetworkCalls();
    onRpc("web_save", ({ args }) => {
        expect(args).toEqual([[1, 2, 3], { bar: true }]);
    });

    // Field boolean_toggle just to simplify the test flow
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list expand="1" multi_edit="1">
                <field name="foo" column_invisible="1"/>
                <field name="bar" widget="boolean_toggle"/>
                <field name="reference"/>
            </list>
        `,
        groupBy: ["foo"],
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);
    await contains(`.o_data_row .o_list_record_selector input:eq(0)`).click();
    await contains(`.o_data_row .o_list_record_selector input:eq(1)`).click();
    await contains(`.o_data_row .o_list_record_selector input:eq(2)`).click();
    await contains(`.o_data_row .o_field_boolean input`).click();
    expect(`.modal`).toHaveCount(1);

    await contains(`.modal .modal-footer .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect.verifySteps(["web_save"]);
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_data_cell[name=reference]`)).toEqual([
        "Value 1",
        "Value 2",
        "USD",
        "Value 2",
        "Value 3",
    ]);
});

test.tags("desktop");
test(`multi edit field with daterange widget`, async () => {
    mockTimeZone(+6);

    class Daterange extends models.Model {
        date_start = fields.Date();
        date_end = fields.Date();

        _records = [
            {
                id: 1,
                date_start: "2017-01-25",
                date_end: "2017-01-26",
            },
            {
                id: 2,
                date_start: "2017-01-02",
                date_end: "2017-01-03",
            },
        ];
    }
    defineModels([Daterange]);

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1, 2], { date_start: "2017-01-16", date_end: "2017-02-12" }]);
    });

    await mountView({
        resModel: "daterange",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="date_start" widget="daterange" options="{'end_date_field': 'date_end'}"/>
            </list>
        `,
    });
    await contains(`.o_list_record_selector input`).click();
    await contains(`.o_data_row .o_data_cell`).click(); // edit first row
    await contains(`.o_data_row .o_data_cell .o_field_daterange input`).click();

    // change dates range
    await contains(getPickerCell("16")).click();
    await contains("button.o_next").click();
    await contains(getPickerCell("12")).click();

    // Apply the changes
    await contains(`.o_list_view`).click();

    expect(`.modal`).toHaveCount(1, {
        message: "The confirm dialog should appear to confirm the multi edition.",
    });
    expect(queryAllTexts(`.modal-body .o_modal_changes td`)).toEqual([
        "Field:",
        "Date start",
        "Update to:",
        "Jan 16, 2017\nFeb 12, 2017",
        "Field:",
        "Date end",
        "Update to:",
        "Feb 12, 2017",
    ]);

    // Valid the confirm dialog
    await contains(`.modal .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`multi edit field with daterange widget (edition without using the picker)`, async () => {
    mockTimeZone(+6);

    class Daterange extends models.Model {
        date_start = fields.Date();
        date_end = fields.Date();

        _records = [
            {
                id: 1,
                date_start: "2017-01-25",
                date_end: "2017-01-26",
            },
            {
                id: 2,
                date_start: "2017-01-02",
                date_end: "2017-01-03",
            },
        ];
    }
    defineModels([Daterange]);

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1, 2], { date_start: "2016-04-01" }]);
    });

    await mountView({
        resModel: "daterange",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="date_start" widget="daterange" options="{'end_date_field': 'date_end'}"/>
            </list>
        `,
    });

    // Test manually edit the date without using the daterange picker
    await contains(`.o_list_record_selector input`).click();
    await contains(`.o_data_row .o_data_cell`).click(); // edit first row

    // Change the date in the first datetime
    await contains(
        `.o_data_row .o_data_cell .o_field_daterange[name='date_start'] input[data-field='date_start']`
    ).edit("2016-04-01 11:00:00", { confirm: "enter" });
    expect(await waitFor(".modal")).toHaveCount(1, {
        message: "The confirm dialog should appear to confirm the multi edition.",
    });
    expect(queryAllTexts(`.modal-body .o_modal_changes td`)).toEqual([
        "Field:",
        "Date start",
        "Update to:",
        "Apr 1, 2016\nJan 26, 2017",
    ]);

    // Valid the confirm dialog
    await contains(`.modal .btn-primary`).click();
    expect(`.modal`).toHaveCount(0);
    expect.verifySteps(["web_save"]);
});

test(`list daterange with start date and empty end date`, async () => {
    Foo._fields.date_end = fields.Date();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="date" widget="daterange" options="{'end_date_field': 'date_end'}"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_row:eq(0) .o_field_widget[name=date] span`)).toEqual([
        "Jan 25, 2017",
        "",
    ]);
});

test(`list daterange with empty start date and end date`, async () => {
    Foo._fields.date_end = fields.Date();
    Foo._records[0].date_end = Foo._records[0].date;
    Foo._records[0].date = false;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="date" widget="daterange" options="{'end_date_field': 'date_end'}"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_row:eq(0) .o_field_widget[name=date] span`)).toEqual([
        "Jan 25, 2017",
    ]);
});

test.tags("desktop");
test(`editable list view: contexts are correctly sent`, async () => {
    serverState.userContext = { someKey: "some value" };

    onRpc(({ method, kwargs }) => {
        if (method === "web_search_read" || method === "web_save") {
            expect.step(method);
            const context = kwargs.context;
            expect(context.active_field).toBe(2, { message: "context should be correct" });
            expect(context.someKey).toBe("some value", {
                message: "context should be correct",
            });
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        context: { active_field: 2 },
    });
    expect.verifySteps(["web_search_read"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("abc", { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`editable list view: contexts with multiple edit`, async () => {
    serverState.userContext = { someKey: "some value" };

    onRpc("web_save", ({ args, kwargs }) => {
        expect.step("web_save");
        const context = kwargs.context;
        expect(context.active_field).toBe(2, { message: "context should be correct" });
        expect(context.someKey).toBe("some value", {
            message: "context should be correct",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo"/></list>`,
        context: { active_field: 2 },
    });
    // Uses the main selector to select all lines.
    await contains(`.o_list_record_selector input`).click();
    await contains(`.o_data_row .o_data_cell`).click();

    // Edits first record then confirms changes.
    await contains(`.o_data_row [name=foo] input`).edit("legion");
    await contains(`.modal-dialog button.btn-primary`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`list view editable and multi editable: click on row with selected records`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" multi_edit="1"><field name="foo"/></list>`,
    });

    // Select first record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(".o_data_row_selected").toHaveCount(1);
    // Click on a cell of the second record
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(".o_data_row_selected").toHaveCount(2);
});

test.tags("desktop");
test(`editable list view: non dirty record with required fields`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" required="1"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_list_button_add`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(1);

    // Leaving edit mode keeps the required-field draft in edition.
    await contains(`.o_list_view`).click();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.o_list_button_add`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(1);

    // do not change anything and then click save button should not allow to discard record
    await contains(`.o_form_button_save`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(1);

    // The invalid draft prevents switching to another row.
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_selected_row`).toHaveCount(1);

    // Clicking outside also leaves edition mode.
    await contains(`.o_list_view`).click();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.o_list_button_add`).click();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(1);

    // do not change anything and press Enter key should not allow to discard record
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);

    // discard row and create new record and keep required field empty and click anywhere
    await contains(`.o_form_button_cancel:not(.dropdown-item)`).click();
    await contains(`.o_list_button_add`).click();
    expect(`.o_selected_row`).toHaveCount(1, { message: "row should be selected" });

    await contains(`.o_selected_row [name=int_field] input`).edit("123", { confirm: false });
    await contains(`.o_list_view`).click();
    expect(`.o_selected_row`).toHaveCount(1, { message: "row should still be in edition" });
    expect(`.o_data_row`).toHaveCount(5);
});

test.tags("desktop");
test(`editable list view: multi edition`, async () => {
    stepAllNetworkCalls();
    onRpc("web_save", ({ args, kwargs }) => {
        if (args[0].length) {
            expect(args).toEqual([[1, 2], { int_field: 666 }], {
                message: "should write on multi records",
            });
            expect.step("conditional web_read");
            expect(kwargs.specification).toEqual({ foo: {}, int_field: {} });
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // edit a line without modifying a field
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await contains(`.o_list_view`).click();
    expect(`.o_selected_row`).toHaveCount(0);

    // create a record and edit its value
    await contains(`.o_list_button_add`).click();
    expect.verifySteps(["onchange"]);

    await contains(`.o_selected_row [name=int_field] input`).edit("123", { confirm: false });
    expect(`.modal`).toHaveCount(0);

    await contains(`.o_form_button_save`).click();
    expect.verifySteps(["web_save"]);

    // edit a field
    await contains(`.o_data_row:eq(0) [name=int_field]`).click();
    await contains(`.o_data_row:eq(0) [name=int_field] input`).edit("666");
    expect(`.modal`).toHaveCount(1);

    await contains(`.modal .btn.btn-secondary`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(2);
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["yop", "10"]);
    expect(`.o_data_row:eq(0) .o_data_cell[name=int_field]`).toBeFocused();

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_data_row [name=int_field] input`).edit("666");
    expect(".modal-body").toHaveText(/update 2 records/, {
        message: "the number of records should be correctly displayed",
    });

    await contains(`.modal .btn-primary`).click();
    expect(`.o_data_cell input.o_field_widget`).toHaveCount(0, {
        message: "no field should be editable anymore",
    });
    // discard selection
    await contains(`.o_unselect_all`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(0, {
        message: "no record should be selected anymore",
    });
    expect.verifySteps(["web_save", "conditional web_read"]);
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["yop", "666"], {
        message: "the first row should be updated",
    });
    expect(queryAllTexts(`.o_data_row:eq(1) .o_data_cell`)).toEqual(["blip", "666"], {
        message: "the second row should be updated",
    });
    expect(`.o_data_cell input.o_field_widget`).toHaveCount(0, {
        message: "no field should be editable anymore",
    });
});

test.tags("desktop");
test(`editable list view: multi edit a field with string attr`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo" string="Custom Label"/>
                <field name="int_field"/>
            </list>
        `,
    });

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // edit foo
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row [name=foo] input`).edit("new value");
    expect(`.modal`).toHaveCount(1);
    expect(queryAllTexts(`.modal-body .o_modal_changes td`)).toEqual([
        "Field:",
        "Custom Label",
        "Update to:",
        "new value",
    ]);
});

test(`create in multi editable list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
        createRecord() {
            expect.step("createRecord");
        },
    });

    // click on CREATE (should trigger a switch_view)
    await contains(`.o_list_button_add`).click();
    expect.verifySteps(["createRecord"]);
});

test.tags("desktop");
test(`editable list view: multi edition cannot call onchanges`, async () => {
    Foo._onChanges = {
        foo(record) {
            record.int_field = record.foo.length;
        },
    };

    stepAllNetworkCalls();
    onRpc("web_save", function ({ args }) {
        for (const record of this.env["foo"].browse(args[0])) {
            record.int_field = args[1].foo.length;
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    // select and edit a single record
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row [name=foo] input`).edit("hi");
    expect(`.modal`).toHaveCount(0);
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["hi", "2"]);
    expect(queryAllTexts(`.o_data_row:eq(1) .o_data_cell`)).toEqual(["blip", "9"]);
    expect.verifySteps(["web_save"]);
    // select the second record (the first one is still selected)
    expect(`.o_list_record_selector input:checked`).toHaveCount(1, {
        message: "Record should be still selected",
    });

    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    // edit foo, first row
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row [name=foo] input`).edit("hello");
    expect(`.modal`).toHaveCount(1); // save dialog

    await contains(`.modal .btn-primary`).click();
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["hello", "5"]);
    expect(queryAllTexts(`.o_data_row:eq(1) .o_data_cell`)).toEqual(["hello", "5"]);
    // should not perform the onchange in multi edition
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`editable list view: multi edition error and cancellation handling`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo" required="1"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // edit a line and cancel
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    expect(`.o_list_record_selector input:enabled`).toHaveCount(0);
    await contains(`.o_selected_row [name=foo] input`).edit("abc");
    await contains(`.modal .btn.btn-secondary`).click();
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["yop", "10"], {
        message: "changes should be discarded",
    });
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);

    // edit a line with an invalid format type
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    expect(`.o_list_record_selector input:enabled`).toHaveCount(0);

    await contains(`.o_selected_row [name=int_field] input`).edit("hahaha", { confirm: "blur" });
    expect(`.o_notification`).toHaveCount(1);
    await contains(`.o_notification_close`).click();
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["yop", "10"], {
        message: "changes should be discarded",
    });
    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);

    // edit a line with an invalid value
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    expect(`.o_list_record_selector input:enabled`).toHaveCount(0);

    await contains(`.o_selected_row [name=foo] input`).edit("", { confirm: false });
    await contains(`.o_control_panel`).click();
    expect(`.o_notification`).toHaveCount(1);
    expect(queryOne(`.o_data_row:eq(0) .o_data_cell.o_invalid_cell`)).toHaveCount(1, {
        message: "changes should remain, and the input should be in invalid state",
    });
    expect(`.o_list_record_selector input:enabled`).toHaveCount(0);
});

test.tags("desktop");
test(`multi edition: many2many_tags in many2many field`, async () => {
    for (let i = 4; i <= 10; i++) {
        Bar._records.push({ id: i, name: "Value" + i });
    }
    Bar._views = {
        list: `<list><field name="name"/></list>`,
    };

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="m2m" widget="many2many_tags"/></list>`,
    });

    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);

    // select two records and enter edit mode
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_field_widget[name=m2m] input`).click();
    await contains(`.o-autocomplete--dropdown-item:contains(Search more...)`).click();
    expect(`.modal`).toHaveCount(1, { message: "should have open the modal" });

    await contains(`.modal .o_data_row:eq(2) .o_field_cell`).click();
    expect(`.modal [role='alert']`).toHaveCount(1, {
        message: "should have open the confirmation modal",
    });
    expect(`.modal .o_field_many2many_tags .badge`).toHaveCount(1);
    expect(`.modal .o_field_many2many_tags .badge:eq(0)`).toHaveText("Value 3", {
        message: "should have display_name in badge",
    });
});

test.tags("desktop");
test(`multi edition: set a numeric field to 0`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });

    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "10",
        "blip",
        "9",
        "gnap",
        "17",
        "blip",
        "-4",
    ]);
    await contains(`.o_list_record_selector`).click();
    expect(".o_data_row_selected").toHaveCount(4);

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_field_widget[name=int_field] input`).edit("0");
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.modal-body`).toHaveText(`Are you sure you want to update 4 records?

Field: Int field
Update to: 0
Use the operators "+=", "-=", "*=" and "/=" to update the current value.
For example, if the value is "1" and you enter "+=2", it will be updated to "3".`);
    await contains(`.o_dialog footer .btn-primary`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "0",
        "blip",
        "0",
        "gnap",
        "0",
        "blip",
        "0",
    ]);
});

test.tags("desktop");
test(`multi edition: many2many_tags field: link a record`, async () => {
    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
    });

    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "Value 1\nValue 2",
        "blip",
        "Value 1\nValue 2\nValue 3",
        "gnap",
        "",
        "blip",
        "Value 1",
    ]);
    await contains(`.o_list_record_selector`).click();
    expect(".o_data_row_selected").toHaveCount(4);

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_field_widget[name=m2m] input`).click();
    await contains(`.o-autocomplete--dropdown-item:contains(Value 3)`).click();
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.modal-body`).toHaveText(`Are you sure you want to update 4 records?

Field: M2m
Add: \nValue 3`);

    await contains(`.o_dialog footer .btn-primary`).click();
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "web_name_search",
        "web_read", // we want only one web_read, not one by selected record
        "web_save",
    ]);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "Value 1\nValue 2\nValue 3",
        "blip",
        "Value 1\nValue 2\nValue 3",
        "gnap",
        "Value 3",
        "blip",
        "Value 1\nValue 3",
    ]);
});

test.tags("desktop");
test(`multi edition: many2many field required field`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        // can't write on record 4 as it would make it invalid
        expect(args[0]).toEqual([1, 2, 3]);
        expect(args[1]).toEqual({ m2m: [[3, 1]] });
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags" required="foo == 'blip'"/>
            </list>
        `,
    });

    await contains(`.o_list_record_selector`).click();
    expect(".o_data_row_selected").toHaveCount(4);

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_field_widget[name=m2m] .o_tag:contains(Value 1) .o_delete`).click();
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.modal-body`).toHaveText(`Among the 4 selected records, 3 are valid for this update.
Are you sure you want to update 3 records?

Field: M2m
Remove: \nValue 1`);

    await contains(`.o_dialog footer .btn-primary`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`multi edition: many2many field required field (edit another field)`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        // can't write on record 3 as it would make it invalid
        expect(args[0]).toEqual([1, 2, 4]);
        expect(args[1]).toEqual({ foo: "force required" });
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags" required="foo == 'force required'"/>
            </list>
        `,
    });

    await contains(`.o_list_record_selector`).click();
    expect(".o_data_row_selected").toHaveCount(4);

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row:eq(0) .o_field_widget[name=foo] input`).edit("force required");
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.modal-body`).toHaveText(`Among the 4 selected records, 3 are valid for this update.
Are you sure you want to update 3 records?

Field: Foo
Update to: force required`);

    await contains(`.o_dialog footer .btn-primary`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`multi edition: many2many field required field (edited field is invalid)`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        // can't write on record 4 as it would make it invalid
        expect(args[0]).toEqual([1, 2, 3]);
        expect(args[1]).toEqual({ m2m: [[3, 1]] });
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags" required="foo == 'blip'"/>
            </list>
        `,
    });

    await contains(`.o_list_record_selector`).click();
    expect(".o_data_row_selected").toHaveCount(4);
    expect(`.o_data_row:eq(3) .o_data_cell:eq(1) .o_tag`).toHaveCount(1);

    await contains(`.o_data_row:eq(3) .o_data_cell:eq(1)`).click(); // edit last row
    await contains(`.o_field_widget[name=m2m] .o_tag:contains(Value 1) .o_delete`).click();
    expect(`.o_data_row:eq(3) .o_data_cell:eq(1) .o_tag`).toHaveCount(1); // still there
    expect(`.o_dialog`).toHaveCount(1);
    expect(`.modal-body`).toHaveText(`Among the 4 selected records, 3 are valid for this update.
Are you sure you want to update 3 records?

Field: M2m
Remove: \nValue 1`);

    await contains(`.o_dialog footer .btn-primary`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`multi edition: many2many field in grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["m2m"],
    });
    await contains(`.o_group_header:eq(1)`).click();
    await contains(`.o_group_header:eq(2)`).click(); // open Value 2 group
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_field_widget[name=m2m] input`).click();
    await contains(`.o-autocomplete--dropdown-item:contains(Value 3)`).click();
    expect(`.o_data_row:eq(0) .o_data_cell:eq(1)`).toHaveText("Value 1\nValue 2\nValue 3", {
        message: "should have a right value in many2many field",
    });
    expect(`.o_data_row:eq(2) .o_data_cell:eq(1)`).toHaveText("Value 1\nValue 2\nValue 3", {
        message: "should have same value in many2many field on all other records with same res_id",
    });
});

test.tags("desktop");
test(`multi edit: saving an invalid required field keeps the invalid cell`, async () => {
    onRpc("web_save", () => expect.step("web_save"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo" required="1"/></list>`,
    });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell[name=foo]`).click();
    await contains(`.o_selected_row [name=foo] input`).edit("", { confirm: false });

    await contains(`.o_form_button_save`).click();

    expect(`.o_notification`).toHaveText("Missing required fields");
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_field_widget[name=foo].o_field_invalid`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveClass("o_invalid_cell");
    expect(`.o_selected_row [name=foo] input`).toHaveValue("");
    expect(`.o_selected_row [name=foo] input`).toBeFocused();
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo]`).toHaveText("blip");
    expect.verifySteps([]);
});

test.tags("desktop");
test(`multi edit: tabbing away from an invalid required field keeps the invalid cell`, async () => {
    onRpc("web_save", () => expect.step("web_save"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo" required="1"/>
                <field name="int_field"/>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell[name=foo]`).click();
    await contains(`.o_selected_row [name=foo] input`).edit("", { confirm: false });

    await press("Tab");
    await animationFrame();

    expect(`.o_notification`).toHaveText("Missing required fields");
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_field_widget[name=foo].o_field_invalid`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveClass("o_invalid_cell");
    expect(`.o_selected_row [name=foo] input`).toHaveValue("");
    expect(`.o_selected_row [name=foo] input`).toBeFocused();
    expect.verifySteps([]);
});

test.tags("desktop");
test(`multi edit: pressing enter on an invalid required field keeps the invalid cell`, async () => {
    onRpc("web_save", () => expect.step("web_save"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo" required="1"/></list>`,
    });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell[name=foo]`).click();
    await contains(`.o_selected_row [name=foo] input`).edit("", { confirm: false });

    await press("Enter");
    await animationFrame();

    expect(`.o_notification`).toHaveText("Missing required fields");
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_field_widget[name=foo].o_field_invalid`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveClass("o_invalid_cell");
    expect(`.o_selected_row [name=foo] input`).toHaveValue("");
    expect(`.o_selected_row [name=foo] input`).toBeFocused();
    expect.verifySteps([]);
});

test.tags("desktop");
test(`multi edit: clicking outside an invalid required field keeps the invalid cell`, async () => {
    onRpc("web_save", () => expect.step("web_save"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo" required="1"/></list>`,
    });

    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell[name=foo]`).click();
    await contains(`.o_selected_row [name=foo] input`).edit("", { confirm: false });

    await contains(`.o_control_panel`).click();
    await animationFrame();

    expect(`.o_notification`).toHaveText("Missing required fields");
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_field_widget[name=foo].o_field_invalid`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveClass("o_invalid_cell");
    expect(`.o_selected_row [name=foo] input`).toHaveValue("");
    expect(`.o_selected_row [name=foo] input`).toBeFocused();
    expect.verifySteps([]);
});

test.tags("desktop");
test(`editable list view: multi edition of many2one: set same value`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1, 2, 3, 4], { m2o: 2 }], {
            message: "should force write value on all selected records",
        });
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="m2o"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_list_many2one`)).toEqual(["Value 1", "Value 2", "Value 1", "Value 1"]);

    // select all records (the first one has value 1 for m2o)
    await contains(`.o_list_record_selector input`).click();

    // set m2o to 1 in first record
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_data_row [name=m2o] input`).fill("Value 2", { confirm: false });
    await runAllTimers();
    await contains(`.o-autocomplete--dropdown-item:contains(Value 2)`).click();
    expect(`.modal`).toHaveCount(1);

    await contains(`.modal .modal-footer .btn-primary`).click();
    expect(queryAllTexts(`.o_list_many2one`)).toEqual(["Value 2", "Value 2", "Value 2", "Value 2"]);
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`editable list view: clicking on "Discard changes" in multi edition`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" multi_edit="1">
                <field name="foo"/>
            </list>
        `,
    });

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).check();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).check();
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row [name=foo] input`).edit("oof", { confirm: "blur" });

    await clickModalButton({ text: "Discard" });

    expect(`.modal`).toHaveCount(0, { message: "should not open modal" });
    expect(`.o_data_row:eq(0) .o_data_cell:eq(0)`).toHaveText("yop");
});

test.tags("desktop");
test(`discard has to wait for changes in each field in multi edit`, async () => {
    const def = Promise.withResolvers();

    class CustomField extends Component {
        static template = xml`<input t-ref="this.input" t-att-value="this.value" t-on-blur="this.onBlur" t-on-input="this.onInput"/>`;
        props = useProps({
            ...standardFieldProps,
        });
        input = signal.ref();

        setup() {
            useBus(this.props.record.model.bus, "NEED_LOCAL_CHANGES", ({ detail }) =>
                detail.proms.push(this.updateValue())
            );
        }

        get value() {
            return this.props.record.data[this.props.name];
        }

        async updateValue() {
            if (!this.isDirty) {
                return;
            }
            const value = this.input().value;
            await def?.promise;
            await this.props.record.update({ [this.props.name]: `update value: ${value}` });
        }

        onBlur() {
            return this.updateValue();
        }

        onInput() {
            this.isDirty = true;
            this.props.record.model.bus.trigger("FIELD_IS_DIRTY", true);
        }
    }
    registry.category("fields").add("custom", { component: CustomField });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" multi_edit="1">
                <field name="foo" widget="custom"/>
            </list>
        `,
    });

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell`).click();
    await contains(`.o_data_row .o_data_cell input`).edit("oof", { confirm: false });
    await contains(`.o_form_button_cancel`).click();
    expect(`.modal`).toHaveCount(0);
    expect(`.o_data_row:eq(0) .o_data_cell input`).toHaveValue("oof");

    def.resolve();
    await animationFrame();
    expect(`.modal`).toHaveCount(0);
    expect(`.o_data_row:eq(0) .o_data_cell input`).toHaveValue("yop");
});

test.tags("desktop");
test(`editable list view: mousedown on "Discard", mouseup somewhere else (no multi-edit)`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row [name=foo] input`).edit("oof", { confirm: false });
    await pointerDown(`.o_form_button_cancel`);
    await pointerUp(".o_control_panel");
    await animationFrame();
    expect(`.modal`).toHaveCount(0, { message: "should not open modal" });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["oof", "blip", "gnap", "blip"]);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
        "web_save",
    ]);
});

test.tags("desktop");
test(`multi edit list view: mousedown on "Discard" with invalid field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_data_row:eq(0) .o_data_cell`).toHaveText("10");

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // edit the numeric field with an invalid value
    await contains(`.o_data_row:eq(0) .o_data_cell`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell input`).edit("oof", { confirm: false });

    // mousedown on Discard and then mouseup also on Discard
    await contains(`.o_form_button_cancel`).click();
    expect(`.o_notification`).toHaveCount(0);
    expect(`.o_data_row:eq(0) .o_data_cell`).toHaveText("10");

    // edit again with an invalid value
    await contains(`.o_data_row:eq(0) .o_data_cell`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell input`).edit("abc", { confirm: false });

    // mousedown on Discard (simulate a mousemove) and mouseup somewhere else
    await pointerDown(".o_form_button_cancel");
    await animationFrame();
    expect(`.o_notification`).toHaveCount(0);

    await pointerUp(".o_control_panel");
    await animationFrame();
    expect(`.o_notification`).toHaveCount(1);
    expect(`.o_data_row:eq(0) .o_data_cell`).toHaveText("10");
});

test.tags("desktop");
test(`editable list view (multi edition): mousedown on 'Discard', but mouseup somewhere else`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo"/></list>`,
    });

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell`).click();
    await contains(`.o_data_row [name=foo] input`).fill("oof", { confirm: false });
    await pointerDown(".o_form_button_cancel");
    await animationFrame();
    await pointerUp(".o_control_panel");
    await animationFrame();
    expect(`.modal-header`).toHaveText("Confirmation", {
        message: "Modal should ask to save changes",
    });
});

test.tags("desktop");
test(`editable list view (multi edition): writable fields in readonly (force save)`, async () => {
    stepAllNetworkCalls();
    onRpc("web_save", ({ args }) => {
        expect(args).toEqual([[1, 3], { bar: false }]);
    });

    // boolean toogle widget allows for writing on the record even in readonly mode
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="bar" widget="boolean_toggle"/>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_boolean_toggle input`).click();
    expect(`.modal-header`).toHaveText("Confirmation");

    await contains(`.modal .btn-primary`).click();
    expect.verifySteps(["web_save"]);
});

test.tags("desktop");
test(`editable list view: multi edition with readonly modifiers`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1, 2], { int_field: 666 }], {
            message: "should only write on the valid records",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="id"/>
                <field name="foo"/>
                <field name="int_field" readonly="id > 2"/>
            </list>
        `,
    });
    // select all records
    await contains(`.o_list_record_selector input`).click();
    await contains(`.o_data_row .o_data_cell:eq(1)`).click();
    await contains(`.o_data_row [name=int_field] input`).edit("666");

    expect(`.modal-body main p`)
        .toHaveText(`Among the 4 selected records, 2 are valid for this update.
Are you sure you want to update 2 records?`);
    expect(`.modal-body main .o_modal_changes`).toHaveText(`Field: Int field
Update to: 666`);
    expect(queryOne(".modal .o_modal_changes .o_field_widget").parentNode.style.pointerEvents).toBe(
        "none",
        { message: "pointer events should be deactivated on the demo widget" }
    );

    await contains(`.modal .btn-primary`).click();
    expect.verifySteps(["web_save"]);
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["1", "yop", "666"], {
        message: "the first row should be updated",
    });
    expect(queryAllTexts(`.o_data_row:eq(1) .o_data_cell`)).toEqual(["2", "blip", "666"], {
        message: "the second row should be updated",
    });
});

test.tags("desktop");
test(`editable list view: multi edition when the domain is selected`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1" limit="2">
                <field name="id"/>
                <field name="int_field"/>
            </list>
        `,
    });

    // select all records, and then select all domain
    await contains(`.o_list_record_selector input`).click();
    await contains(`.o_selection_box .o_select_domain`).click();

    // edit a field
    await contains(`.o_data_row .o_data_cell:eq(1)`).click();
    await contains(`.o_data_row [name=int_field] input`).edit("666");
    expect(`.modal-body`).toHaveText(
        /This update will only consider the records of the current page./
    );
});

test.tags("desktop");
test(`editable list view: many2one with readonly modifier`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="m2o" readonly="1"/>
                <field name="foo"/>
            </list>
        `,
    });

    // edit a field
    await contains(`.o_data_row .o_data_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_data_row:eq(0) .o_data_cell:eq(0) div[name=m2o] a`).toHaveCount(1);
    expect(`.o_data_row .o_data_cell:eq(1) input`).toBeFocused({
        message: "focus should go to the char input",
    });
});

test.tags("desktop");
test(`editable list view: multi edition server error handling`, async () => {
    onRpc("web_save", () => {
        throw makeServerError();
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo" required="1"/></list>`,
    });

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // edit a line and confirm
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_selected_row [name=foo] input`).edit("abc");
    await contains(`.o_list_view`).click();

    expect.errors(1);
    await contains(`.modal .btn-primary`).click();
    expect.verifyErrors(["RPC_ERROR"]);

    expect(`.o_data_row:eq(0) .o_data_cell`).toHaveText("yop", {
        message: "first cell should have discarded any change",
    });
    expect(`.o_data_row:eq(1) .o_data_cell`).toHaveText("blip", {
        message: "second selected record should not have changed",
    });
    expect(`.o_data_cell input.o_field_widget`).toHaveCount(0, {
        message: "no field should be editable anymore",
    });
});

test.tags("desktop");
test(`editable readonly list view: navigation`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
        selectRecord(resId) {
            expect.step(`resId: ${resId}`);
        },
    });
    expect(`.o_searchview_input`).toBeFocused();

    // ArrowDown two times must get to the checkbox selector of first data row
    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeFocused();

    // select the second record
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).toBeFocused();
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).not.toBeChecked();

    await press("space");
    await animationFrame();
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).toBeFocused();
    expect(`.o_data_row:eq(1) .o_list_record_selector input`).toBeChecked();

    // select the fourth record
    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeFocused();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).not.toBeChecked();

    await press("space");
    await animationFrame();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeFocused();
    expect(`.o_data_row:eq(3) .o_list_record_selector input`).toBeChecked();

    // toggle a row mode
    await press("ArrowUp");
    await press("ArrowUp");
    await press("ArrowRight");
    await animationFrame();
    expect(`.o_data_row:eq(1) [name=foo]`).toBeFocused();

    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // Keyboard navigation only interracts with selected elements
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(3) [name=foo] input`).toBeFocused();

    await press("Tab"); // go to 4th row int_field
    await press("Tab"); // go to 2nd row foo field
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    await press("Tab"); // go to 2nd row int_field
    await press("Tab"); // go to 4th row foo field
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(3) [name=foo] input`).toBeFocused();

    await press("Shift+Tab"); // go to 2nd row int_field
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=int_field] input`).toBeFocused();

    await press("Shift+Tab"); // go to 2nd row foo field
    await press("Shift+Tab"); // go to 4th row int_field field
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Clicking on an unselected row while a row is being edited will leave the edition
    await contains(`.o_data_row:eq(2) [name=foo]`).click();
    expect(`.o_selected_row`).toHaveCount(0);

    // Clicking on an unselected record while no row is being edited will select it
    expect(`.o_data_row_selected`).toHaveCount(2);
    await contains(`.o_data_row:eq(2) [name=foo]`).click();
    expect(`.o_data_row_selected`).toHaveCount(3);
    expect.verifySteps([]);
});

test.tags("desktop");
test(`editable list view: multi edition: edit and validate last row`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);
    await contains(`.o_list_view .o_list_record_selector input`).click();

    await contains(`.o_data_row:eq(-1) [name=int_field]`).click();
    await contains(`.o_data_row:eq(-1) [name=int_field] input`).fill("7", { confirm: "Enter" });
    expect(`.modal`).toHaveCount(1);

    await contains(`.modal .btn-primary`).click();
    expect(`.o_data_row`).toHaveCount(4);
});

test.tags("desktop");
test(`editable readonly list view: navigation in grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo"/></list>`,
        groupBy: ["bar"],
        selectRecord(resId) {
            expect.step(`resId: ${resId}`);
        },
    });

    // Open both groups
    expect(`.o_group_header`).toHaveCount(2);
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();

    // select 2 records
    expect(`.o_data_row`).toHaveCount(4);
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();

    // toggle a row mode
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Keyboard navigation only interracts with selected elements
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();

    // Click on a non selected row
    await contains(`.o_data_row:eq(3) [name=foo]`).click();
    expect(`.o_selected_row`).toHaveCount(0);

    // Click again should select the clicked record
    expect(`.o_data_row_selected`).toHaveCount(2);
    await contains(`.o_data_row:eq(3) [name=foo]`).click();
    expect(`.o_data_row_selected`).toHaveCount(3);
    expect.verifySteps([]);
});

test.tags("desktop");
test(`editable readonly list view: single edition does not behave like a multi-edition`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="foo" required="1"/></list>`,
    });

    // select a record
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    // edit a field (invalid input)
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await clear({ confirm: "blur" });
    await animationFrame();
    expect(`.o_notification`).toHaveCount(1);
    await contains(`.o_form_button_cancel`).click();

    // edit a field
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_data_row [name=foo] input`).edit("bar");
    expect(`.o_notification`).toHaveCount(0);
    expect(`.o_data_row:eq(0) .o_data_cell`).toHaveText("bar", {
        message: "the first row should be updated",
    });
});

test.tags("desktop");
test(`non editable list view: multi edition`, async () => {
    stepAllNetworkCalls();
    onRpc("web_save", ({ args, kwargs }) => {
        if (args[0].length) {
            expect(args).toEqual([[1, 2], { int_field: 666 }], {
                message: "should write on multi records",
            });
            expect.step("conditional web_read");
            expect(kwargs.specification).toEqual({ foo: {}, int_field: {} });
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    // select two records
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();

    // edit a field
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_data_row [name=int_field] input`).edit("666");
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    expect(`.modal`).toHaveCount(1, { message: "modal appears when switching cells" });

    await contains(`.modal .btn-secondary`).click();
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["yop", "10"], {
        message: "changes have been discarded and row is back to readonly",
    });

    await contains(`.o_data_row:eq(0) .o_data_cell:eq(1)`).click();
    await contains(`.o_data_row [name=int_field] input`).edit("666");
    expect(`.modal`).toHaveCount(1);
    expect(".modal").toHaveText(/update 2 records/, {
        message: "the number of records should be correctly displayed",
    });

    await contains(`.modal .btn-primary`).click();
    expect.verifySteps(["web_save", "conditional web_read"]);
    expect(queryAllTexts(`.o_data_row:eq(0) .o_data_cell`)).toEqual(["yop", "666"], {
        message: "the first row should be updated",
    });
    expect(queryAllTexts(`.o_data_row:eq(1) .o_data_cell`)).toEqual(["blip", "666"], {
        message: "the second row should be updated",
    });
    expect(`.o_data_cell input.o_field_widget`).toHaveCount(0, {
        message: "no field should be editable anymore",
    });
});

test.tags("desktop");
test(`editable list view: m2m tags in grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" multi_edit="1">
                <field name="bar"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
        groupBy: ["bar"],
    });

    // Opens first group
    await contains(`.o_group_header:eq(1)`).click();
    expect(queryAllTexts(`td.o_many2many_tags_cell`)).toEqual([
        "Value 1\nValue 2",
        "Value 1\nValue 2\nValue 3",
        "",
    ]);

    await contains(`thead .o_list_record_selector input`).click();
    await contains(`.o_data_row .o_field_many2many_tags`).click();
    await contains(`.o_selected_row .o_field_many2many_tags .o_delete`).click();
    await contains(`.modal .btn-primary`).click();
    expect(queryAllTexts(`td.o_many2many_tags_cell`)).toEqual(["Value 2", "Value 2\nValue 3", ""]);
});

test.tags("desktop");
test(`multi editable list: edit many2one from external link`, async () => {
    Bar._views = {
        form: `<form><field name="name"/></form>`,
    };

    onRpc("get_formview_id", () => false);

    await mountViewInDialog({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" multi_edit="1"><field name="m2o"/></list>`,
    });
    expect(`.o_dialog .o_list_view`).toHaveCount(1);
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`thead .o_list_record_selector input`).click();
    await contains(`.o_data_row .o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1, { message: "in edit mode" });

    await contains(`.o_external_button`).click();
    // Clicking somewhere on the form dialog should not close it
    // and should not leave edit mode
    expect(`.modal[role='dialog']`).toHaveCount(2);

    await contains(`.modal[role='dialog']`).click();
    expect(`.modal[role='dialog']`).toHaveCount(2);
    expect(`.o_selected_row`).toHaveCount(1, { message: "in edit mode" });

    // Change the M2O value in the Form dialog
    await contains(`.modal:eq(1) input`).edit("OOF");
    await contains(`.modal:eq(1) .o_form_button_save`).click();
    await contains(".o_dialog .o_control_panel").click();
    expect(`.o_data_cell:eq(0)`).toHaveText("OOF", {
        message: "Value of the m2o should be updated in the list",
    });
});

test.tags("desktop");
test(`editable list with fields with readonly modifier`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="bar"/>
                <field name="foo" readonly="bar"/>
                <field name="m2o" readonly="not bar"/>
                <field name="int_field"/>
            </list>
        `,
    });

    await contains(`.o_list_button_add`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row .o_field_boolean input`).not.toBeChecked();
    expect(`.o_selected_row .o_field_char`).not.toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row .o_field_many2one`).toHaveClass("o_readonly_modifier");

    await contains(`.o_selected_row .o_field_boolean input`).click();
    expect(`.o_selected_row .o_field_boolean input`).toBeChecked();
    expect(`.o_selected_row .o_field_char`).toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row .o_field_many2one`).not.toHaveClass("o_readonly_modifier");

    await contains(`.o_selected_row .o_field_many2one`).click();
    expect(`.o_selected_row .o_field_many2one input`).toBeFocused();
});

test.tags("desktop");
test(`editable form alongside html field: click out to unselect the row`, async () => {
    Bar._fields.name = fields.Char();

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="text" widget="html"/>
                <field name="o2m">
                    <list editable="bottom">
                        <field name="name"/>
                    </list>
                </field>
            </form>
        `,
    });
    expect(`.o_data_row`).toHaveCount(0);

    await contains(`.o_field_x2many_list_row_add button`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_data_row`).toHaveClass("o_selected_row");

    await contains(`[name=o2m] .o_field_x2many .o_selected_row [name=name] input`).edit(
        "new value"
    );
    // click outside to unselect the row
    await contains(`.o_form_view`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_data_row`).not.toHaveClass("o_selected_row");
});

test(`list grouped by date:month`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="date"/></list>`,
        groupBy: ["date:month"],
    });
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual(
        ["January 2017 1 record", "None 3 records"],
        {
            message: "the group names should be correct",
        }
    );
});

test(`grouped list edition with boolean_favorite widget`, async () => {
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1]).toEqual({ bar: false }, { message: "should write the correct value" });
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="bar" widget="boolean_favorite"/></list>`,
        groupBy: ["m2o"],
    });

    await contains(`.o_group_header`).click();
    expect(`.o_data_row:eq(0) [data-icon='star'].oi-filled`).toHaveCount(1, {
        message: "boolean value of the first record should be true",
    });

    await contains(".o_data_row:eq(0) [data-icon='star'].oi-filled", { visible: false }).click();
    expect.verifySteps(["web_save"]);
    expect(`.o_data_row:eq(0) [data-icon='star']:not(.oi-filled)`).toHaveCount(1, {
        message: "boolean value of the first record should have been updated",
    });
});

test(`grouped list view, indentation for empty group`, async () => {
    Foo._fields.priority = fields.Selection({
        selection: [
            [1, "Low"],
            [2, "Medium"],
            [3, "High"],
        ],
        default: 1,
    });
    Foo._records.push({
        id: 5,
        foo: "blip",
        int_field: -7,
        m2o: 1,
        priority: 2,
    });
    Foo._records.push({
        id: 6,
        foo: "blip",
        int_field: 5,
        m2o: 1,
        priority: 3,
    });

    onRpc("web_read_group", ({ kwargs }) => {
        // Override of the web_read_group to display the row even if there is no record in it,
        // to mock the behavihour of some fields e.g stage_id on the sale order.
        if (kwargs.groupby[0] === "m2o") {
            return {
                groups: [
                    {
                        id: 8,
                        m2o: [1, "Value 1"],
                        m2o_count: 0,
                    },
                    {
                        id: 2,
                        m2o: [2, "Value 2"],
                        m2o_count: 1,
                    },
                ],
                length: 1,
            };
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="id"/></list>`,
        groupBy: ["priority", "m2o"],
    });

    // open the first group
    await contains(`.o_group_header`).click();
    expect(`tr:nth-child(1) th.o_group_name span.o_group_caret`).toHaveCount(1, {
        message: "There should be an element creating the indentation for the subgroup.",
    });
    expect(`tr:nth-child(1) th.o_group_name span.o_group_caret`).toHaveStyle(
        { "--o-list-group-level": "0" },
        {
            message:
                "The element creating the indentation should have a group level to use for margin css calculation.",
        }
    );
});

test.tags("desktop");
test(`use the limit attribute in arch`, async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step("web_search_read");
        expect(kwargs.limit).toBe(2, {
            message: "should use the correct limit value",
        });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
    });
    expect.verifySteps(["web_search_read"]);
    expect(getPagerValue()).toEqual([1, 2]);
    expect(getPagerLimit()).toBe(4);
    expect(`.o_data_row`).toHaveCount(2, { message: "should display 2 data rows" });
});

test(`concurrent reloads finishing in inverse order`, async () => {
    let blockSearchRead = false;
    const deferred = Promise.withResolvers();
    onRpc("web_search_read", () => {
        if (blockSearchRead) {
            return deferred?.promise;
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter name="yop" domain="[('foo', '=', 'yop')]"/>
            </search>
        `,
    });
    expect(`.o_list_view .o_data_row`).toHaveCount(4, {
        message: "list view should contain 4 records",
    });

    // reload with a domain (this request is blocked)
    blockSearchRead = true;
    // list.reload({ domain: [["foo", "=", "yop"]] });
    await toggleSearchBarMenu();
    await toggleMenuItem("yop");
    expect(`.o_list_view .o_data_row`).toHaveCount(4, {
        message: "list view should still contain 4 records (search_read being blocked)",
    });

    // reload without the domain
    blockSearchRead = false;
    await toggleMenuItem("yop");
    expect(`.o_list_view .o_data_row`).toHaveCount(4, {
        message: "list view should still contain 4 records",
    });

    // unblock the RPC
    deferred.resolve();
    await animationFrame();
    expect(`.o_list_view .o_data_row`).toHaveCount(4, {
        message: "list view should still contain 4 records",
    });
});

test.tags("desktop");
test(`list view move to previous page when all records from last page deleted`, async () => {
    let checkSearchRead = false;
    onRpc("web_search_read", ({ kwargs }) => {
        if (checkSearchRead) {
            expect.step(`web_search_read (limit: ${kwargs.limit}, offset: ${kwargs.offset})`);
        }
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="3"><field name="display_name"/></list>`,
        actionMenus: {},
    });
    expect(getPagerValue()).toEqual([1, 3]);
    expect(getPagerLimit()).toBe(4);

    // move to next page
    await pagerNext();
    expect(getPagerValue()).toEqual([4, 4]);
    expect(getPagerLimit()).toBe(4);

    // delete a record
    await contains(`tbody .o_data_row td.o_list_record_selector input`).click();
    checkSearchRead = true;

    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await contains(`.o-dropdown--menu .o_menu_item:contains(Delete)`).click();
    await contains(`.modal button.btn-danger`).click();
    expect(getPagerValue()).toEqual([1, 3]);
    expect(getPagerLimit()).toBe(3);
    expect.verifySteps([
        "web_search_read (limit: 3, offset: 3)",
        "web_search_read (limit: 3, offset: 0)",
    ]);
});

test.tags("desktop");
test(`grouped list view move to previous page of group when all records from last page deleted`, async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step(`web_search_read ${kwargs.limit} - ${kwargs.offset}`);
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="display_name"/></list>`,
        actionMenus: {},
        groupBy: ["m2o"],
    });
    expect(`th:contains(Value 1 3 records)`).toHaveCount(1, {
        message: "Value 1 should contain 3 records",
    });
    expect(`th:contains(Value 2 1 record)`).toHaveCount(1, {
        message: "Value 2 should contain 1 record",
    });

    await contains(`.o_group_header:eq(0)`).click();
    expect(getPagerValue(queryFirst(`.o_group_header`))).toEqual([1, 2]);
    expect(getPagerLimit(queryFirst(`.o_group_header`))).toBe(3);
    expect.verifySteps(["web_search_read 2 - 0"]);

    // move to next page
    await pagerNext(queryFirst(`.o_group_header`));
    expect(getPagerValue(queryFirst(`.o_group_header`))).toEqual([3, 3]);
    expect(getPagerLimit(queryFirst(`.o_group_header`))).toBe(3);
    expect.verifySteps(["web_search_read 2 - 2"]);

    // delete a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await contains(`.dropdown-item:contains(Delete)`).click();
    await contains(`.modal .btn-danger`).click();
    expect(`th.o_group_name:eq(0) .o_pager:visible`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(2);
});

test.tags("desktop");
test(`grouped list view move to previous page of group when all records from last page deleted with more pages`, async () => {
    Foo._records.push({ id: 6, foo: "foo", m2o: 1 });
    Foo._records.push({ id: 7, foo: "foo", m2o: 1 });
    onRpc("web_search_read", ({ kwargs }) => {
        expect.step(`web_search_read ${kwargs.limit} - ${kwargs.offset}`);
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="display_name"/></list>`,
        actionMenus: {},
        groupBy: ["m2o"],
    });
    expect(`th:contains(Value 1 5 records)`).toHaveCount(1, {
        message: "Value 1 should contain 5 records",
    });
    expect(`th:contains(Value 2 1 record)`).toHaveCount(1, {
        message: "Value 2 should contain 1 record",
    });
    await contains(`.o_group_header:eq(0)`).click();
    expect(getPagerValue(queryFirst(`.o_group_header`))).toEqual([1, 2]);
    expect(getPagerLimit(queryFirst(`.o_group_header`))).toBe(5);
    expect.verifySteps(["web_search_read 2 - 0"]);

    // move to next page
    await pagerNext(queryFirst(`.o_group_header`));
    await pagerNext(queryFirst(`.o_group_header`));
    expect(getPagerValue(queryFirst(`.o_group_header`))).toEqual([5, 5]);
    expect(getPagerLimit(queryFirst(`.o_group_header`))).toBe(5);
    expect.verifySteps(["web_search_read 2 - 2", "web_search_read 2 - 4"]);

    // delete a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await contains(`.dropdown-item:contains(Delete)`).click();
    await contains(`.modal .btn-danger`).click();
    expect(`th.o_group_name:eq(0) .o_pager_counter`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(2);
});

test.tags("desktop");
test(`grouped list view move to next page when all records from the current page deleted`, async () => {
    Foo._records = [1, 2, 3, 4, 5, 6]
        .map((i) => ({
            id: i,
            foo: `yop${i}`,
            m2o: 1,
        }))
        .concat([{ id: 7, foo: "blip", m2o: 2 }]);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
        actionMenus: {},
        groupBy: ["m2o"],
    });
    expect(`tr.o_group_header:eq(0) th:eq(0)`).toHaveText("Value 1 6 records", { inline: true });
    expect(`tr.o_group_header:eq(1) th:eq(0)`).toHaveText("Value 2 1 record", { inline: true });

    const firstGroup = queryFirst(`tr.o_group_header:eq(0)`);
    await contains(firstGroup).click();
    expect(getPagerValue(firstGroup)).toEqual([1, 2]);
    expect(getPagerLimit(firstGroup)).toBe(6);

    // delete all records from current page
    await contains(`thead .o_list_record_selector input`).click();
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await contains(`.dropdown-item:contains(Delete)`).click();
    await contains(`.modal .btn-danger`).click();
    expect(`.o_group_header:eq(0) .o_group_name`).toHaveText(`Value 1 4 records 1-2 / 4`, {
        inline: true,
    });
    expect(queryAllTexts(`.o_data_row`)).toEqual(["yop3", "yop4"]);
});

test.tags("desktop");
test(`list view move to previous page when all records from last page archive/unarchived`, async () => {
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="3"><field name="display_name"/></list>`,
        actionMenus: {},
    });
    expect(`.o_pager_counter`).toHaveText("1-3 / 4", {
        message: "should have 2 pages and current page should be first page",
    });
    expect(`tbody td.o_list_record_selector`).toHaveCount(3, {
        message: "should have 3 records",
    });

    // move to next page
    await contains(`.o_pager_next`).click();
    expect(`.o_pager_counter`).toHaveText("4-4 / 4", {
        message: "should be on second page",
    });
    expect(`tbody td.o_list_record_selector`).toHaveCount(1, {
        message: "should have 1 record",
    });
    expect(`.o_control_panel_actions .o_cp_action_menus`).toHaveCount(0, {
        message: "sidebar should not be available",
    });

    await contains(`tbody .o_data_row:eq(0) td.o_list_record_selector:eq(0) input`).click();
    expect(`.o_control_panel_actions .o_cp_action_menus`).toHaveCount(1, {
        message: "sidebar should be available",
    });

    // archive all records of current page
    await contains(`.o_cp_action_menus .dropdown-toggle`).click();
    await toggleMenuItem("Archive");
    expect(`.modal`).toHaveCount(1, { message: "a confirm modal should be displayed" });

    await contains(`.modal-footer .btn-primary`).click();
    expect(`tbody td.o_list_record_selector`).toHaveCount(3, {
        message: "should have 3 records",
    });
    expect(queryFirst(`.o_pager_counter`)).toHaveText("1-3 / 3", {
        message: "should have 1 page only",
    });
});

test.tags("desktop");
test(`list should ask to scroll to top on page changes`, async () => {
    // add records to be able to scroll
    for (let i = 5; i < 55; i++) {
        Foo._records.push({ id: i, foo: "foo" });
    }
    patchWithCleanup(ListController.prototype, {
        onPageChange() {
            super.onPageChange(...arguments);
            expect.step("scroll");
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="3"><field name="display_name"/></list>`,
    });
    // switch pages (should ask to scroll)
    await pagerNext();
    await pagerPrevious();
    // should ask to scroll when switching pages
    expect.verifySteps(["scroll", "scroll"]);

    // change the limit (should not ask to scroll)
    await contains(`.o_pager_value`).click();
    await contains(`.o_pager_value`).edit("1-25");
    await animationFrame();
    expect(getPagerValue()).toEqual([1, 25]);
    // should not ask to scroll when changing the limit
    expect.verifySteps([]);

    await contains(".o_list_renderer").scroll({ top: 250 });
    expect(".o_list_renderer").toHaveProperty("scrollTop", 250);

    // switch pages again (should still ask to scroll)
    await pagerNext();
    // this is still working after a limit change
    expect.verifySteps(["scroll"]);
    // Should effectively reset the scroll position
    expect(".o_list_renderer").toHaveProperty("scrollTop", 0);
});

test.tags("desktop");
test(`list with handle field, override default_get, bottom when inline`, async () => {
    Foo._fields.int_field = fields.Integer({ default: 10 });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" default_order="int_field">
                <field name="int_field" widget="handle"/>
                <field name="foo"/>
            </list>
        `,
    });
    // starting condition
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual(["blip", "blip", "yop", "gnap"]);

    // click add a new line
    // save the record
    // check line is at the correct place
    await contains(`.o_list_button_add`).click();
    await contains(`[name=foo] input`).edit("ninja", { confirm: false });
    await contains(`.o_form_button_save`).click();
    await contains(`.o_list_button_add`).click();
    expect(queryAllTexts(`.o_data_cell.o_list_char`)).toEqual([
        "blip",
        "blip",
        "yop",
        "gnap",
        "ninja",
        "",
    ]);
});

test.tags("desktop");
test(`create record on list with modifiers depending on id`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="id" column_invisible="1"/>
                <field name="foo" readonly="id"/>
                <field name="int_field" invisible="id"/>
            </list>
        `,
    });
    // add a new record
    await contains(`.o_list_button_add`).click();
    // modifiers should be evaluted to false
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_selected_row [name=foo].o_field_widget`).not.toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row div[name=int_field]`).toHaveCount(1);

    // set a value and save
    await contains(`.o_selected_row [name=foo] input`).edit("some value");
    await contains(`.o_form_button_save`).click();
    // int_field should not be displayed
    expect(`.o_data_row .o_data_cell:eq(1)`).toHaveText("");

    // edit again the just created record
    await contains(`.o_data_row .o_data_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    // modifiers should be evaluated to true
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row div[name=int_field]`).toHaveCount(0);
});

test(`readonly boolean in editable list is readonly`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="bar" readonly="foo != 'yop'"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(1) .o_data_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_data_row:eq(1) [name=bar] input`).not.toBeEnabled();
    expect(`.o_data_row:eq(1) [name=bar] input`).toBeChecked();

    await contains(`.o_data_row:eq(1) [name=bar] div`).click();
    expect(`.o_data_row:eq(1) [name=bar] input`).toBeChecked();

    // clicking on enabled checkbox with active row toggles check mark
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    expect(`.o_data_row:eq(0) [name=bar] input`).toBeEnabled();
    expect(`.o_data_row:eq(0) [name=bar] input`).toBeChecked();

    await contains(`.o_data_row:eq(0) div[name=bar] div`).click();
    expect(`.o_data_row:eq(0) [name=bar] input`).not.toBeChecked();
    expect(`.o_data_row:eq(0) [name=bar] input[type=checkbox]`).toBeFocused();
});

test(`grouped list with groups_limit attribute`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list groups_limit="3"><field name="foo"/></list>`,
        groupBy: ["int_field"],
    });
    expect(`.o_group_header`).toHaveCount(3); // page 1
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_pager`).toHaveCount(1); // has a pager

    await pagerNext(); // switch to page 2
    expect(`.o_group_header`).toHaveCount(1); // page 2
    expect(`.o_data_row`).toHaveCount(0);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group", // web_read_group page 1
        "has_group",
        "web_read_group", // web_read_group page 2
    ]);
});

test.tags("desktop");
test(`ungrouped list with groups_limit attribute, then group`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list groups_limit="3"><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter name="int_field" string="GroupBy IntField" context="{'group_by': 'int_field'}"/>
            </search>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);

    // add a custom group in searchview groupby
    await toggleSearchBarMenu();
    await toggleMenuItem("GroupBy IntField");
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_pager_value`).toHaveText("1-3", {
        message: "pager should be correct",
    });
    expect(`.o_pager_limit`).toHaveText("4");
});

test.tags("desktop");
test(`grouped list with groups_limit attribute, then ungroup`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list groups_limit="3"><field name="foo"/></list>`,
        irFilters: [
            {
                context: "{'group_by': ['int_field']}",
                domain: "[]",
                id: 8,
                is_default: true,
                name: "GroupBy IntField",
                sort: "[]",
                user_ids: [2],
            },
        ],
    });
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_pager_value`).toHaveText("1-3", {
        message: "pager should be correct",
    });
    expect(`.o_pager_limit`).toHaveText("4");

    // remove groupby
    await removeFacet("GroupBy IntField");
    expect(`.o_data_row`).toHaveCount(4);
});

test.tags("desktop");
test(`multi level grouped list with groups_limit attribute`, async () => {
    for (let i = 50; i < 55; i++) {
        Foo._records.push({ id: i, foo: "foo", int_field: i });
    }
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list groups_limit="3"><field name="foo"/></list>`,
        groupBy: ["foo", "int_field"],
    });
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_pager_value`).toHaveText("1-3", {
        message: "pager should be correct",
    });
    expect(`.o_pager_limit`).toHaveText("4");
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "blip 2 records",
        "foo 5 records",
        "gnap 1 record",
    ]);

    // open foo group
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_group_header`).toHaveCount(6);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "blip 2 records",
        "foo 5 records 1-3 / 5",
        "50 1 record",
        "51 1 record",
        "52 1 record",
        "gnap 1 record",
    ]);
});

test(`grouped list with expand attribute`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="1"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_data_row`).toHaveCount(4);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["blip", "yop", "blip", "gnap"]);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);
});

test(`grouped list with dynamic expand attribute (eval true)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="context.get('expand', False)"><field name="foo"/></list>`,
        groupBy: ["bar"],
        context: {
            expand: true,
        },
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_data_row`).toHaveCount(4);
});

test(`grouped list with dynamic expand attribute (eval false)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="context.get('expand', False)"><field name="foo"/></list>`,
        groupBy: ["bar"],
        context: {
            expand: false,
        },
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_data_row`).toHaveCount(0);
});

test(`grouped list (two levels) with expand attribute`, async () => {
    stepAllNetworkCalls();

    // the expand attribute only opens the first level groups
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="1"><field name="foo"/></list>`,
        groupBy: ["bar", "int_field"],
    });
    expect(`.o_group_header`).toHaveCount(6);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group", // global
        "has_group",
    ]);
});

test.tags("desktop");
test(`grouped lists with expand attribute and a lot of groups`, async () => {
    for (let i = 0; i < 15; i++) {
        Foo._records.push({ foo: "record " + i, int_field: i });
    }

    onRpc("web_read_group", () => {
        expect.step("web_read_group");
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list expand="1"><field name="foo"/></list>`,
        groupBy: ["int_field"],
    });
    expect(`.o_group_header`).toHaveCount(10); // page 1
    expect(`.o_data_row`).toHaveCount(10); // two groups contains two records
    expect(`.o_pager`).toHaveCount(1); // has a pager
    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "-4 1 record",
        "0 1 record",
        "1 1 record",
        "2 1 record",
        "3 1 record",
        "4 1 record",
        "5 1 record",
        "6 1 record",
        "7 1 record",
        "8 1 record",
    ]);

    await pagerNext(); // switch to page 2
    expect(`.o_group_header`).toHaveCount(7); // page 2
    expect(`.o_data_row`).toHaveCount(9); // two groups contains two records
    expect(queryAllTexts(`.o_group_name`, { inline: true })).toEqual([
        "9 2 records",
        "10 2 records",
        "11 1 record",
        "12 1 record",
        "13 1 record",
        "14 1 record",
        "17 1 record",
    ]);
    expect.verifySteps([
        "web_read_group", // web_read_group page 1
        "web_read_group", // web_read_group page 2
    ]);
});

test.tags("desktop");
test(`add filter in a grouped list with a pager`, async () => {
    defineActions([
        {
            id: 11,
            name: "Action 11",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [9, "search"],
            context: { group_by: ["int_field"] },
        },
    ]);

    Foo._views = {
        "list,3": `<list groups_limit="3"><field name="foo"/></list>`,
        "search,9": `
            <search>
                <filter string="Not Bar" name="not bar" domain="[['bar','=',False]]"/>
            </search>
        `,
    };

    onRpc("web_read_group", ({ kwargs }) => {
        expect.step({ domain: kwargs.domain, offset: kwargs.offset });
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction(11);
    expect(`.o_list_view`).toHaveCount(1);
    expect(getPagerValue()).toEqual([1, 3]);
    expect(`.o_group_header`).toHaveCount(3); // page 1

    await pagerNext();
    expect(getPagerValue()).toEqual([4, 4]);
    expect(`.o_group_header`).toHaveCount(1); // page 2

    // toggle a filter -> there should be only one group left (on page 1)
    await toggleSearchBarMenu();
    await toggleMenuItem("Not Bar");
    expect(getPagerValue()).toEqual([1, 1]);
    expect(`.o_group_header`).toHaveCount(1); // page 1
    expect.verifySteps([
        { domain: [], offset: 0 },
        { domain: [], offset: 3 },
        { domain: [["bar", "=", false]], offset: 0 },
    ]);
});

test.tags("desktop");
test(`grouped list: have a group with pager, then apply filter`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter name="Some Filter" domain="[('foo', '=', 'gnap')]"/>
            </search>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header`).toHaveCount(2);

    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_group_header .o_pager:first`).toHaveText("1-2 / 3");

    await contains(`.o_group_header .o_pager_next`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_group_header .o_pager:first`).toHaveText("3-3 / 3");

    await toggleSearchBarMenu();
    await toggleMenuItem("Some Filter");
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(1);
    expect(`.o_group_header .o_pager`).toHaveCount(0);
});

test(`editable grouped lists`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="bar"/></list>`,
        searchViewArch: `
            <search>
                <filter name="bar" string="bar" context="{'group_by': 'bar'}"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");
    await contains(`.o_group_header`).click();
    // enter edition (grouped case)
    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    // click on the body should leave the edition
    await contains(`.o_list_view`).click();
    expect(`.o_selected_row`).toHaveCount(0);

    // reload without groupBy
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");

    // enter edition (ungrouped case)
    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    // click on the body should leave the edition
    await contains(`.o_list_view`).click();
    expect(`.o_selected_row`).toHaveCount(0);
});

test(`grouped lists are editable (ungrouped first)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="bar"/></list>`,
        searchViewArch: `
            <search>
                <filter name="bar" string="bar" context="{'group_by': 'bar'}"/>
            </search>
        `,
    });
    // enter edition (ungrouped case)
    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    // reload with a groupby
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");

    // open first group
    await contains(`.o_group_header`).click();

    // enter edition (grouped case)
    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);
});

test(`char field edition in editable grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    await contains(`.o_data_cell`).click();
    await contains(`.o_selected_row .o_data_cell [name=foo] input`).edit("pla");
    await contains(`.o_form_button_save`).click();
    expect(MockServer.env["foo"].browse(4)[0].foo).toBe("pla", {
        message: "the edition should have been properly saved",
    });
    expect(`.o_data_row:eq(0):contains(pla)`).toHaveCount(1);
});

test(`control panel buttons in editable grouped list views`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="bar"/></list>`,
        searchViewArch: `
            <search>
                <filter name="bar" string="bar" context="{'group_by': 'bar'}"/>
            </search>
        `,
    });
    expect(`.o_list_button_add`).toHaveCount(1);

    // reload with a groupby
    await toggleSearchBarMenu();
    await toggleMenuItem("bar");
    expect(`.o_list_button_add`).toHaveCount(1);

    // reload without groupby
    await toggleMenuItem("bar");
    expect(`.o_list_button_add`).toHaveCount(1);
});

test(`control panel buttons in multi editable grouped list views`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["foo"],
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    expect(`.o_data_row`).toHaveCount(0, { message: "all groups should be closed" });
    expect(`.o_list_button_add`).toHaveCount(1, {
        message: "should have a visible Create button",
    });

    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(2, { message: "first group should be opened" });
    expect(`.o_list_button_add`).toHaveCount(1, {
        message: "should have a visible Create button",
    });

    await clickRecordSelector();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_data_row_selected", {
        message: "should have selected first record",
    });
    expect(`.o_list_button_add`).toHaveCount(1, {
        message: "should have a visible Create button",
    });

    await contains(`.o_group_header:eq(-1)`).click();
    expect(`.o_data_row`).toHaveCount(3, { message: "two groups should be opened" });
    expect(`.o_list_button_add`).toHaveCount(1, {
        message: "should have a visible Create button",
    });
});

test.tags("desktop");
test(`edit a line and discard it in grouped editable`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="int_field"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header:nth-child(2)`).click();
    await contains(`.o_data_row:nth-child(5) .o_data_cell:nth-child(2)`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:nth-child(5)`).toHaveClass("o_selected_row");

    await contains(`.o_selected_row [name=foo] input`).edit("plop", { confirm: false });
    await contains(`.o_form_button_cancel`).click();
    await contains(`.o_data_row:nth-child(4) .o_data_cell:nth-child(2)`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:nth-child(4)`).toHaveClass("o_selected_row");

    await contains(`.o_selected_row [name=foo] input`).edit("plop", { confirm: false });
    await contains(`.o_form_button_cancel`).click();
    expect(`.o_selected_row`).toHaveCount(0);

    await contains(`.o_data_row:nth-child(5) .o_data_cell:nth-child(2)`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:nth-child(5)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`add and discard a record in a multi-level grouped list view`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
        groupBy: ["foo", "bar"],
    });
    // unfold first subgroup
    await contains(`.o_group_header`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_group_header:eq(0)`).toHaveClass("o_group_open");
    expect(`.o_group_header:eq(1)`).toHaveClass("o_group_open");
    expect(`.o_data_row`).toHaveCount(1);

    // add a record to first subgroup
    await contains(`.o_group_field_row_add a`).click();
    expect(`.o_data_row`).toHaveCount(2);

    // discard
    await contains(`.o_form_button_cancel`).click();
    expect(`.o_data_row`).toHaveCount(1);
});

test.tags("desktop");
test(`pressing ESC in editable grouped list should discard the current line changes`, async () => {
    // This test is wrong, there's a bug in list view when pressing "Escape".
    // The row becomes readonly but the value is not reset.

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header:eq(1)`).click();
    expect(`tr.o_data_row`).toHaveCount(3);

    await contains(`.o_data_cell`).click();
    // update foo field of edited row
    await contains(`.o_data_cell [name=foo] input`).edit("new_value", { confirm: false });
    expect(`.o_data_cell [name=foo] input`).toBeFocused();

    // discard by pressing ESC
    await press("Escape");
    await animationFrame();
    expect(`.modal`).toHaveCount(0);
    expect(`tbody tr td:contains(yop)`).toHaveCount(1);
    expect(`tr.o_data_row`).toHaveCount(3);
    expect(`tr.o_data_row.o_selected_row`).toHaveCount(0);
    expect(`.o_form_button_save`).not.toHaveCount();
});

test.tags("desktop");
test(`pressing TAB in editable="bottom" grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    // open two groups
    await contains(`.o_group_header:eq(0)`).click();
    expect(`.o_data_row`).toHaveCount(1, { message: "first group contains 1 row" });

    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4, { message: "second group contains 3 rows" });

    await contains(`.o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go to first line of second group
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go to next line (still in second group)
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go to next line (still in second group)
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go back to first line of first group
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`pressing TAB in editable="top" grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
            </list>
        `,
        groupBy: ["bar"],
    });

    // open two groups
    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(1);

    await contains(`.o_group_header:eq(-1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`pressing TAB in editable grouped list with create=0`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom" create="0"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });

    // open two groups
    await contains(`.o_group_header:eq(0)`).click();
    expect(`.o_data_row`).toHaveCount(1, { message: "first group contains 1 rows" });

    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4, { message: "first group contains 3 row" });

    await contains(`.o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go to the second group
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go to next line (still in second group)
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go to next line (still in second group)
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");

    // Press 'Tab' -> should go back to first line of first group
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable="bottom" grouped list`, async () => {
    Foo._records[2].bar = false;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo" required="1"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(2);

    await contains(`.o_group_header:eq(-1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    // navigate inside a group
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1)`).not.toHaveClass("o_selected_row");

    // navigate between groups
    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable="top" grouped list`, async () => {
    Foo._records[2].bar = false;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo" required="1"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(2);

    await contains(`.o_group_header:eq(-1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    // navigate inside a group
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1)`).not.toHaveClass("o_selected_row");

    // navigate between groups
    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`pressing SHIFT-TAB in editable grouped list with create="0"`, async () => {
    Foo._records[2].bar = false;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" create="0">
                <field name="foo" required="1"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    expect(`.o_data_row`).toHaveCount(2);

    await contains(`.o_group_header:eq(-1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    // navigate inside a group
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1)`).not.toHaveClass("o_selected_row");

    // navigate between groups
    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
});

test(`editing then pressing TAB in editable grouped list`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });

    // open two groups
    await contains(`.o_group_header:eq(0)`).click();
    expect(`.o_data_row`).toHaveCount(1, { message: "first group contains 1 row" });

    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4, { message: "second group contains 3 rows" });

    // select and edit last row of first group
    await contains(`.o_data_row:eq(0) .o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await edit("new value", { confirm: "tab" });
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    // fill foo field for the new record and press 'tab' -> should create another record
    // FIXME: input field hook calls update, but in a mutex -> .dirty is not set when we call applyCellKeydownEditModeGroup
    await edit("new record", { confirm: "tab" });
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    // leave this new row empty and press tab -> should discard the new record and move to the
    // next group while retaining the empty draft row
    await press("tab");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(3)`).toHaveClass("o_data_row o_sample_data_disabled");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
        "web_search_read",
        "web_search_read",
        "web_save",
        "onchange",
        "web_save",
        "onchange",
    ]);
});

test(`editing then pressing TAB (with a readonly field) in grouped list`, async () => {
    Foo._records[0].bar = false;

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" readonly="1"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    await contains(`.o_data_row [name=foo]`).click();
    await contains(`.o_selected_row [name=foo] input`).edit("new value", { confirm: "tab" });
    expect(`.o_data_row:eq(0) [name=foo]`).toHaveText("new value");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
        "web_search_read",
        "web_save",
    ]);
});

test.tags("desktop");
test(`pressing ENTER in editable="bottom" grouped list view`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header:eq(0)`).click(); // open first group
    await contains(`.o_group_header:eq(1)`).click(); // open second group
    expect(`tr.o_data_row`).toHaveCount(4);

    await contains(`.o_data_row:eq(2) .o_data_cell`).click();
    expect(`tr.o_data_row:eq(2)`).toHaveClass("o_selected_row");

    // press enter in input should move to next record
    await press("Enter");
    await animationFrame();
    expect(`tr.o_data_row:eq(3)`).toHaveClass("o_selected_row");
    expect(`tr.o_data_row:eq(2)`).not.toHaveClass("o_selected_row");

    // press enter on last row should create a new record
    await press("Enter");
    await animationFrame();
    expect(`tr.o_data_row`).toHaveCount(5);
    expect(`tr.o_data_row:eq(4)`).toHaveClass("o_selected_row");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
        "web_search_read",
        "web_search_read",
        "onchange",
    ]);
});

test.tags("desktop");
test(`pressing ENTER in editable="top" grouped list view`, async () => {
    Foo._records[2].bar = false;

    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    await contains(`.o_group_header:eq(-1)`).click();
    expect(`tr.o_data_row`).toHaveCount(4);

    await contains(`.o_data_row .o_data_cell`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await press("Enter");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await press("Enter");
    await animationFrame();
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
        "web_search_read",
        "web_search_read",
    ]);
});

test.tags("desktop");
test(`pressing ENTER in editable grouped list view with create=0`, async () => {
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom" create="0"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_data_row`).toHaveCount(0);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);

    // Open group headers
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_selected_row`).toHaveCount(0);
    expect.verifySteps(["web_search_read", "web_search_read"]);

    // Click on first data row
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Press enter in input should move to next record, even if record is in another group
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // Press enter in input should move to next record
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(2)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();

    // Once again
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(3)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(3) [name=foo] input`).toBeFocused();

    // Once again on the last data row should cycle to the first data row
    await press("Enter");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();
    expect.verifySteps([]);
});

test.tags("desktop");
test(`cell-level keyboard navigation in non-editable list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo" required="1"/></list>`,
        selectRecord(resId) {
            expect.step(`resId: ${resId}`);
        },
    });
    expect(`.o_searchview_input`).toBeFocused();

    await press("ArrowDown");
    await animationFrame();
    expect(`thead .o_list_record_selector input`).toBeFocused();

    await press("ArrowUp");
    await animationFrame();
    expect(`.o_searchview_input`).toBeFocused();

    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(0) .o_list_record_selector input`).toBeFocused();

    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(0) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(0) .o_field_cell[name=foo]`).toHaveText("yop");

    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(0) .o_field_cell[name=foo]`).toBeFocused();

    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(1) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(1) .o_field_cell[name=foo]`).toHaveText("blip");

    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(2) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(2) .o_field_cell[name=foo]`).toHaveText("gnap");

    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(3) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(3) .o_field_cell[name=foo]`).toHaveText("blip");

    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(3) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(3) .o_field_cell[name=foo]`).toHaveText("blip");

    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(3) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(3) .o_field_cell[name=foo]`).toHaveText("blip");

    await press("ArrowLeft");
    await animationFrame();
    expect(`tbody tr:eq(3) .o_list_record_selector input`).toBeFocused();

    await press("ArrowLeft");
    await animationFrame();
    expect(`tbody tr:eq(3) .o_list_record_selector input`).toBeFocused();

    await press("ArrowUp");
    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(2) .o_field_cell[name=foo]`).toBeFocused();
    expect(`tbody tr:eq(2) .o_field_cell[name=foo]`).toHaveText("gnap");

    await press("Enter");
    await animationFrame();
    expect.verifySteps(["resId: 3"]);
});

test.tags("desktop");
test(`keyboard navigation: reach and leave the optional fields column in rows`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" optional="show"/>
            </list>
        `,
    });

    await press("ArrowDown");
    await press("ArrowDown");
    await press("ArrowRight");
    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(0) .o_field_cell[name=int_field]`).toBeFocused();

    // the cell below the optional fields toggler is reachable...
    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(0) td:last-child`).toBeFocused();

    // ...it is the last cell, so ArrowRight keeps the focus there...
    await press("ArrowRight");
    await animationFrame();
    expect(`tbody tr:eq(0) td:last-child`).toBeFocused();

    // ...and the other arrows still move away from it
    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(1) td:last-child`).toBeFocused();

    await press("ArrowUp");
    await animationFrame();
    expect(`tbody tr:eq(0) td:last-child`).toBeFocused();

    await press("ArrowLeft");
    await animationFrame();
    expect(`tbody tr:eq(0) .o_field_cell[name=int_field]`).toBeFocused();
});

test.tags("desktop");
test(`keyboard navigation: reach and leave the optional fields toggler in header`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field" optional="show"/>
            </list>
        `,
    });

    await press("ArrowDown");
    await animationFrame();
    expect(`thead th.o_list_record_selector input`).toBeFocused();

    await press("ArrowRight");
    await press("ArrowRight");
    await animationFrame();
    expect(`thead th[data-name=int_field]`).toBeFocused();

    await press("ArrowRight");
    await animationFrame();
    expect(`thead th.o_list_actions_header`).toBeFocused();

    await press("ArrowLeft");
    await animationFrame();
    expect(`thead th[data-name=int_field]`).toBeFocused();

    await press("ArrowRight");
    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:eq(0) td:last-child`).toBeFocused();

    await press("ArrowUp");
    await animationFrame();
    expect(`thead th.o_list_actions_header`).toBeFocused();
});

test.tags("desktop");
test(`keyboard navigation: go across a widget column and use its dropdown`, async () => {
    class TestWidget extends Component {
        static components = { Dropdown, DropdownItem };
        static template = xml`
            <Dropdown>
                <button class="test_toggler">Toggle</button>
                <t t-set-slot="content">
                    <DropdownItem>Item 1</DropdownItem>
                    <DropdownItem>Item 2</DropdownItem>
                </t>
            </Dropdown>
        `;
        props = useProps();
    }
    registry.category("view_widgets").add("test_widget", { component: TestWidget });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <widget name="test_widget"/>
                <field name="int_field"/>
            </list>
        `,
        selectRecord: (resId) => expect.step(`open record ${resId}`),
    });

    // header
    await press("ArrowDown");
    await press("ArrowRight");
    await press("ArrowRight");
    await animationFrame();
    expect(`thead th:nth-child(3)`).toBeFocused();

    await press("ArrowRight");
    await animationFrame();
    expect(`thead th[data-name=int_field]`).toBeFocused();

    // first data row
    await press("ArrowDown");
    await press("ArrowLeft");
    await animationFrame();
    expect(`.o_data_row:eq(0) .test_toggler`).toBeFocused();

    // Space is left to the browser, which clicks on the button (not simulated by Hoot)
    const [keydown] = await press(" ");
    expect(keydown.defaultPrevented).toBe(false);
    await click(`.o_data_row:eq(0) .test_toggler`);
    await animationFrame();

    // the arrows move inside the dropdown as long as it is open
    await press("ArrowDown");
    await press("ArrowDown");
    await animationFrame();
    expect(`.o-dropdown-item:eq(1)`).toHaveClass("focus");

    await press("Escape");
    await animationFrame();
    expect(`.o-dropdown-item`).toHaveCount(0);

    // Enter opens the record, like on the other cells
    await press("Enter");
    await animationFrame();
    expect(`.o-dropdown-item`).toHaveCount(0);
    expect.verifySteps(["open record 1"]);

    await press("ArrowLeft");
    await animationFrame();
    expect(`.o_data_row:eq(0) td[name=foo]`).toBeFocused();
});

test.tags("desktop");
test(`keyboard navigation: tab from the optional fields cell of the edited row`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field" optional="show"/>
            </list>
        `,
    });

    // put the first row in edition
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    // focus the empty cell below the optional fields toggler
    await contains(`.o_data_row:eq(0) td:last-child`).click();
    expect(`.o_data_row:eq(0) td:last-child`).toBeFocused();

    // Tab behaves like on the last field: the next row is edited
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`keyboard interactions with list header: sort and optional columns`, async () => {
    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" open_form_view="1">
                <field name="foo"/>
                <field name="bar" optional="hide"/>
            </list>
        `,
    });
    expect.verifySteps([""]);

    await press("ArrowDown");
    await press("ArrowRight");
    await animationFrame();
    expect(`thead th[data-name=foo]`).toBeFocused();

    await press("Enter");
    await animationFrame();
    expect.verifySteps(["foo ASC"]);

    await press(" ");
    await animationFrame();
    expect.verifySteps(["foo DESC"]);

    await press("ArrowRight");
    await animationFrame();
    expect(`thead th.o_list_open_form_view`).toBeFocused();

    await press("ArrowRight");
    await animationFrame();
    expect(`thead th.o_list_actions_header`).toBeFocused();

    await press("Enter");
    await animationFrame();
    expect(`.o_optional_columns_dropdown`).toHaveCount(1);

    await press("ArrowDown");
    await animationFrame();
    expect(`.o_optional_columns_dropdown input[name=bar]`).toBeFocused();

    await press(" ");
    await animationFrame();
    expect(`thead th[data-name=bar]`).toHaveCount(1);
    expect(`.o_optional_columns_dropdown input[name=bar]`).toBeChecked();

    await press(" ");
    await animationFrame();
    expect(`thead th[data-name=bar]`).toHaveCount(0);

    await press("Escape");
    await animationFrame();
    expect(`.o_optional_columns_dropdown`).toHaveCount(0);
    expect(`thead th.o_list_actions_header`).toBeFocused();

    await press(" ");
    await animationFrame();
    expect(`.o_optional_columns_dropdown`).toHaveCount(1);
    expect(`thead th.o_list_actions_header`).toBeFocused();

    // Space and Enter close the dropdown, like a click on the button
    let [keydown] = await press(" ");
    await animationFrame();
    expect(keydown.defaultPrevented).toBe(true); // no page scroll
    expect(`.o_optional_columns_dropdown`).toHaveCount(0);
    expect(`thead th.o_list_actions_header`).toBeFocused();

    await press("Enter");
    await animationFrame();
    expect(`.o_optional_columns_dropdown`).toHaveCount(1);

    [keydown] = await press("Enter");
    await animationFrame();
    expect(keydown.defaultPrevented).toBe(true);
    expect(`.o_optional_columns_dropdown`).toHaveCount(0);
    expect(`thead th.o_list_actions_header`).toBeFocused();
});

test.tags("desktop");
test(`keyboard interactions with list header: holding a key sorts only once`, async () => {
    onRpc("web_search_read", ({ kwargs }) => expect.step(kwargs.order));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
    });
    expect.verifySteps([""]);

    await press("ArrowDown");
    await press("ArrowRight");
    await animationFrame();
    expect(`thead th[data-name=foo]`).toBeFocused();

    // Consecutive keydowns without keyup are auto-repeats (ev.repeat = true)
    await keyDown("Enter");
    await keyDown("Enter");
    await keyDown("Enter");
    await keyUp("Enter");
    await animationFrame();
    expect.verifySteps(["foo ASC"]);
});

test.tags("desktop");
test(`keyboard navigation from last cell in editable list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    // Click on last cell
    await contains(`.o_data_row:eq(-1) [name=int_field]`).click();
    expect(`.o_data_row:eq(-1) [name=int_field] input`).toBeFocused();

    // Tab should focus the first field of first row
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Shift+Tab should focus back the last field of last row
    await press("Shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(-1) [name=int_field] input`).toBeFocused();
    // Enter should add a new row at the bottom
    expect(`.o_data_row`).toHaveCount(4);

    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(-1) [name=foo] input`).toBeFocused();

    // Enter should discard the edited row as it is pristine + get to first row
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Click on last cell
    await contains(`.o_data_row:eq(-1) [name=int_field]`).click();
    expect(`.o_data_row:eq(-1) [name=int_field] input`).toBeFocused();

    // Enter should add a new row at the bottom
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);

    // Edit the row and press enter: should add a new row
    await contains(`.o_data_row:eq(-1) [name=foo] input`).edit("blork", { confirm: "enter" });
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_data_row:eq(-1) [name=foo] input`).toBeFocused();

    // Escape should discard the added row as it is pristine + view should go into readonly mode
    await press("Escape");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(0);
});

test.tags("desktop");
test(`keyboard navigation from last cell in editable grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header`).toHaveCount(2);

    // Open first and second groups
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    // Click on last cell
    await contains(`.o_data_row:eq(3) [name=int_field]`).click();
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Tab should focus the first field of first data row
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Shift+Tab should focus back the last field of last row
    await press("Shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Enter should add a new row at the bottom
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(4) [name=foo] input`).toBeFocused();

    // Enter should discard the edited row as it is pristine + get to first row
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Click on last cell
    await contains(`.o_data_row:eq(3) [name=int_field]`).click();
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Enter should add a new row at the bottom
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(4) [name=foo] input`).toBeFocused();

    // Edit the row and press enter: should add a new row
    await contains(`.o_data_row:eq(4) [name=foo] input`).edit("blork", { confirm: "enter" });
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_data_row:eq(5) [name=foo] input`).toBeFocused();

    // Escape should discard the added row as it is pristine + view should go into readonly mode
    await press("Escape");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(0);

    // Click on last data row of first group
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record -4", { inline: true });
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Enter should add a new row in the first group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_group_header:eq(0)`).toHaveText("No 2 records -4", { inline: true });

    // Enter should discard the edited row as it is pristine + get to next data row
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record -4", { inline: true });
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // Shift+Tab should focus back the last field of first row
    await press("Shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=int_field] input`).toBeFocused();

    // Enter should add a new row in the first group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_group_header:eq(0)`).toHaveText("No 2 records -4", { inline: true });

    // Edit the row and press enter: should add a new row
    await contains(`.o_data_row:eq(1) [name=foo] input`).edit("zzapp", { confirm: "enter" });
    expect(`.o_data_row`).toHaveCount(7);
    expect(`.o_group_header:eq(0)`).toHaveText("No 3 records -4", { inline: true });
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`keyboard navigation from last cell in multi-edit list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
        groupBy: ["bar"],
    });
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header`).toHaveCount(2);

    // Open first and second groups
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    // Click on last cell
    await contains(`.o_data_row:eq(3) [name=int_field]`).click();
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Tab should focus the first field of first data row
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Shift+Tab should focus back the last field of last row
    await press("Shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Enter should add a new row at the bottom
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(4) [name=foo] input`).toBeFocused();

    // Enter should discard the edited row as it is pristine + get to first row
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Click on last cell
    await contains(`.o_data_row:eq(3) [name=int_field]`).click();
    expect(`.o_data_row:eq(3) [name=int_field] input`).toBeFocused();

    // Enter should add a new row at the bottom
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(4) [name=foo] input`).toBeFocused();

    // Edit the row and press enter: should add a new row
    await contains(`.o_data_row:eq(4) [name=foo] input`).edit("blork", { confirm: "enter" });
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_data_row:eq(5) [name=foo] input`).toBeFocused();

    // Escape should discard the added row as it is pristine + view should go into readonly mode
    await press("Escape");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_selected_row`).toHaveCount(0);
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record -4", { inline: true });

    // Click on last data row of first group
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    // Enter should add a new row in the first group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_group_header:eq(0)`).toHaveText("No 2 records -4", { inline: true });

    // Enter should discard the edited row as it is pristine + get to next data row
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record -4", { inline: true });
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // Shift+Tab should focus back the last field of first row
    await press("Shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=int_field] input`).toBeFocused();

    // Enter should add a new row in the first group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(6);
    expect(`.o_group_header:eq(0)`).toHaveText("No 2 records -4", { inline: true });

    // Edit the row and press enter: should add a new row
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();
    await contains(`.o_data_row:eq(1) [name=foo] input`).edit("zzapp", { confirm: "enter" });
    expect(`.o_data_row`).toHaveCount(7);
    expect(`.o_group_header:eq(0)`).toHaveText("No 3 records -4", { inline: true });
    expect(`.o_data_row:eq(2) [name=foo] input`).toBeFocused();
});

test.tags("desktop");
test(`keyboard navigation with date range`, async () => {
    Foo._fields.date_end = fields.Date();
    Foo._records[0].date_end = "2017-01-26";

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="date" widget="daterange" options="{'end_date_field': 'date_end'}"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(".o_data_row:eq(0) [name=date] input").toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(".o_data_row:eq(0) [name=date] input").toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=int_field] input`).toBeFocused();
});

test.tags("desktop");
test(`keyboard navigation with Many2One field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="m2o"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_row:eq(0) [name=foo]`).click();
    expect(`.o_data_row:eq(0) [name=foo] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=m2o] input`).toBeFocused();

    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0) [name=int_field] input`).toBeFocused();
});

test.tags("desktop");
test(`multi-edit records with ENTER does not crash`, async () => {
    const deferred = Promise.withResolvers();
    onRpc("write", () => deferred?.promise);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_data_cell[name=int_field]`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1) [name=int_field] input`).toBeFocused();

    await contains(`.o_data_row:eq(1) [name=int_field] input`).edit("234", { confirm: "enter" });
    expect(`.o_dialog`).toHaveCount(1); // confirmation dialog

    await contains(`.o_dialog .modal-footer .btn-primary`).click();
    deferred.resolve();
    await animationFrame();
    expect(queryAllTexts(`.o_data_cell.o_list_number`)).toEqual(["10", "234", "234", "-4"]);
    expect(`.o_dialog`).toHaveCount(0); // no more confirmation dialog, no error dialog
});

test(`editable grouped list: adding a second record pass the first in readonly`, async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
            </list>`,
        groupBy: ["bar"],
    });

    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header`).toHaveCount(2);

    // Open first and second groups
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record", { inline: true });
    expect(`.o_group_header:eq(1)`).toHaveText("Yes 3 records", { inline: true });

    // add a row in first group
    await contains(`.o_group_field_row_add:eq(0) a`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_group_header:eq(0)`).toHaveText("No 2 records", { inline: true });
    expect(`.o_data_row:eq(1) [name=foo] input`).toBeFocused();

    // add a row in second group
    await contains(`.o_group_field_row_add:eq(1) a`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_group_header:eq(1)`).toHaveText("Yes 4 records", { inline: true });
    expect(`.o_group_header:eq(0)`).toHaveText("No 1 record", { inline: true });
    expect(`.o_data_row:eq(4) [name=foo] input`).toBeFocused();
});

test(`removing a groupby while adding a line from list`, async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list multi_edit="1" editable="bottom">
                <field name="display_name"/>
                <field name="foo"/>
            </list>`,
        searchViewArch: `
            <search>
                <field name="foo"/>
                <group expand="1" string="Group By">
                    <filter name="groupby_foo" context="{'group_by': 'foo'}"/>
                </group>
            </search>`,
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");

    // expand group
    await contains(`th.o_group_name`).click();
    expect(`.o_selected_row`).toHaveCount(0);
    await contains(`td.o_group_field_row_add a`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    await contains(`.o_searchview_facet .o_facet_remove`).click();
    expect(`.o_selected_row`).toHaveCount(0);
});

test.tags("desktop");
test("cell-level keyboard navigation in editable grouped list", async () => {
    Foo._records[0].bar = false;
    Foo._records[1].bar = false;
    Foo._records[2].bar = false;
    Foo._records[3].bar = true;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo" required="1"/>
            </list>
        `,
        groupBy: ["bar"],
    });

    await contains(`.o_group_name`).click();
    await contains(`.o_data_row:eq(1) .o_data_cell[name=foo]`).click();

    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await contains(`.o_data_row:eq(1) .o_data_cell[name=foo] input`).click();
    await edit("blipbloup", { confirm: false });
    await press("escape");
    await animationFrame();

    expect(`.modal`).toHaveCount(0);
    expect(`.o_data_row:eq(1)`).not.toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo]`).toBeFocused();
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo]`).toHaveText("blip");

    await press("ArrowLeft");

    expect(`.o_data_row:eq(1) input[type=checkbox]`).toBeFocused();

    await press("ArrowUp");
    await press("ArrowRight");

    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toBeFocused();

    await press("Enter");
    await animationFrame();

    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    await edit("Zipadeedoodah", { confirm: "enter" });
    await animationFrame();

    expect(`.o_data_row:eq(0)`).not.toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveText("Zipadeedoodah");
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo] .o_input`).toHaveValue("blip");
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo] .o_input`).toBeFocused();

    await press("ArrowUp");
    await press("ArrowRight");
    await animationFrame();

    expect(`.o_data_row:eq(1) .o_data_cell[name=foo] .o_input`).toBeFocused();
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo] .o_input`).toHaveValue("blip");

    await press("ArrowDown");
    await press("ArrowLeft");
    await animationFrame();

    expect(`.o_data_row:eq(1) .o_data_cell[name=foo] .o_input`).toBeFocused();
    expect(`.o_data_row:eq(1) .o_data_cell[name=foo] .o_input`).toHaveValue("blip");

    await press("Escape");
    await animationFrame();

    expect(`.o_data_row:eq(1) .o_data_cell[name=foo]`).toBeFocused();

    await press("ArrowDown");
    await press("ArrowDown");

    expect(`.o_group_field_row_add a`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_group_name:eq(1)`).toBeFocused();
    expect(`.o_data_row`).toHaveCount(3);

    await press("Enter");
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_group_name:eq(1)`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_data_row:eq(3) [name=foo]`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_group_field_row_add:eq(1) a`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_group_field_row_add:eq(1) a`).toBeFocused();

    // default Enter on a A tag
    await press("Enter");
    await animationFrame();
    await click(`.o_group_field_row_add a:eq(1)`);
    await animationFrame();

    expect(`.o_data_row:eq(4) [name=foo] input`).toBeFocused();

    await click(`.o_data_row:eq(4) [name=foo] input`);
    await edit("cheateur arrete de cheater", { confirm: "enter" });
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(6);

    await press("Escape");
    await animationFrame();

    expect(`.o_group_field_row_add:eq(1) a`).toBeFocused();

    // come back to the top
    for (let i = 0; i < 9; i++) {
        await press("ArrowUp");
    }

    expect(`thead th:eq(1)`).toBeFocused();

    await press("ArrowLeft");

    expect(`thead th.o_list_record_selector input`).toBeFocused();

    await press("ArrowDown");
    await press("ArrowDown");
    await press("ArrowRight");

    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toBeFocused();

    await press("ArrowUp");

    expect(`.o_group_header:eq(0) .o_group_name`).toBeFocused();
    expect(`.o_data_row`).toHaveCount(5);

    await press("Enter");
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_group_header:eq(0) .o_group_name`).toBeFocused();

    await press("ArrowRight");
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_group_header:eq(0) .o_group_name`).toBeFocused();

    await press("ArrowRight");
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_group_header:eq(0) .o_group_name`).toBeFocused();

    await press("ArrowLeft");
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_group_header:eq(0) .o_group_name`).toBeFocused();

    await press("ArrowLeft");
    await animationFrame();

    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_group_header:eq(0) .o_group_name`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_group_header:eq(1) .o_group_name`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_data_row:eq(1) .o_data_cell[name=foo]`).toBeFocused();

    await press("ArrowDown");

    expect(`.o_group_field_row_add a`).toBeFocused();

    await press("ArrowUp");

    expect(`.o_data_row:eq(1) .o_data_cell[name=foo]`).toBeFocused();

    await press("ArrowUp");

    expect(`.o_data_row:eq(0) .o_data_cell[name=foo]`).toBeFocused();
});

test.tags("desktop");
test(`execute group header button with keyboard navigation`, async () => {
    mockService("action", {
        doActionButton: ({ name }) => {
            expect.step(name);
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <groupby name="m2o">
                    <button type="object" name="some_method" string="Do this"/>
                </groupby>
            </list>
        `,
        groupBy: ["m2o"],
    });
    expect(`.o_data_row`).toHaveCount(0);

    // focus create button as a starting point
    expect(`.o_list_button_add`).toHaveCount(1);

    queryFirst(`thead th.o_list_record_selector input`).focus();
    expect(`thead th.o_list_record_selector input`).toBeFocused();

    await press("ArrowDown");
    await animationFrame();
    expect(`.o_group_header:nth-child(1) .o_group_name`).toBeFocused();

    // unfold first group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_group_header:nth-child(1) .o_group_name`).toBeFocused();

    // move to first record of opened group
    await press("ArrowDown");
    await animationFrame();
    expect(`tbody tr:nth-child(2) td:nth-child(1) input`).toBeFocused();

    // move back to the group header
    await press("ArrowUp");
    await animationFrame();
    expect(`.o_group_header:nth-child(1) .o_group_name`).toBeFocused();

    // fold the group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header:nth-child(1) .o_group_name`).toBeFocused();

    // unfold the group
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_group_header:nth-child(1) .o_group_name`).toBeFocused();

    // tab to the group header button
    await press("Tab");
    await animationFrame();
    expect(`.o_group_header .o_group_buttons button:eq(0)`).toBeFocused();

    // click on the button by pressing enter
    expect.verifySteps([]);
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(3);
    expect.verifySteps(["some_method"]);
});

test.tags("desktop");
test(`add a new row in grouped editable="top" list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
        groupBy: ["bar"],
    });

    await contains(`.o_group_header`).click(); // open group "No"
    await contains(`.o_group_field_row_add a`).click(); // add a new row
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row [name=foo] input`).toBeFocused({
        message: "The first input of the line should have the focus",
    });
    expect(`.o_data_row`).toHaveCount(2);

    await contains(`.o_form_button_cancel`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_group_field_row_add a:eq(1)`).click(); // create row in second group "Yes"
    expect(`.o_group_name:eq(1)`).toHaveText("Yes 4 records", {
        inline: true,
        message: "group should have correct name and count",
    });
    expect(`.o_data_row`).toHaveCount(5);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");

    await contains(`.o_selected_row [name=foo] input`).edit("pla", { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect(`.o_data_row`).toHaveCount(5);
});

test.tags("desktop");
test(`add a new row in grouped editable="bottom" list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo" required="1"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click(); // open group "No"
    await contains(`.o_group_field_row_add a`).click(); // add a new row
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_data_row`).toHaveCount(2);

    await contains(`.o_form_button_cancel`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_group_field_row_add a:eq(1)`).click(); // create row in second group "Yes"
    expect(`.o_data_row:eq(4)`).toHaveClass("o_selected_row");

    await contains(`.o_selected_row [name=foo] input`).edit("pla", { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect(`.o_data_row`).toHaveCount(5);
});

test("editable grouped list: fold group with edited row", async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list editable="top"><field name="foo"/></list>',
        groupBy: ["bar"],
    });

    await contains(".o_group_header").click();
    expect(".o_data_row .o_data_cell").toHaveText("blip");
    await contains(".o_data_row .o_data_cell").click();
    await contains(".o_selected_row [name=foo] input").edit("some change");
    await contains(".o_group_header").click();
    await contains(".o_group_header").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["some change"]);
});

test("editable grouped list: add row with edited row", async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: '<list editable="bottom"><field name="foo"/></list>',
        groupBy: ["bar"],
    });

    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(1);
    await contains(".o_data_row .o_data_cell").click();
    await contains(".o_selected_row [name=foo] input").edit("some change");
    await contains(".o_group_field_row_add a").click();
    expect(".o_data_row").toHaveCount(2);
    expect(".o_data_row:first .o_data_cell").toHaveText("some change");
});

test.tags("desktop");
test(`add and discard a line through keyboard navigation without crashing`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo" required="1"/></list>`,
        groupBy: ["bar"],
    });

    // open the last group
    await contains(`.o_group_header:eq(-1)`).click();
    expect(`.o_data_row`).toHaveCount(3);

    // Can trigger ENTER on "Add a line" link ?
    expect(`.o_group_field_row_add a`).toHaveCount(1);

    queryFirst(`.o_group_field_row_add a`).focus();
    expect(`.o_group_field_row_add a`).toBeFocused();
    await press("Enter");
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_form_button_cancel`).click();
    // At this point, a crash manager should appear if no proper link targetting
    expect(`.o_data_row`).toHaveCount(3);
});

test.tags("desktop");
test(`discard an invalid row in a list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
    });

    await contains(`.o_data_cell`).click();
    expect(`.o_field_invalid`).toHaveCount(0);
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`[name=foo] input`).edit("");
    await contains(`.o_list_view`).click();
    expect(`.o_field_invalid`).toHaveCount(1);
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`[name=foo] input`).toHaveValue("");

    await contains(`.o_form_button_cancel`).click();
    expect(`.o_field_invalid`).toHaveCount(0);
    expect(`.o_selected_row`).toHaveCount(0);
    expect(`[name='foo']:eq(0)`).toHaveText("yop");
});

test(`editable grouped list with create="0"`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" create="0"><field name="foo" required="1"/></list>`,
        groupBy: ["bar"],
    });

    await contains(`.o_group_header`).click(); // open group
    expect(`.o_group_field_row_add a`).toHaveCount(0, {
        message: "Add a line should not be available in readonly",
    });
});

test(`add a new row in (selection) grouped editable list`, async () => {
    Foo._fields.priority = fields.Selection({
        selection: [
            [1, "Low"],
            [2, "Medium"],
            [3, "High"],
        ],
        default: 1,
    });
    Foo._records.push({
        id: 5,
        foo: "blip",
        int_field: -7,
        m2o: 1,
        priority: 2,
    });
    Foo._records.push({
        id: 6,
        foo: "blip",
        int_field: 5,
        m2o: 1,
        priority: 3,
    });

    onRpc("onchange", ({ kwargs }) => expect.step(kwargs.context.default_priority.toString()));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="priority"/>
                <field name="m2o"/>
            </list>
        `,
        groupBy: ["priority"],
    });
    await contains(`.o_group_header`).click(); // open group
    await contains(`.o_group_field_row_add a`).click(); // add a new row
    await contains(`[name=foo] input`).edit("xyz", { confirm: false }); // make record dirty
    await contains(`.o_list_view`).click(); // unselect row
    expect.verifySteps(["1"]);
    expect(`.o_data_row .o_data_cell:eq(1)`).toHaveText("Low", {
        message: "should have a column name with a value from the groupby",
    });

    await contains(`.o_group_header:eq(1)`).click();
    await contains(`.o_group_field_row_add a:eq(1)`).click(); // create row in second group
    await contains(`.o_list_view`).click(); // unselect row
    expect(`.o_data_row:eq(5) .o_data_cell:eq(1)`).toHaveText("Medium", {
        message: "should have a column name with a value from the groupby",
    });
    expect.verifySteps(["2"]);
});

test(`add a new row in (m2o) grouped editable list`, async () => {
    onRpc("onchange", ({ kwargs }) => {
        expect.step(kwargs.context.default_m2o.toString());
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="m2o"/>
            </list>
        `,
        groupBy: ["m2o"],
    });
    await contains(`.o_group_header`).click(); // open group
    await contains(`.o_group_field_row_add a`).click(); // add a new row
    await contains(`.o_list_view`).click(); // unselect row
    expect(`.o_data_row:eq(0) .o_data_cell:eq(1)`).toHaveText("Value 1", {
        message: "should have a column name with a value from the groupby",
    });
    expect.verifySteps(["1"]);

    await contains(`.o_group_header:eq(1)`).click();
    await contains(`.o_group_field_row_add a:eq(1)`).click(); // create row in second group
    await contains(`.o_list_view`).click(); // unselect row
    expect(`.o_data_row:eq(3) .o_data_cell:eq(1)`).toHaveText("Value 2", {
        message: "should have a column name with a value from the groupby",
    });
    expect.verifySteps(["2"]);
});

test(`list view with optional fields rendering`, async () => {
    defineParams({ lang_parameters: { direction: "ltr" } });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
                <field name="amount"/>
                <field name="reference" optional="hide"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "should have 4 th, 1 for selector, 2 for columns and 1 for optional columns",
    });
    expect(`tbody tr:first > td:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "should have 4 td, 1 for selector, 2 for columns and 1 for optional columns",
    });
    expect(`table .o_optional_columns`).toHaveCount(1, {
        message: "should have the optional columns dropdown toggle inside the table",
    });
    expect(`table > thead > tr > th:eq(-1) .o_optional_columns`).toHaveCount(1, {
        message: "The optional fields toggler is in the last header column",
    });

    // optional fields
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    expect(`.o-dropdown--menu span.dropdown-item`).toHaveCount(2, {
        message: "dropdown have 2 optional field foo with checked and bar with unchecked",
    });

    // enable optional field
    await contains(`.o-dropdown--menu span.dropdown-item:eq(0)`).click();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(4, {
        message:
            "should have 1 th for checkbox (desktop only), 3 th for columns, 1 th for optional columns",
    });
    expect(`tbody tr:first > td:not(.o_list_record_selector)`).toHaveCount(4, {
        message:
            "should have 1 td for checkbox (desktop only), 3 td for columns, 1 td for optional columns",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);
    expect(queryAllTexts(`.o-dropdown--menu span.dropdown-item`)).toEqual(["M2o", "Reference"]);
    expect(`.o-dropdown--menu span.dropdown-item [name=m2o]`).toBeChecked();

    await contains(`.o-dropdown--menu span.dropdown-item [name=m2o]`).click();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message:
            "should have 1 th for checkbox (desktop only), 2 th for columns, 1 th for optional columns",
    });
    expect(`tbody tr:first > td:not(.o_list_record_selector)`).toHaveCount(3, {
        message:
            "should have 1 td for checkbox (desktop only), 2 td for columns, 1 td for optional columns",
    });
    expect(`th[data-name=m2o]`).toHaveCount(0);
    expect(`.o-dropdown--menu span.dropdown-item [name=m2o]`).not.toBeChecked();
});

test(`list view with optional fields rendering in RTL mode`, async () => {
    defineParams({
        lang_parameters: {
            direction: "rtl",
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
                <field name="amount"/>
                <field name="reference" optional="hide"/>
            </list>
        `,
    });
    expect(`table .o_optional_columns`).toHaveCount(1, {
        message: "should have the optional columns dropdown toggle inside the table",
    });
    expect(`table > thead > tr > th:eq(-1) .o_optional_columns`).toHaveCount(1, {
        message: "The optional fields toggler is in the last header column",
    });
});

test.tags("desktop");
test(`optional fields do not disappear even after listview reload`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
                <field name="amount"/>
                <field name="reference" optional="hide"/>
            </list>
        `,
    });
    expect(`th`).toHaveCount(4, {
        message: "should have 3 th, 1 for selector, 2 for columns, 1 for optional columns",
    });

    // enable optional field
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    expect(`.o-dropdown--menu span.dropdown-item:eq(0) input`).not.toBeChecked();

    await contains(`.o-dropdown--menu span.dropdown-item:eq(0)`).click();
    expect(`th`).toHaveCount(5, {
        message: "should have 5 th 1 for selector, 3 for columns, 1 for optional columns",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);

    await contains(`tbody .o_list_record_selector input`).click();
    expect(`.o_selection_box`).toHaveCount(1);

    await contains(`.o_pager_value`).click();
    await contains(`input.o_pager_value`).edit("1-4");
    expect(`.o_selection_box`).toHaveCount(0);
    expect(`th`).toHaveCount(5, {
        message:
            "should have 5 th 1 for selector, 3 for columns, 1 for optional columns ever after listview reload",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);

    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    expect(`.o-dropdown--menu span.dropdown-item:eq(0) input`).toBeChecked();
});

test(`optional fields is shown only if enabled`, async () => {
    defineActions([
        {
            id: 1,
            name: "Currency Action 1",
            res_model: "foo",
            views: [[1, "list"]],
        },
    ]);

    Foo._views = {
        "list,1": `
            <list>
                <field name="currency_id" optional="show"/>
                <field name="display_name" optional="show"/>
            </list>
        `,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "should have 4 th, 1 for selector, 2 for columns, 1 for optional columns",
    });

    // disable optional field
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    await contains(`.o-dropdown--menu span.dropdown-item:eq(0)`).click();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2, {
        message: "should have 1 for selector (desktop only), 1 for columns, 1 for optional columns",
    });

    await getService("action").doAction(1);
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2, {
        message:
            "should have 1 for selector (desktop only)), 1 for columns, 1 for optional columns ever after listview reload",
    });
});

test.tags("desktop");
test(`selection is kept when optional fields are toggled`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
            </list>
        `,
    });
    expect(`th`).toHaveCount(3);

    // select a record
    await contains(`.o_data_row .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(1);

    // add an optional field
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    await contains(`.o-dropdown--menu span.dropdown-item:eq(0) label`).click();
    expect(`th`).toHaveCount(4);
    expect(`.o_list_record_selector input:checked`).toHaveCount(1);

    // select all records (the header checkbox first clears the partial
    // selection, then selects everything)
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(0);
    await contains(`thead .o_list_record_selector input`).click();
    expect(`.o_list_record_selector input:checked`).toHaveCount(5);

    // remove an optional field
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    await contains(`.o-dropdown--menu span.dropdown-item:eq(0) label`).click();
    expect(`th`).toHaveCount(3);
    expect(`.o_list_record_selector input:checked`).toHaveCount(5);
});

test(`list view with optional fields and async rendering`, async () => {
    const deferred = Promise.withResolvers();
    const charField = registry.category("fields").get("char");
    class AsyncCharField extends charField.component {
        setup() {
            super.setup();
            onWillStart(() => {
                expect.step("onWillStart");
                return deferred?.promise;
            });
        }
    }
    registry.category("fields").add("asyncwidget", { component: AsyncCharField });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="m2o"/>
                <field name="foo" widget="asyncwidget" optional="hide"/>
            </list>
        `,
    });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`.o_optional_columns .show`).toHaveCount(0);

    // add an optional field (we click on the label on purpose, as it will trigger
    // a second event on the input)
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    expect(`.o_optional_columns .show`).toHaveCount(1);
    expect(`.o-dropdown--menu input:checked`).toHaveCount(0);

    await contains(`.o-dropdown--menu span.dropdown-item:eq(0) label`).click();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`.o_optional_columns .show`).toHaveCount(1);
    expect(`.o-dropdown--menu input:checked`).toHaveCount(1);
    expect.verifySteps(["onWillStart", "onWillStart", "onWillStart", "onWillStart"]); // 4 rows

    deferred.resolve();
    await animationFrame();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3);
    expect(`.o_optional_columns .show`).toHaveCount(1);
    expect(`.o-dropdown--menu input:checked`).toHaveCount(1);
});

test.tags("desktop");
test(`change the viewType of the current action`, async () => {
    defineActions([
        {
            id: 1,
            name: "Partners Action 1",
            res_model: "foo",
            views: [[1, "kanban"]],
        },
        {
            id: 2,
            name: "Partners",
            res_model: "foo",
            views: [
                [false, "list"],
                [1, "kanban"],
            ],
        },
    ]);

    Foo._views = {
        "kanban,1": `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>
        `,
        list: `
            <list limit="3">
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
                <field name="o2m" optional="show"/>
            </list>
        `,
        search: `<search><field name="foo" string="Foo"/></search>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction(2);
    expect(`.o_list_view`).toHaveCount(1, { message: "should have rendered a list view" });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message:
            "should have 1 th for selector (desktop only), 2 for fields, 1 for optional columns)",
    });

    // enable optional field
    await contains(`table .o_optional_columns_dropdown_toggle`).click();
    expect(`.o-dropdown--menu span.dropdown-item [name=m2o]`).not.toBeChecked();
    expect(`.o-dropdown--menu span.dropdown-item [name=o2m]`).toBeChecked();

    await contains(`.o-dropdown--menu span.dropdown-item`).click();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(4, {
        message:
            "should have 1 th for selector (desktop only), 3 for fields, 1 for optional columns)",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);

    // switch to kanban view
    await switchView("kanban");
    expect(`.o_list_view`).toHaveCount(0, { message: "should not display the list view anymore" });
    expect(`.o_kanban_view`).toHaveCount(1, { message: "should have switched to the kanban view" });

    // switch back to list view
    await switchView("list");
    expect(`.o_kanban_view`).toHaveCount(0, {
        message: "should not display the kanban view anymoe",
    });
    expect(`.o_list_view`).toHaveCount(1, { message: "should display the list view" });
    expect(`th:not(.o_list_record_selector)`).toHaveCount(4, {
        message:
            "should have 1 th for selector (desktop only), 3 for fields, 1 for optional columns)",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);
    expect(`th[data-name=o2m]`).toHaveCount(1);

    // disable optional field
    await contains(`table .o_optional_columns_dropdown_toggle`).click();
    expect(`.o-dropdown--menu span.dropdown-item [name=m2o]`).toBeChecked();
    expect(`.o-dropdown--menu span.dropdown-item [name=o2m]`).toBeChecked();

    await contains(`.o-dropdown--menu span.dropdown-item input:eq(1)`).click();
    expect(`.o-dropdown--menu span.dropdown-item [name=m2o]`).toBeChecked();
    expect(`.o-dropdown--menu span.dropdown-item [name=o2m]`).not.toBeChecked();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message:
            "should have 1 th for selector (desktop only), 2 for fields, 1 for optional columns)",
    });

    await getService("action").doAction(1);
    expect(`.o_list_view`).toHaveCount(0, { message: "should not display the list view anymore" });
    expect(`.o_kanban_view`).toHaveCount(1, { message: "should have switched to the kanban view" });

    await getService("action").doAction(2);
    expect(`.o_kanban_view`).toHaveCount(0, { message: "should not havethe kanban view anymoe" });
    expect(`.o_list_view`).toHaveCount(1, { message: "should display the list view" });

    await contains(`table .o_optional_columns_dropdown_toggle`).click();
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message:
            "should have 1 th for selector (desktop only), 2 for fields, 1 for optional columns)",
    });
    expect(`.o-dropdown--menu span.dropdown-item [name=m2o]`).toBeChecked();
    expect(`.o-dropdown--menu span.dropdown-item [name=o2m]`).not.toBeChecked();
});

test(`list view with optional fields rendering and local storage mock`, async () => {
    let forceLocalStorage = true;
    patchWithCleanup(localStorage, {
        getItem(key) {
            if (key.startsWith("optional_fields")) {
                expect.step(["getItem", key]);
                if (forceLocalStorage) {
                    return "m2o";
                }
            }
            return super.getItem(...arguments);
        },
        setItem(key, value) {
            if (key.startsWith("optional_fields")) {
                expect.step(["setItem " + key, value]);
            }
            super.setItem(...arguments);
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
                <field name="reference" optional="show"/>
            </list>
        `,
        viewId: 42,
    });

    const localStorageKey = "optional_fields,foo,list,42,foo,m2o,reference";
    expect.verifySteps([["getItem", localStorageKey]]);
    expect(`th:not(.o_list_record_selector)`).toHaveCount(3, {
        message: "should have 1 for selector (desktop only), 2 for columns, 1 for optional columns",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);
    expect(`th[data-name=reference]`).toHaveCount(0);

    // optional fields
    await contains(`table .o_optional_columns button`).click();
    expect(`.o-dropdown--menu span.dropdown-item`).toHaveCount(2, {
        message: "dropdown have 2 optional fields",
    });

    forceLocalStorage = false;
    // enable optional field
    await contains(`.o-dropdown--menu span.dropdown-item:eq(1) input`).click();
    // Only a setItem since the list view maintains its own internal state of toggled
    // optional columns.
    expect.verifySteps([
        [`setItem ${localStorageKey}`, ["m2o", "reference"]],
        ["getItem", "optional_fields,foo,list,42,foo,m2o,reference"],
    ]);
    expect(`th:not(.o_list_record_selector)`).toHaveCount(4, {
        message: "should have 1 for checkbox (desktop only), 3 for columns, 1 for optional columns",
    });
    expect(`th[data-name=m2o]`).toHaveCount(1);
    expect(`th[data-name=reference]`).toHaveCount(1);
});

test(`list view with optional fields from local storage being the empty array`, async () => {
    patchWithCleanup(localStorage, {
        getItem(key) {
            if (key.startsWith("optional_fields")) {
                expect.step(["getItem", key]);
            }
            return super.getItem(...arguments);
        },
        setItem(key, value) {
            if (key.startsWith("optional_fields")) {
                expect.step(["setItem " + key, value]);
            }
            super.setItem(...arguments);
        },
    });

    const verifyHeaders = (namedHeaders) => {
        expect(`.o_list_table thead th:not(.o_list_record_selector)`).toHaveCount(
            namedHeaders.length + 1
        );
        expect(`.o_list_table thead th:last`).toHaveClass("o_list_actions_header");
        for (let i = 0; i < namedHeaders.length; i++) {
            expect(`.o_list_table thead th:not(.o_list_record_selector):eq(${i})`).toHaveAttribute(
                "data-name",
                namedHeaders[i],
                { message: `header at index ${i} is ${namedHeaders[i]}` }
            );
        }
    };

    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[42, "list"]],
            search_view_id: [1, "search"],
        },
    ]);

    Foo._views = {
        "search,1": `<search/>`,
        "list,42": `
            <list>
                <field name="foo"/>
                <field name="m2o" optional="hide"/>
                <field name="reference" optional="show"/>
            </list>
        `,
    };

    const localStorageKey = "optional_fields,foo,list,42,foo,m2o,reference";
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    // verify initialization
    expect.verifySteps([["getItem", localStorageKey]]);
    verifyHeaders(["foo", "reference"]);
    // open optional columns headers dropdown
    await contains(`table .o_optional_columns button`).click();
    expect(`.o-dropdown--menu span.dropdown-item`).toHaveCount(2, {
        message: "dropdown has 2 optional column headers",
    });
    // disable optional field "reference" (no optional column enabled)
    await contains(`.o-dropdown--menu span.dropdown-item input:eq(1)`).click();
    expect.verifySteps([
        [`setItem ${localStorageKey}`, []],
        ["getItem", "optional_fields,foo,list,42,foo,m2o,reference"],
    ]);
    verifyHeaders(["foo"]);
    // mount again to ensure that active optional columns will not be reset while empty
    await getService("action").doAction(1);
    expect.verifySteps([["getItem", localStorageKey]]);
    verifyHeaders(["foo"]);
});

test.tags("desktop");
test(`quickcreate in a many2one in a list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="m2o"/></list>`,
    });
    await contains(`.o_data_row .o_data_cell`).click();
    await contains(`.o_data_row .o_data_cell input`).edit("aaa", { confirm: false });
    await runAllTimers();
    await press("tab");
    await animationFrame();
    expect(`.o_data_cell:eq(0) input`).toHaveValue("aaa");
});

test.tags("desktop");
test(`quickcreate (grouped) multiple records`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });

    await contains(".o_group_header:eq(1)").click();

    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap"]);

    await contains(".o_group_field_row_add a").click();
    await contains(`.o_data_row .o_data_cell input`).edit("aaa");
    await contains(`.o_data_row .o_data_cell input`).edit("ooo");
    await contains(`.o_data_row .o_data_cell input`).edit("ttt");

    expect(queryAllTexts(`.o_data_cell`)).toEqual(["", "ttt", "ooo", "aaa", "yop", "blip", "gnap"]);
});

test(`float field render with digits attribute on listview`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="qux" digits="[12,6]"/></list>`,
    });
    expect(`td.o_list_number:eq(0)`).toHaveText("0.400000", {
        message: "should contain 6 digits decimal precision",
    });
});

test(`enter edition in editable list with multi_edit = 0`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" multi_edit="0"><field name="int_field"/></list>`,
    });

    // click on int_field cell of first row
    await contains(`.o_data_row .o_data_cell`).click();
    expect(`.o_selected_row .o_field_widget[name=int_field] input`).toBeFocused();
});

test(`enter edition in editable list with multi_edit = 1`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" multi_edit="1">
                <field name="int_field"/>
            </list>
        `,
    });

    // click on int_field cell of first row
    await contains(`.o_data_row .o_data_cell`).click();
    expect(`.o_selected_row .o_field_widget[name=int_field] input:eq(0)`).toBeFocused();
});

test(`continue creating new lines in editable=top on keyboard nav`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="int_field"/></list>`,
    });

    const initialRowCount = queryAll(`.o_data_cell[name=int_field]`).length;

    // click on int_field cell of first row
    await contains(`.o_list_button_add`).click();
    await contains(`.o_data_cell[name=int_field] input`).edit("1", { confirm: "tab" });
    await contains(`.o_data_cell[name=int_field] input`).edit("2", { confirm: "enter" });

    // 3 new rows: the two created ("1" and "2", and a new still in edit mode)
    expect(`.o_data_cell[name=int_field]`).toHaveCount(initialRowCount + 3);
});

test(`Date in evaluation context works with date field`, async () => {
    mockDate("1997-01-09 12:00:00");

    Foo._fields.birthday = fields.Date();
    Foo._records[0].birthday = "1997-01-08";
    Foo._records[1].birthday = "1997-01-09";
    Foo._records[2].birthday = "1997-01-10";

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="birthday" decoration-danger="birthday > today"/>
            </list>
        `,
    });
    expect(`.o_data_row .text-danger`).toHaveCount(1);
});

test(`Datetime in evaluation context works with datetime field`, async () => {
    mockDate("1997-01-09 12:00:00");

    /**
     * Returns "1997-01-DD HH:MM:00" with D, H and M holding current UTC values
     * from patched date + (deltaMinutes) minutes.
     * This is done to allow testing from any timezone since UTC values are
     * calculated with the offset of the current browser.
     */
    function dateStringDelta(deltaMinutes) {
        return luxon.DateTime.now().plus({ minutes: deltaMinutes }).toSQL({ includeZone: false });
    }

    // "datetime" field may collide with "datetime" object in context
    Foo._fields.birthday = fields.Datetime();
    Foo._records[0].birthday = dateStringDelta(-120);
    Foo._records[1].birthday = dateStringDelta(0);
    Foo._records[2].birthday = dateStringDelta(+120);

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="birthday" decoration-danger="birthday > now"/>
            </list>
        `,
    });
    expect(`.o_data_row .text-danger`).toHaveCount(1);
});

test(`Auto save: add a record and leave action`, async () => {
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[2, "list"]],
            search_view_id: [1, "search"],
        },
        {
            id: 2,
            name: "Action 2",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [1, "search"],
        },
    ]);
    Foo._views = {
        "search,1": `<search/>`,
        "list,2": `<list editable="top"><field name="foo"/></list>`,
        "list,3": `<list editable="top"><field name="foo"/></list>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_list_button_add`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("test");
    // change action and come back
    await getService("action").doAction(2);
    await getService("action").doAction(1, { clearBreadcrumbs: true });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip", "test"]);
    expect(`.o_data_row`).toHaveCount(5);
});

test(`Auto save: create a new record without modifying it and leave action`, async () => {
    Foo._fields.foo = fields.Char({ required: true });

    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[2, "list"]],
            search_view_id: [1, "search"],
        },
        {
            id: 2,
            name: "Action 2",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [1, "search"],
        },
    ]);
    Foo._views = {
        "search,1": `<search/>`,
        "list,2": `<list editable="top"><field name="foo"/></list>`,
        "list,3": `<list editable="top"><field name="foo"/></list>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);
    expect(`.o_data_row`).toHaveCount(4);

    await contains(`.o_list_button_add`).click();
    expect(`.o_data_row`).toHaveCount(5);

    // change action and come back
    await getService("action").doAction(2);
    await getService("action").doAction(1, { clearBreadcrumbs: true });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);
    expect(`.o_data_row`).toHaveCount(4);
});

test(`Auto save: modify a record and leave action`, async () => {
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[2, "list"]],
            search_view_id: [1, "search"],
        },
        {
            id: 2,
            name: "Action 2",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [1, "search"],
        },
    ]);
    Foo._views = {
        "search,1": `<search/>`,
        "list,2": `<list editable="top"><field name="foo"/></list>`,
        "list,3": `<list editable="top"><field name="foo"/></list>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("test");
    // change action and come back
    await getService("action").doAction(2);
    await getService("action").doAction(1, { clearBreadcrumbs: true });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["test", "blip", "gnap", "blip"]);
});

test(`Auto save: modify a record and leave action (reject)`, async () => {
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[2, "list"]],
            search_view_id: [1, "search"],
        },
        {
            id: 2,
            name: "Action 2",
            res_model: "foo",
            views: [[3, "list"]],
            search_view_id: [1, "search"],
        },
    ]);
    Foo._views = {
        "search,1": `<search/>`,
        "list,2": `<list editable="top"><field name="foo" required="1"/></list>`,
        "list,3": `<list editable="top"><field name="foo"/></list>`,
    };

    mockService("notification", {
        add(message, _) {
            expect.step(message);
        },
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap", "blip"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("", { confirm: false });
    getService("action").doAction(2);
    await animationFrame();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["", "blip", "gnap", "blip"]);
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_field_invalid");
    expect(`.o_data_row`).toHaveCount(4);
    expect.verifySteps(["Missing required fields"]);
});

test(`Auto save: add a record and change page`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" limit="3">
                <field name="foo"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap"]);

    await contains(`.o_list_button_add`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("test", { confirm: false });
    await pagerNext();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["blip", "test"]);

    await pagerPrevious();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap"]);
});

test(`Auto save: modify a record and change page`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" limit="3">
                <field name="foo"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell input`).edit("test");
    await pagerNext();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["blip"]);

    await pagerPrevious();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["test", "blip", "gnap"]);
});

test(`Auto save: modify a record and change page (reject)`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top" limit="3">
                <field name="foo" required="1"/>
            </list>
        `,
    });
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["yop", "blip", "gnap"]);

    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell input`).edit("", { confirm: false });
    await pagerNext();
    expect(`.o_selected_row .o_field_widget[name=foo]`).toHaveClass("o_field_invalid");
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["", "blip", "gnap"]);
});

test(`Auto save: save on closing tab/browser`, async () => {
    onRpc("foo", "web_save", ({ args }) => {
        expect.step("save"); // should be called
        expect(args).toEqual([[1], { foo: "test" }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("test");

    const [event] = await unload();
    await animationFrame();
    expect(event.defaultPrevented).toBe(false);
    expect.verifySteps(["save"]);
});

test(`Auto save: save on closing tab/browser (pending changes)`, async () => {
    const sendBeaconDeferred = Promise.withResolvers();
    mockSendBeacon((_, blob) => {
        expect.step("sendBeacon");
        blob.text().then((r) => {
            const { params } = JSON.parse(r);
            if (params.method === "web_save" && params.model === "foo") {
                expect(params.args).toEqual([[1], { foo: "test" }]);
            }
            sendBeaconDeferred.resolve();
        });
        return true;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("test", { confirm: false });

    const [event] = await unload();
    await sendBeaconDeferred?.promise;
    expect.verifySteps(["sendBeacon"]);
    expect(event.defaultPrevented).toBe(false);
});

test(`Auto save: save on closing tab/browser (invalid field)`, async () => {
    mockSendBeacon(() => {
        expect.step("sendBeacon"); // should not be called
    });
    onRpc("foo", "web_save", () => {
        expect.step("save"); // should not be called
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo" required="1"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name=foo] input`).edit("");

    const [event] = await unload();
    await animationFrame();
    // should not save because of invalid field
    expect.verifySteps([]);
    expect(event.defaultPrevented).toBe(true);
});

test(`Auto save: save on closing tab/browser (onchanges + pending changes)`, async () => {
    Foo._onChanges = {
        int_field(record) {
            record.foo = `${record.int_field}`;
        },
    };

    const deferred = Promise.withResolvers();
    onRpc("foo", "onchange", () => deferred?.promise);

    const sendBeaconDeferred = Promise.withResolvers();
    mockSendBeacon((_, blob) => {
        expect.step("sendBeacon");
        blob.text().then((r) => {
            const { params } = JSON.parse(r);
            if (params.method === "web_save" && params.model === "foo") {
                expect(params.args).toEqual([[1], { int_field: 2021 }]);
            }
            sendBeaconDeferred.resolve();
        });
        return true;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name="int_field"] input`).edit("2021", { confirm: "blur" });

    await unload();
    await sendBeaconDeferred?.promise;
    expect.verifySteps(["sendBeacon"]);
});

test(`Auto save: save on closing tab/browser (onchanges)`, async () => {
    Foo._onChanges = {
        int_field(record) {
            record.foo = `${record.int_field}`;
        },
    };

    const deferred = Promise.withResolvers();
    onRpc("foo", "onchange", () => deferred?.promise);

    const sendBeaconDeferred = Promise.withResolvers();
    mockSendBeacon((_, blob) => {
        expect.step("sendBeacon");
        blob.text().then((r) => {
            const { params } = JSON.parse(r);
            if (params.method === "web_save" && params.model === "foo") {
                expect(params.args).toEqual([[1], { foo: "test", int_field: 2021 }]);
            }
            sendBeaconDeferred.resolve();
        });
        return true;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell [name="int_field"] input`).edit("2021", { confirm: false });
    await contains(`.o_data_cell [name="foo"] input`).edit("test", { confirm: "blur" });

    await unload();
    await sendBeaconDeferred?.promise;
    expect.verifySteps(["sendBeacon"]);
});

test.tags("desktop");
test(`edition, then navigation with tab (with a readonly re-evaluated field and onchange)`, async () => {
    // This test makes sure that if we have a cell in a row that will become
    // read-only after editing another cell, in case the keyboard navigation
    // move over it before it becomes read-only and there are unsaved changes
    // (which will trigger an onchange), the focus of the next activable
    // field will not crash
    Bar._onChanges = {
        o2m() {},
    };
    Bar._fields.o2m = fields.One2many({ relation: "foo" });
    Bar._records[0].o2m = [1, 4];

    onRpc("onchange", ({ model }) => {
        expect.step(`onchange:${model}`);
    });

    await mountView({
        resModel: "bar",
        type: "form",
        arch: `
            <form>
                <group>
                    <field name="display_name"/>
                    <field name="o2m">
                        <list editable="bottom">
                            <field name="foo"/>
                            <field name="date" readonly="foo != 'yop'"/>
                            <field name="int_field"/>
                        </list>
                    </field>
                </group>
            </form>
        `,
        resId: 1,
    });
    await contains(`.o_data_cell`).click();
    expect(`.o_data_cell[name=foo] input`).toBeFocused();

    await contains(`.o_data_cell[name=foo] input`).edit("new value", { confirm: "tab" });
    expect(`.o_data_cell[name=date] input`).toHaveCount(0);
    expect.verifySteps(["onchange:bar"]);
});

test(`selecting a row after another one containing a table within an html field should be the correct one`, async () => {
    Foo._fields.html = fields.Html();
    Foo._records[0].html = `
        <table class="table table-bordered">
            <tbody>
                <tr>
                    <td><br></td>
                    <td><br></td>
                </tr>
                    <tr>
                    <td><br></td>
                    <td><br></td>
                </tr>
            </tbody>
        </table>
    `;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" multi_edit="1"><field name="html"/></list>`,
    });
    await contains(`.o_data_row:eq(1) .o_data_cell`).click();
    expect(`.o_list_table > tbody > tr:eq(1)`).toHaveClass("o_selected_row");
});

test(`archive/unarchive not available on active readonly models`, async () => {
    Foo._fields.active = fields.Boolean({ default: true, readonly: true });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="3"><field name="display_name"/></list>`,
        actionMenus: {},
    });
    await clickRecordSelector();
    expect(`.o_cp_action_menus`).toHaveCount(1, { message: "sidebar should be available" });

    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click();
    expect(`a:contains(Archive)`).toHaveCount(0, {
        message: "Archive action should not be available",
    });
});

test(`open groups are kept when leaving and coming back`, async () => {
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Partners",
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "form"],
        ],
        context: {
            group_by: ["bar"],
        },
    });
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_group_open`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(0);

    // unfold the second group
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_group_open`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(3);

    // open a record and go back
    await contains(`.o_data_cell`).click();
    expect(`.o_form_view`).toHaveCount(1);

    await contains(`.breadcrumb-item a, .o_back_button`).click();
    expect(`.o_group_open`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(3);
});

test("empty groups are removed when leaving and coming back", async () => {
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
        search: "<search/>",
        form: `<form><field name="bar"/></form>`,
    };
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Partners",
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "form"],
        ],
        context: {
            group_by: ["bar"],
        },
    });
    expect(".o_group_header").toHaveCount(2);
    await contains(".o_group_header").click();
    await contains(".o_data_cell").click();
    await contains("[name='bar'] input").click();
    await contains(".breadcrumb-item a, .o_back_button").click();
    expect(".o_group_header").toHaveCount(1);
});

test(`open groups are kept when leaving and coming back (grouped by date)`, async () => {
    Foo._fields.date = fields.Date({ default: "2022-10-10" });
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Partners",
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "form"],
        ],
        context: {
            group_by: ["date"],
        },
    });
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_group_open`).toHaveCount(0);
    expect(`.o_data_row`).toHaveCount(0);

    // unfold the second group
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_group_open`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(3);

    // open a record and go back
    await contains(`.o_data_cell`).click();
    expect(`.o_form_view`).toHaveCount(1);

    await contains(`.breadcrumb-item a, .o_back_button`).click();
    expect(`.o_group_open`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(3);
});

test(`go to the next page after leaving and coming back to a grouped list view`, async () => {
    Foo._views = {
        list: `<list groups_limit="1"><field name="foo"/></list>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Partners",
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "form"],
        ],
        context: {
            group_by: ["bar"],
        },
    });
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(1);
    expect(`.o_group_header`).toHaveText("No 1 record", { inline: true });

    // unfold the second group
    await contains(`.o_group_header`).click();
    expect(`.o_group_open`).toHaveCount(1);
    expect(`.o_data_row`).toHaveCount(1);

    // open a record and go back
    await contains(`.o_data_cell`).click();
    expect(`.o_form_view`).toHaveCount(1);

    await contains(`.breadcrumb-item a, .o_back_button`).click();
    expect(`.o_group_header`).toHaveCount(1);
    expect(`.o_group_header`).toHaveText("No 1 record", { inline: true });

    await pagerNext();
    expect(`.o_group_header`).toHaveCount(1);
    expect(`.o_group_header`).toHaveText("Yes 3 records", { inline: true });
});

test(`keep order after grouping`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter name="group_by_foo" string="Foo" context="{'group_by':'foo'}"/>
            </search>
        `,
    });
    expect(queryAllTexts`.o_data_row td[name=foo]`).toEqual(["yop", "blip", "gnap", "blip"]);

    // Descending order on Bar
    await contains(`th.o_column_sortable[data-name=foo]`).click();
    await contains(`th.o_column_sortable[data-name=foo]`).click();
    expect(queryAllTexts`.o_data_row td[name=foo]`).toEqual(["yop", "gnap", "blip", "blip"]);

    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");
    expect(queryAllTexts`.o_group_name`).toEqual([
        "yop 1 record",
        "gnap 1 record",
        "blip 2 records",
    ]);

    await toggleMenuItem("Foo");
    expect(queryAllTexts`.o_data_row td[name=foo]`).toEqual(["yop", "gnap", "blip", "blip"]);
});

test.tags("desktop");
test(`editable list header click should unselect record`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_data_cell input`).edit("someInput", { confirm: false });
    await contains(`thead th:eq(1)`).click();
    await press("down");
    await animationFrame();
    expect(`.o_selected_row`).toHaveCount(0);
});

test.tags("desktop");
test(`editable list group header click should unselect record`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header`).click();
    await contains(`.o_group_header:not(.o_group_open)`).click();
    await contains(`.o_data_cell`).click();
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_data_cell input`).edit("someInput", { confirm: false });
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_selected_row`).toHaveCount(0);
});

test(`fieldDependencies support for fields`, async () => {
    Foo._records = [{ id: 1, int_field: 2 }];

    registry.category("fields").add("custom_field", {
        component: class CustomField extends Component {
            static template = xml`<span t-out="this.props.record.data.int_field"/>`;
            props = useProps();
        },
        fieldDependencies: [{ name: "int_field", type: "integer" }],
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo" widget="custom_field"/></list>`,
    });
    expect(`[name=foo] span:eq(0)`).toHaveText("2");
});

test(`fieldDependencies support for fields: dependence on a relational field`, async () => {
    registry.category("fields").add("custom_field", {
        component: class CustomField extends Component {
            static template = xml`<span t-out="this.props.record.data.m2o.id"/>`;
            props = useProps();
        },
        fieldDependencies: [{ name: "m2o", type: "many2one", relation: "bar" }],
    });

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo" widget="custom_field"/></list>`,
    });
    expect(`[name=foo] span:eq(0)`).toHaveText("1");
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
});

test.tags("desktop");
test(`editable list correctly saves dirty fields `, async () => {
    Foo._records = [Foo._records[0]];

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { foo: "test" }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_data_cell input`).edit("test", { confirm: "tab" });
    expect.verifySteps(["web_save"]);
});

test(`edit a field with a slow onchange in a new row`, async () => {
    Foo._onChanges = {
        int_field() {},
    };
    Foo._records = [];

    let deferred;
    onRpc("onchange", () => deferred?.promise);
    stepAllNetworkCalls();

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="int_field"/></list>`,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    // add a new line
    await contains(`.o_list_button_add`).click();
    expect.verifySteps(["onchange"]);

    // we want to add a delay to simulate an onchange
    deferred = Promise.withResolvers();

    // write something in the field
    await contains(`[name=int_field] input`).edit("14", { confirm: false });
    expect(`[name=int_field] input`).toHaveValue("14");

    await contains(`.o_list_view`).click();
    // check that nothing changed before the onchange finished
    expect(`[name=int_field] input`).toHaveValue("14");
    expect.verifySteps(["onchange"]);

    // unlock onchange
    deferred.resolve();
    await animationFrame();

    // check the current line is added with the correct content
    expect(`.o_data_row [name=int_field]:eq(0)`).toHaveText("14");
    expect.verifySteps(["web_save"]);
});

test(`create a record with the correct context`, async () => {
    Foo._fields.text = fields.Text({ required: true });
    Foo._records = [];

    onRpc("web_save", ({ kwargs }) => {
        expect.step("web_save");
        const { context } = kwargs;
        expect(context.default_text).toBe("yop");
        expect(context.test).toBe(true);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="text"/>
            </list>
        `,
        context: {
            default_text: "yop",
            test: true,
        },
    });
    await contains(`.o_list_button_add`).click();
    await contains(`[name='foo'] input`).edit("blop", { confirm: false });
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_list_view`).click();
    expect(`.o_selected_row`).toHaveCount(0);
    expect(queryAllTexts`.o_data_row:eq(-1) .o_data_cell`).toEqual(["blop", "yop"]);
    expect.verifySteps(["web_save"]);
});

test(`create a record with the correct context in a group`, async () => {
    Foo._fields.text = fields.Text({ required: true });

    onRpc("web_save", ({ kwargs }) => {
        expect.step("web_save");
        const { context } = kwargs;
        expect(context.default_bar).toBe(true);
        expect(context.default_text).toBe("yop");
        expect(context.test).toBe(true);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="text"/>
            </list>
        `,
        groupBy: ["bar"],
        context: {
            default_text: "yop",
            test: true,
        },
    });
    await contains(`.o_group_name:eq(1)`).click();
    await contains(`.o_group_field_row_add a`).click();
    await contains(`[name='foo'] input`).edit("blop", { confirm: false });
    expect(`.o_selected_row`).toHaveCount(1);

    await contains(`.o_list_view`).click();
    expect(`.o_selected_row`).toHaveCount(0);
    expect(queryAllTexts`.o_data_row:eq(-1) .o_data_cell`).toEqual(["blop", "yop"]);
    expect.verifySteps(["web_save"]);
});

test(`classNames given to a field are set on the right field directly`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field class="d-flex align-items-center" name="int_field" widget="progressbar"/>
                <field class="d-none" name="bar"/>
            </list>
        `,
    });
    expect(`.o_field_cell:eq(2)`).not.toHaveClass("d-flex align-items-center", {
        message: "classnames are not set on the first cell",
    });
    expect(`.o_field_progressbar`).toHaveClass("d-flex align-items-center", {
        message: "classnames are set on the corresponding field div directly",
    });
    expect(`.o_field_cell:eq(3)`).toHaveClass("d-none", {
        message: "classnames are set on the second cell",
    });
});

test(`use a filter_domain in a list view`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="m2o"/></list>`,
        searchViewArch: `
            <search>
                <field name="m2o" filter_domain="[('m2o', 'child_of', raw_value)]"/>
            </search>
        `,
        context: {
            search_default_m2o: 1,
        },
    });
    expect(`.o_data_row`).toHaveCount(3);
});

test(`Formatted group operator`, async () => {
    Foo._records[0].qux = 0.4;
    Foo._records[1].qux = 0.2;
    Foo._records[2].qux = 0.01;
    Foo._records[3].qux = 0.48;
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="qux" widget="percentage"/></list>`,
        groupBy: ["bar"],
    });
    expect(`td.o_list_number:eq(0)`).toHaveText("48%");
    expect(`td.o_list_number:eq(1)`).toHaveText("61%");
});

test(`Formatted group operator with digit precision on the field definition`, async () => {
    Foo._fields.qux = fields.Float({ digits: [16, 3] });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="qux"/></list>`,
        groupBy: ["bar"],
    });
    expect(`td.o_list_number:eq(0)`).toHaveText("9.000");
    expect(`td.o_list_number:eq(1)`).toHaveText("10.400");
});

test(`list view does not crash when clicked button cell`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><button name="a" type="object" icon="directions_car"/></list>`,
    });
    expect(`.o_data_row:eq(0) td.o_list_button`).toHaveCount(1);
    await contains(`.o_data_row:eq(0) td.o_list_button`).click();
});

test.tags("desktop");
test(`group by going to next page then back to first`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list groups_limit="1"><field name="foo"/><field name="bar"/></list>`,
        groupBy: ["bar"],
    });
    expect([...getPagerValue(), getPagerLimit()]).toEqual([1, 2]);

    await pagerNext();
    expect([...getPagerValue(), getPagerLimit()]).toEqual([2, 2]);

    await pagerPrevious();
    expect([...getPagerValue(), getPagerLimit()]).toEqual([1, 2]);
});

test(`sort on a non sortable field with allow_order option`, async () => {
    Foo._records = [{ bar: true }, { bar: false }, { bar: true }];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="bar" options="{ 'allow_order': true }"/></list>`,
    });
    expect(queryAllProperties(`[name=bar] input`, "checked")).toEqual([true, false, true]);
    expect(`th[data-name=bar]`).toHaveClass("o_column_sortable");
    expect(`th[data-name=bar]`).not.toHaveClass("table-active");

    await contains(`th[data-name=bar]`).click();
    expect(queryAllProperties(`[name=bar] input`, "checked")).toEqual([false, true, true]);
    expect(`th[data-name=bar]`).toHaveClass("o_column_sortable");
    expect(`th[data-name=bar]`).toHaveClass("table-active");
    expect(`th[data-name=bar] i`).toHaveAttribute("data-icon", "arrow_upward");
});

test(`sort rows in a grouped list view`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="int_field"/></list>`,
        groupBy: ["bar"],
    });
    await contains(`.o_group_header:eq(1)`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["10", "9", "17"]);
    expect(`th[data-name=int_field]`).toHaveClass("o_column_sortable");

    await contains(`th[data-name=int_field]`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual(["9", "10", "17"]);
    expect(`th[data-name=int_field]`).toHaveClass("o_column_sortable");
    expect(`th[data-name=int_field] i`).toHaveAttribute("data-icon", "arrow_upward");
});

test.tags("desktop");
test(`have some records, then go to next page in pager then group by some field: at least one group should be visible`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list limit="2">
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
        searchViewArch: `
            <search>
                <filter name="group_by_bar" string="Bar" context="{ 'group_by': 'bar' }"/>
            </search>
        `,
    });
    expect(`tbody .o_data_row`).toHaveCount(2);
    expect(queryAllTexts(`tbody .o_data_row`)).toEqual(["yop", "blip"]);

    await toggleSearchBarMenu();
    await toggleMenuItem("Bar");
    expect(`tbody .o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`tbody .o_group_header`, { inline: true })).toEqual([
        "No 1 record",
        "Yes 3 records",
    ]);

    await removeFacet("Bar");
    expect(`tbody .o_data_row`).toHaveCount(2);
    expect(queryAllTexts(`tbody .o_data_row`)).toEqual(["yop", "blip"]);

    await pagerNext();
    expect(`tbody .o_data_row`).toHaveCount(2);
    expect(queryAllTexts(`tbody .o_data_row`)).toEqual(["gnap", "blip"]);

    await toggleSearchBarMenu();
    await toggleMenuItem("Bar");
    expect(`tbody .o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`tbody .o_group_header`, { inline: true })).toEqual([
        "No 1 record",
        "Yes 3 records",
    ]);
});

test(`optional field selection do not unselect current row`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="text" optional="hide"/>
                <field name="foo" optional="show"/>
                <field name="bar" optional="hide"/>
            </list>
        `,
    });
    await contains(`.o_list_button_add`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`div[name=foo] input`).toBeFocused();

    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    // input loses focus when we open dropdown but gets it back when an item is toggled.
    expect(`div[name=foo] input`).not.toBeFocused();

    await contains(`.o-dropdown--menu span.dropdown-item:eq(2) label`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`div[name=foo] input`).toBeFocused();
    expect(`.o_selected_row div[name=bar]`).toHaveCount(1);

    await contains(`.o-dropdown--menu span.dropdown-item:eq(0) label`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    // This below would be better if it still focused foo, but it is an acceptable tradeoff.
    expect(`div[name=text] textarea`).toBeFocused();
    expect(`.o_selected_row div[name=text]`).toHaveCount(1);
});

test(`view widgets are rendered in list view`, async () => {
    class TestWidget extends Component {
        static template = xml`<div class="test_widget" t-out="this.props.record.data.bar"/>`;
        props = useProps();
    }
    registry.category("view_widgets").add("test_widget", { component: TestWidget });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="bar" column_invisible="1"/>
                <widget name="test_widget"/>
            </list>
        `,
    });
    expect(`td .test_widget`).toHaveCount(4, {
        message: "there should be one widget (inside td) per record",
    });
    expect(queryAllTexts`.test_widget`).toEqual(["true", "true", "true", "false"]);
});

test(`view widget with options in list view`, async () => {
    class TestWidget extends Component {
        static template = xml`<div class="test_widget" t-out="this.props.x"/>`;
        props = useProps();
    }
    registry.category("view_widgets").add("test_widget", {
        component: TestWidget,
        extractProps: ({ options }) => ({
            x: options.x,
        }),
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <widget name="test_widget" options="{'x': 'y'}"/>
            </list>
        `,
    });
    expect(queryAllTexts`.test_widget`).toEqual(["y", "y", "y", "y"]);
});

test(`edit a record then select another record with a throw error when saving`, async () => {
    onRpc("web_save", () => {
        throw makeServerError({ message: "Can't write" });
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="foo"/></list>`,
    });
    await contains(`.o_data_cell:eq(1)`).click();
    await contains(`[name=foo] input`).edit("plop", { confirm: false });
    expect(`[name=foo] input`).toHaveCount(1);

    expect.errors(1);
    await contains(`.o_data_cell:eq(0)`).click();
    await animationFrame();
    expect.verifyErrors(["RPC_ERROR"]);
    expect(`.o_error_dialog`).toHaveCount(1);

    await contains(`.o_error_dialog .btn-primary.o-default-button`).click();
    expect(`.o_selected_row`).toHaveCount(1);
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
});

test(`no highlight of a (sortable) column without label`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_order="foo">
                <field name="foo" nolabel="1"/>
                <field name="bar"/>
            </list>
        `,
    });
    expect(`thead th[data-name=foo]`).toHaveCount(1);
    expect(`thead th[data-name=foo]`).not.toHaveClass("table-active");
});

test(`highlight of a (sortable) column with label`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_order="foo">
                <field name="foo"/>
            </list>
        `,
    });
    expect(`thead th[data-name=foo]`).toHaveCount(1);
    expect(`thead th[data-name=foo]`).toHaveClass("table-active");
});

test.tags("desktop");
test(`Search more in a many2one`, async () => {
    Bar._views = {
        list: `<list><field name="display_name"/></list>`,
    };

    patchWithCleanup(many2XAutocompleteProps, {
        searchLimit: t.number().optional(1),
    });

    onRpc("web_read", ({ args }) => expect.step(`web_read ${args[0]}`));
    onRpc("web_save", ({ args }) => expect.step(`web_save ${args[0]}`));

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="bottom"><field name="m2o"/></list>`,
    });
    expect(queryAllTexts`.o_data_row td[name=m2o]`).toEqual([
        "Value 1",
        "Value 2",
        "Value 1",
        "Value 1",
    ]);

    await contains(`.o_data_row:eq(0) td.o_list_many2one`).click();
    await selectFieldDropdownItem("m2o", "Search more...");
    expect.verifySteps([]);

    await contains(`.modal .o_data_row:eq(2) td[name=display_name]`).click();
    expect.verifySteps(["web_read 3"]);

    await contains(`.o_form_button_save`).click();
    expect(queryAllTexts`.o_data_row td[name=m2o]`).toEqual([
        "Value 3",
        "Value 2",
        "Value 1",
        "Value 1",
    ]);
    expect.verifySteps(["web_save 1"]);
});

test.tags("desktop");
test(`view's context is passed down as evalContext`, async () => {
    onRpc("web_name_search", ({ kwargs }) => {
        expect.step(`web_name_search`);
        expect(kwargs.domain).toEqual([["someField", "=", "some_value"]]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o" domain="[['someField', '=', context.get('default_global_key', 'nope')]]"/>
            </list>
        `,
        context: {
            default_global_key: "some_value",
        },
    });
    await contains(`.o_data_row:eq(0) td.o_list_many2one`).click();
    await contains(`.o_field_many2one_selection .o-autocomplete--input`).click();
    expect.verifySteps(["web_name_search"]);
});

test(`list view with default_group_by`, async () => {
    let readGroupCount = 0;
    onRpc("web_read_group", ({ kwargs }) => {
        readGroupCount++;
        expect.step(`web_read_group${readGroupCount}`);
        switch (readGroupCount) {
            case 1:
            case 3:
            case 4: {
                expect(kwargs.groupby).toEqual(["bar"]);
                break;
            }
            case 2: {
                expect(kwargs.groupby).toEqual(["m2m"]);
                break;
            }
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_group_by="bar">
                <field name="bar"/>
            </list>
        `,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '>', 1)]"/>
            </search>
        `,
    });
    expect(`.o_list_renderer table`).toHaveClass("o_list_table_grouped");
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_searchview_facet`).toHaveCount(1);
    expect(`.o_searchview_facet`).toHaveText("Bar");
    expect.verifySteps(["web_read_group1"]);

    await selectGroup("m2m");
    expect(`.o_group_header`).toHaveCount(4);
    expect(`.o_searchview_facet`).toHaveCount(1);
    expect(`.o_searchview_facet`).toHaveText("M2m");
    expect.verifySteps(["web_read_group2"]);

    await toggleMenuItem("M2m");
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_searchview_facet`).toHaveCount(1);
    expect(`.o_searchview_facet`).toHaveText("Bar");
    expect.verifySteps(["web_read_group3"]);

    await toggleMenuItem("My Filter");
    expect(`.o_searchview_facet`).toHaveCount(2);
    expect(queryAllTexts(`.o_searchview_facet`)).toEqual(["Bar", "My Filter"]);
    expect.verifySteps(["web_read_group4"]);
});

test(`list view with multi-fields default_group_by`, async () => {
    let readGroupCount = 0;
    onRpc("web_read_group", ({ kwargs }) => {
        readGroupCount++;
        expect.step(`web_read_group${readGroupCount}`);
        switch (readGroupCount) {
            case 1: {
                expect(kwargs.groupby).toEqual(["foo", "bar"]);
                break;
            }
            case 2: {
                expect(kwargs.groupby).toEqual(["bar"]);
                break;
            }
        }
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list default_group_by="foo,bar">
                <field name="bar"/>
            </list>
        `,
    });
    expect(`.o_list_renderer table`).toHaveClass("o_list_table_grouped");
    expect(`.o_group_header`).toHaveCount(3);
    expect(`.o_searchview_facet`).toHaveCount(1);
    expect(`.o_searchview_facet`).toHaveText("Foo\n>\nBar");
    expect.verifySteps(["web_read_group1"]);
    await contains(`.o_group_header`).click();
    expect(`.o_group_header`).toHaveCount(5);
    expect.verifySteps(["web_read_group2"]);
});

test.tags("desktop");
test(`ungrouped list, apply filter, decrease limit`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="4"><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '>', 1)]"/>
            </search>
        `,
    });
    expect(`.o_data_row`).toHaveCount(4);

    // apply the filter to trigger a reload of datapoints
    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");
    expect(`.o_data_row`).toHaveCount(3);

    // edit the pager with a smaller limit
    await contains(`.o_pager_value`).click();
    await contains(`.o_pager_value`).edit("1-2");
    expect(`.o_data_row`).toHaveCount(2);
});

test(`Properties: char`, async () => {
    const definition = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "CHAR" };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: "TEST" }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveText("Property char");
    expect(`.o_field_cell.o_char_cell`).toHaveCount(3);
    expect(`.o_field_cell.o_char_cell`).toHaveText("CHAR");

    await contains(`.o_field_cell.o_char_cell`).click();
    await contains(`.o_field_cell.o_char_cell input`).edit("TEST", { confirm: false });
    expect(`.o_field_cell.o_char_cell input`).toHaveValue("TEST");

    await contains(`[name='m2o']`).click();
    expect(`.o_field_cell.o_char_cell input`).toHaveValue("TEST");

    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_char_cell:eq(0)`).toHaveText("TEST");
    expect.verifySteps(["web_save"]);

    expect(
        `.o_list_renderer th[data-name='properties.property_char'] .o_list_sortable_icon`
    ).not.toHaveClass("d-none"); // sortable
});

test(`Properties: boolean`, async () => {
    const definition = {
        type: "boolean",
        name: "property_boolean",
        string: "Property boolean",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: true };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: false }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveText(
        "Property boolean"
    );
    expect(`.o_field_cell.o_boolean_cell`).toHaveCount(3);

    await contains(`.o_field_cell.o_boolean_cell`).click();
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_boolean_cell input:first`).not.toBeChecked();
    expect.verifySteps(["web_save"]);
});

test(`Properties: integer`, async () => {
    const definition = {
        type: "integer",
        name: "property_integer",
        string: "Property integer",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: 123 };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: 321 }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_integer']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_integer']`).toHaveText(
        "Property integer"
    );
    expect(`.o_field_cell.o_integer_cell`).toHaveCount(3);

    await contains(`.o_field_cell.o_integer_cell`).click();
    await contains(`.o_field_cell.o_integer_cell input`).edit(321, { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_integer_cell:eq(0)`).toHaveText("321");
    expect(`.o_list_footer .o_list_number`).toHaveText("567", {
        message:
            "First property is 321, second is zero because it has a different parent and the 2 others are 123 so the total should be 321 + 123 * 2 = 567",
    });
    expect.verifySteps(["web_save"]);
});

test(`Properties: float`, async () => {
    const definition = {
        type: "float",
        name: "property_float",
        string: "Property float",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: record.id === 4 ? false : 123.45 };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: 3.21 }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_float']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_float']`).toHaveText(
        "Property float"
    );
    expect(`.o_field_cell.o_float_cell`).toHaveCount(3);

    await contains(`.o_field_cell.o_float_cell`).click();
    await contains(`.o_field_cell.o_float_cell input`).edit(3.21, { confirm: false });
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_float_cell:eq(0)`).toHaveText("3.21");
    expect(`.o_list_footer .o_list_number`).toHaveText("126.66", {
        message:
            "First property is 3.21, second is zero because it has a different parent the other is 123.45 and the last one zero because it is false so the total should be 3.21 + 123.45 = 126.66",
    });
    expect.verifySteps(["web_save"]);
});

test(`Properties: date`, async () => {
    const definition = {
        type: "date",
        name: "property_date",
        string: "Property date",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "2022-12-12" };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: "2022-12-19" }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_date']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_date']`).toHaveText("Property date");
    expect(`.o_field_cell.o_date_cell`).toHaveCount(3);

    await contains(`.o_field_cell.o_date_cell`).click();
    await contains(`.o_field_date input`).click();
    await contains(getPickerCell("19")).click();
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_date_cell:eq(0)`).toHaveText("Dec 19, 2022");
    expect.verifySteps(["web_save"]);
});

test(`Properties: datetime`, async () => {
    mockTimeZone(0);

    const definition = {
        type: "datetime",
        name: "property_datetime",
        string: "Property datetime",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "2022-12-12 12:12:00" };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([
            [1],
            { properties: [{ ...definition, value: "2022-12-19 12:12:00" }] },
        ]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    if (isSmall()) {
        await click(".o_bottom_sheet_backdrop");
    }
    expect(`.o_list_renderer th[data-name='properties.property_datetime']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_datetime']`).toHaveText(
        "Property datetime"
    );
    expect(`.o_field_cell.o_datetime_cell`).toHaveCount(3);
    await contains(`.o_field_cell.o_datetime_cell`).click();

    //FIXME: The picker should open with a single click, but it currently requires two in JS.
    await runAllTimers();
    await contains(`.o_field_datetime .o_input`).click();

    await contains(getPickerCell("19")).click();
    if (isSmall()) {
        await click(".o_bottom_sheet_backdrop");
    }
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_datetime_cell:eq(0)`).toHaveText("Dec 19, 2022, 12:12 PM");
    expect.verifySteps(["web_save"]);
});

test(`Properties: selection`, async () => {
    const definition = {
        type: "selection",
        name: "property_selection",
        string: "Property selection",
        selection: [
            ["a", "A"],
            ["b", "B"],
            ["c", "C"],
        ],
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "b" };
        }
    }

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: "a" }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_selection']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_selection']`).toHaveText(
        "Property selection"
    );
    expect(`.o_field_cell.o_selection_cell`).toHaveCount(3);

    await contains(`.o_field_cell.o_selection_cell`).click();
    await editSelectMenu(".o_field_cell.o_selection_cell input", { value: "A" });
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_selection_cell:eq(0)`).toHaveText("A");
    expect.verifySteps(["web_save"]);
});

test(`Properties: tags`, async () => {
    const clickFieldDropdownItem = async (fieldName, itemContent, options) => {
        const dropdowns = queryAll(".o-autocomplete--dropdown-menu");
        if (!queryAll(`[name='${fieldName}'] .dropdown input[aria-expanded=true]`).length) {
            throw new Error(`No dropdown found for field ${fieldName}`);
        } else if (dropdowns.length > 1) {
            throw new Error(`Found ${dropdowns.length} dropdowns for field ${fieldName}`);
        }
        const dropdownItems = queryAll(buildSelector("li", options), { root: dropdowns[0] });
        const indexToClick = queryAllTexts(dropdownItems).indexOf(itemContent);
        if (indexToClick === -1) {
            throw new Error(`The element '${itemContent}' does not exist in the dropdown`);
        }
        await click(dropdownItems[indexToClick]);
        await animationFrame();
    };
    const definition = {
        type: "tags",
        name: "property_tags",
        string: "Property tags",
        tags: [
            ["a", "A", 1],
            ["b", "B", 2],
            ["c", "C", 3],
        ],
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: ["a", "c"] };
        }
    }

    let expectedValue = null;
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args).toEqual([[1], { properties: [{ ...definition, value: expectedValue }] }]);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_tags']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_tags']`).toHaveText("Property tags");
    expect(`.o_field_cell.o_property_tags_cell`).toHaveCount(3);

    await contains(`.o_field_cell.o_property_tags_cell`).click();
    await contains(`.o_field_cell.o_property_tags_cell .o_delete`).click();
    expectedValue = ["c"];
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_property_tags_cell:eq(0)`).toHaveText("C");
    expect.verifySteps(["web_save"]);

    await contains(`.o_field_cell.o_property_tags_cell`).click();
    await clickFieldDropdown(`properties.property_tags`);
    await clickFieldDropdownItem(`properties.property_tags`, "B");
    expectedValue = ["c", "b"];
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_property_tags_cell:eq(0)`).toHaveText("B\nC");
    expect.verifySteps(["web_save"]);
});

test(`Properties: many2one`, async () => {
    Currency._views = {
        kanban: `<kanban><templates><t t-name="card"><field name="name"/></t></templates></kanban>`,
    };
    const definition = {
        type: "many2one",
        name: "property_many2one",
        string: "Property many2one",
        comodel: "res.currency",
        domain: "[]",
    };
    Bar._records[0].definitions = [definition];

    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1].properties[0].value[0]).toBe(2);
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_many2one']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_many2one']`).toHaveText(
        "Property many2one"
    );
    expect(`.o_field_cell.o_many2one_cell`).toHaveCount(3);

    await selectMany2xItem(`properties.property_many2one`, "EUR");
    await contains(`.o_form_button_save`).click();
    expect(`.o_field_cell.o_many2one_cell:eq(0)`).toHaveText("EUR");
    expect.verifySteps(["web_save"]);
});

test(`Properties: many2many`, async () => {
    const definition = {
        type: "many2many",
        name: "property_many2many",
        string: "Property many2many",
        comodel: "res.currency",
        domain: "[]",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: [[1, "USD"]] };
        }
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type='checkbox']`).click();
    expect(`.o_list_renderer th[data-name='properties.property_many2many']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_many2many']`).toHaveText(
        "Property many2many"
    );
    expect(`.o_field_cell.o_many2many_tags_cell`).toHaveCount(3);
});

test(`multiple sources of properties definitions`, async () => {
    const definition0 = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    const definition1 = {
        type: "boolean",
        name: "property_boolean",
        string: "Property boolean",
    };
    Bar._records[0].definitions = [definition0];
    Bar._records[1].definitions = [definition1];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition0.name]: "0" };
        } else if (record.m2o === 2) {
            record.properties = { [definition1.name]: true };
        }
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown--menu input[type=checkbox]:eq(0)`).click();
    await contains(`.o-dropdown--menu input[type=checkbox]:eq(1)`).click();
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveCount(1);
    expect(`.o_field_cell.o_char_cell`).toHaveCount(3);
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveCount(1);
    expect(`.o_field_cell.o_boolean_cell`).toHaveCount(1);
});

test(`toggle properties`, async () => {
    const definition0 = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    const definition1 = {
        type: "separator",
        name: "property_separator",
        string: "Group 1",
    };
    const definition2 = {
        type: "boolean",
        name: "property_boolean",
        string: "Property boolean",
    };
    Bar._records[0].definitions = [definition0];
    Bar._records[1].definitions = [definition1, definition2];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition0.name]: "0" };
        } else if (record.m2o === 2) {
            record.properties = {
                [definition1.name]: false,
                [definition2.name]: true,
            };
        }
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    await contains(`.o_optional_columns_dropdown_toggle`).click();
    expect(`.o-dropdown--menu input[type='checkbox']`).toHaveCount(2);

    await contains(`.o-dropdown--menu input[type='checkbox']:eq(0)`).click();
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveCount(0);

    await contains(`.o-dropdown--menu input[type='checkbox']:eq(1)`).click();
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveCount(1);
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveCount(1);

    await contains(`.o-dropdown--menu input[type='checkbox']:eq(0)`).click();
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveCount(0);
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveCount(1);

    await contains(`.o-dropdown--menu input[type='checkbox']:eq(1)`).click();
    expect(`.o_list_renderer th[data-name='properties.property_char']`).toHaveCount(0);
    expect(`.o_list_renderer th[data-name='properties.property_boolean']`).toHaveCount(0);
});

test(`properties: optional show/hide (no config in local storage)`, async () => {
    const definition = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "0" };
        }
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    expect(`.o_list_table thead th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`.o_list_table thead th[data-name=m2o]`).toHaveCount(1);
    expect(`.o_list_table thead th.o_list_actions_header`).toHaveCount(1);
});

test(`properties: optional show/hide (config from local storage)`, async () => {
    const definition = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "0" };
        }
    }

    localStorage.setItem("optional_fields,foo,list,1,m2o,properties", "properties.property_char");

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
        viewId: 1,
    });
    expect(`.o_list_table thead th:not(.o_list_record_selector)`).toHaveCount(3);
    expect(`.o_list_table thead th[data-name=m2o]`).toHaveCount(1);
    expect(`.o_list_table thead th[data-name='properties.property_char']`).toHaveCount(1);
    expect(`.o_list_table thead th.o_list_actions_header`).toHaveCount(1);
});

test(`properties: optional show/hide (at reload, config from local storage)`, async () => {
    const definition = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: "0" };
        }
    }

    localStorage.setItem("optional_fields,foo,list,1,m2o,properties", "properties.property_char");

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
        viewId: 1,
        groupBy: ["m2o"],
    });

    // list is grouped, no record displayed
    expect(`.o_group_header`).toHaveCount(2);
    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_list_table thead th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`.o_list_table thead th[data-name=m2o]`).toHaveCount(1);

    await contains(`.o_group_header`).click(); // open group Value 1
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_list_table thead th:not(.o_list_record_selector)`).toHaveCount(3);
    expect(`.o_list_table thead th[data-name=m2o]`).toHaveCount(1);
    expect(`.o_list_table thead th[data-name='properties.property_char']`).toHaveCount(1);
    expect(`.o_list_table thead th.o_list_actions_header`).toHaveCount(1);
});

test(`reload properties definitions when domain change`, async () => {
    const definition0 = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition0];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition0.name]: "AA" };
        }
    }

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
        irFilters: [
            {
                context: "{}",
                domain: "[['id', '=', 1]]",
                id: 7,
                name: "only one",
                sort: "[]",
                user_ids: [2],
            },
        ],
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await toggleSearchBarMenu();
    await toggleMenuItem("only one");
    expect.verifySteps(["web_search_read"]);
});

test(`do not reload properties definitions when page change`, async () => {
    const definition0 = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition0];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition0.name]: "0" };
        }
    }

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom" limit="2">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);

    await pagerNext();
    expect.verifySteps(["web_search_read"]);
});

test(`load properties definitions only once when grouped`, async () => {
    const definition0 = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition0];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition0.name]: "0" };
        }
    }

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
        groupBy: ["m2o"],
    });
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_read_group",
        "has_group",
    ]);

    await contains(`.o_group_header`).click();
    expect.verifySteps(["web_search_read"]);
});

test(`Invisible Properties`, async () => {
    const definition = {
        type: "integer",
        name: "property_integer",
        string: "Property integer",
    };
    Bar._records[0].definitions = [definition];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition.name]: 123 };
        }
    }

    stepAllNetworkCalls();
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties" column_invisible="1"/>
            </list>
        `,
    });
    expect(`.o_optional_columns_dropdown_toggle`).toHaveCount(0);
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "web_search_read",
        "has_group",
    ]);
});

test(`header buttons in list view`, async () => {
    onRpc("/web/dataset/call_button/*", async (request) => {
        const { params } = await request.json();
        expect.step(params.method);
        return true;
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <header>
                    <button name="a" type="object" string="Confirm" confirm="Are you sure?"/>
                </header>
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
    });
    await clickRecordSelector();
    await clickControlPanelAction("a");
    expect(`.modal`).toHaveCount(1);
    expect(`.modal-body`).toHaveText("Are you sure?");

    await contains(`.modal footer button.btn-primary`).click();
    expect.verifySteps(["a"]);
});

test(`restore order from state when using default order`, async () => {
    defineActions([
        {
            id: 1,
            name: "Foo",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
        },
    ]);

    Foo._views = {
        list: `
            <list default_order="foo">
                <field name="foo"/>
                <field name="amount"/>
            </list>
        `,
        form: `
            <form>
                <field name="amount"/>
                <field name="foo"/>
            </form>
        `,
    };

    onRpc("web_search_read", ({ kwargs }) => expect.step(`order:${kwargs.order}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    await contains(`th[data-name=amount]`).click(); // order by amount
    await contains(`.o_data_row .o_data_cell`).click(); // switch to the form view
    await contains(`.breadcrumb-item, .o_back_button`).click(); // go back to the list view
    expect.verifySteps([
        "order:foo ASC", // initial list view
        "order:amount ASC, foo ASC", // order by amount
        "order:amount ASC, foo ASC", // go back to the list view, it should still be ordered by amount
    ]);
});

test(`x2many onchange, check result`, async () => {
    const deferred = Promise.withResolvers();
    Foo._onChanges = {
        m2m() {},
    };
    Bar._views = {
        list: `<list><field name="name"/></list>`,
        kanban: `<kanban><templates><t t-name="card"><field name="name"/></t></templates></kanban>`,
    };
    onRpc("onchange", async () => {
        expect.step("onchange");
        await deferred?.promise;
        return { value: { m2o: [3, "Value 3"] } };
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2m" widget="many2many_tags"/>
                <field name="m2o"/>
            </list>
        `,
    });
    expect(`.o_data_cell.o_many2many_tags_cell:eq(0)`).toHaveText("Value 1\nValue 2");
    expect(`.o_data_cell.o_list_many2one:eq(0)`).toHaveText("Value 1");

    await selectMany2xItem("m2m", "Value 3");
    expect.verifySteps(["onchange"]);

    await contains(`.o_form_button_save`).click();
    deferred.resolve();
    await animationFrame();
    expect(`.o_data_cell.o_many2many_tags_cell:eq(0)`).toHaveText("Value 1\nValue 2\nValue 3");
    expect(`.o_data_cell.o_list_many2one:eq(0)`).toHaveText("Value 3", {
        message: "onchange result should be applied",
    });
});

test.tags("desktop");
test(`list view: prevent record selection when editable list in edit mode`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });

    //  When we try to select new record in edit mode
    await contains(`.o_control_panel_main_buttons .o_list_button_add`).click();
    await contains(`.o_data_row .o_list_record_selector`).click();
    expect(`.o_data_row .o_list_record_selector input[type="checkbox"]`).not.toBeChecked();

    //  When we try to select all records in edit mode
    await contains(`th.o_list_record_selector.o_list_controller`).click();
    expect(`.o_list_controller input[type="checkbox"]`).not.toBeChecked();
});

test.tags("desktop");
test(`context keys not passed down the stack and not to fields`, async () => {
    defineActions([
        {
            id: 1,
            name: "Foo",
            res_model: "foo",
            views: [[false, "list"]],
            context: {
                list_view_ref: "foo_view_ref",
                search_default_bar: true,
            },
        },
    ]);

    Foo._views = {
        "list,foo_view_ref": `
            <list default_order="foo" editable="top">
                <field name="m2m" widget="many2many_tags"/>
            </list>
        `,
    };
    Bar._views = {
        list: `<list><field name="name"/></list>`,
    };

    Bar._records = [];
    for (let i = 1; i < 50; i++) {
        Bar._records.push({ id: i, name: `Value ${i}` });
    }

    onRpc(["foo", "bar"], "*", ({ model, method, kwargs }) => {
        expect.step({ model, method, context: kwargs.context });
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect.verifySteps([
        {
            model: "foo",
            method: "get_views",
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                list_view_ref: "foo_view_ref",
            },
        },
        {
            model: "foo",
            method: "web_search_read",
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
                list_view_ref: "foo_view_ref",
            },
        },
    ]);

    await contains(`.o_data_row .o_data_cell:eq(1)`).click();
    await contains(`.o_selected_row .o_field_many2many_tags input`).click();
    await runAllTimers();
    expect.verifySteps([
        {
            model: "bar",
            method: "web_name_search",
            context: { lang: "en", tz: "taht", uid: 7, allowed_company_ids: [1] },
        },
    ]);

    await contains(
        `.o-autocomplete--dropdown-menu .dropdown-item:contains(Search more...)`
    ).click();
    expect.verifySteps([
        {
            model: "bar",
            method: "get_views",
            context: { lang: "en", tz: "taht", uid: 7, allowed_company_ids: [1] },
        },
        {
            model: "bar",
            method: "web_search_read",
            context: {
                lang: "en",
                tz: "taht",
                uid: 7,
                allowed_company_ids: [1],
            },
        },
    ]);
    expect(`.modal`).toHaveCount(1);
    expect(`.modal .modal-header .modal-title`).toHaveText("Search: M2m");
});

test.tags("desktop");
test(`search nested many2one field with early option selection`, async () => {
    class Parent extends models.Model {
        foo = fields.One2many({ relation: "foo" });
    }
    defineModels([Parent]);

    const deferred = Promise.withResolvers();
    onRpc("web_name_search", () => deferred?.promise);

    await mountView({
        resModel: "parent",
        type: "form",
        arch: `
            <form>
                <field name="foo">
                    <list editable="bottom">
                        <field name="m2o"/>
                    </list>
                </field>
            </form>
        `,
    });
    await contains(`.o_field_x2many_list_row_add button`).click();

    await edit("alu", { confirm: false });
    await runAllTimers();

    await edit("alue", { confirm: false });
    await press("enter");
    await runAllTimers();

    deferred.resolve();
    await animationFrame();
    expect(`.o_field_widget input`).toBeFocused();
    expect(`.o_field_widget input`).toHaveValue("Value 1");
});

test(`monetary field display for rtl languages`, async () => {
    defineParams({ lang_parameters: { direction: "rtl" } });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="amount"/></list>`,
    });
    expect(`thead th:not(.o_list_record_selector):eq(1) .o_list_number_th`).toHaveCount(1, {
        message: "header cells of monetary fields should have o_list_number_th class",
    });
    expect(`thead th:not(.o_list_record_selector):eq(1)`).toHaveStyle(
        { "text-align": "right" },
        {
            message: "header cells of monetary fields should be right aligned",
        }
    );
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(1)`).toHaveStyle(
        { "text-align": "right" },
        {
            message: "Monetary cells should be right aligned",
        }
    );
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(1)`).toHaveStyle(
        { direction: "ltr" },
        {
            message: "Monetary cells should have ltr direction",
        }
    );
});

test(`Adding new record in list view with open form view button`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top" open_form_view="1"><field name="foo"/></list>`,
        selectRecord(resId, options) {
            expect.step(`switch to form - resId: ${resId} activeIds: ${options.activeIds}`);
        },
    });

    await contains(`.o_list_button_add`).click();
    expect(`td.o_list_record_open_form_view`).toHaveCount(5, {
        message: "button to open form view should be present on each row",
    });

    await contains(`.o_field_widget[name=foo] input`).edit("new", { confirm: false });
    await contains(`td.o_list_record_open_form_view`).click();
    expect.verifySteps(["switch to form - resId: 5 activeIds: 5,1,2,3,4"]);
});

test(`onchange should only be called once after pressing enter on a field`, async () => {
    Foo._onChanges.foo = (record) => {
        if (record.foo) {
            record.int_field = 1;
        }
    };

    onRpc("onchange", () => expect.step("onchange"));
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });
    await contains(`.o_data_cell`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("1", { confirm: "enter" });
    // There should only be one onchange call
    expect.verifySteps(["onchange"]);
});

test.tags("desktop");
test(`list: remove a record from sorted recordlist`, async () => {
    Foo._records = [{ id: 1, o2m: [1, 2, 3, 4, 5, 6] }];
    Bar._fields.name = fields.Char();
    Bar._fields.city = fields.Boolean({ default: false, sortable: false });
    Bar._records = [
        { id: 1, name: "a", city: true },
        { id: 2, name: "b" },
        { id: 3, name: "c" },
        { id: 4, name: "d" },
        { id: 5, name: "e" },
        { id: 6, name: "f", city: true },
    ];

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="o2m">
                        <list limit="2">
                            <field name="name" required="not city"/>
                            <field name="city"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });
    // 3 th (1 for delete button, 2 for columns)
    expect(`th`).toHaveCount(3, { message: "should have 2 columns and delete buttons" });
    expect(`tbody tr.o_data_row`).toHaveCount(2, { message: "should have 2 rows" });
    expect(`th.o_column_sortable`).toHaveCount(1, { message: "should have 1 sortable column" });
    expect(queryAllTexts`.o_data_cell[name="name"]`).toEqual(["a", "b"]);

    // sort by name desc
    await contains(`th.o_column_sortable[data-name=name]`).click();
    await contains(`th.o_column_sortable[data-name=name]`).click();
    expect(queryAllTexts`.o_data_cell[name="name"]`).toEqual(["f", "e"]);

    // remove second record
    await contains(`.o_list_record_remove:eq(1)`).click();
    expect(queryAllTexts`.o_data_cell[name="name"]`).toEqual(["f", "d"]);
    expect(`.o_list_view .o_pager_counter`).toHaveText("1-2 / 5");
});

test("Pass context when duplicating data in list view", async () => {
    onRpc("copy", ({ kwargs }) => {
        expect(kwargs.context.ctx_key).toBe("ctx_val");
        expect.step("copy");
    });
    await mountView({
        type: "list",
        resModel: "res.partner",
        actionMenus: {},
        arch: `
            <list>
                <field name="name" />
            </list>`,
        context: { ctx_key: "ctx_val" },
    });
    await clickRecordSelector();
    await toggleActionMenu();
    await toggleMenuItem("Duplicate");
    expect.verifySteps(["copy"]);
});

test(`properties do not disappear after domain change`, async () => {
    const definition0 = {
        type: "char",
        name: "property_char",
        string: "Property char",
    };
    Bar._records[0].definitions = [definition0];
    for (const record of Foo._records) {
        if (record.m2o === 1) {
            record.properties = { [definition0.name]: "AA" };
        }
    }

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="m2o"/>
                <field name="properties"/>
            </list>
        `,
        searchViewArch: `
            <search>
                <filter name="properties_filter" string="My filter" domain="[['properties.property_char', '=', 'AA']]"/>
                <group>
                    <!-- important -->
                    <filter name="properties_groupby" string="My groupby" context="{'group_by':'properties'}"/>
                </group>
            </search>
        `,
    });

    await contains(`.o_optional_columns_dropdown_toggle`).click();
    await contains(`.o-dropdown-item input[type="checkbox"]`).click();
    expect(`.o_list_renderer th[data-name="properties.property_char"]`).toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleMenuItem("My filter");
    expect(`.o_list_renderer th[data-name="properties.property_char"]`).toHaveCount(1);

    await toggleMenuItem("My filter");
    expect(`.o_list_renderer th[data-name="properties.property_char"]`).toHaveCount(1);
});

test.tags("desktop");
test("two pages, go page 2, record deleted meanwhile", async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="3">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });

    expect(".o_data_row").toHaveCount(3);
    expect(getPagerValue()).toEqual([1, 3]);
    expect(getPagerLimit()).toBe(4);

    MockServer.env["foo"].unlink(4);
    await pagerNext();
    expect(".o_data_row").toHaveCount(3);
    expect(getPagerValue()).toEqual([1, 3]);
    expect(getPagerLimit()).toBe(3);
});

test.tags("desktop");
test("two pages, go page 2, record deleted meanwhile (grouped case)", async () => {
    for (let i = 0; i < 4; i++) {
        Foo._records[i].bar = true;
    }
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["bar"],
        arch: `<list limit="3">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });

    expect(".o_group_header").toHaveCount(1);
    expect(".o_data_row").toHaveCount(0);

    await contains(".o_group_header").click();
    expect(".o_data_row").toHaveCount(3);
    expect(getPagerValue(queryFirst(".o_group_header"))).toEqual([1, 3]);
    expect(getPagerLimit(queryFirst(".o_group_header"))).toBe(4);

    MockServer.env["foo"].unlink(4);
    await pagerNext(queryFirst(".o_group_header"));
    expect(".o_data_row").toHaveCount(3);
    expect(".o_group_header .o_pager").toHaveCount(0);
});

test.tags("desktop");
test("select records range with shift click on several page", async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
        <list limit="3">
            <field name="foo"/>
            <field name="int_field"/>
        </list>`,
    });

    await contains(`.o_data_row .o_list_record_selector input:eq(0)`).click();
    expect(`.o_data_row:eq(0) .o_list_record_selector input`).toBeChecked();

    expect(`.o_selection_box .o_select_domain`).toHaveCount(0);
    expect(`.o_selection_box`).toHaveText("1\nselected");
    expect(`.o_data_row .o_list_record_selector input:checked`).toHaveCount(1);
    // click the pager next button
    await contains(".o_pager_next").click();
    // shift click the first record of the second page
    await contains(`.o_data_row .o_list_record_selector input`).click({ shiftKey: true });
    expect(`.o_selection_box`).toHaveText("1\nselected\n Select all 4");
});

test("open record, with invalid record in list", async () => {
    // in this scenario, the record is already invalid in db, so we should be allowed to
    // leave it
    Foo._records[0].foo = false;
    Foo._views = {
        form: `<form><field name="foo"/><field name="int_field"/></form>`,
        list: `<list><field name="foo" required="1"/><field name="int_field"/></list>`,
    };

    mockService("notification", {
        add() {
            throw new Error("should not display a notification");
        },
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "form"],
        ],
    });

    await contains(".o_data_cell").click();

    expect(".o_form_view").toHaveCount(1);
});

test("Open record in new tab on ctrl+click and middleclick", async () => {
    await mountView({
        type: "list",
        resModel: "res.partner",
        actionMenus: {},
        arch: `
            <list>
                <field name="name" />
            </list>`,
        selectRecord(resId, options) {
            expect.step(`open record - newWindow: ${options.newWindow}`);
        },
    });
    await contains(".o_data_cell").click({ ctrlKey: true });
    expect.verifySteps(["open record - newWindow: true"]);
    await middleClick(".o_data_cell");
    await animationFrame();
    expect.verifySteps(["open record - newWindow: true"]);
});

test("Open record in new tab on ctrl+click and middleclick for an editable list", async () => {
    await mountView({
        type: "list",
        resModel: "res.partner",
        actionMenus: {},
        arch: `
            <list editable="bottom" open_form_view="true">
                <field name="name" />
            </list>`,
        selectRecord(resId, options) {
            expect.step(`open record - newWindow: ${options.newWindow}`);
        },
    });
    await contains(".o_list_record_open_form_view").click({ ctrlKey: true });
    expect.verifySteps(["open record - newWindow: true"]);
    await middleClick(".o_list_record_open_form_view");
    await animationFrame();
    expect.verifySteps(["open record - newWindow: true"]);
});

test("middle click on New button opens a new record in a new window", async () => {
    await mountView({
        resModel: "res.partner",
        type: "list",
        arch: `
            <list>
                <field name="name" />
            </list>`,
        createRecord: (newWindow) => expect.step(`createRecord - newWindow: ${newWindow}`),
    });

    await contains(".o_list_button_add").click();
    expect.verifySteps(["createRecord - newWindow: false"]);

    await contains(".o_list_button_add").middleClick();
    expect.verifySteps(["createRecord - newWindow: true"]);
});

test("middle click on New button of an editable list opens a new record in a new window", async () => {
    await mountView({
        resModel: "res.partner",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="name" />
            </list>`,
        createRecord: (newWindow) => expect.step(`createRecord - newWindow: ${newWindow}`),
    });

    await contains(".o_list_button_add").middleClick();
    expect.verifySteps(["createRecord - newWindow: true"]);

    await contains(".o_list_button_add").click();
    expect(".o_selected_row").toHaveCount(1);
    expect.verifySteps([]);
});

test.tags("mobile");
test("selection is properly displayed (single page) on mobile", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
        loadActionMenus: true,
    });

    expect(".o_data_row").toHaveCount(4);
    expect(".o_selection_box").toHaveCount(0);
    expect(".o_control_panel [data-icon='search']").toHaveCount(1);

    // select a record
    await longPress(".o_data_row:nth-child(1)");
    expect(".o_selection_box").toHaveCount(1);
    expect(".o_selection_box .o_select_domain").toHaveCount(1);
    expect(".o_control_panel .o_cp_searchview").toHaveCount(0);
    expect(queryFirst(".o_selection_box")).toHaveText("1\nselected\nAll");

    // unselect a record
    await longPress(".o_data_row:nth-child(1)");
    expect(".o_selection_box .o_select_domain").toHaveCount(0);

    // select 2 records
    await longPress(".o_data_row:nth-child(1)");
    await longPress(".o_data_row:nth-child(2)");
    expect(queryFirst(".o_selection_box")).toHaveText("2\nselected\nAll");

    expect("div.o_control_panel .o_cp_action_menus").toHaveCount(1);

    await toggleActionMenu();
    expect(getMenuItemTexts()).toEqual(["Export", "Duplicate", "Delete"]);

    // unselect all
    await unselectAllRecords();
    expect(".o_selection_box").toHaveCount(0);
    expect(".o_control_panel [data-icon='search']").toHaveCount(1);
});

test.tags("mobile");
test("export button is properly hidden", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar"/>
            </list>
        `,
    });

    expect(".o_data_row").toHaveCount(4);
    expect(".o_list_export_xlsx").not.toHaveCount();
});

test.tags("mobile");
test("editable readonly list view is disabled", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo" />
            </list>
        `,
    });

    await contains(".o_data_row:nth-child(1)").click();
    await contains(".o_data_row:nth-child(1) .o_data_cell:nth-child(1)").click();
    expect(".o_selected_row .o_field_widget[name=foo]").toHaveCount(0, {
        message: "The listview should not contains an edit field",
    });
});

test.tags("mobile");
test("add custom field button not shown in mobile (with opt. col.)", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo" />
                <field name="bar" optional="hide" />
            </list>
        `,
    });
    expect("table .o_optional_columns_dropdown_toggle").toHaveCount(1);
    await contains("table .o_optional_columns_dropdown_toggle").click();
    expect(".dropdown-item").toHaveCount(1);
});

test.tags("mobile");
test("add custom field button not shown to non-system users (wo opt. col.)", async () => {
    patchWithCleanup(user, { isSystem: false });
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo" />
                <field name="bar" />
            </list>
        `,
    });

    expect("table .o_optional_columns_dropdown_toggle").toHaveCount(0);
});

test(`display 'None' for false group, when grouped by char field`, async () => {
    Foo._records[0].foo = false;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["foo"],
    });

    expect(`tbody tr:nth-child(3)`).toHaveText("None 1 record", { inline: true });
});

test(`display '0' for false group, when grouped by int field`, async () => {
    Foo._records[0].int_field = 0;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["int_field"],
    });

    expect(`tbody tr:nth-child(2)`).toHaveText("0 1 record", { inline: true });
});

test(`display the field's falsy_value_label for false group, if defined`, async () => {
    Foo._fields.foo.falsy_value_label = "I'm the false group";
    Foo._records[0].foo = false;

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        groupBy: ["foo"],
    });

    expect(`tbody tr:nth-child(3)`).toHaveText("I'm the false group 1 record", { inline: true });
});

test(`hide pager in the list view with sample data`, async () => {
    Foo._records = [];

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <field name="foo"/>
                <field name="bar"/>
                <field name="int_field"/>
            </list>
        `,
        noContentHelp: "click to add a partner",
    });

    expect(".o_content").toHaveClass("o_view_sample_data");
    expect(".o_cp_pager").not.toHaveCount();
});

test.tags("desktop");
test("list views make their control panel available directly", async () => {
    const def = Promise.withResolvers();
    onRpc("web_search_read", () => def?.promise);
    await mountView({
        arch: `<list><field name="foo"/></list>`,
        resModel: "foo",
        type: "list",
    });

    expect(".o_list_view").toHaveCount(1);
    expect(".o_list_view .o_control_panel .o_searchview").toHaveCount(1);
    expect(".o_list_view .o_list_renderer").toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(".o_list_view .o_list_renderer").toHaveCount(1);
    expect(".o_list_view .o_data_row").toHaveCount(4);
});

test.tags("desktop");
test("interact with search view while list is loading", async () => {
    onRpc("web_search_read", () => new Promise(() => {}));
    await mountView({
        arch: `<list><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter name="group_by_foo" domain="[]" string="GroupBy Foo" context="{ 'group_by': 'foo' }"/>
            </search>`,
        resModel: "foo",
        type: "list",
    });

    expect(".o_list_view").toHaveCount(1);
    expect(".o_list_view .o_control_panel .o_searchview").toHaveCount(1);
    expect(".o_list_view .o_list_renderer").toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("GroupBy Foo");
    expect(".o_list_view .o_list_renderer").toHaveCount(1);
    expect(".o_list_view .o_group_header").toHaveCount(3);
});

test("click on New while list is loading", async () => {
    onRpc("web_search_read", () => new Promise(() => {}));
    await mountView({
        arch: `<list><field name="foo"/></list>`,
        resModel: "foo",
        type: "list",
        createRecord: () => expect.step("create record"),
    });

    expect(".o_list_view").toHaveCount(1);
    expect(".o_list_view .o_control_panel").toHaveCount(1);
    expect(".o_list_view .o_list_renderer").toHaveCount(0);

    await contains(".o_list_button_add").click();
    expect.verifySteps(["create record"]);
});

test("click on New while list is loading (editable)", async () => {
    const def = Promise.withResolvers();
    onRpc("web_search_read", () => def?.promise);
    await mountView({
        arch: `<list editable="top"><field name="foo"/></list>`,
        resModel: "foo",
        type: "list",
        createRecord: () => expect.step("create record"),
    });

    expect(".o_list_view").toHaveCount(1);
    expect(".o_list_view .o_control_panel").toHaveCount(1);
    expect(".o_list_view .o_list_renderer").toHaveCount(0);

    await contains(".o_list_button_add").click();
    expect(".o_list_view").toHaveCount(1);
    expect(".o_list_view .o_list_renderer").toHaveCount(0);
    expect.verifySteps([]);

    def.resolve();
    await animationFrame();
    expect(".o_list_view .o_list_renderer").toHaveCount(1);
    expect(".o_list_view .o_data_row").toHaveCount(5);
    expect(".o_list_view .o_data_row:eq(0)").toHaveClass("o_selected_row");
});

test.tags("desktop");
test(`cell-level keyboard navigation in grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field"/>
                <field name="bar"/>
            </list>
        `,
        groupBy: ["bar"],
    });

    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header`).toHaveCount(2);

    // Expand the first and second group
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();
    expect(`.o_data_row`).toHaveCount(4);
    await contains(`table thead tr th:nth-child(2)`).click();

    //Navigate downward from the last cell of the first group
    await press("ArrowDown");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    // Move right to focus on the next cell in the same row
    await press("ArrowRight");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    //Ensure focus has moved to the same column in the second group
    await animationFrame();
    expect(`tbody tr:nth-child(4) td:nth-child(3)`).toBeFocused();

    //Move back up within the second group
    await press("ArrowUp");
    await animationFrame();

    //Verify that focus returns to the same column in the first group
    await press("ArrowUp");
    await animationFrame();
    expect(`tbody tr:nth-child(2) td:nth-child(3)`).toBeFocused();
});

test.tags("desktop");
test(`cell-level keyboard navigation in multiple grouped list`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="int_field"/>
                <field name="bar"/>
            </list>
        `,
        groupBy: ["bar", "foo"],
        noContentHelp: "<p>should not be displayed</p>",
    });

    expect(`.o_data_row`).toHaveCount(0);
    expect(`.o_group_header`).toHaveCount(2);

    // Expand the first and second group
    await contains(`.o_group_header:eq(0)`).click();
    await contains(`.o_group_header:eq(1)`).click();

    await contains(`table thead tr th:nth-child(2)`).click();
    //Navigate downward from the last cell of the sub group of first group
    await press("ArrowDown");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    // Move right to focus on the next cell in the same row
    await press("ArrowRight");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    await press("Enter");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    await press("Enter");
    await animationFrame();

    await press("ArrowDown");
    await animationFrame();

    await animationFrame();
    expect(`tbody tr:nth-child(6) td:nth-child(3)`).toBeFocused();

    await press("ArrowUp");
    await animationFrame();

    await press("ArrowUp");
    await animationFrame();

    await press("ArrowUp");
    await animationFrame();

    await animationFrame();
    expect(`tbody tr:nth-child(3) td:nth-child(3)`).toBeFocused();
});

test(`list with custom cog action that has a confirmation target="new" action`, async () => {
    const contextualAction = {
        id: 80,
        name: "Sort of confirmation dialog",
        res_model: "foo",
        context: "{}",
        views: [[false, "form"]],
        type: "ir.actions.act_window",
        target: "new",
    };
    Foo._toolbar = {
        action: [contextualAction],
        print: [],
    };
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
        search: `<search/>`,
        form: `
            <form>
                Are you sure blablabla
                <footer>
                    <button name="my_action" type="action" string="Do it"/>
                </footer>
            </form>`,
    };
    defineActions([
        {
            id: 1,
            name: "Foo",
            res_model: "foo",
            views: [[false, "list"]],
        },
        {
            id: 2,
            name: "Foo",
            res_model: "foo",
            views: [[false, "form"]],
            res_id: 1,
            xml_id: "my_action",
        },
        contextualAction,
    ]);

    stepAllNetworkCalls();
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(".o_list_view").toHaveCount(1);

    await selectAllRecords();
    await contains(`.o_cp_action_menus button[data-hotkey='u']`).click();
    await contains(`.o-dropdown-item:contains(Sort of confirmation dialog)`).click();
    expect(".o_dialog").toHaveCount(1);

    await contains(".o_dialog footer button:contains(Do it)").click();
    expect(".o_dialog").toHaveCount(0);
    expect(".o_form_view").toHaveCount(1);

    // should not reload the list view when confirming with Do it
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "/web/action/load",
        "get_views",
        "web_search_read",
        "has_group",
        "/web/action/load",
        "get_views",
        "onchange",
        "web_save",
        "/web/action/load",
        "get_views",
        "web_read",
    ]);
});

test(`cache web_search_read`, async () => {
    let searchReadDef;
    onRpc("web_search_read", () => searchReadDef?.promise);

    Foo._views = {
        "list,false": `<list><field name="foo"/></list>`,
        "form,false": `<form><field name="foo"/></form>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    await contains(`.o_data_row .o_data_cell`).click(); // Open the first record

    searchReadDef = Promise.withResolvers();
    await contains(`.breadcrumb-item a, .o_back_button`).click();

    // Cached values !
    expect(`tbody tr`).toHaveCount(4, { message: "should have 4 rows" });
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    // record 1 (yop) is removed
    // record 3 (gnap) is updated to gnap11
    // record 5 (plop) and record 6 (plop2) are added
    searchReadDef.resolve({
        length: 5,
        records: [
            {
                id: 2,
                foo: "blip",
            },
            {
                id: 3,
                foo: "gnap11",
            },
            {
                id: 4,
                foo: "blip",
            },
            {
                id: 5,
                foo: "plop",
            },
            {
                id: 6,
                foo: "plop2",
            },
        ],
    });

    await animationFrame();
    // Updated values !
    expect(`tbody tr`).toHaveCount(5);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["blip", "gnap11", "blip", "plop", "plop2"]);
});

test(`cache web_search_read (onUpdate called after another load)`, async () => {
    const searchReadDefs = [null, Promise.withResolvers(), Promise.withResolvers()];
    let webSearchReadCount = 0;
    onRpc("web_search_read", () => searchReadDefs[webSearchReadCount++]?.promise);

    Foo._views = {
        "list,false": `<list><field name="foo"/></list>`,
        "form,false": `<form><field name="foo"/></form>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_data_row`).toHaveCount(4);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    // create a record and go back to the list => will display data from the cache
    await contains(`.o_list_button_add`).click();
    await contains(`.o_field_widget[name=foo] input`).edit("new record");
    await contains(`.breadcrumb-item a, .o_back_button`).click();
    // cached values
    expect(`.o_data_row`).toHaveCount(4);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    // sort data
    await contains(".o_column_sortable").click();
    // still cached values
    expect(`.o_data_row`).toHaveCount(4);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    // resolve third web_search_read (with the orderby)
    searchReadDefs[2].resolve();
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["blip", "blip", "gnap", "new record", "yop"]);

    // resolve second web_search_read (without filter, when coming back to list) => must be ignored
    searchReadDefs[1].resolve();
    await animationFrame();
    expect(`.o_data_row`).toHaveCount(5);
    expect(queryAllTexts(`.o_list_char`)).toEqual(["blip", "blip", "gnap", "new record", "yop"]);
});

test(`cache web_read_group (no change)`, async () => {
    let def;
    onRpc("web_read_group", () => def?.promise);

    Foo._views = {
        "list,false": `<list default_group_by="bar"><field name="foo"/></list>`,
        "kanban,false": `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
        {
            id: 2,
            name: "Another action",
            res_model: "foo",
            views: [[false, "kanban"]],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "No 1 record",
        "Yes 3 records",
    ]);

    // execute another action to remove the list from the DOM
    await getService("action").doAction(2);
    expect(`.o_kanban_view`).toHaveCount(1);

    // execute again action 1, but web_read_group is delayed
    def = Promise.withResolvers();
    await getService("action").doAction(1);
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "No 1 record",
        "Yes 3 records",
    ]);

    // simulate the return of web_read_group => nothing should have changed
    def.resolve();
    await animationFrame();
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "No 1 record",
        "Yes 3 records",
    ]);
});

test(`cache web_read_group (change)`, async () => {
    let def;
    onRpc("web_read_group", () => def?.promise);

    Foo._views = {
        "list,false": `<list default_group_by="int_field"><field name="foo"/></list>`,
        "kanban,false": `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
        {
            id: 2,
            name: "Another action",
            res_model: "foo",
            views: [[false, "kanban"]],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(4);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "-4 1 record",
        "9 1 record",
        "10 1 record",
        "17 1 record",
    ]);

    // simulate the create of new records by someone else
    MockServer.env.foo.create([{ int_field: 44 }, { int_field: -4 }]);

    // execute another action to remove the list from the DOM
    await getService("action").doAction(2);
    expect(`.o_kanban_view`).toHaveCount(1);

    // execute again action 1, but web_read_group is delayed
    def = Promise.withResolvers();
    await getService("action").doAction(1);
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(4);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "-4 1 record",
        "9 1 record",
        "10 1 record",
        "17 1 record",
    ]);

    // simulate the return of web_read_group => the data should have been updated
    def.resolve();
    await animationFrame();
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(5);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "-4 2 records",
        "9 1 record",
        "10 1 record",
        "17 1 record",
        "44 1 record",
    ]);
});

test(`cache web_read_group (with sample data, no change)`, async () => {
    let def;
    onRpc("web_read_group", () => def?.promise);

    Foo._records = [];
    Foo._views = {
        "list,false": `<list sample="1" default_group_by="int_field"><field name="foo"/></list>`,
        "kanban,false": `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
        {
            id: 2,
            name: "Another action",
            res_model: "foo",
            views: [[false, "kanban"]],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_list_view .o_view_sample_data`).toHaveCount(1);

    // execute another action to remove the list from the DOM
    await getService("action").doAction(2);
    expect(`.o_kanban_view`).toHaveCount(1);

    // execute again action 1, but web_read_group is delayed
    def = Promise.withResolvers();
    await getService("action").doAction(1);
    expect(`.o_list_view .o_view_sample_data`).toHaveCount(1);

    // simulate the return of web_read_group => the sample data should still be displayed
    def.resolve();
    await animationFrame();
    expect(`.o_list_view .o_view_sample_data`).toHaveCount(1);
});

test(`cache web_read_group (with sample data, change)`, async () => {
    let def;
    onRpc("web_read_group", () => def?.promise);

    Foo._records = [];
    Foo._views = {
        "list,false": `<list sample="1" default_group_by="int_field"><field name="foo"/></list>`,
        "kanban,false": `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
        {
            id: 2,
            name: "Another action",
            res_model: "foo",
            views: [[false, "kanban"]],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_list_view .o_view_sample_data`).toHaveCount(1);

    // simulate the create of new records by someone else
    MockServer.env.foo.create([{ int_field: 44 }, { int_field: -4 }]);

    // execute another action to remove the list from the DOM
    await getService("action").doAction(2);
    expect(`.o_kanban_view`).toHaveCount(1);

    // execute again action 1, but web_read_group is delayed
    def = Promise.withResolvers();
    await getService("action").doAction(1);
    expect(`.o_list_view .o_view_sample_data`).toHaveCount(1);

    // simulate the return of web_read_group => the data should have been updated
    def.resolve();
    await animationFrame();
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(2);
    expect(queryAllTexts(`.o_group_header`, { inline: true })).toEqual([
        "-4 1 record",
        "44 1 record",
    ]);
});

test.tags("desktop");
test(`cache web_read_group (switch view, go back)`, async () => {
    // This test ensures that the params of the web_read_group don't change between the first load
    // and a reload, s.t. we reload does a cache hit
    let def;
    onRpc("web_read_group", () => {
        expect.step("web_read_group");
        return def?.promise;
    });

    Foo._views = {
        "list,false": `<list default_group_by="int_field"><field name="foo"/></list>`,
        "kanban,false": `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>`,
        "search,false": `<search/>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [
                [false, "list"],
                [false, "kanban"],
            ],
            search_view_id: [false, "search"],
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(4);
    expect.verifySteps(["web_read_group"]);

    await getService("action").switchView("kanban");
    expect(`.o_kanban_view`).toHaveCount(1);
    expect.verifySteps([]);

    // go back to list, but slow down the web_read_group
    def = Promise.withResolvers();
    await getService("action").switchView("list");
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(4);
    expect.verifySteps(["web_read_group"]);

    def.resolve();
    await animationFrame();
    expect(`.o_list_view`).toHaveCount(1);
    expect(`.o_group_header`).toHaveCount(4);
});

test(`cache web_read_group: do not send opening_info if not necessary`, async () => {
    // This test ensures that the params of the web_read_group aren't polluted by the opening_info
    // kwargs when successively toggling different filters
    expect.errors(2);
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("web_read_group", async () => {
        expect.step("web_read_group");
    });

    Foo._views = {
        "list,false": `<list default_group_by="int_field"><field name="foo"/></list>`,
        "search,false": `
            <search>
                <filter name="filter_1" string="First filter" domain="[('int_field', '>', 10)]"/>
                <filter name="filter_2" string="Second filter" domain="[('int_field', '>', 0)]"/>
            </search>`,
    };

    defineActions([
        {
            id: 1,
            name: "Partners Action",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
            context: {
                search_default_filter_1: true,
            },
        },
    ]);

    await mountWithCleanup(WebClient);
    // Populate the cache for action 1 with several filters
    await getService("action").doAction(1);
    expect(`.o_group_header`).toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleMenuItem("Second filter");
    expect(`.o_group_header`).toHaveCount(3);

    await removeFacet("First filter or Second filter");
    expect(`.o_group_header`).toHaveCount(4);

    expect.verifySteps(["web_read_group", "web_read_group", "web_read_group"]);

    // Switch offline and execute action 1 again (rely on the cache)
    await setOffline(true);
    await getService("action").doAction(1);
    expect(`.o_group_header`).toHaveCount(1);

    // Do not follow the same steps as earlier, directly remove the filter
    await contains(".o_searchview_facet [data-icon='close']").click();
    expect(`.o_group_header`).toHaveCount(4);

    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/web_read_group" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_read_group" couldn't be established`,
    ]);
    expect.verifySteps([
        "offline: /web/dataset/call_kw/foo/web_read_group",
        "offline: /web/dataset/call_kw/foo/web_read_group",
    ]);
});

test(`[Offline] cache web_search_read: browsing with pager online/offline`, async () => {
    expect.errors(2);
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));

    let searchReadDef;
    onRpc("web_search_read", () => {
        expect.step("web_search_read");
        return searchReadDef?.promise;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list limit="2"><field name="foo"/></list>`,
    });

    // put data in cache
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip"]); // page 1
    await contains(".o_pager_next").click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["gnap", "blip"]); // page 2
    expect.verifySteps(["web_search_read", "web_search_read"]);

    // simulate a slow network => do not use data from cache
    searchReadDef = Promise.withResolvers();
    await contains(".o_pager_next").click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["gnap", "blip"]); // still display page 2
    expect.verifySteps(["web_search_read"]);

    // unblock web_search_read rpc
    searchReadDef.resolve();
    await animationFrame();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip"]); // display page 1

    expect.verifyErrors([]);

    // switch offline => use data from cache
    await setOffline(true);

    await contains(".o_pager_next").click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["gnap", "blip"]); // page 1
    await contains(".o_pager_next").click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip"]); // page 2

    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
    ]);
    expect.verifySteps([
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "offline: /web/dataset/call_kw/foo/web_search_read",
    ]);
});

test(`[Offline] delete records`, async () => {
    onRpc("web_unlink", () => expect.step(`web_unlink`));
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
        search: `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(4, { message: "Checking initial number of records" });

    await setOffline(true);

    await clickRecordSelector(2); //select two records

    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    await toggleMenuItem("Delete"); // toggle delete action
    await contains(`.modal-footer .btn-danger`).click(); // confirm the delete action

    // The deleted records will be saved the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "ACTION 1",
        "2 Records",
        "Deleted",
        "",
    ]);

    expect.verifySteps(["offline: /web/dataset/call_kw/foo/web_unlink"]);

    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps(["web_unlink"]);
});

test(`[Offline] archiving records`, async () => {
    onRpc("action_archive", () => expect.step(`action_archive`));
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
        search: `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(4, { message: "Checking initial number of records" });

    await setOffline(true);

    await clickRecordSelector(2); //select two records

    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    await toggleMenuItem("Archive"); // toggle archive action
    await contains(`.modal-footer .btn-primary`).click(); // confirm the archive action

    // The deleted records will be saved the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "ACTION 1",
        "2 Records",
        "Archived",
        "",
    ]);

    expect.verifySteps(["offline: /web/dataset/call_kw/foo/action_archive"]);

    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps(["action_archive"]);
});

test(`[Offline] unarchiving records`, async () => {
    onRpc("action_unarchive", () => expect.step(`action_unarchive`));
    // add active field on foo model and make all records active
    Foo._fields.active = fields.Boolean({ default: true });
    Foo._views = {
        list: `<list><field name="foo"/></list>`,
        search: `<search/>`,
    };
    defineActions([
        {
            id: 1,
            name: "Action 1",
            res_model: "foo",
            views: [[false, "list"]],
            search_view_id: [false, "search"],
        },
    ]);

    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    // Check for the initial number of records
    expect(`.o_data_row`).toHaveCount(4, { message: "Checking initial number of records" });

    await setOffline(true);

    await clickRecordSelector(2); //select two records

    await contains(`div.o_control_panel .o_cp_action_menus .dropdown-toggle`).click(); // click on actions
    await toggleMenuItem("Unarchive"); // toggle archive action

    // The deleted records will be saved the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "ACTION 1",
        "2 Records",
        "Unarchived",
        "",
    ]);

    expect.verifySteps(["offline: /web/dataset/call_kw/foo/action_unarchive"]);

    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps(["action_unarchive"]);
});

test(`[Offline] cache web_search_read: enable filter online/offline`, async () => {
    expect.errors(2);
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));

    let searchReadDef;
    onRpc("web_search_read", () => {
        expect.step("web_search_read");
        return searchReadDef?.promise;
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/></list>`,
        searchViewArch: `
            <search>
                <filter string="My filter" name="my_filter" domain="[['foo', '=', 'blip']]"/>
            </search>`,
        config: { actionId: 234 },
    });

    // put data in cache
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);
    await toggleSearchBarMenu();
    await toggleMenuItem("My filter");
    expect(queryAllTexts(`.o_list_char`)).toEqual(["blip", "blip"]);
    expect.verifySteps(["web_search_read", "web_search_read"]);

    // simulate a slow network => do not use data from cache
    searchReadDef = Promise.withResolvers();
    await toggleMenuItem("My filter");
    expect(queryAllTexts(`.o_list_char`)).toEqual(["blip", "blip"]); // still display filtered records
    expect.verifySteps(["web_search_read"]);

    // unblock web_search_read rpc
    searchReadDef.resolve();
    await animationFrame();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    expect.verifyErrors([]);

    // switch offline => use data from cache
    await setOffline(true);

    expect(".o_offline_search_bar").toHaveCount(1);
    await contains(".o_offline_search_bar .o_searchview_input").click();
    expect(".o_search_bar_menu_offline .o-dropdown-item").toHaveCount(1);
    await contains(".o_search_bar_menu_offline .o-dropdown-item").click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["blip", "blip"]);
    await contains(".o_searchview_facet [data-icon='close']").click();
    expect(queryAllTexts(`.o_list_char`)).toEqual(["yop", "blip", "gnap", "blip"]);

    expect.verifyErrors([
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
        `Connection to "/web/dataset/call_kw/foo/web_search_read" couldn't be established`,
    ]);
    expect.verifySteps([
        "offline: /web/dataset/call_kw/foo/web_search_read",
        "offline: /web/dataset/call_kw/foo/web_search_read",
    ]);
});

test.tags("desktop");
test(`multi_edit: edit field with operator with localization`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="int_field"/>
                <field name="qux"/>
                <field name="amount"/>
                <field name="foo"/>
            </list>
        `,
    });
    await contains(`th .o-checkbox`).click();
    async function checkFieldValue(field, value, text) {
        await contains(`.o_data_cell[name=${field}]`).click();
        await edit(value, { confirm: "tab" });
        await waitFor(`.modal table [name=${field}]`);
        expect(`.modal table [name=${field}]`).toHaveText(text);
        expect(`.modal .alert`).toHaveCount(1);
        await contains(".modal footer button:contains(Discard)").click();
    }
    await checkFieldValue("int_field", "+=100", "Int field + 100");
    await checkFieldValue("int_field", "-=00100", "Int field - 100");
    await checkFieldValue("int_field", "/=100", "Int field / 100");
    await checkFieldValue("int_field", "*=100", "Int field * 100");
    patchWithCleanup(localization, { decimalPoint: ",", thousandsSep: "." });
    await checkFieldValue("qux", "*=1,5", "Qux * 1.5");
    await checkFieldValue("qux", "-=1,50000", "Qux - 1.5");
    await checkFieldValue("qux", "+=00001,50000", "Qux + 1.5");
    patchWithCleanup(localization, { decimalPoint: ".", thousandsSep: "@" });
    await checkFieldValue("amount", "/ = 1.4", "Amount / 1.4");
    await checkFieldValue("amount", "*=1.4", "Amount * 1.4");
    await checkFieldValue("amount", "- =1.4", "Amount - 1.4");
    await checkFieldValue("amount", "+= 1.4", "Amount + 1.4");
    await checkFieldValue("amount", "*=(1+0.4)", "Amount * 1.4");
    await checkFieldValue("amount", "-= 2*0.7", "Amount - 1.4");

    let field = "amount";
    await contains(`.o_data_cell[name=${field}]`).click();
    await edit("100", { confirm: "tab" });
    await waitFor(`.modal table [name=${field}]`);
    expect(`.modal table [name=${field}]`).toHaveText("100.00");
    expect(`.modal .alert`).toHaveCount(1);
    await contains(".modal footer button:contains(update)").click();
    expect(`table tr:eq(1) td[name=${field}]`).toHaveText("100.00");
    expect(`table tr:eq(2) td[name=${field}]`).toHaveText("100.00");
    expect(`table tr:eq(3) td[name=${field}]`).toHaveText("100.00");
    expect(`table tr:eq(4) td[name=${field}]`).toHaveText("100.00");

    field = "int_field";
    await contains(`.o_data_cell[name=${field}]`).click();
    await edit("*=2", { confirm: "tab" });
    await waitFor(`.modal table [name=${field}]`);
    expect(`.modal table [name=${field}]`).toHaveText("Int field * 2");
    expect(`.modal .alert`).toHaveCount(1);
    await contains(".modal footer button:contains(update)").click();
    expect(`table tr:eq(1) td[name=${field}]`).toHaveText("20");
    expect(`table tr:eq(2) td[name=${field}]`).toHaveText("18");
    expect(`table tr:eq(3) td[name=${field}]`).toHaveText("34");
    expect(`table tr:eq(4) td[name=${field}]`).toHaveText("-8");
});

test.tags("desktop");
test(`multi_edit: float_time field with operation`, async () => {
    // records have qux = 0.4, 13, -3, 9 (in hours)
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="qux" widget="float_time"/>
            </list>
        `,
    });
    await contains(`th .o-checkbox`).click();
    await contains(`.o_data_cell[name=qux]`).click();
    await edit("+=1h", { confirm: "tab" });
    await waitFor(`.modal table [name=qux]`);
    expect(`.modal table [name=qux]`).toHaveText("Qux + 1h");
    expect(`.modal .alert`).toHaveCount(1);
    await contains(".modal footer button:contains(update)").click();
    // each record is incremented individually, not overwritten with a single value
    expect(`table tr:eq(1) td[name=qux]`).toHaveText("1h 24m");
    expect(`table tr:eq(2) td[name=qux]`).toHaveText("14h");
    expect(`table tr:eq(3) td[name=qux]`).toHaveText("-2h");
    expect(`table tr:eq(4) td[name=qux]`).toHaveText("10h");
});

test.tags("desktop");
test(`list_view: leave edition when click on searchbar dropdown`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top"><field name="foo"/></list>`,
    });
    await contains(".o_data_cell").click();
    await contains(".o_data_cell input").edit("blabla", { confirm: false });
    await contains(".o_searchview_input").click();
    expect(`.o_data_cell:eq(0)`).toHaveText("blabla");
    expect(`.o_control_panel_breadcrumbs .o_list_button_add`).toHaveCount(1);
});

test.tags("desktop");
test(`basic open record with allowOpenAction`, async () => {
    mockService("action", {
        doActionButton(params) {
            const { name } = params;
            expect.step(`execute_action: ${name}`, params);
        },
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list action="test_action" type="object"><field name="foo"/></list>`,
        allowOpenAction: false,
    });
    await contains(".o_field_cell").click();
    expect.verifySteps([]);
});

test.tags("desktop");
test(`multi edition: many2many_tags add few tags in one time`, async () => {
    for (let i = 4; i <= 10; i++) {
        Bar._records.push({ id: i, name: "Value" + i });
    }
    Bar._views = {
        list: `<list><field name="name"/></list>`,
    };

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list multi_edit="1"><field name="m2m" widget="many2many_tags"/></list>`,
    });

    expect(`.o_list_record_selector input:enabled`).toHaveCount(5);

    // select two records and enter edit mode
    await contains(`.o_data_row:eq(0) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await contains(`.o_data_row:eq(0) .o_data_cell:eq(0)`).click();
    await contains(`.o_field_widget[name=m2m] input`).click();
    await contains(`.o-autocomplete--dropdown-item:contains(Search more...)`).click();
    expect(`.modal`).toHaveCount(1, { message: "should have open the modal" });

    await contains(`.modal .o_list_record_selector .o-checkbox`).click();
    await contains(`.modal button:contains(select):enabled`).click();
    expect(`.modal .modal-header:contains(confirmation)`).toHaveCount(1, {
        message: "should have open the confirmation modal",
    });
    expect(`.modal .o_field_many2many_tags .badge`).toHaveCount(8);
    expect(`.modal .o_field_many2many_tags .badge:eq(0)`).toHaveText("Value 3", {
        message: "should have display_name in badge",
    });
});

test.tags("desktop");
test("multi_edit: must work for copy/paster or operation", async () => {
    Foo._records[1].datetime = "1989-05-03 12:51:35";
    Foo._records[2].datetime = "1987-11-13 12:12:34";
    Foo._records[3].datetime = "2019-04-09 03:21:35";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="datetime"/>
            </list>
        `,
    });

    await contains(`.o_list_record_selector`).click();
    await contains(`.o_data_cell[name=datetime]`).click();
    await contains(`.o_data_cell[name=datetime] input`).click();
    await waitFor(`.o_datetime_picker`);
    await contains(`input[data-field=datetime]`).edit("+125d", { confirm: "tab" });
    expect(`tbody tr:eq(0) td[name=datetime]`).toHaveText("Jul 14, 11:30 AM");
    await contains(`.modal button:contains(update)`).click();
    expect(".modal").toHaveCount(0);
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "Jul 14, 11:30 AM",
        "blip",
        "Jul 14, 11:30 AM",
        "gnap",
        "Jul 14, 11:30 AM",
        "blip",
        "Jul 14, 11:30 AM",
    ]);
});

test.tags("mobile");
test("scroll position is restored when coming back to list view", async () => {
    Foo._views = {
        kanban: `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>`,
        list: `<list><field name="foo"/></list>`,
        search: `<search />`,
    };

    for (let i = 1; i < 30; i++) {
        Foo._records.push({ id: 100 + i, foo: `Record ${i}` });
    }

    let def;
    onRpc("web_search_read", () => def?.promise);
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "kanban"],
            [false, "list"],
        ],
    });

    expect(".o_kanban_view").toHaveCount(1);
    await getService("action").switchView("list");
    expect(".o_list_view").toHaveCount(1);

    // simulate a scroll in the list view
    queryOne(".o_list_view").scrollTop = 200;

    await getService("action").switchView("kanban");
    expect(".o_kanban_view").toHaveCount(1);

    // the list is "lazy", so it displays the control panel directly, and the renderer later with
    // the data => simulate this and check that the scroll position is correctly restored
    def = Promise.withResolvers();
    await getService("action").switchView("list");
    expect(".o_list_view").toHaveCount(1);
    expect(".o_list_renderer").toHaveCount(0);
    def.resolve();
    await animationFrame();
    expect(".o_list_renderer").toHaveCount(1);
    expect(".o_list_view").toHaveProperty("scrollTop", 200);
});

test(`groupby use odoomark`, async () => {
    patchWithCleanup(Foo.prototype, {
        _getFormattedDisplayName(record) {
            return `**${record.name}** \`tag\``;
        },
    });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list><field name="foo"/><field name="m2o"/></list>`,
        groupBy: ["m2o"],
    });

    expect(`.o_group_name`).toHaveCount(2);
    expect(`.o_group_name b`).toHaveCount(2);
    expect(`.o_group_name span.o_badge`).toHaveCount(2);
});

test.tags("desktop");
test(`multi edition: edit date with operation`, async () => {
    Foo._records[1].datetime = "2019-04-09 03:55:05";
    Foo._records[2].datetime = "1987-11-13 13:13:13";
    Foo._records[3].datetime = "2021-01-01 00:00:01";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list multi_edit="1">
                <field name="foo"/>
                <field name="datetime"/>
            </list>`,
    });

    const operations = [
        { op: "+=4w", text: "+ 4 weeks" },
        { op: "-=1w", text: "- 1 weeks" },
        { op: "+=1", text: "+ 1 days" },
        { op: "-=3", text: "- 3 days" },
        { op: "+=4m", text: "+ 4 months" },
        { op: "+=1m", text: "+ 1 months" },
        { op: "+=4y", text: "+ 4 years" },
        { op: "-=1y", text: "- 1 years" },
        { op: "+=199939S", text: "+ 199939 seconds" },
        { op: "+=0M", text: "+ 0 minutes" },
        { op: "-=9999999999999999999999999999M", text: "- 1e+28 minutes" },
        { op: "+=4H", text: "+ 4 hours" },
    ];

    async function checkOperation(operation) {
        await contains(`tr:eq(1) .o_data_cell[name=datetime]`).click();
        await contains(`tr:eq(1) .o_data_cell[name=datetime] input`).edit(operation.op);
        await waitFor(".modal");
        expect(`.modal .o_modal_changes [name=datetime]`).toHaveText(`Datetime ${operation.text}`);
        expect(`.modal .alert`).toHaveCount(1);
        await contains(`.modal-dialog button:contains(Discard)`).click();
    }

    await contains(`th .o-checkbox`).click();
    for (const operation of operations) {
        await checkOperation(operation);
    }

    await contains(`tr:eq(1) .o_data_cell[name=datetime]`).click();
    await contains(`tr:eq(1) .o_data_cell[name=datetime] input`).edit("-=4d");
    await animationFrame();
    expect(`.modal .alert`)
        .toHaveText(`Use the operators "+=", "-=" to update the current date by days (d), weeks (w), months (m), years (y), hours (H), minutes (M) and seconds (S).
For example, if the date is Mar 11 and you enter "+=2d", it will be updated to Mar 13.`);
    await contains(`.modal-dialog button:contains(update)`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "Dec 8, 2016, 11:55 AM",
        "blip",
        "Apr 5, 5:55 AM",
        "gnap",
        "Nov 9, 1987, 2:13 PM",
        "blip",
        "Dec 28, 2020, 1:00 AM",
    ]);
    await contains(`tr:eq(1) .o_data_cell[name=datetime]`).click();
    await contains(`tr:eq(1) .o_data_cell[name=datetime] input`).edit("+=4y");
    await animationFrame();
    await contains(`.modal-dialog button:contains(update)`).click();
    expect(queryAllTexts(`.o_data_cell`)).toEqual([
        "yop",
        "Dec 8, 2020, 11:55 AM",
        "blip",
        "Apr 5, 2023, 5:55 AM",
        "gnap",
        "Nov 9, 1991, 2:13 PM",
        "blip",
        "Dec 28, 2024, 1:00 AM",
    ]);
});

test(`custom button that creates record in list with sample data`, async () => {
    Foo._records = [];
    onRpc("custom_create", () => {
        MockServer.env.foo.create({ foo: "new record" });
        return false;
    });
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list sample="1">
                <header>
                    <button class="custom_create" type="object" name="custom_create" string="Custom create" display="always"/>
                </header>
                <field name="foo"/>
            </list>
        `,
    });
    expect(`.o_list_view .o_content`).toHaveClass("o_view_sample_data");

    if (isSmall()) {
        await contains(".o_control_panel_main_buttons .btn.dropdown-toggle").click();
    }
    await contains(".custom_create").click();
    expect(`.o_list_view .o_content`).not.toHaveClass("o_view_sample_data");
    expect(`.o_data_row`).toHaveCount(1);
});

test(`widget visibility with invisible attribute`, async () => {
    class TestWidget extends Component {
        static template = xml`<div class="test_widget">Widget Content</div>`;
    }
    registry.category("view_widgets").add("test_widget", { component: TestWidget });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <widget name="test_widget" invisible="foo == 'yop'"/>
            </list>
        `,
    });

    expect(`.o_data_row`).toHaveCount(4);
    expect(`.o_data_row .test_widget`).toHaveCount(3);
});

test(`widget column visibility with column_invisible attribute`, async () => {
    class TestWidget extends Component {
        static template = xml`<div class="test_widget">Widget Content</div>`;
    }
    registry.category("view_widgets").add("test_widget", { component: TestWidget });

    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar"/>
                <widget name="test_widget" column_invisible="1"/>
            </list>
        `,
    });
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`.o_data_row .test_widget`).toHaveCount(0);
});

test(`column tag: stacks multiple fields in a single cell`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`thead th:not(.o_list_record_selector):eq(1)`).toHaveText("Int field", {
        message: "The stacked cell uses the first field's label as header",
    });
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector)`).toHaveCount(2, {
        message: "Each row has 2 data cells",
    });
    expect(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    ).toHaveCount(2, { message: "Both sub-fields appear in the second cell" });
});

test(`column tag: empty value in a stacked cell`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="date"/>
                </column>
            </list>
        `,
    });

    // only the first record has a date
    const dates = queryAll(`tbody .o_column_group_field[data-field-name='date']`);
    expect(dates).toHaveLength(4);
    expect(dates[0]).toHaveText("Jan 25, 2017");
    expect(dates[1]).toHaveText("\u00a0", {
        raw: true,
        message: "an empty stacked value is rendered as a non-breaking space",
    });
    expect(queryRect(dates[1]).height).toBe(queryRect(dates[0]).height, {
        message: "an empty stacked value is as tall as a filled one, keeping stacks aligned",
    });
});

test(`column tag: uses string attribute as header label`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column string="Details">
                    <field name="int_field"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    expect(`thead th:not(.o_list_record_selector):eq(1)`).toHaveText("Details");
});

test(`column tag: numeric columns are right aligned`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <column name="stacked_amount">
                    <field name="amount"/>
                    <field name="qux"/>
                </column>
                <column>
                    <field name="foo"/>
                    <field name="bar"/>
                </column>
                <column>
                    <field name="date"/>
                    <field name="int_field"/>
                </column>
            </list>
        `,
    });

    expect(`thead th:not(.o_list_record_selector):eq(0)`).toHaveClass("o_list_number_th");
    expect(`thead th:not(.o_list_record_selector):eq(0) .o_list_number_th`).toHaveCount(1, {
        message: "header of a numeric stacked column should have o_list_number_th class",
    });
    expect(`thead th:not(.o_list_record_selector):eq(0) .o_list_number_th`).toHaveStyle(
        { "text-align": "right" },
        { message: "header label of a numeric stacked column should be right aligned" }
    );
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(0)`).toHaveClass("o_list_number");
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(0)`).toHaveStyle(
        { "text-align": "right" },
        { message: "cells of a numeric stacked column should be right aligned" }
    );

    expect(`thead th:not(.o_list_record_selector):eq(1) .o_list_number_th`).toHaveCount(0, {
        message: "header of a non numeric stacked column should not be right aligned",
    });
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(1)`).not.toHaveClass("o_list_number");

    expect(`thead th:not(.o_list_record_selector):eq(2) .o_list_number_th`).toHaveCount(0, {
        message: "a stacked column follows its first sub-field, not the ones below it",
    });
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector):eq(2)`).not.toHaveClass("o_list_number");
});

test(`column tag: aggregates of numeric columns are right aligned`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["bar"],
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" sum="Sum"/>
                    <field name="date"/>
                </column>
                <column>
                    <field name="bar"/>
                    <field name="qux" sum="Total"/>
                </column>
            </list>
        `,
    });

    expect(`.o_group_header:eq(0) td.o_list_number`).toHaveCount(1, {
        message: "group aggregate of a stacked column should be right aligned",
    });
    expect(`.o_group_header:eq(0) td.o_list_number`).toHaveText("-4");
    expect(`tfoot td.o_list_number`).toHaveCount(1, {
        message: "footer aggregate of a stacked column should be right aligned",
    });
    expect(`tfoot td.o_list_number`).toHaveText("32");

    expect(`.o_group_header:eq(0) td:last`).not.toHaveClass("o_list_number", {
        message: "the aggregate lines up with the values it aggregates",
    });
    expect(`tfoot td:last`).not.toHaveClass("o_list_number");
});

test(`column tag: column_invisible hides the entire stacked column`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column column_invisible="1">
                    <field name="int_field"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(1);
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector)`).toHaveCount(1);
});

test(`column tag: sub-field invisible hides only that sub-field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="bar" invisible="1"/>
                </column>
            </list>
        `,
    });

    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(2);
    // Only one sub-field is visible in each cell (bar is invisible)
    expect(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    ).toHaveCount(1);
});

test.tags("desktop");
test(`column tag: clicking column_group cell focuses first sub-field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="date"/>
                </column>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='int_field']`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row td[name='int_field'] [name='int_field'] input`).toBeFocused();

    // Re-clicking on the cell (not on a specific sub-field) keeps focus unchanged
    await contains(`.o_data_row:eq(0) td[name='int_field']`).click();
    expect(`.o_selected_row td[name='int_field'] [name='int_field'] input`).toBeFocused();
});

test.tags("desktop");
test(`column tag: clicking a specific sub-field focuses that sub-field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="date"/>
                    <field name="m2o" readonly="1"/>
                </column>
            </list>
        `,
    });

    // Click on the second sub-field of an unselected row
    await contains(`.o_data_row:eq(0) [data-field-name='date']`).click();
    expect(`.o_selected_row td[name='int_field'] [name='date'] button`).toBeFocused();

    // Re-clicking on the same sub-field keeps focus unchanged
    await contains(`.o_selected_row [data-field-name='date']`).click();
    expect(`.o_selected_row td[name='int_field'] [name='date'] input`).toBeFocused();

    // Clicking the first sub-field now moves focus to it
    await contains(`.o_selected_row [data-field-name='int_field']`).click();
    expect(`.o_selected_row td[name='int_field'] [name='int_field'] input`).toBeFocused();

    // Clicking a readonly sub-field falls back to the first editable one, as
    // its link must not take the focus
    await contains(`.o_selected_row [data-field-name='m2o']`).click();
    expect(`.o_selected_row td[name='int_field'] [name='int_field'] input`).toBeFocused();
});

test.tags("desktop");
test(`column tag: clicking a readonly column_group does not enter edit mode`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <column>
                    <field name="int_field" readonly="1"/>
                    <field name="date" readonly="1"/>
                </column>
                <field name="foo"/>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='int_field']`).click();
    expect(`.o_data_row:eq(0)`).not.toHaveClass("o_selected_row");
    expect(`.o_data_row:eq(0) td[name='int_field']`).toHaveClass("cursor-default");

    // Clicking an editable cell of the row enters edit mode
    await contains(`.o_data_row:eq(0) td[name='foo']`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();
});

test.tags("desktop");
test(`column tag: Tab/Shift+Tab navigation through column_group`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    // Tab from regular field → first sub-field of column_group
    await contains(`.o_data_row:first .o_data_cell[name='foo']`).click();
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row td[name='int_field'] [name='int_field'] input`).toBeFocused();

    // Tab from column_group (first sub-field) → last sub-field
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row td[name='int_field'] [name='bar'] input`).toBeFocused();

    // Tab from column_group (last column) → next row, first field
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(1)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();

    // Shift+Tab → previous row, last sub-field of column_group
    await press("shift+Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row td[name='int_field'] [name='bar'] input`).toBeFocused();
});

test(`column tag: optional attribute on sub-fields shows/hides individual sub-fields`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field"/>
                    <field name="date" optional="hide"/>
                </column>
            </list>
        `,
    });

    // Column is always shown; only the optional sub-field is hidden
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(3);
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector)`).toHaveCount(3);
    // Only int_field is visible inside the column group cell
    expect(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    ).toHaveCount(1);

    // Toggle date on via the optional columns dropdown
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    await contains(`.o-dropdown-item`).click();
    expect(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    ).toHaveCount(2);
});

test(`column tag: column is hidden when all its fields are optional and disabled`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" optional="show"/>
                    <field name="date" optional="hide"/>
                </column>
            </list>
        `,
    });

    // Disable int_field: no sub-field is left, so the whole column disappears
    await contains(`table .o_optional_columns .dropdown-toggle`).click();
    await contains(`.o-dropdown-item:eq(0)`).click();
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(2);
    expect(`tbody tr:eq(0) td:not(.o_list_record_selector)`).toHaveCount(2);

    // Enable date: the column is back, with date only
    await contains(`.o-dropdown-item:eq(1)`).click();
    expect(`thead th:not(.o_list_record_selector)`).toHaveCount(3);
    expect(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    ).toHaveCount(1);
});

test(`column tag: aggregate computed for first aggregatable stacked field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" sum="Sum"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32"]);
});

test(`column tag: aggregate uses first aggregatable field, skipping non-aggregatable`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="bar"/>
                    <field name="int_field" sum="Sum"/>
                </column>
            </list>
        `,
    });
    expect(queryAllTexts(`tfoot td`)).toEqual(["", "32"]);
});

test(`column tag: aggregate shown in grouped list header for stacked field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        groupBy: ["m2o"],
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" sum="Sum"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });
    expect(`.o_group_header:eq(0) td:eq(-1)`).toHaveText("23");
    expect(`.o_group_header:eq(1) td:eq(-1)`).toHaveText("9");
    expect(`tfoot td:eq(-1)`).toHaveText("32");
});

test(`column tag: class attribute is applied to sub-field wrapper`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" class="my_class"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    const groupFields = queryAll(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    );
    expect(groupFields[0]).toHaveClass("my_class");
    expect(groupFields[1]).not.toHaveClass("my_class");
});

test(`column tag: field decorations are applied to sub-field wrapper`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" decoration-danger="int_field > 5"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    expect(`tbody tr`).toHaveCount(4);
    expect(`tbody .o_column_group_field.text-danger`).toHaveCount(3, {
        message: "3 out of 4 values have the decoration since 4th row int is < 5",
    });
    expect(`tbody td.text-danger`).toHaveCount(0, {
        message: "the decoration is restricted to the sub-field, not the whole cell",
    });
    const firstRowGroupFields = queryAll(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    );
    expect(firstRowGroupFields[0]).toHaveClass("text-danger");
    expect(firstRowGroupFields[1]).not.toHaveClass("text-danger");
});

test(`column tag: class attribute combines with field decorations on sub-field wrapper`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list>
                <field name="foo"/>
                <column>
                    <field name="int_field" class="my_class" decoration-danger="int_field > 5"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    expect(`tbody .o_column_group_field.my_class`).toHaveCount(4, {
        message: "the class attribute is applied on every row",
    });
    expect(`tbody .o_column_group_field.my_class.text-danger`).toHaveCount(3, {
        message: "the decoration combines with the class attribute where its condition holds",
    });
    const firstRowGroupFields = queryAll(
        `tbody tr:eq(0) td:not(.o_list_record_selector):eq(1) .o_column_group_field`
    );
    expect(firstRowGroupFields[0]).toHaveClass("my_class text-danger");
    expect(firstRowGroupFields[1]).not.toHaveClass("my_class");
    expect(firstRowGroupFields[1]).not.toHaveClass("text-danger");
});

test.tags("desktop");
test(`column tag: required styling is applied to the required sub-field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="int_field"/>
                <column>
                    <field name="foo" required="1"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    // select from another cell, as :focus-within hides the styling
    await contains(`.o_data_row:eq(0) td[name='int_field']`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    const groupFields = queryAll(`.o_selected_row td[name='foo'] .o_column_group_field`);
    expect(groupFields[0]).toHaveClass("o_required_modifier");
    expect(groupFields[1]).not.toHaveClass("o_required_modifier");
    expect(groupFields[0]).toHaveStyle({ "border-bottom-width": "0px" });
    expect(`.o_selected_row td[name='foo']`).toHaveStyle({ "border-bottom-width": "0px" });
    // the cell stacks several fields, so the underline is carried by the input
    expect(`.o_selected_row .o_field_widget[name='foo'] .o_input`).toHaveStyle({
        "border-bottom-width": "1px",
    });
});

test.tags("desktop");
test(`column tag: invalid styling is applied to the invalid sub-field`, async () => {
    Foo._records[0].foo = "";
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="int_field"/>
                <column>
                    <field name="foo" required="1"/>
                    <field name="bar"/>
                </column>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='foo']`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    const groupFields = queryAll(`.o_selected_row td[name='foo'] .o_column_group_field`);
    expect(groupFields[0]).toHaveClass("o_invalid_cell");
    expect(groupFields[1]).not.toHaveClass("o_invalid_cell");
    expect(`.o_selected_row td.o_invalid_cell`).toHaveCount(0, {
        message: "a cell stacking several fields is not marked, only its sub-fields",
    });

    await contains(`.o_selected_row [name='foo'] input`).edit("abc");
    expect(`.o_selected_row .o_invalid_cell`).toHaveCount(0);
});

test.tags("desktop");
test(`column tag: readonly styling is applied to the readonly sub-field`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="date"/>
                <column>
                    <field name="int_field" readonly="1"/>
                    <field name="foo"/>
                </column>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='int_field']`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");

    const groupFields = queryAll(`.o_selected_row td[name='int_field'] .o_column_group_field`);
    expect(groupFields[0]).toHaveClass(["o_readonly_modifier", "text-muted"]);
    expect(groupFields[1]).not.toHaveClass("o_readonly_modifier");
    expect(groupFields[1]).not.toHaveClass("text-muted");
    expect(`.o_selected_row td.o_readonly_modifier`).toHaveCount(0, {
        message: "a cell stacking several fields is not marked, only its sub-fields",
    });
});

test.tags("desktop");
test(`column tag: a lone visible field is styled on the cell only`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="date"/>
                <column>
                    <field name="int_field" readonly="1" decoration-danger="1"/>
                    <field name="foo" invisible="1"/>
                </column>
            </list>
        `,
    });

    expect(`.o_data_row:eq(1) td[name='int_field']`).toHaveClass("text-danger");
    expect(`.o_data_row:eq(1) .o_column_group_field`).not.toHaveClass("text-danger");

    await contains(`.o_data_row:eq(0) td[name='date']`).click();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row td[name='int_field']`).toHaveClass([
        "o_readonly_modifier",
        "text-muted",
    ]);
    expect(`.o_selected_row td[name='int_field']`).not.toHaveClass("o_stacked_fields");
    expect(`.o_selected_row .o_column_group_field`).toHaveCount(1);
    expect(`.o_selected_row .o_column_group_field`).not.toHaveClass("o_readonly_modifier");
    expect(`.o_selected_row .o_column_group_field`).not.toHaveClass("text-muted");
});

test.tags("desktop");
test(`column tag: Tab navigation skips a column group only if all its fields are readonly`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <column>
                    <field name="m2o" readonly="1"/>
                    <field name="bar" readonly="1"/>
                </column>
                <column>
                    <field name="date" readonly="1"/>
                    <field name="int_field"/>
                </column>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='foo']`).click();
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();

    // the readonly many2one renders a tabable link
    await press("Tab");
    await animationFrame();
    expect(`.o_data_row:eq(0)`).toHaveClass("o_selected_row");
    expect(`.o_selected_row td[name='date'] [name='int_field'] input`).toBeFocused();
});

test.tags("desktop");
test(`column tag: Tab navigation skips a lone readonly many2one of a column group`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <column>
                    <field name="m2o" readonly="1"/>
                    <field name="bar" invisible="1"/>
                </column>
                <field name="int_field"/>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='foo']`).click();
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();

    // the readonly many2one renders a tabable link
    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row [name='int_field'] input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();
});

test.tags("desktop");
test(`column tag: Tab navigation ignores the readonly fields of a column group`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="int_field"/>
                <column>
                    <field name="m2o" readonly="1"/>
                    <field name="foo"/>
                    <field name="currency_id" readonly="1"/>
                </column>
                <field name="qux"/>
            </list>
        `,
    });

    await contains(`.o_data_row:eq(0) td[name='int_field']`).click();
    expect(`.o_selected_row [name='int_field'] input`).toBeFocused();

    // the link of the leading readonly many2one must not take the focus
    await press("Tab");
    await animationFrame();
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();

    // nor the one of the trailing readonly many2one, when coming back from the right
    await contains(`.o_selected_row td[name='qux']`).click();
    expect(`.o_selected_row [name='qux'] input`).toBeFocused();

    await press("shift+Tab");
    await animationFrame();
    expect(`.o_selected_row [name='foo'] input`).toBeFocused();
});

test(`x2many list: create control supports hotkey`, async () => {
    Foo._records[0].o2m = [1];

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <field name="o2m">
                        <list editable="bottom">
                            <control>
                                <create string="Add a line"/>
                                <create string="Add a note" data-hotkey="n"/>
                                <button type="object" name="custom_button" string="Catalog" data-hotkey="k"/>
                            </control>
                            <field name="name"/>
                        </list>
                    </field>
                </sheet>
            </form>
        `,
        resId: 1,
    });

    expect(queryAllTexts(`.o_field_x2many_list_row_add button`)).toEqual([
        "Add a line",
        "Add a note",
        "Catalog",
    ]);
    expect(`.o_field_x2many_list_row_add button:eq(0)`).not.toHaveAttribute("data-hotkey");
    expect(`.o_field_x2many_list_row_add button:eq(1)`).toHaveAttribute("data-hotkey", "n");
    expect(`.o_field_x2many_list_row_add button:eq(2)`).toHaveAttribute("data-hotkey", "k");
});

test.tags("desktop");
test(`select menu navigation with hot keys`, async () => {
    Bar._fields.stage = fields.Selection({
        selection: [
            ["aab", "aab"],
            ["aac", "aac"],
        ],
    });

    await mountView({
        resModel: "foo",
        type: "form",
        arch: `
            <form>
                <field name="o2m">
                    <list editable="top">
                        <field name="stage"/>
                    </list>
                </field>
            </form>
        `,
        resId: 1,
    });
    await contains(".o_field_x2many_list_row_add button").click();
    await contains(`.o_field_widget[name=o2m] .o_data_row [name=stage] input`).click();
    await press("Tab");
    await animationFrame();
    await press("Enter");
    await animationFrame();

    await contains(`.o_field_widget[name=o2m] .o_data_row [name=stage] input`).click();
    await press("ArrowUp");
    await animationFrame();
    await press("Enter");
    await animationFrame();

    await contains(`.o_form_button_save`).click();
    expect(queryAllTexts(`.o_field_x2many_list .o_data_row`)).toEqual(["aac", "aab"]);
});

test("save filter with list_optional_show, untoggle, and reapply", async () => {
    // Intercept the RPC call to prevent the missing 'ir.filters' model error
    onRpc("create_filter", () => [99]);

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar" optional="hide"/>
            </list>`,
    });
    expect("th[data-name='bar']").toHaveCount(0);

    await contains("table .o_optional_columns .dropdown-toggle").click();
    await contains(".o-dropdown--menu span.dropdown-item:eq(0)").click();

    expect("th[data-name='bar']").toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleSaveFavorite();
    await editFavoriteName("My favorite");
    await saveFavorite();

    await removeFacet("My favorite");

    await contains("table .o_optional_columns .dropdown-toggle").click();
    await contains(".o-dropdown--menu span.dropdown-item:eq(0)").click();

    expect("th[data-name='bar']").toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("My favorite");

    expect("th[data-name='bar']").toHaveCount(1);
});

test.tags("desktop");
test("apply a filter with list_optional_show property", async () => {
    // Use an in-memory store so getItem correctly returns what setItem saves
    patchWithCleanup(localStorage, {
        setItem(key, value) {
            super.setItem(key, String(value));
            if (key.startsWith("optional_fields")) {
                expect.step(`localStorage set: ${value}`);
            }
        },
    });

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar" optional="hide"/>
            </list>`,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[]" context="{'list_optional_show': ['bar']}"/>
            </search>`,
    });

    expect("th[data-name='bar']").toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");

    expect("th[data-name='bar']").toHaveCount(1);
    expect.verifySteps(["localStorage set: bar"]);

    await removeFacet("My Filter");

    expect("th[data-name='bar']").toHaveCount(1);
});

test.tags("desktop");
test("apply a filter with list_optional_show property containing an unknown field", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="bar" optional="hide"/>
            </list>`,
        searchViewArch: `
            <search>
                <filter name="my_filter" string="My Filter" domain="[]" context="{'list_optional_show': ['unknown_field', 'bar']}"/>
            </search>`,
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");
    await animationFrame();

    expect(".o_list_table").toHaveCount(1);
    expect("th[data-name='bar']").toHaveCount(1);
    expect("th[data-name='unknown_field']").toHaveCount(0);
});

test("editable list: text fields place cursor at the end, numeric fields auto-select content", async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="bottom">
                <field name="foo"/>
                <field name="int_field"/>
            </list>
        `,
    });

    await contains(`tbody .o_data_row:eq(0) .o_data_cell[name="foo"]`).click();

    let input = queryFirst(`.o_field_char[name="foo"] input`);
    expect(input).toBeFocused();

    expect(input.selectionStart).toBe(input.value.length);
    expect(input.selectionEnd).toBe(input.value.length);

    await contains(`tbody .o_data_row:eq(0) .o_data_cell[name="int_field"]`).click();

    input = queryFirst(`.o_field_integer[name="int_field"] input`);
    expect(input).toBeFocused();

    expect(input.selectionStart).toBe(0);
    expect(input.selectionEnd).toBe(input.value.length);
});

test(`optional columns toggle button is highlighted when a hidden field is invalid`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `
            <list editable="top">
                <field name="int_field"/>
                <field name="foo" required="1" optional="show"/>
            </list>
        `,
    });

    expect(`.o_invalid_optional_columns_button`).toHaveCount(0);

    await contains(`.o_data_row:eq(0) .o_data_cell[name=foo]`).click();
    await contains(`[name=foo] input`).edit("", { confirm: false });
    await contains(".o_form_button_save").click();
    expect(`.o_field_invalid`).toHaveCount(1);
    expect(`.o_invalid_optional_columns_button`).toHaveCount(0);
    await contains(`.o_optional_columns button`).click();
    await contains(`.o-dropdown--menu span.dropdown-item [name=foo]`).click();
    await animationFrame();
    expect(`.o_invalid_optional_columns_button`).toHaveCount(1);
    expect(`.o-dropdown--menu .o_invalid_dropdown_item`).toHaveCount(1);
});

test("should not crash in lists with groupby node and sample data", async () => {
    Foo._records = [];
    Bar._fields.bar_grouped = fields.Boolean({ default: false });

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list sample="1" default_group_by="m2o">
                <groupby name="m2o">
                    <field name="bar_grouped" invisible="1" />
                    <button type="object" name="group_btn" string="Do Something" invisible="bar_grouped"/>
                </groupby>
                <field name="foo"/>
                <field name="amount"/>
                <field name="properties"/>
            </list>`,
    });

    expect(queryAll(".o_group_header").length).toBeGreaterThan(0);
});

test("Empty Groups: filter out empty groups unless field has group_expand", async () => {
    Foo._fields.active = fields.Boolean({ default: true });
    Foo._fields.m2o = fields.Many2one({ relation: "bar", group_expand: true });

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2o"],
    });

    expect(".o_group_header").toHaveCount(2);

    await contains(".o_group_name:eq(1)").click();
    await clickRecordSelector(1);
    await contains("div.o_control_panel .o_cp_action_menus .dropdown-toggle").click();
    await toggleMenuItem("Archive");
    await contains(".modal-footer .btn-primary").click();

    expect(".o_group_header").toHaveCount(2);
});

test("Empty Groups: filter out empty groups", async () => {
    Foo._fields.active = fields.Boolean({ default: true });

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <field name="foo"/>
                <field name="m2o"/>
            </list>
        `,
        actionMenus: {},
        groupBy: ["m2o"],
    });

    expect(".o_group_header").toHaveCount(2);

    await contains(".o_group_name:eq(1)").click();
    await clickRecordSelector(1);
    await contains("div.o_control_panel .o_cp_action_menus .dropdown-toggle").click();
    await toggleMenuItem("Archive");
    await contains(".modal-footer .btn-primary").click();

    expect(".o_group_header").toHaveCount(1);
});

test("handles empty column node", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <column/>
                <field name="display_name" />
            </list>
        `,
    });
    expect(".o_list_view th:not(.o_list_record_selector)").toHaveCount(1);
});

test("handles column node with untolerrated content", async () => {
    await mountView({
        type: "list",
        resModel: "foo",
        arch: `
            <list>
                <column><button name="a" type="obj" string="button"/></column>
                <field name="display_name" />
            </list>
        `,
    });
    expect(".o_list_view th:not(.o_list_record_selector)").toHaveCount(1);
});

test.tags("desktop");
test(`list status indicator replaces save/discard buttons when not in dialog`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top">
            <field name="foo"/>
            <field name="int_field"/>
        </list>`,
    });

    // Enter edit mode
    await contains(`.o_data_row:eq(0) .o_data_cell:not(.o_readonly_modifier)`).click();
    expect(`.o_form_status_indicator`).toHaveCount(1);

    // The status indicator now handles the save/discard buttons
    expect(`.o_form_status_indicator .o_form_button_save`).toHaveCount(1);
    expect(`.o_form_status_indicator .o_form_button_cancel`).toHaveCount(1);
});

test.tags("desktop");
test(`list status indicator only displays its buttons when the edited record has changes`, async () => {
    await mountView({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top">
            <field name="foo"/>
            <field name="int_field"/>
        </list>`,
    });

    // Entering edit mode on an existing record does not display the buttons
    await contains(`.o_data_row:eq(0) .o_data_cell[name=foo]`).click();
    expect(`.o_form_status_indicator_buttons`).toHaveClass("invisible");

    // A pending change displays them, as soon as the input is dirty
    await contains(`.o_selected_row [name=foo] input`).edit("changed", { confirm: false });
    expect(`.o_form_status_indicator_buttons`).not.toHaveClass("invisible");

    // Saving hides them again
    await contains(`.o_form_status_indicator .o_form_button_save`).click();
    expect(`.o_form_status_indicator`).toHaveCount(0);

    // A new record displays them right away
    await contains(`.o_list_button_add`).click();
    expect(`.o_form_status_indicator_buttons`).not.toHaveClass("invisible");
});

test(`save/discard buttons remain standard when list is rendered in dialog`, async () => {
    await mountViewInDialog({
        resModel: "foo",
        type: "list",
        arch: `<list editable="top">
            <field name="foo"/>
            <field name="int_field"/>
        </list>`,
    });

    // Enter edit mode
    await contains(`.o_data_row:eq(0) .o_data_cell:not(.o_readonly_modifier)`).click();

    expect(`.o_form_status_indicator`).toHaveCount(0);
    expect(`.o_form_button_save`).toHaveCount(1);
    expect(`.o_form_button_cancel`).toHaveCount(1);
});
