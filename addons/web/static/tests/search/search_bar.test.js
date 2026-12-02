import { expect, test } from "@odoo/hoot";
import {
    advanceTime,
    clear,
    click,
    edit,
    hover,
    keyDown,
    pointerDown,
    press,
    queryAll,
    queryAllTexts,
    queryFirst,
    runAllTimers,
} from "@odoo/hoot-dom";
import { animationFrame, mockDate, mockTimeZone, mockTouch } from "@odoo/hoot-mock";
import { Component, useOnChange, useProps, xml } from "@odoo/owl";
import {
    SELECTORS,
    addNewRule,
    clickOnButtonDeleteNode,
    editValue,
    getCurrentOperator,
    getCurrentPath,
    getCurrentValue,
    label,
} from "@web/../tests/core/tree_editor/condition_tree_editor_test_helpers";
import {
    contains,
    defineActions,
    defineModels,
    defineWebModels,
    editFavoriteName,
    editSearch,
    fields,
    getFacetTexts,
    getService,
    models,
    mountWebClient,
    mountWithCleanup,
    mountWithSearch,
    onRpc,
    patchWithCleanup,
    removeFacet,
    saveFavorite,
    selectGroup,
    serverState,
    switchView,
    toggleMenuItem,
    toggleMenuItemOption,
    toggleSaveFavorite,
    toggleSearchBarMenu,
    validateSearch,
} from "@web/../tests/web_test_helpers";
import { cookie } from "@web/core/browser/cookie";
import { localization } from "@web/core/l10n/localization";
import { SearchBar, DROPDOWN_CLOSE_DELAY } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";

async function mountWithRelativeFilter(string, fieldName, option) {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="${string}" name="date_filter" date="${fieldName}"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem(string);
    await toggleMenuItemOption(string, option);
    return searchBar;
}

async function openDatePeriodMenu() {
    if (!queryAll(`.o_date_period_menu`).length) {
        await contains(`.o_searchview_facet .o_facet_values`).click();
    }
}

async function editDateRange(start, end) {
    await openDatePeriodMenu();
    await contains(`.o_date_period_edit`).click();
    await contains(`${SELECTORS.valueEditor} .o_datetime_input:first`).edit(start);
    await contains(`${SELECTORS.valueEditor} .o_datetime_input:last`).edit(end);
    await contains(`.modal footer button`).click();
}

class Partner extends models.Model {
    name = fields.Char();
    bar = fields.Many2one({ relation: "partner" });
    birthday = fields.Date();
    birth_datetime = fields.Datetime({ string: "Birth DateTime" });
    foo = fields.Char();
    bool = fields.Boolean();
    company = fields.Many2one({ relation: "partner" });
    properties = fields.Properties({
        definition_record: "bar",
        definition_record_field: "child_properties",
    });
    child_properties = fields.PropertiesDefinition();

    _records = [
        {
            id: 1,
            name: "First record",
            foo: "yop",
            bar: 2,
            bool: true,
            birthday: "1983-07-15",
            birth_datetime: "1983-07-15 01:00:00",
        },
        {
            id: 2,
            name: "Second record",
            foo: "blip",
            bar: 1,
            bool: false,
            birthday: "1982-06-04",
            birth_datetime: "1982-06-04 02:00:00",
            company: 1,
        },
        {
            id: 3,
            name: "Third record",
            foo: "gnap",
            bar: 1,
            bool: false,
            birthday: "1985-09-13",
            birth_datetime: "1985-09-13 03:00:00",
            company: 5,
        },
        {
            id: 4,
            name: "Fourth record",
            foo: "plop",
            bar: 2,
            bool: true,
            birthday: "1983-05-05",
            birth_datetime: "1983-05-05 04:00:00",
        },
        {
            id: 5,
            name: "Fifth record",
            foo: "zoup",
            bar: 2,
            bool: true,
            birthday: "1800-01-01",
            birth_datetime: "1800-01-01 05:00:00",
        },
    ];
    _views = {
        list: `<list><field name="foo"/></list>`,
        search: `
            <search>
                <field name="foo"/>
                <field name="birthday"/>
                <field name="birth_datetime"/>
                <field name="bar" context="{'bar': self}"/>
                <field name="company" domain="[('bool', '=', True)]"/>
                <filter string="Birthday" name="date_filter" date="birthday"/>
                <filter string="Birthday" name="date_group_by" context="{'group_by': 'birthday:day'}"/>
            </search>
        `,
        form: `
            <form>
                <field name="foo" />
                <field name="bool" />
            </form>
        `,
    };
}

defineModels([Partner]);

defineActions([
    {
        id: 1,
        name: "Partners Action",
        res_model: "partner",
        search_view_id: [false, "search"],
        views: [
            [false, "list"],
            [false, "form"],
        ],
    },
]);

test.tags("desktop");
test("basic rendering", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });
    expect(queryFirst`.o_searchview input`).toBeFocused();
});

test.tags("desktop");
test("navigation with facets", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"],
        searchViewId: false,
        context: { search_default_date_group_by: 1 },
    });

    expect(`.o_searchview .o_searchview_facet`).toHaveCount(1);
    expect(queryFirst`.o_searchview input`).toBeFocused();

    await keyDown("ArrowLeft"); // press left to focus the facet
    await animationFrame();
    expect(queryFirst`.o_searchview .o_searchview_facet`).toBeFocused();

    await keyDown("ArrowRight"); // press right to focus the input
    await animationFrame();
    expect(queryFirst`.o_searchview input`).toBeFocused();
});

test.tags("desktop");
test("Inner filter: facets are 'or' separated", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter string="Garf">
                    <filter string="Meow" name="meow" domain="[('garf', '=', 'meow')]"/>
                    <filter string="Woof" name="woof" domain="[('garf', '=', 'woof')]"/>
                </filter>
            </search>
        `,
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("Garf");
    await contains(`.o_item_option:eq(0)`).click();
    await contains(`.o_item_option:eq(1)`).click();
    expect(getFacetTexts().map((str) => str.replace(/\s+/g, " "))).toEqual(["Meow or Woof"]);
});

test.tags("desktop");
test("navigation with facets (2)", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"],
        searchViewId: false,
        context: {
            search_default_date_group_by: 1,
            search_default_foo: 1,
        },
    });

    expect(`.o_searchview .o_searchview_facet`).toHaveCount(2);
    expect(queryFirst`.o_searchview input`).toBeFocused();

    // press left to focus the rightmost facet
    await keyDown("ArrowLeft");
    await animationFrame();
    expect(queryFirst`.o_searchview .o_searchview_facet:nth-child(2)`).toBeFocused();

    // press left to focus the leftmost facet
    await keyDown("ArrowLeft");
    await animationFrame();
    expect(queryFirst`.o_searchview .o_searchview_facet:nth-child(1)`).toBeFocused();

    // press left to focus the input
    await keyDown("ArrowLeft");
    await animationFrame();
    expect(queryFirst`.o_searchview input`).toBeFocused();

    // press left to focus the leftmost facet
    await keyDown("ArrowRight");
    await animationFrame();
    expect(queryFirst`.o_searchview .o_searchview_facet:nth-child(1)`).toBeFocused();
});

test.tags("desktop");
test("navigation should move forward from search bar filter", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"],
        searchViewId: false,
        context: { search_default_date_group_by: 1 },
    });

    expect(`.o_searchview .o_searchview_facet`).toHaveCount(1);
    expect(queryFirst`.o_searchview input`).toBeFocused();

    // press tab to navigate forward to the toggler
    await keyDown("Tab");
    await animationFrame();
    expect(queryFirst`.o_searchview_dropdown_toggler`).toBeFocused();
});

test.tags("desktop");
test("navigation should move backward from search bar filter", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"],
        searchViewId: false,
        context: { search_default_date_group_by: 1 },
    });

    expect(`.o_searchview .o_searchview_facet`).toHaveCount(1);
    expect(queryFirst`.o_searchview input`).toBeFocused();

    // press shift+tab to navigate backward to the search icon button
    await keyDown("Shift");
    await press("Tab");
    await animationFrame();
    await press("Tab");
    await animationFrame();
    expect(queryFirst`.d-print-none.btn`).toBeFocused();
});

test.tags("mobile");
test("search input is focused when being toggled", async () => {
    class Parent extends Component {
        static template = xml`
            <div>
                <t t-component="this.searchBarToggler.component" t-props="this.searchBarToggler.props"/>
                <SearchBar toggler="this.searchBarToggler"/>
            </div>
        `;
        static components = { SearchBar };
        setup() {
            this.searchBarToggler = useSearchBarToggler();
        }
    }
    await mountWithSearch(Parent, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });
    expect(".o_searchview input").toHaveCount(0);
    await contains(`button [data-icon="search"]`).click();
    expect(".o_searchview input").toHaveCount(1);
    expect(queryFirst`.o_searchview input`).toBeFocused();
});

test.tags("mobile");
test("search bar is displayed by default when there are default facets", async () => {
    class Parent extends Component {
        static template = xml`
            <div>
                <t t-component="this.searchBarToggler.component" t-props="this.searchBarToggler.props"/>
                <SearchBar toggler="this.searchBarToggler"/>
            </div>
        `;
        static components = { SearchBar };
        setup() {
            this.searchBarToggler = useSearchBarToggler();
        }
    }
    await mountWithSearch(Parent, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"],
        searchViewId: false,
        context: { search_default_date_group_by: 1 },
    });
    expect(".o_searchview .o_searchview_facet").toHaveCount(1);
    expect(".o_searchview input").toHaveCount(1);
    await contains(`button [data-icon="search"]`).click();
    expect(".o_searchview input").toHaveCount(0);
});

test.tags("mobile");
test("search input is not focused when the search bar is displayed by default", async () => {
    mockTouch(true);
    class Parent extends Component {
        static template = xml`
            <div>
                <t t-component="this.searchBarToggler.component" t-props="this.searchBarToggler.props"/>
                <SearchBar toggler="this.searchBarToggler"/>
            </div>
        `;
        static components = { SearchBar };
        setup() {
            this.searchBarToggler = useSearchBarToggler();
        }
    }
    await mountWithSearch(Parent, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"],
        searchViewId: false,
        context: { search_default_date_group_by: 1 },
    });
    expect(".o_searchview input").toHaveCount(1);
    expect(".o_searchview input").not.toBeFocused();

    // closing and reopening the search bar focuses the input
    await contains(`button [data-icon="search"]`).click();
    expect(".o_searchview input").toHaveCount(0);
    await contains(`button [data-icon="search"]`).click();
    expect(".o_searchview input").toHaveCount(1);
    expect(".o_searchview input").toBeFocused();
});

test.tags("mobile");
test("search bar toggle state is kept when switching views", async () => {
    Partner._views.kanban = `
        <kanban>
            <templates>
                <t t-name="card"><field name="foo"/></t>
            </templates>
        </kanban>
    `;
    defineWebModels();
    await mountWebClient();
    await getService("action").doAction({
        res_model: "partner",
        type: "ir.actions.act_window",
        views: [
            [false, "list"],
            [false, "kanban"],
        ],
    });
    expect(".o_list_view").toHaveCount(1);
    expect(".o_searchview input").toHaveCount(0);

    await contains(`button:not(.o_searchview button) [data-icon="search"]`).click();
    expect(".o_searchview input").toHaveCount(1);

    await switchView("kanban");
    expect(".o_kanban_view").toHaveCount(1);
    expect(".o_searchview input").toHaveCount(1);

    await contains(`button:not(.o_searchview button) [data-icon="search"]`).click();
    expect(".o_searchview input").toHaveCount(0);

    await switchView("list");
    expect(".o_list_view").toHaveCount(1);
    expect(".o_searchview input").toHaveCount(0);
});

test.tags("desktop");
test("search input is not focused on larger touch devices", async () => {
    mockTouch(true);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });
    expect(".o_searchview input").toHaveCount(1);
    expect(".o_searchview input").not.toBeFocused();
});

test("search date and datetime fields. Support of timezones", async () => {
    mockTimeZone(6);

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    // Date case
    await editSearch("07/15/1983");
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("Enter");
    await animationFrame();
    expect(getFacetTexts().map((str) => str.replace(/\s+/g, " "))).toEqual(["Birthday 07/15/1983"]);
    expect(searchBar.env.searchModel.domain).toEqual([["birthday", "=", "1983-07-15"]]);

    // Close Facet
    await click(`.o_searchview_facet .o_facet_remove`);
    await animationFrame();

    // DateTime case
    await editSearch("07/15/1983 00:00:00");
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("Enter");
    await animationFrame();
    expect(getFacetTexts().map((str) => str.replace(/\s+/g, " "))).toEqual([
        "Birth DateTime 07/15/1983 00:00:00",
    ]);
    expect(searchBar.env.searchModel.domain).toEqual([
        ["birth_datetime", "=", "1983-07-14 18:00:00"],
    ]);
});

test("autocomplete menu clickout interactions", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: /* xml */ `
            <search>
                <field name="bar"/>
                <field name="birthday"/>
                <field name="birth_datetime"/>
                <field name="foo"/>
                <field name="bool"/>
            </search>
        `,
    });

    // Create an input outside of the search panel to simulate another input outside of the search panel
    await mountWithCleanup(/* xml */ `<input id="foo"/>`);

    expect(`.o_searchview_autocomplete`).toHaveCount(0);

    await editSearch("Hello there");
    expect(`.o_searchview input`).toHaveValue("Hello there");
    expect(`.o_searchview_autocomplete`).toHaveCount(1);

    await keyDown("Escape");
    await animationFrame();
    expect(`.o_searchview input`).toHaveValue("");
    expect(`.o_searchview_autocomplete`).toHaveCount(0);

    await editSearch("General Kenobi");
    expect(`.o_searchview input`).toHaveValue("General Kenobi");
    expect(`.o_searchview_autocomplete`).toHaveCount(1);

    await click(`input#foo`);
    await animationFrame();
    await runAllTimers();
    expect(`.o_searchview input`).toHaveValue("");
    expect(`.o_searchview_autocomplete`).toHaveCount(0);
    expect("input#foo").toBeFocused();
});

test("select an autocomplete field", async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await editSearch("a");
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(4);

    await keyDown("Enter");
    await animationFrame();
    expect(`.o_searchview_input_container .o_facet_values`).toHaveText("a");
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "a"]]);
});

test("select an autocomplete field with `context` key", async () => {
    let updateCount = 0;
    class TestComponent extends Component {
        static template = xml`<SearchBar/>`;
        static components = { SearchBar };
        props = useProps();
        setup() {
            useOnChange(
                () => [this.props.domain],
                () => updateCount++,
                { initialRun: false }
            );
        }
    }

    const searchBar = await mountWithSearch(TestComponent, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    // 'r' key to filter on bar "First Record"
    await editSearch("record");
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowRight");
    await animationFrame();
    await runAllTimers();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("Enter");
    await animationFrame();
    expect(getFacetTexts().map((str) => str.replace(/\s+/g, " "))).toEqual(["Bar First record"]);
    expect(updateCount).toBe(1);
    expect(searchBar.env.searchModel.domain).toEqual([["bar", "=", 1]]);
    expect(searchBar.env.searchModel.context.bar).toEqual([1]);

    // 'r' key to filter on bar "Second Record"
    await editSearch("record");
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowRight");
    await animationFrame();
    await runAllTimers();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("Enter");
    await animationFrame();
    expect(getFacetTexts().map((str) => str.replace(/\s+/g, " "))).toEqual([
        "Bar First record or Second record",
    ]);
    expect(updateCount).toBe(2);
    expect(searchBar.env.searchModel.domain).toEqual(["|", ["bar", "=", 1], ["bar", "=", 2]]);
    expect(searchBar.env.searchModel.context.bar).toEqual([1, 2]);
});

test.tags("desktop");
test("no search text triggers a reload", async () => {
    let updateCount = 0;
    class TestComponent extends Component {
        static template = xml`<SearchBar/>`;
        static components = { SearchBar };
        props = useProps();
        setup() {
            useOnChange(
                () => [this.props.domain],
                () => updateCount++,
                { initialRun: false }
            );
        }
    }

    await mountWithSearch(TestComponent, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });
    await keyDown("Enter");
    await animationFrame();
    expect(`.o_searchview_facet_label`).toHaveCount(0);
    expect(updateCount).toBe(1);
});

test("search on enter/icon click is debounced", async () => {
    let updateCount = 0;
    class TestComponent extends Component {
        static template = xml`<SearchBar/>`;
        static components = { SearchBar };
        props = useProps();
        setup() {
            useOnChange(
                () => [this.props.domain],
                () => updateCount++,
                { initialRun: false }
            );
        }
    }

    await mountWithSearch(TestComponent, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await keyDown("Enter");
    expect(updateCount).toBe(1);
    await keyDown("Enter");
    expect(updateCount).toBe(1);
    await click(".o_searchview button");
    expect(updateCount).toBe(1);

    await advanceTime(500);

    await click(".o_searchview button");
    expect(updateCount).toBe(2);
    await queryFirst(".o_searchview_input").focus();
    await keyDown("Enter");
    expect(updateCount).toBe(2);

    await advanceTime(500);

    await keyDown("Enter");
    expect(updateCount).toBe(3);
});

test("selecting (no result) triggers a search bar rendering", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar"/>
            </search>
        `,
    });

    await editSearch("hello there");

    // 'a' key to filter nothing on bar
    await keyDown("ArrowRight");
    await animationFrame();
    await runAllTimers();
    await keyDown("ArrowDown");
    await animationFrame();
    expect(`.o_searchview_autocomplete .focus`).toHaveText("(no result)");

    await keyDown("Enter");
    await animationFrame();
    expect(`.o_searchview_facet_label`).toHaveCount(0);
    expect(`.o_searchview input`).toHaveValue("");
});

test("update suggested filters in autocomplete menu with Japanese IME", async () => {
    // The goal here is to simulate as many events happening during an IME
    // assisted composition session as possible. Some of these events are
    // not handled but are triggered to ensure they do not interfere.
    const TEST = "TEST";
    const TEST_JP = "テスト";

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await click(".o_searchview input");

    // Simulate typing "TEST" on search view.
    await edit(TEST, { composition: true });
    await animationFrame();
    expect(`.o_searchview_autocomplete`).toHaveCount(1);
    expect(`.o_searchview_autocomplete .o-dropdown-item:first`).toHaveText(
        `Search Foo for: ${TEST}`
    );

    // Simulate soft-selection of another suggestion from IME through keyboard navigation.
    await edit(TEST_JP, { composition: true });
    await animationFrame();
    expect(`.o_searchview_autocomplete .o-dropdown-item:first`).toHaveText(
        `Search Foo for: ${TEST_JP}`
    );

    // Simulate selection on suggestion item "TEST" from IME.
    await edit(TEST, { composition: true });
    await animationFrame();
    expect(`.o_searchview_autocomplete`).toHaveCount(1);
    expect(queryFirst`.o_searchview_autocomplete .o-dropdown-item`).toHaveText(
        `Search Foo for: ${TEST}`
    );
});

test("intermediate Backspace events from iOS Korean IME shouldn't close autocomplete", async () => {
    // This test simulates the behavior of the iOS Korean IME during composition.
    // On iOS, `isComposing` is not set, but the IME sends a Backspace before
    // rewriting the composing syllable. Our component (SearchBar) must handle
    // this without closing the autocomplete dropdown.

    // Typing 'ㄱ' followed by 'ㅏ' produces the precomposed syllable '가'.
    const COMPOSED_SYLLABLE = "가";

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await click(".o_searchview input");

    // User types the initial consonant 'ㄱ'
    await press("ㄱ");

    // Wait search autocomplete
    await animationFrame();

    // User types the second character 'ㅏ'
    // iOS sends Backspace to remove previous char and inserts the precomposed syllable
    await press("Backspace");
    await press("가");

    // Autocomplete should remain open even after composition with backspace.
    await animationFrame();
    await advanceTime(DROPDOWN_CLOSE_DELAY);
    await animationFrame();
    expect(queryFirst`.o_searchview input`).toHaveValue(COMPOSED_SYLLABLE);
    expect(`.o_searchview_autocomplete .o-dropdown-item:first`).toHaveText(
        `Search Foo for: ${COMPOSED_SYLLABLE}`
    );
});

test("open search view autocomplete on paste value using mouse", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    // Simulate paste text through the mouse.
    await navigator.clipboard.writeText("ABC");
    await pointerDown(".o_searchview input");
    await press(["ctrl", "v"]);
    await animationFrame();
    expect(`.o_searchview_autocomplete`).toHaveCount(1);
});

test("select autocompleted many2one", async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="foo"/>
                <field name="birthday"/>
                <field name="birth_datetime"/>
                <field name="bar" operator="child_of"/>
            </search>
        `,
    });
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("rec");
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-last-child(2)").click();
    expect(searchBar.env.searchModel.domain).toEqual([["bar", "child_of", "rec"]]);

    await removeFacet("Bar rec");
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("rec");
    await contains(".o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item.o_indent").click();
    expect(searchBar.env.searchModel.domain).toEqual([["bar", "child_of", 1]]);
});

test(`"null" as autocomplete value`, async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("null");
    expect(`.o_searchview_autocomplete .focus`).toHaveText("Search Foo for: null");

    await contains(".o_searchview_autocomplete .o-dropdown-item.focus a").click();
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "null"]]);
});

test("autocompletion with a boolean field", async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bool"/>
            </search>
        `,
    });
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("y");
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(2);
    expect(`.o_searchview_autocomplete .o-dropdown-item:nth-last-child(2)`).toHaveText(
        "Search Bool for: Yes"
    );

    // select "Yes"
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-last-child(2)").click();
    expect(searchBar.env.searchModel.domain).toEqual([["bool", "=", true]]);

    await removeFacet("Bool Yes");
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("No");
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(2);
    expect(`.o_searchview_autocomplete .o-dropdown-item:nth-last-child(2)`).toHaveText(
        "Search Bool for: No"
    );

    // select "No"
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-last-child(2)").click();
    expect(searchBar.env.searchModel.domain).toEqual([["bool", "=", false]]);
});

test("autocompletion with a selection field", async () => {
    Partner._fields.selection_field = fields.Selection({
        string: "Selection Field",
        selection: [
            ["abc", "ABC"],
            ["aef", "AEF"],
            ["ghi", "GHI"],
        ],
    });
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="selection_field"/>
            </search>
        `,
    });
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("a");
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(2);
    expect(`.o_searchview_autocomplete .o-dropdown-item:first`).toHaveText(
        "Search Selection Field for: a"
    );
    // expand results
    await contains(".o_searchview_autocomplete .o-dropdown-item:first").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(4);
    expect(`.o_searchview_autocomplete .o-dropdown-item:eq(1)`).toHaveText("ABC");
    expect(`.o_searchview_autocomplete .o-dropdown-item:eq(2)`).toHaveText("AEF");
    // select "AEF"
    await contains(`.o_searchview_autocomplete .o-dropdown-item:eq(2)`).click();
    expect(searchBar.env.searchModel.domain).toEqual([["selection_field", "=", "aef"]]);

    await removeFacet("Selection Field AEF");
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("h");
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(2);
    expect(`.o_searchview_autocomplete .o-dropdown-item:first`).toHaveText(
        "Search Selection Field for: h"
    );
    // expand results
    await contains(".o_searchview_autocomplete .o-dropdown-item:first").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(3);
    expect(`.o_searchview_autocomplete .o-dropdown-item:eq(1)`).toHaveText("GHI");

    // select "GHI"
    await contains(`.o_searchview_autocomplete .o-dropdown-item:eq(1)`).click();
    expect(searchBar.env.searchModel.domain).toEqual([["selection_field", "=", "ghi"]]);
});

test("the search value is trimmed to remove unnecessary spaces", async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="foo" filter_domain="[('foo', 'ilike', self)]"/>
            </search>
        `,
    });
    await editSearch("bar");
    await validateSearch();
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "bar"]]);

    await removeFacet("Foo bar");
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("   bar ");
    await validateSearch();
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "bar"]]);
});

test("reference fields are supported in search view", async () => {
    Partner._fields.ref = fields.Reference({ selection: [["partner", "Partner"]] });

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="ref"/>
            </search>
        `,
    });
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("ref");
    await validateSearch();
    expect(searchBar.env.searchModel.domain).toEqual([["ref", "ilike", "ref"]]);

    await removeFacet("Ref ref");
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("ref002");
    await validateSearch();
    expect(searchBar.env.searchModel.domain).toEqual([["ref", "ilike", "ref002"]]);
});

test("expand an asynchronous menu and change the selected item with the mouse during expansion", async () => {
    const def = Promise.withResolvers();
    onRpc("name_search", () => def.promise);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" operator="child_of"/>
            </search>
        `,
    });
    await editSearch("rec");
    await contains(`.o_expand`).click();
    await contains(`.o_searchview_autocomplete .o-dropdown-item:first-child`).hover();
    expect(`.o_searchview_autocomplete .o-dropdown-item.o_indent`).toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(`.o_searchview_autocomplete .o-dropdown-item.o_indent`).toHaveCount(5);
});

test("expand an asynchronous menu and change the selected item with the arrow during expansion", async () => {
    const def = Promise.withResolvers();
    onRpc("name_search", () => def.promise);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" operator="child_of"/>
            </search>
        `,
    });
    await editSearch("rec");
    await contains(".o_expand").click();
    await keyDown("ArrowDown");
    await animationFrame();
    expect(`.o_searchview_autocomplete .o-dropdown-item.o_indent`).toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(`.o_searchview_autocomplete .o-dropdown-item.o_indent`).toHaveCount(5);
});

test("checks that an arrowDown always selects an item", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" operator="child_of"/>
            </search>
        `,
    });
    await editSearch("rec");
    await contains(".o_expand").click();
    await hover(`.o_searchview_autocomplete .o-dropdown-item.o_indent:last`);
    await contains(".o_expand").click();
    await keyDown("ArrowDown");
    expect(".o_searchview_autocomplete .focus").toHaveCount(1);
});

test("checks that an arrowUp always selects an item", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" operator="child_of"/>
            </search>
        `,
    });
    await editSearch("rec");
    await contains(".o_expand").click();
    await hover(`.o_searchview_autocomplete .o-dropdown-item.o_indent:last`);
    await contains(".o_expand").click();
    await keyDown("ArrowUp");
    expect(".o_searchview_autocomplete .focus").toHaveCount(1);
});

test("many2one_reference fields are supported in search view", async () => {
    Partner._fields.res_id = fields.Many2oneReference({
        string: "Resource ID",
        model_field: "res_model",
    });
    Partner._fields.res_model = fields.Char();

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: /*xml*/ `
            <search>
                <field name="foo" />
                <field name="res_id" />
            </search>
        `,
    });

    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("12");
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Foo for: 12",
        "Search Resource ID for: 12",
        "Custom Filter...",
    ]);

    await keyDown("ArrowDown");
    await validateSearch();
    expect(searchBar.env.searchModel.domain).toEqual([["res_id", "=", 12]]);

    await removeFacet("Resource ID 12");
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await editSearch("abc");
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Foo for: abc",
        "Custom Filter...",
    ]);

    await validateSearch();
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "abc"]]);
});

test("check kwargs of a rpc call with a domain", async () => {
    onRpc("name_search", (params) => {
        expect(params).toMatchObject({
            model: "partner",
            method: "name_search",
            args: [],
            kwargs: {
                domain: [["bool", "=", true]],
                limit: 8 + 1,
                name: "F",
            },
        });
    });

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await editSearch("F");
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(4);

    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowRight");
    await animationFrame();
    await runAllTimers();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("ArrowDown");
    await animationFrame();
    await keyDown("Enter");
    await animationFrame();
    expect(searchBar.env.searchModel.domain).toEqual([["company", "=", 5]]);
});

test("should wait label promises for many2one search defaults", async () => {
    const def = Promise.withResolvers();
    onRpc("read", () => def.promise);

    mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        context: { search_default_company: 1 },
    });
    await animationFrame();
    expect(`.o_cp_searchview`).toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(`.o_cp_searchview`).toHaveCount(1);
    expect(getFacetTexts()[0].replace("\n", "")).toBe("CompanyFirst record");
});

test("should wait label promises for many2many search defaults", async () => {
    Partner._fields.m2m = fields.Many2many({ relation: "partner" });
    const def = Promise.withResolvers();
    onRpc("read", () => def.promise);

    mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="m2m"/>
            </search>
        `,
        context: { search_default_m2m: [1, 2] },
    });
    await animationFrame();
    expect(`.o_cp_searchview`).toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(`.o_cp_searchview`).toHaveCount(1);
    expect(getFacetTexts()[0].replace("\n", "")).toBe("M2mFirst record or Second record");
});

test("globalContext keys in name_search", async () => {
    onRpc("name_search", ({ kwargs }) => {
        expect.step("name_search");
        expect(kwargs.context.specialKey).toBe("ABCD");
    });

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="company"/>
            </search>
        `,
        context: { specialKey: "ABCD" },
    });
    await editSearch("F");
    await keyDown("ArrowRight");
    await animationFrame();
    expect.verifySteps(["name_search"]);
});

test("search a property", async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        if (kwargs.specification.display_name && kwargs.specification.child_properties) {
            const definition1 = [
                {
                    type: "many2one",
                    string: "My Partner",
                    name: "my_partner",
                    comodel: "partner",
                },
                {
                    type: "many2many",
                    string: "My Partners",
                    name: "my_partners",
                    comodel: "partner",
                },
                {
                    type: "selection",
                    string: "My Selection",
                    name: "my_selection",
                    selection: [
                        ["a", "A"],
                        ["b", "B"],
                        ["c", "C"],
                        ["aa", "AA"],
                    ],
                },
                {
                    type: "tags",
                    string: "My Tags",
                    name: "my_tags",
                    tags: [
                        ["a", "A", 1],
                        ["b", "B", 5],
                        ["c", "C", 3],
                        ["aa", "AA", 2],
                    ],
                },
            ];

            const definition2 = [
                {
                    type: "char",
                    string: "My Text",
                    name: "my_text",
                },
            ];

            return {
                records: [
                    { id: 1, display_name: "Bar 1", child_properties: definition1 },
                    { id: 2, display_name: "Bar 2", child_properties: definition2 },
                ],
            };
        }
    });
    onRpc("name_search", ({ kwargs }) => {
        if (kwargs.name === "Bo") {
            return [
                [5, "Bob"],
                [6, "Bobby"],
            ];
        } else if (kwargs.name === "Ali") {
            return [
                [9, "Alice"],
                [10, "Alicia"],
            ];
        }
    });

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="properties"/>
            </search>
        `,
    });

    // expand the properties field
    await editSearch("a");
    await contains(".o_expand").click();

    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(9);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "My Partners (Bar 1)",
        "My Selection (Bar 1) for: A",
        "My Selection (Bar 1) for: AA",
        "My Tags (Bar 1) for: A",
        "My Tags (Bar 1) for: AA",
        "My Text (Bar 2) for: a",
        "Custom Filter...",
    ]);

    // click again on the expand icon to hide the properties
    await contains(".o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "Custom Filter...",
    ]);

    // search for a partner, and expand the many2many property
    await contains(`.o_searchview_input`).clear();
    // wait for autocomplete to close to make sure it updates its state
    await advanceTime(DROPDOWN_CLOSE_DELAY);
    await editSearch("Bo");
    await contains(".o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(3) .o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(7);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "My Partners (Bar 1)",
        "Bob",
        "Bobby",
        "My Text (Bar 2) for: Bo",
        "Custom Filter...",
    ]);

    // fold all the properties (included the search result)
    await contains(".o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "Custom Filter...",
    ]);

    // unfold all the properties but fold the search result
    await contains(".o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(3) .o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(5);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "My Partners (Bar 1)",
        "My Text (Bar 2) for: Bo",
        "Custom Filter...",
    ]);

    // select Bobby
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(3) .o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(5)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["bar", "=", 1],
        ["properties.my_partners", "in", 6],
    ]);

    // expand the selection properties
    await contains(".o_cp_searchview").click();
    await editSearch("a");
    await contains(".o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(9);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "My Partners (Bar 1)",
        "My Selection (Bar 1) for: A",
        "My Selection (Bar 1) for: AA",
        "My Tags (Bar 1) for: A",
        "My Tags (Bar 1) for: AA",
        "My Text (Bar 2) for: a",
        "Custom Filter...",
    ]);

    // select the selection option "AA"
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(5)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        "&",
        ["bar", "=", 1],
        ["properties.my_partners", "in", 6],
        "&",
        ["bar", "=", 1],
        ["properties.my_selection", "=", "aa"],
    ]);

    // select the selection option "A"
    await contains(".o_cp_searchview").click();
    await editSearch("a");
    await contains(".o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(4)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        "&",
        ["bar", "=", 1],
        ["properties.my_partners", "in", 6],
        "|",
        "&",
        ["bar", "=", 1],
        ["properties.my_selection", "=", "aa"],
        "&",
        ["bar", "=", 1],
        ["properties.my_selection", "=", "a"],
    ]);

    // reset the search
    await contains(".o_facet_remove").click();
    await contains(".o_facet_remove").click();

    // search a many2one value
    await contains(".o_cp_searchview").click();
    await editSearch("Ali");
    await contains(".o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(2) .o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(7);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "Alice",
        "Alicia",
        "My Partners (Bar 1)",
        "My Text (Bar 2) for: Ali",
        "Custom Filter...",
    ]);
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(4)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["bar", "=", 1],
        ["properties.my_partner", "=", 10],
    ]);

    // search a tag value
    await contains(".o_cp_searchview").click();
    await editSearch("A");
    await contains(".o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(9);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "My Partners (Bar 1)",
        "My Selection (Bar 1) for: A",
        "My Selection (Bar 1) for: AA",
        "My Tags (Bar 1) for: A",
        "My Tags (Bar 1) for: AA",
        "My Text (Bar 2) for: A",
        "Custom Filter...",
    ]);

    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(7)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        "&",
        ["bar", "=", 1],
        ["properties.my_partner", "=", 10],
        "&",
        ["bar", "=", 1],
        ["properties.my_tags", "in", "aa"],
    ]);
    // add the tag "B"
    await contains(".o_cp_searchview").click();
    await editSearch("B");
    await contains(".o_expand").click();
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(7);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "My Partners (Bar 1)",
        "My Selection (Bar 1) for: B",
        "My Tags (Bar 1) for: B",
        "My Text (Bar 2) for: B",
        "Custom Filter...",
    ]);
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(5)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        "&",
        ["bar", "=", 1],
        ["properties.my_partner", "=", 10],
        "|",
        "&",
        ["bar", "=", 1],
        ["properties.my_tags", "in", "aa"],
        "&",
        ["bar", "=", 1],
        ["properties.my_tags", "in", "b"],
    ]);

    // try to click on the many2one properties without unfolding
    // it should not add the domain, but unfold the item
    await editSearch("Bobby");
    await contains(".o_expand").click();
    await contains(".o_searchview_autocomplete .o-dropdown-item:nth-child(2)").click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        "&",
        ["bar", "=", 1],
        ["properties.my_partner", "=", 10],
        "|",
        "&",
        ["bar", "=", 1],
        ["properties.my_tags", "in", "aa"],
        "&",
        ["bar", "=", 1],
        ["properties.my_tags", "in", "b"],
    ]);
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(6);
    expect(queryAllTexts`.o_searchview_autocomplete .o-dropdown-item`).toEqual([
        "Search Properties",
        "My Partner (Bar 1)",
        "(no result)",
        "My Partners (Bar 1)",
        "My Text (Bar 2) for: Bobby",
        "Custom Filter...",
    ]);

    // test the navigation with keyboard
    await contains(`.o_searchview_input`).clear();
    await animationFrame();
    await runAllTimers();

    await editSearch("Bo");
    await animationFrame();
    expect(`.o-dropdown-item.focus`).toHaveText("Search Properties");
    // unfold the properties field
    await keyDown("ArrowRight");
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("Search Properties");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_drop_down']").toHaveCount(1);
    // move on the many2one property
    await keyDown("ArrowRight", { repeat: false });
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("My Partner (Bar 1)");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_right']").toHaveCount(1);
    // move on the many2many property
    await keyDown("ArrowDown");
    await animationFrame();
    expect(`.o-dropdown-item.focus`).toHaveText("My Partners (Bar 1)");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_right']").toHaveCount(1);
    // move on the many2one property again
    await keyDown("ArrowUp");
    await animationFrame();
    expect(`.o-dropdown-item.focus`).toHaveText("My Partner (Bar 1)");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_right']").toHaveCount(1);
    // unfold the many2one
    await keyDown("ArrowRight");
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("My Partner (Bar 1)");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_drop_down']").toHaveCount(1);
    // select the first many2one
    await keyDown("ArrowRight", { repeat: false });
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("Bob");
    // go up on the parent
    await keyDown("ArrowLeft");
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("My Partner (Bar 1)");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_drop_down']").toHaveCount(1);
    // fold the parent
    await keyDown("ArrowLeft");
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("My Partner (Bar 1)");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_right']").toHaveCount(1);
    // go up on the properties field
    await keyDown("ArrowLeft");
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("Search Properties");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_drop_down']").toHaveCount(1);
    // fold the properties field
    await keyDown("ArrowLeft");
    await animationFrame();
    await runAllTimers();
    expect(`.o-dropdown-item.focus`).toHaveText("Search Properties");
    expect(".o-dropdown-item.focus:only [data-icon='arrow_right']").toHaveCount(1);
});

test("search a property: definition record id in the context", async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        if (kwargs.specification.display_name && kwargs.specification.child_properties) {
            expect.step("web_search_read");
            expect(kwargs.domain).toEqual(["&", ["child_properties", "!=", false], ["id", "=", 2]]);

            const definition2 = [
                {
                    type: "char",
                    string: "My Text",
                    name: "my_text",
                },
            ];

            return {
                records: [{ id: 2, display_name: "Bar 2", child_properties: definition2 }],
            };
        }
    });

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="properties"/>
            </search>
        `,
        context: { active_id: 2, active_model: "partner" },
    });

    await contains(".o_cp_searchview").click();
    await editSearch("a");
    await contains(".o_expand").click();
    expect.verifySteps(["web_search_read"]);
    expect(`.o_searchview_autocomplete .o-dropdown-item`).toHaveCount(3);
    expect(queryAll`.o_searchview_autocomplete .o-dropdown-item`[1]).toHaveText(
        "My Text (Bar 2) for: a"
    );
});

test("search a property: active record is not the definition record", async () => {
    onRpc("web_search_read", ({ kwargs }) => {
        if (kwargs.specification.display_name && kwargs.specification.child_properties) {
            expect.step("web_search_read");
            expect(kwargs.domain).toEqual([["child_properties", "!=", false]]);
            return {
                records: [
                    {
                        id: 2,
                        display_name: "Bar 2",
                        child_properties: [{ type: "char", string: "My Text", name: "my_text" }],
                    },
                ],
            };
        }
    });

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="properties"/>
            </search>
        `,
        context: { active_id: 42, active_model: "other.model" },
    });

    await contains(".o_cp_searchview").click();
    await editSearch("a");
    await contains(".o_expand").click();
    expect.verifySteps(["web_search_read"]);
    expect(queryAll`.o_searchview_autocomplete .o-dropdown-item`[1]).toHaveText(
        "My Text (Bar 2) for: a"
    );
});

test("edit a filter", async () => {
    onRpc("/web/domain/validate", () => true);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"], // we need it to have facet (see facets getter in search_model)
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="filter" string="Filter" domain="[('birthday', '>=', context_today())]"/>
                <filter name="bool" string="Bool" domain="[]" context="{'group_by': 'bool'}"/>
            </search>
        `,
        context: {
            search_default_filter: true,
            search_default_bool: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter", "Bool"]);
    expect(`.o_searchview_facet .o_searchview_facet_label`).toHaveCount(2);
    expect(`.o_searchview_facet.o_facet_with_domain .o_searchview_facet_label`).toHaveCount(1);
    expect(`.modal`).toHaveCount(0);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    expect(`.modal`).toHaveCount(1);
    expect(`.modal header`).toHaveText("Custom Filter");
    expect(`.modal .o_domain_selector`).toHaveCount(1);
    expect(SELECTORS.condition).toHaveCount(1);
    expect(queryAllTexts`.modal footer button`).toEqual(["Search", "Discard"]);
    expect(getCurrentPath()).toBe("Birthday");
    expect(getCurrentOperator()).toBe(label(">="));
    expect(getCurrentValue()).toBe("context_today()");
    expect(`.modal footer button`).toBeEnabled();

    await clickOnButtonDeleteNode();
    expect(SELECTORS.condition).toHaveCount(0);
    expect(`.modal footer button:first`).not.toBeEnabled();

    await contains(`.modal ${SELECTORS.addNewRule}`).click();
    expect(SELECTORS.condition).toHaveCount(1);
    expect(getCurrentPath()).toBe("Id");
    expect(getCurrentOperator()).toBe(label("in"));
    expect(getCurrentValue()).toBe("");

    await contains(".modal footer button").click();
    expect(`.modal`).toHaveCount(0);
    expect(getFacetTexts()).toEqual(["Id = ( )", "Bool"]);
});

test("edit a filter with context: context is kept after edition", async () => {
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="filter" string="Filter"  context="{'specialKey': 'abc'}" domain="[('foo', '=', 'abc')]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect(searchBar.env.searchModel.context.specialKey).toBe("abc");

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    await contains(`.modal ${SELECTORS.addNewRule}`).click();
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Foo = abc`, `Foo = abc`]);
    expect(searchBar.env.searchModel.context.specialKey).toBe("abc");
});

test("navigation: shifting a relative filter into the past updates the domain and label", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Birthday" name="date_filter" date="birthday"/>
            </search>
        `,
    });

    // Activate a relative date option to get a facet of type "relative"
    await toggleSearchBarMenu();
    await toggleMenuItem("Birthday");
    await toggleMenuItemOption("Birthday", "This Month");
    expect(getFacetTexts()).toEqual(["Birthday: March"]);
    // offset 0 must use the same locale-aware boundaries as the shifted periods
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d"],
        ["birthday", "<", "today =1d +1m"],
    ]);

    // Relative facets render prev/next navigation buttons instead of an editable label
    expect(`.o_searchview_facet .o_date_nav_btn`).toHaveCount(2);

    // Shift one period into the past
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: February"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d -1m"],
        ["birthday", "<", "today =1d"],
    ]);
    // Navigating the period must NOT open the editor dialog
    expect(`.modal`).toHaveCount(0);

    // Shift another period into the past
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: January"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d -2m"],
        ["birthday", "<", "today =1d -1m"],
    ]);
    expect(`.modal`).toHaveCount(0);
});

test("navigation: shifting a relative filter into the future updates the domain and label", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Birthday" name="date_filter" date="birthday"/>
            </search>
        `,
    });

    // Activate a relative date option to get a facet of type "relative"
    await toggleSearchBarMenu();
    await toggleMenuItem("Birthday");
    await toggleMenuItemOption("Birthday", "This Month");
    expect(getFacetTexts()).toEqual(["Birthday: March"]);

    // Shift one period into the future
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: April"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d +1m"],
        ["birthday", "<", "today =1d +2m"],
    ]);
    // Navigating the period must NOT open the editor dialog
    expect(`.modal`).toHaveCount(0);

    // Shift another period into the future
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: May"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d +2m"],
        ["birthday", "<", "today =1d +3m"],
    ]);
    expect(`.modal`).toHaveCount(0);
});

test("navigation: a relative facet keeps its initial width while shifting its period", async () => {
    mockDate("2017-03-22T01:00:00");
    await mountWithRelativeFilter("Birthday", "birthday", "This Month");
    const facetWidth = () => queryFirst(`.o_searchview_facet`).getBoundingClientRect().width;
    const isCropped = () => {
        const valueEl = queryFirst(`.o_searchview_facet .o_facet_value`);
        return valueEl.scrollWidth > valueEl.clientWidth;
    };
    expect(`.o_searchview_facet`).not.toHaveAttribute("style");
    const marchWidth = facetWidth();

    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: February"]);
    expect(facetWidth()).toBeCloseTo(marchWidth, { margin: 0.01 });
    expect(isCropped()).toBe(true);
    expect(`.o_searchview_facet .o_facet_value`).toHaveAttribute(
        "data-tooltip",
        "Birthday: February"
    );

    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: January"]);
    expect(facetWidth()).toBeCloseTo(marchWidth, { margin: 0.01 });
    expect(`.o_searchview_facet .o_facet_value`).toHaveAttribute(
        "data-tooltip",
        "Birthday: January"
    );

    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: March"]);
    expect(facetWidth()).toBeCloseTo(marchWidth, { margin: 0.01 });
    expect(isCropped()).toBe(false);

    // picking a period resets the width
    await contains(`.o_searchview_facet .o_facet_values`).click();
    await contains(`.o_date_period_menu .o_item_option:contains(This Month)`).click();
    expect(getFacetTexts()).toEqual(["Birthday: March"]);
    expect(`.o_searchview_facet`).not.toHaveAttribute("style");
});

test("navigation: select the period of a relative filter in its dropdown", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "This Month");
    expect(`.o_searchview_facet [data-tooltip="Previous period"]`).toHaveCount(1);
    expect(`.o_searchview_facet [data-tooltip="Next period"]`).toHaveCount(1);
    expect(`.o_searchview_facet .o_facet_caret`).toHaveCount(1);

    await contains(`.o_searchview_facet .o_facet_values`).click();
    expect(queryAllTexts(`.o_date_period_menu .o_item_option`)).toEqual([
        "Today",
        "This Week",
        "This Month",
        "This Quarter",
        "This Year",
    ]);
    expect(queryAllTexts(`.o_date_period_menu .o_item_option.selected`)).toEqual(["This Month"]);

    await press("Escape");
    await animationFrame();
    expect(`.o_date_period_menu`).toHaveCount(0);

    // the period of an option shifted by the arrows is not the current one
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(`.o_date_period_menu`).toHaveCount(0);
    await contains(`.o_searchview_facet .o_facet_values`).click();
    expect(`.o_date_period_menu .o_item_option.selected`).toHaveCount(0);

    await contains(`.o_date_period_menu .o_item_option:contains(Today)`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 22"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today"],
        ["birthday", "<", "today +1d"],
    ]);

    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 23"]);
});

test("navigation: edit the period of a relative filter as a custom range", async () => {
    serverState.debug = "1";
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "Today");

    await contains(`.o_searchview_facet .o_facet_values`).click();
    await contains(`.o_date_period_edit`).click();
    expect(`.o_domain_selector_debug_container textarea`).toHaveValue(
        `["&", ("birthday", ">=", "2017-03-22"), ("birthday", "<=", "2017-03-22")]`
    );
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("birthday", ">=", "2017-03-02"), ("birthday", "<=", "2017-03-11")]`
    );
    await contains(`.modal footer button`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 2 to Mar 11"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-03-02"],
        ["birthday", "<=", "2017-03-11"],
    ]);

    // the range is shifted by its own number of days
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 12 to Mar 21"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-03-12"],
        ["birthday", "<=", "2017-03-21"],
    ]);
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Feb 20 to Mar 1"]);

    await contains(`.o_searchview_facet .o_facet_values`).click();
    expect(`.o_date_period_menu .o_item_option.selected`).toHaveCount(0);

    // a domain which is not a range of days replaces the relative filter
    await contains(`.o_date_period_edit`).click();
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("birthday", ">", "2017-03-02")]`
    );
    await contains(`.modal footer button`).click();
    expect(`.o_date_nav_btn`).toHaveCount(0);
    expect(searchBar.env.searchModel.domain).toEqual([["birthday", ">", "2017-03-02"]]);
});

test("navigation: edit the period of a datetime relative filter as a custom range", async () => {
    serverState.debug = "1";
    mockTimeZone(2);
    mockDate("2017-03-22T10:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birth DateTime", "birth_datetime", "Today");

    await contains(`.o_searchview_facet .o_facet_values`).click();
    await contains(`.o_date_period_edit`).click();
    expect(`.o_domain_selector_debug_container textarea`).toHaveValue(
        `["&", ("birth_datetime", ">=", "2017-03-21 22:00:00"), ("birth_datetime", "<=", "2017-03-22 21:59:59")]`
    );
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `["&", ("birth_datetime", ">=", "2017-03-01 22:00:00"), ("birth_datetime", "<=", "2017-03-03 21:59:59")]`
    );
    await contains(`.modal footer button`).click();
    expect(getFacetTexts()).toEqual(["Birth DateTime: Mar 2 to Mar 3"]);

    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birth DateTime: Mar 4 to Mar 5"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birth_datetime", ">=", "2017-03-03 22:00:00"],
        ["birth_datetime", "<=", "2017-03-05 21:59:59"],
    ]);
});

test("navigation: a custom range covering the period of an option steps by that period", async () => {
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "Today");

    await editDateRange("03/01/2017", "03/31/2017");
    expect(getFacetTexts()).toEqual(["Birthday: March"]);
    // the range is fixed: it is not the variable period of the option
    await openDatePeriodMenu();
    expect(`.o_date_period_menu .o_item_option.selected`).toHaveCount(0);

    // the navigation steps by month, not by 31 days
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: April"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-04-01"],
        ["birthday", "<=", "2017-04-30"],
    ]);

    // a range covering a past period of an option steps by that period too
    await editDateRange("03/05/2017", "03/11/2017"); // from Sunday to Saturday
    expect(getFacetTexts()).toEqual(["Birthday: Week 10, Mar 5 - Mar 11"]);
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Week 11, Mar 12 - Mar 18"]);
});

test("navigation: the week of a relative filter follows the week start", async () => {
    patchWithCleanup(localization, { weekStart: 7 }); // Sunday
    mockDate("2017-03-22T01:00:00"); // Wednesday
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "This Week");

    await openDatePeriodMenu();
    await contains(`.o_date_period_edit`).click();
    expect(queryAll(`${SELECTORS.valueEditor} .o_datetime_input`).map((i) => i.value)).toEqual([
        "03/19/2017",
        "03/25/2017",
    ]);
    await contains(`.modal-header [aria-label="Close"]`).click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =week_start"],
        ["birthday", "<", "today =week_start +1w"],
    ]);
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =week_start -1w"],
        ["birthday", "<", "today =week_start"],
    ]);

    // from Monday to Sunday is not a week
    await editDateRange("03/13/2017", "03/19/2017");
    expect(getFacetTexts()).toEqual(["Birthday: Mar 13 to Mar 19"]);

    await editDateRange("03/19/2017", "03/25/2017");
    expect(getFacetTexts()).toEqual(["Birthday: Week 12, Mar 19 - Mar 25"]);
});

test("navigation: edit the period of a relative filter with the tree editor", async () => {
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "Today");

    await contains(`.o_searchview_facet .o_facet_values`).click();
    await contains(`.o_date_period_edit`).click();
    expect(getCurrentOperator()).toBe(label("in range"));
    expect(queryAll(`${SELECTORS.valueEditor} .o_datetime_input`).map((i) => i.value)).toEqual([
        "03/22/2017",
        "03/22/2017",
    ]);
    await contains(`${SELECTORS.valueEditor} .o_datetime_input:first`).edit("03/02/2017");
    await contains(`${SELECTORS.valueEditor} .o_datetime_input:last`).edit("03/11/2017");
    await contains(`.modal footer button`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 2 to Mar 11"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-03-02"],
        ["birthday", "<=", "2017-03-11"],
    ]);
});

test("navigation: edit the period of a relative filter with an end date as a custom range", async () => {
    serverState.debug = "1";
    mockTimeZone(0);
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Birthday" name="date_filter" date="birthday" end_date="birth_datetime"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Birthday");
    await toggleMenuItemOption("Birthday", "Today");

    await contains(`.o_searchview_facet .o_facet_values`).click();
    await contains(`.o_date_period_edit`).click();
    expect(`.o_domain_selector_debug_container textarea`).toHaveValue(
        `["&", ("birthday", "<=", "2017-03-22"), "|", ("birth_datetime", ">=", "2017-03-22 00:00:00"), "&", ("birth_datetime", "=", False), ("birthday", ">=", "2017-03-22")]`
    );
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `["&", ("birthday", "<=", "2017-03-11"), "|", ("birth_datetime", ">=", "2017-03-02 00:00:00"), "&", ("birth_datetime", "=", False), ("birthday", ">=", "2017-03-02")]`
    );
    await contains(`.modal footer button`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 2 to Mar 11"]);

    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 12 to Mar 21"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", "<=", "2017-03-21"],
        "|",
        ["birth_datetime", ">=", "2017-03-12 00:00:00"],
        "&",
        ["birth_datetime", "=", false],
        ["birthday", ">=", "2017-03-12"],
    ]);
});

test("navigation: select an option of a relative filter in the filter menu over a custom range", async () => {
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "Today");
    await editDateRange("03/02/2017", "03/11/2017");
    expect(getFacetTexts()).toEqual(["Birthday: Mar 2 to Mar 11"]);

    await toggleSearchBarMenu();
    await toggleMenuItem("Birthday");
    expect(`.o_filter_menu .o_item_option.selected`).toHaveCount(0);
    await toggleMenuItemOption("Birthday", "This Year");
    expect(getFacetTexts()).toEqual(["Birthday: 2017"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d =1m"],
        ["birthday", "<", "today =1d =1m +1y"],
    ]);
});

test("navigation: an option shifted by the arrows is not selected in the filter menu", async () => {
    mockDate("2017-03-22T01:00:00");
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "This Month");
    expect(`.o_filter_menu .o_item_option.selected`).toHaveCount(1);

    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: February"]);
    await toggleSearchBarMenu();
    await toggleMenuItem("Birthday");
    expect(`.o_filter_menu .o_item_option.selected`).toHaveCount(0);

    await toggleMenuItemOption("Birthday", "This Month");
    expect(getFacetTexts()).toEqual(["Birthday: March"]);
    expect(`.o_filter_menu .o_item_option.selected`).toHaveCount(1);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today =1d"],
        ["birthday", "<", "today =1d +1m"],
    ]);
});

test("navigation: remove a relative filter while its period dropdown is open", async () => {
    mockDate("2017-03-22T01:00:00");
    await mountWithRelativeFilter("Birthday", "birthday", "This Month");
    await toggleSearchBarMenu();
    await openDatePeriodMenu();
    await contains(`.o_searchview_facet .o_facet_remove`).click();
    await animationFrame();
    expect(`.o_searchview_facet`).toHaveCount(0);
    expect(`.o_date_period_menu`).toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("Birthday");
    await toggleMenuItemOption("Birthday", "This Month");
    await toggleSearchBarMenu();
    queryFirst(`.o_searchview input`).focus();
    await keyDown("ArrowLeft");
    await animationFrame();
    await press("ArrowDown");
    await animationFrame();
    expect(`.o_date_period_menu`).toHaveCount(1);
    await press("Backspace");
    await animationFrame();
    await runAllTimers();
    expect(`.o_searchview_facet`).toHaveCount(0);
    expect(`.o_date_period_menu`).toHaveCount(0);
});

test("navigation: keyboard interactions with the period dropdown of a relative filter", async () => {
    mockDate("2017-03-22T01:00:00");
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "This Month");
    await toggleSearchBarMenu();
    expect(`.o_searchview_facet`).toHaveAttribute("aria-haspopup", "menu");
    expect(`.o_searchview_facet`).toHaveAttribute("aria-expanded", "false");

    queryFirst(`.o_searchview input`).focus();
    await keyDown("ArrowLeft");
    await animationFrame();
    expect(`.o_searchview_facet`).toBeFocused();

    await press("ArrowDown");
    await animationFrame();
    expect(`.o_date_period_menu`).toHaveCount(1);
    expect(`.o_searchview_facet`).toHaveAttribute("aria-expanded", "true");

    await press("Escape");
    await animationFrame();
    expect(`.o_date_period_menu`).toHaveCount(0);
    expect(`.o_searchview_facet`).toHaveAttribute("aria-expanded", "false");
    expect(`.o_searchview_facet`).toBeFocused();

    // Enter opens the dropdown instead of triggering a search
    await press("Enter");
    await animationFrame();
    expect(`.o_date_period_menu`).toHaveCount(1);
    expect(`.o_searchview_facet`).toHaveAttribute("aria-expanded", "true");

    await press("ArrowDown");
    await press("Enter");
    await animationFrame();
    expect(`.o_date_period_menu`).toHaveCount(0);
    expect(getFacetTexts()).toEqual(["Birthday: Mar 22"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "today"],
        ["birthday", "<", "today +1d"],
    ]);
});

test("navigation: the custom range of a relative filter is kept in the exported state and favorites", async () => {
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "Today");
    await editDateRange("03/02/2017", "03/11/2017");
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: Mar 12 to Mar 21"]);
    const irFilter = searchBar.env.searchModel.getIrFilterValues({});
    expect(irFilter.domain).toBe(
        `["&", ("birthday", ">=", "2017-03-12"), ("birthday", "<=", "2017-03-21")]`
    );
    const searchModel = JSON.stringify(searchBar.env.searchModel.exportState());

    const restoredSearchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `<search/>`,
        globalState: { searchModel },
    });
    expect(restoredSearchBar.env.searchModel.facets.map((f) => f.values)).toEqual([
        ["Birthday: Mar 12 to Mar 21"],
    ]);
    expect(restoredSearchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-03-12"],
        ["birthday", "<=", "2017-03-21"],
    ]);
});

test("navigation: a fixed range stays fixed and a variable period stays variable", async () => {
    mockDate("2017-03-22T01:00:00");
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithRelativeFilter("Birthday", "birthday", "Today");
    await editDateRange("02/01/2017", "02/28/2017");
    expect(getFacetTexts()).toEqual(["Birthday: February"]);
    expect(searchBar.env.searchModel.getIrFilterValues({}).domain).toBe(
        `["&", ("birthday", ">=", "2017-02-01"), ("birthday", "<=", "2017-02-28")]`
    );
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: January"]);
    expect(searchBar.env.searchModel.getIrFilterValues({}).domain).toBe(
        `["&", ("birthday", ">=", "2017-01-01"), ("birthday", "<=", "2017-01-31")]`
    );
    const fixedState = JSON.stringify(searchBar.env.searchModel.exportState());

    await openDatePeriodMenu();
    await contains(`.o_date_period_menu .o_item_option:contains(This Month)`).click();
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Birthday: February"]);
    expect(searchBar.env.searchModel.getIrFilterValues({}).domain).toBe(
        `["&", ("birthday", ">=", "today =1d -1m"), ("birthday", "<", "today =1d")]`
    );
    const variableState = JSON.stringify(searchBar.env.searchModel.exportState());

    // restored on a later day, the fixed range keeps its dates while the
    // variable period follows today
    mockDate("2017-05-10T01:00:00");
    const mountRestored = (searchModel) =>
        mountWithSearch(SearchBar, {
            resModel: "partner",
            searchViewId: false,
            searchMenuTypes: ["filter"],
            searchViewArch: `<search/>`,
            globalState: { searchModel },
        });
    const fixedSearchBar = await mountRestored(fixedState);
    expect(fixedSearchBar.env.searchModel.facets.map((f) => f.values)).toEqual([
        ["Birthday: January"],
    ]);
    expect(fixedSearchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-01-01"],
        ["birthday", "<=", "2017-01-31"],
    ]);
    const variableSearchBar = await mountRestored(variableState);
    expect(variableSearchBar.env.searchModel.facets.map((f) => f.values)).toEqual([
        ["Birthday: April"],
    ]);
});

test.tags("desktop");
test("date filters and group bys are hidden in views hiding date search items", async () => {
    mockDate("2017-03-22T01:00:00");
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter", "groupBy"],
        searchViewArch: `
            <search>
                <filter string="Yop" name="yop" domain="[('foo', '=', 'yop')]"/>
                <filter string="Birthday" name="date_filter" date="birthday"/>
                <filter string="Birth Day" name="date_group_by" context="{'group_by': 'birthday:day'}"/>
            </search>
        `,
        context: {
            search_default_yop: 1,
            search_default_date_filter: 1,
            search_default_date_group_by: 1,
        },
        hideDateSearchItems: true,
    });
    expect(getFacetTexts()).toEqual(["Yop"]);
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "=", "yop"]]);
    expect(searchBar.env.searchModel.groupBy).toEqual([]);

    await toggleSearchBarMenu();
    expect(queryAllTexts`.o_filter_menu .o_menu_item`).not.toInclude("Birthday");
    expect(queryAllTexts`.o_group_by_menu .o_menu_item`).not.toInclude("Birth Day");
    expect(queryAllTexts`.o_add_custom_group_menu option:not([disabled])`).not.toInclude(
        "Birthday"
    );

    await removeFacet("Yop");
    expect(getFacetTexts()).toEqual([]);

    const restoredSearchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter", "groupBy"],
        searchViewArch: `<search/>`,
        globalState: { searchModel: JSON.stringify(searchBar.env.searchModel.exportState()) },
    });
    expect(restoredSearchBar.env.searchModel.facets.map((f) => f.values)).toEqual([
        ["Birthday: March 2017"],
        ["Birth Day: Day"],
    ]);
    expect(restoredSearchBar.env.searchModel.domain).toEqual([
        "&",
        ["birthday", ">=", "2017-03-01"],
        ["birthday", "<=", "2017-03-31"],
    ]);
    expect(restoredSearchBar.env.searchModel.groupBy).toEqual(["birthday:day"]);
});

test.tags("desktop");
test("hidden date search items are kept when favorites replace the query", async () => {
    mockDate("2017-03-22T01:00:00");
    onRpc("create_filter", ({ args }) => {
        expect.step(args[0].domain);
        return [7];
    });
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter", "favorite"],
        searchViewArch: `
            <search>
                <filter string="Yop" name="yop" domain="[('foo', '=', 'yop')]"/>
                <filter string="Birthday" name="date_filter" date="birthday"/>
            </search>
        `,
        irFilters: [
            {
                context: "{}",
                domain: "[('bar', '=', True)]",
                id: 1,
                is_default: false,
                name: "My favorite",
                sort: "[]",
                user_ids: [2],
            },
        ],
        context: { search_default_yop: 1, search_default_date_filter: 1 },
        hideDateSearchItems: true,
    });
    expect(getFacetTexts()).toEqual(["Yop"]);

    await toggleSearchBarMenu();
    await toggleSaveFavorite();
    await editFavoriteName("Saved");
    await saveFavorite();
    expect.verifySteps([`[("foo", "=", "yop")]`]);
    expect(getFacetTexts()).toEqual(["Saved"]);

    await toggleMenuItem("My favorite");
    expect(getFacetTexts()).toEqual(["My favorite"]);

    searchBar.env.searchModel.clearQuery();
    await animationFrame();
    expect(getFacetTexts()).toEqual([]);

    const restoredSearchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `<search/>`,
        globalState: { searchModel: JSON.stringify(searchBar.env.searchModel.exportState()) },
    });
    expect(restoredSearchBar.env.searchModel.facets.map((f) => f.values)).toEqual([
        ["Birthday: March 2017"],
    ]);
});

test("edit a favorite", async () => {
    const irFilters = [
        {
            context: "{ 'some_key': 'some_value', 'group_by': ['bool'] }",
            domain: "[('foo', 'ilike', 'abc')]",
            id: 1,
            is_default: true,
            name: "My favorite",
            sort: "[]",
            user_ids: [2],
        },
    ];

    onRpc("/web/domain/validate", () => true);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy"], // we need it to have facet (see facets getter in search_model)
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="company" string="Company" domain="[]" context="{'group_by': 'company'}"/>
            </search>
        `,
        irFilters,
    });
    expect(getFacetTexts()).toEqual(["My favorite"]);
    expect(`.o_searchview_facet.o_facet_with_domain .o_searchview_facet_label`).toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleMenuItem("Company");
    expect(getFacetTexts()).toEqual(["My favorite", "Company"]);
    expect(`.o_searchview_facet .o_searchview_facet_label`).toHaveCount(2);
    expect(`.o_searchview_facet.o_facet_with_domain .o_searchview_facet_label`).toHaveCount(1);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    expect(`.modal`).toHaveCount(1);
    expect(getCurrentPath()).toBe("Foo");
    expect(getCurrentOperator()).toBe("contains");
    expect(getCurrentValue()).toBe("abc");

    await editValue("def");
    expect(getCurrentPath()).toBe("Foo");
    expect(getCurrentOperator()).toBe("contains");
    expect(getCurrentValue()).toBe("def");

    await contains(".modal footer button").click();
    expect(`.modal`).toHaveCount(0);
    expect(getFacetTexts()).toEqual([`Foo ${label("ilike")} def`, "Bool\n>\nCompany"]);
});

test("edit a field", async () => {
    onRpc("/web/domain/validate", () => true);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="foo"/>
            </search>
        `,
        context: {
            search_default_foo: "abc",
        },
    });
    expect(getFacetTexts()).toEqual(["Foo\nabc"]);
    expect(`.o_searchview_facet.o_facet_with_domain .o_searchview_facet_label`).toHaveCount(1);

    await editSearch("def");
    await keyDown("Enter"); // select
    await animationFrame();
    expect(getFacetTexts()).toEqual(["Foo\nabc\nor\ndef"]);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    expect(SELECTORS.condition).toHaveCount(2);

    expect(getCurrentPath(0)).toBe("Foo");
    expect(getCurrentOperator(0)).toBe("contains");
    expect(getCurrentValue(0)).toBe("abc");
    expect(getCurrentPath(1)).toBe("Foo");
    expect(getCurrentOperator(1)).toBe("contains");
    expect(getCurrentValue(1)).toBe("def");

    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Foo\nabc\nor\ndef`]);
});

test("no rpc for getting display_name for facets if known", async () => {
    onRpc("/web/domain/validate", () => true);
    onRpc("name_search", ({ kwargs }) => {
        expect.step(kwargs.domain);
    });
    onRpc(({ method }) => expect.step(method));

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="filter" string="Filter" domain="[('bar', 'in', [])]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect.verifySteps(["get_views"]);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    expect.verifySteps(["fields_get"]);

    await contains(".o-autocomplete--input").click();
    expect.verifySteps(["name_search", ["!", ["id", "in", []]]]);

    await contains(".o-autocomplete--dropdown-menu .o-autocomplete--dropdown-item").click();
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual(["Bar = First record"]);
});

test.tags("desktop");
test("clicking on search input trigger the search menu", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
    });
    await contains(`.o_searchview_input`).click();
    expect(`.o_search_bar_menu`).toHaveCount(1);
});

test.tags("desktop");
test("pointerDown on the search input should not hide the search menu", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
    });
    await contains(".o_searchview_input").click();
    expect(`.o_search_bar_menu`).toHaveCount(1);

    await pointerDown(".o_searchview_input");
    await animationFrame();
    expect(`.o_search_bar_menu`).toHaveCount(1);
});

test("clicking on the searchview icon trigger the search", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
    });
    await editSearch("a");
    await contains(`.o_searchview button`).click();
    expect(`.o_searchview_input_container .o_facet_values`).toHaveText("a");
});

test("facets display with any / not any operator", async function () {
    onRpc(({ method }) => expect.step(method));
    onRpc("/web/domain/validate", () => {
        expect.step("/web/domain/validate");
        return true;
    });

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="filter" string="Filter" domain="[('company', 'any', [('bar', 'any', [('company', 'in', ['JD7', 'KDB'])])])]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect.verifySteps([`get_views`]);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    expect.verifySteps([`fields_get`]);

    await addNewRule();

    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([
        "Company : ( Bar : ( Company = JD7 or KDB and Company = JD7 or KDB ) )",
    ]);
    expect.verifySteps([`/web/domain/validate`]);
});

test("facets display with any / not any operator (with a complex path)", async function () {
    onRpc(({ method }) => expect.step(method));
    onRpc("/web/domain/validate", () => {
        expect.step("/web/domain/validate");
        return true;
    });
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="filter" string="Filter" domain="['|', ('company.company', 'any', [('id', '=', 1)]), ('Bar', '=', false)]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect.verifySteps([`get_views`]);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    // the "id" condition displays the record name, which needs to be fetched
    expect.verifySteps([`fields_get`, `web_search_read`]);

    await addNewRule();

    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([
        `Company ➔ Company : ( Id = First record and Id = First record ) or Bar ${label(
            "not set"
        )}`,
    ]);
    expect.verifySteps([`/web/domain/validate`]);
});

test("facets display with any / not any operator (with a or)", async function () {
    onRpc(({ method }) => expect.step(method));
    onRpc("/web/domain/validate", () => {
        expect.step("/web/domain/validate");
        return true;
    });
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter name="filter" string="Filter" domain="['|', ('company', 'any', [('id', '=', 1)]), ('bar', '=', false)]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect.verifySteps([`get_views`]);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    // the "id" condition displays the record name, which needs to be fetched
    expect.verifySteps([`fields_get`, `web_search_read`]);

    await addNewRule();

    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([
        `Company : ( Id = First record and Id = First record ) or Bar ${label("not set")}`,
    ]);
    expect.verifySteps([`/web/domain/validate`]);
});

test("facets display with any / not any operator (check brackets)", async function () {
    onRpc(({ method }) => expect.step(method));
    onRpc("/web/domain/validate", () => {
        expect.step("/web/domain/validate");
        return true;
    });
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter isDebugMode="true" name="filter" string="Filter" domain="['|', ('company', 'any', [('bar', 'any', [('bool', '=', False)]), ('bar', 'any', [('bool', '=', True)])]), ('bar', '=', false)]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect.verifySteps([`get_views`]);

    await contains(".o_facet_with_domain .o_searchview_facet_label").click();
    expect.verifySteps([`fields_get`]);

    await addNewRule();

    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([
        `Company : ( Bar : ( Bool ${label("not set")} and Bool ${label(
            "not set"
        )} ) and Bar : ( Bool ${label("set")} ) ) or Bar ${label("not set")}`,
    ]);
    expect.verifySteps([`/web/domain/validate`]);
});

test("select autocompleted many2one with allowed_company_ids domain (cids: 1-5)", async () => {
    cookie.set("cids", "1-5");
    // allowed_company_ids is initially set by the company_service
    serverState.companies = [
        ...serverState.companies,
        // company_service only includes existing companies from cids
        {
            id: 5,
            name: "Hierophant",
        },
    ];

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" domain="[('company', 'in', allowed_company_ids)]"/>
            </search>
        `,
    });

    await editSearch("rec");
    await contains(`.o_expand`).click();
    expect(queryAllTexts(`.o_searchview_autocomplete .o-dropdown-item`)).toEqual([
        "Search Bar for: rec",
        "Second record",
        "Third record",
        "Custom Filter...",
    ]);
});

test("select autocompleted many2one with allowed_company_ids domain (cids: 1)", async () => {
    cookie.set("cids", "1");
    // allowed_company_ids is initially set by the company_service
    serverState.companies = [
        ...serverState.companies,
        // company_service only includes existing companies from cids
        {
            id: 5,
            name: "Hierophant",
        },
    ];

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" domain="[('company', 'in', allowed_company_ids)]"/>
            </search>
        `,
    });

    await click(".o_searchview input");
    await clear();
    await animationFrame();

    await editSearch("rec");
    await contains(`.o_expand`).click();
    await runAllTimers();
    expect(queryAllTexts(`.o_searchview_autocomplete .o-dropdown-item`)).toEqual([
        "Search Bar for: rec",
        "Second record",
        "Custom Filter...",
    ]);
});

test("throw error when domain can not be parsed", async () => {
    expect.errors(1);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar" domain="[('company', 'in', wrong)]"/>
            </search>
        `,
    });

    await editSearch("rec");
    await contains(`.o_expand`).click();
    expect.verifyErrors(["Error: Name 'wrong' is not defined"]);
});

test("dropdown menu last element is 'Custom Filter...'", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="foo"/>
            </search>
        `,
    });
    await editSearch("a");
    await animationFrame();
    expect(".o_searchview_autocomplete .o-dropdown-item:last").toHaveText("Custom Filter...");
});

test("autocomplete is closed after applying a filter from 'Custom Filter...'", async () => {
    onRpc("/web/domain/validate", () => true);
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="foo"/>
            </search>
        `,
    });
    await editSearch("a");
    await contains(".o_searchview_autocomplete .o-dropdown-item:last").click();
    expect(".o_searchview_autocomplete").toHaveCount(1);
    await contains(".modal footer button:contains(Search)").click();
    expect(".o_searchview_autocomplete").toHaveCount(0);
    expect(".o_searchview input").toHaveValue("");
    expect(getFacetTexts()).toEqual(["Id = ( )"]);
});

test("order by count resets when there is no group left", async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: ["groupBy", "filter"],
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter string="Foo" name="foo" domain="[('foo', '=', 'qsdf')]"/>
            </search>
        `,
    });
    searchBar.env.searchModel.canOrderByCount = true;
    await toggleSearchBarMenu();
    await selectGroup("bool");
    await selectGroup("bar");
    await toggleMenuItem("Foo");
    expect(".oi[data-icon='swap_vert']").toHaveCount(1);
    await contains(".oi[data-icon='swap_vert']", { visible: false }).click();
    expect(".o_searchview_facet_label .oi[data-icon='arrow_downward']").toHaveCount(1);
    await contains(".o_searchview_facet_label .oi[data-icon='arrow_downward']").click();
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(1);

    await toggleMenuItem("Foo");
    await toggleMenuItem("Bool");
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(1);
    await toggleMenuItem("Bar");
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(0);

    await toggleMenuItem("Bar");
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(0);
    expect(".oi[data-icon='swap_vert']").toHaveCount(1);
    await contains(".oi[data-icon='swap_vert']", { visible: false }).click();
    await contains(".o_searchview_facet_label .oi[data-icon='arrow_downward']").click();
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(1);
    await toggleSearchBarMenu();
    await toggleMenuItem("Bool");
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(1);

    await contains(".o_facet_remove").click();
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(1);
    await contains(".o_facet_remove").click();
    expect(".o_searchview_facet").toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("Bar");
    expect(".o_searchview_facet_label .oi[data-icon='arrow_upward']").toHaveCount(0);
    expect(".oi[data-icon='swap_vert']").toHaveCount(1);
});

test("subitems have a load more item if there is more records available", async () => {
    for (let i = 0; i < 20; i++) {
        Partner._records.push({
            id: 100 + i,
            name: `Home Depot ${i}`,
        });
    }
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="company"/>
            </search>
        `,
    });
    await editSearch("Home");
    await contains(".o_expand").click();
    await expect(".o_searchview_autocomplete .o-dropdown-item.o_indent").toHaveCount(8 + 1);
    await expect(".o_searchview_autocomplete .o-dropdown-item.o_indent:last").toHaveText(
        "Load more"
    );
    await contains(".o_searchview_autocomplete .o-dropdown-item.o_indent:last").click();
    await expect(".o_searchview_autocomplete .o-dropdown-item.o_indent").toHaveCount(8 + 8 + 1);
    await expect(".o_searchview_autocomplete .o-dropdown-item.o_indent:last").toHaveText(
        "Load more"
    );
});

test("subitems do not have a load more item if there is no more records available", async () => {
    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="company"/>
            </search>
        `,
    });
    await editSearch("home");
    await contains(".o_expand").click();
    await expect(".o_searchview_autocomplete .o-dropdown-item.o_indent").toHaveCount(1);
    await expect(".o_searchview_autocomplete .o-dropdown-item.o_indent").toHaveText("(no result)");
});

test("single name_search call and no flicker when holding ArrowRight", async function () {
    onRpc(({ method }) => {
        if (method === "name_search") {
            expect.step(method);
        }
    });

    await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await editSearch("a");
    await press("arrowdown");
    await press("arrowleft");
    await animationFrame();

    for (let i = 0; i < 3; i++) {
        await press("arrowright", { repeat: i > 0 });
        await animationFrame();
        expect(".o_menu_item.o_indent").toHaveCount(0);
        expect("input.o_searchview_input").toBeFocused();
    }
    await press("arrowright");
    expect.verifySteps(["name_search"]);
});

test.tags("desktop");
test("no crash when search component is destroyed with input", async () => {
    const def = Promise.withResolvers();
    onRpc("web_read", () => def.promise);
    defineWebModels();
    await mountWebClient();
    await getService("action").doAction(1);
    expect(".o_list_view").toHaveCount(1);
    await contains(".o_data_cell:eq(0)").click();
    expect(".o_list_view").toHaveCount(1);
    await editSearch("Jethalal");
    def.resolve();
    await animationFrame();
    await runAllTimers();
    expect(".o_form_view").toHaveCount(1);
});

test("search on full query without waiting for display synchronisation", async () => {
    /* Typically a barcode scan where the dropdown display doesn't have the time to update */
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchMenuTypes: [],
        searchViewId: false,
    });

    await editSearch("01234");
    expect(".o-dropdown-item:first").toHaveText("Search Foo for: 01234");
    await press("5");
    expect(".o-dropdown-item:first").toHaveText("Search Foo for: 01234");
    await press("6");
    expect(".o-dropdown-item:first").toHaveText("Search Foo for: 01234");
    await keyDown("Enter");
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "0123456"]]);
});

test("default non existent many2one", async () => {
    patchWithCleanup(console, {
        error: (msg) => {
            expect.step(`console.error: "${msg}"`);
        },
    });
    Partner._records = [];
    onRpc("partner", "read", ({ args }) => {
        expect.step(`partner read`);
        expect(args).toEqual([45, ["display_name"]]);
    });
    onRpc("partner", "web_search_read", ({ kwargs }) => {
        expect(kwargs.domain).toEqual([["bar", "!=", false]]);
        expect.step(`web_search_read`);
    });

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "partner",
        searchViewId: false,
        searchViewArch: `
            <search>
                <field name="bar"/>
            </search>
        `,
        context: {
            search_default_bar: [45],
        },
    });
    expect.verifySteps([
        "partner read",
        `console.error: "The autocomplete value for bar has not been found: the record with id 45 doesn't seem to exist"`,
    ]);
    expect(searchBar.env.searchModel.domain).toEqual([]);
    expect(".o_searchview_facet").toHaveCount(0);
});
