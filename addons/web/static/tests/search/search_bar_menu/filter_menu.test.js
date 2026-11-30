import { expect, test } from "@odoo/hoot";
import { queryAll, queryAllTexts, queryFirst, queryOne } from "@odoo/hoot-dom";
import { animationFrame, mockDate } from "@odoo/hoot-mock";
import {
    addNewRule,
    clickOnButtonAddBranch,
    clickOnButtonAddRule,
    getCurrentOperator,
    getCurrentPath,
    getCurrentValue,
    label,
    openModelFieldSelectorPopover,
    selectOperator,
    SELECTORS,
    selectValue,
    toggleConnector,
} from "@web/../tests/core/tree_editor/condition_tree_editor_test_helpers";
import {
    contains,
    defineModels,
    fields,
    getFacetTexts,
    isItemSelected,
    isOptionSelected,
    mockService,
    models,
    mountWithSearch,
    onRpc,
    openAddCustomFilterDialog,
    serverState,
    toggleMenuItem,
    toggleMenuItemOption,
    toggleSearchBarMenu,
} from "@web/../tests/web_test_helpers";
import { Foo, Partner, defineSearchBarModels } from "./models";

import { SearchBar } from "@web/search/search_bar/search_bar";
import { SearchBarMenu } from "@web/search/search_bar_menu/search_bar_menu";

defineSearchBarModels();

test("simple rendering with no filter", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
    });
    await toggleSearchBarMenu();
    expect(".o_menu_item").toHaveCount(1);
    expect(".dropdown-divider").toHaveCount(0);
    expect(".dropdown-item").toHaveCount(1);
    expect(`.dropdown-item`).toHaveText("Custom Filter...");
});

test("simple rendering with a single filter", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Foo" name="foo" domain="[]"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    expect(`.o_menu_item`).toHaveCount(2);
    expect(`.o_menu_item[role=menuitemcheckbox]`).toHaveCount(1);
    expect(queryFirst`.o_menu_item`).toHaveProperty("ariaChecked", "false");
    expect(`.dropdown-divider`).toHaveCount(1);
    expect(`.o_menu_item:nth-of-type(2)`).toHaveText("Custom Filter...");
});

test(`toggle a "simple" filter in filter menu works`, async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Foo" name="foo" domain="[('foo', '=', 'qsdf')]"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    expect(getFacetTexts()).toEqual([]);
    expect(isItemSelected("Foo")).toBe(false);
    expect(searchBar.env.searchModel.domain).toEqual([]);
    expect(".o_menu_item[role=menuitemcheckbox]").toHaveCount(1);
    expect(queryFirst`.o_menu_item`).toHaveProperty("ariaChecked", "false");

    await toggleMenuItem("Foo");
    expect(queryFirst`.o_menu_item`).toHaveProperty("ariaChecked", "true");
    expect(getFacetTexts()).toEqual(["Foo"]);
    expect(`.o_searchview .o_searchview_facet .o_searchview_facet_label`).toHaveCount(1);
    expect(isItemSelected("Foo")).toBe(true);
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "=", "qsdf"]]);

    await toggleMenuItem("Foo");
    expect(getFacetTexts()).toEqual([]);
    expect(isItemSelected("Foo")).toBe(false);
    expect(searchBar.env.searchModel.domain).toEqual([]);
});

test("filter by a date field using period works", async () => {
    mockDate("2017-03-22T01:00:00");

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
            </search>
        `,
        context: { search_default_date_field: 1 },
    });
    await toggleSearchBarMenu();

    // default filter should be activated with the global default period 'this_month'
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-03-01"],
        ["date_field", "<=", "2017-03-31"],
    ]);
    expect(isItemSelected("Date")).toBe(true);
    expect(isOptionSelected("Date", "March")).toBe(true);
    expect(queryAllTexts`.o-dropdown--menu .o_item_option`).toEqual([
        "Today",
        "This Week",
        "This Month",
        "This Quarter",
        "This Year",
        "March",
        "February",
        "January",
        "Q4",
        "Q3",
        "Q2",
        "Q1",
        "2017",
        "2016",
        "2015",
    ]);

    await toggleMenuItemOption("Date", "March");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2017"]);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "February");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-02-01"],
        ["date_field", "<=", "2017-02-28"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: February 2017"]);
    expect(isOptionSelected("Date", "February")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "February");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2017"]);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "January");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-01-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: January 2017"]);
    expect(isOptionSelected("Date", "January")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "Q4");
    expect(searchBar.env.searchModel.domain).toEqual([
        "|",
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-01-31"],
        "&",
        ["date_field", ">=", "2017-10-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: January 2017/Q4 2017"]);
    expect(isOptionSelected("Date", "January")).toBe(true);
    expect(isOptionSelected("Date", "Q4")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "January");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-10-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: Q4 2017"]);
    expect(isOptionSelected("Date", "Q4")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "Q4");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2017"]);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "Q1");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-03-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: Q1 2017"]);
    expect(isOptionSelected("Date", "Q1")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "Q1");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2017"]);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "2017");
    expect(searchBar.env.searchModel.domain).toEqual([]);
    expect(getFacetTexts()).toEqual([]);

    await toggleMenuItem("Date");
    await toggleMenuItemOption("Date", "2017");
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2017"]);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "2016");
    expect(searchBar.env.searchModel.domain).toEqual([
        "|",
        "&",
        ["date_field", ">=", "2016-01-01"],
        ["date_field", "<=", "2016-12-31"],
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2016/2017"]);
    expect(isOptionSelected("Date", "2016")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "2015");
    expect(searchBar.env.searchModel.domain).toEqual([
        "|",
        "&",
        ["date_field", ">=", "2015-01-01"],
        ["date_field", "<=", "2015-12-31"],
        "|",
        "&",
        ["date_field", ">=", "2016-01-01"],
        ["date_field", "<=", "2016-12-31"],
        "&",
        ["date_field", ">=", "2017-01-01"],
        ["date_field", "<=", "2017-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: 2015/2016/2017"]);
    expect(isOptionSelected("Date", "2015")).toBe(true);
    expect(isOptionSelected("Date", "2016")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);

    await toggleMenuItemOption("Date", "March");
    expect(searchBar.env.searchModel.domain).toEqual([
        "|",
        "&",
        ["date_field", ">=", "2015-03-01"],
        ["date_field", "<=", "2015-03-31"],
        "|",
        "&",
        ["date_field", ">=", "2016-03-01"],
        ["date_field", "<=", "2016-03-31"],
        "&",
        ["date_field", ">=", "2017-03-01"],
        ["date_field", "<=", "2017-03-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: March 2015/March 2016/March 2017"]);
    expect(isOptionSelected("Date", "March")).toBe(true);
    expect(isOptionSelected("Date", "2015")).toBe(true);
    expect(isOptionSelected("Date", "2016")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);
});

test("filter by a date field using period works even in January", async () => {
    mockDate("2017-01-07T03:00:00");

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="some_filter" date="date_field" default_period="month-1"/>
            </search>
        `,
        context: { search_default_some_filter: 1 },
    });
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "2016-12-01"],
        ["date_field", "<=", "2016-12-31"],
    ]);
    expect(getFacetTexts()).toEqual(["Date: December 2016"]);

    await toggleSearchBarMenu();
    expect(isItemSelected("Date")).toBe(true);
    expect(isOptionSelected("Date", "December")).toBe(true);
    expect(isOptionSelected("Date", "2016")).toBe(true);
});

test("`context` key in <filter> is used", async () => {
    const searchBarMenu = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Filter" name="some_filter" domain="[]" context="{'coucou_1': 1}"/>
            </search>
        `,
        context: { search_default_some_filter: 1 },
    });
    expect(searchBarMenu.env.searchModel.context).toEqual({
        coucou_1: 1,
        lang: "en",
        tz: "taht",
        uid: 7,
        allowed_company_ids: [1],
    });
});

test("Filter with JSON-parsable domain works", async () => {
    const searchBarMenu = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Foo" name="gently_weeps" domain="[[&quot;foo&quot;,&quot;=&quot;,&quot;Gently Weeps&quot;]]"/>
            </search>
        `,
        context: { search_default_gently_weeps: 1 },
    });
    expect(searchBarMenu.env.searchModel.domain).toEqual([["foo", "=", "Gently Weeps"]]);
});

test("filter with date attribute set as search_default", async () => {
    mockDate("2019-07-31T13:43:00");

    await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field" default_period="month-1"/>
            </search>
        `,
        context: { search_default_date_field: true },
    });
    expect(getFacetTexts()).toEqual(["Date: June 2019"]);
});

test("filter with multiple values in default_period date attribute set as search_default", async () => {
    mockDate("2019-07-31T13:43:00");

    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field" default_period="year,year-1"/>
            </search>
        `,
        context: { search_default_date_field: true },
    });
    await toggleSearchBarMenu();
    expect(isItemSelected("Date")).toBe(true);
    expect(isOptionSelected("Date", "2019")).toBe(true);
    expect(isOptionSelected("Date", "2018")).toBe(true);
});

test("date filter with custom option set as default_period", async () => {
    mockDate("2019-07-31T13:43:00");

    const searchBarMenu = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field" default_period="custom_date_field_today">
                    <filter name="date_field_today" string="Now" domain="[('date_field', '=', context_today().strftime('%Y-%m-%d'))]"/>
                </filter>
            </search>
        `,
        context: { search_default_date_field: true },
    });
    await toggleSearchBarMenu();
    expect(isItemSelected("Date")).toBe(true);
    expect(isOptionSelected("Date", "Now")).toBe(true);
    expect(searchBarMenu.env.searchModel.domain).toEqual([["date_field", "=", "2019-07-31"]]);
});

test("date filter with default_period in the context", async () => {
    mockDate("2019-07-31T13:43:00");

    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        context: { search_default_date_field: "year-1,month-1" },
    });
    await toggleSearchBarMenu();
    expect(isItemSelected("Date")).toBe(true);
    expect(isOptionSelected("Date", "June")).toBe(true);
    expect(isOptionSelected("Date", "2018")).toBe(true);
});

for (const contextValue of ["True", "1"]) {
    test(`date filter with search_default with a value of "${contextValue}" in the context`, async () => {
        mockDate("2019-07-31T13:43:00");
        const searchBarMenu = await mountWithSearch(SearchBarMenu, {
            resModel: "foo",
            searchViewId: false,
            searchMenuTypes: ["filter"],
            searchViewArch: `
                <search>
                    <filter string="Date" name="date_field" date="date_field" default_period="custom_date_field_today">
                        <filter name="date_field_today" string="Now" domain="[('date_field', '=', context_today().strftime('%Y-%m-%d'))]"/>
                    </filter>
                </search>
            `,
            context: { search_default_date_field: contextValue },
        });
        await toggleSearchBarMenu();
        expect(isItemSelected("Date")).toBe(true);
        expect(isOptionSelected("Date", "Now")).toBe(true);
        expect(searchBarMenu.env.searchModel.domain).toEqual([["date_field", "=", "2019-07-31"]]);
    });
}

test("date filter with a relative option set as default_period", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field" default_period="today"/>
            </search>
        `,
        context: { search_default_date_field: true },
    });
    await toggleSearchBarMenu();

    // The relative option is active, and no period option was activated alongside it.
    expect(isOptionSelected("Date", "Today")).toBe(true);
    expect(isOptionSelected("Date", "March")).toBe(false);
    expect(isOptionSelected("Date", "2017")).toBe(false);
    expect(getFacetTexts()).toEqual(["Date: Mar 22"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today"],
        ["date_field", "<", "today +1d"],
    ]);
});

test("date filter with a relative option as search_default value in the context", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
            </search>
        `,
        context: { search_default_date_field: "this_week" },
    });
    await toggleSearchBarMenu();

    expect(isOptionSelected("Date", "This Week")).toBe(true);
    expect(isOptionSelected("Date", "March")).toBe(false);
    expect(getFacetTexts()).toEqual(["Date: Week 12, Mar 19 - Mar 25"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =week_start"],
        ["date_field", "<", "today =week_start +1w"],
    ]);

    // Should also be able to navigate
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Date: Week 11, Mar 12 - Mar 18"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =week_start -1w"],
        ["date_field", "<", "today =week_start"],
    ]);
});

test("date filter with a shifted relative option as search_default value in the context", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
            </search>
        `,
        context: { search_default_date_field: "this_week-1" },
    });
    await toggleSearchBarMenu();
    // No option is active on a shifted period: the item is not opened.
    await toggleMenuItem("Date");

    expect(isOptionSelected("Date", "This Week")).toBe(false);
    expect(isOptionSelected("Date", "March")).toBe(false);
    expect(getFacetTexts()).toEqual(["Date: Week 11, Mar 12 - Mar 18"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =week_start -1w"],
        ["date_field", "<", "today =week_start"],
    ]);

    // Should also be able to navigate
    await contains(`.o_searchview_facet [aria-label="Next period"]`).click();
    expect(getFacetTexts()).toEqual(["Date: Week 12, Mar 19 - Mar 25"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =week_start"],
        ["date_field", "<", "today =week_start +1w"],
    ]);
});

test("date filter with a shifted relative option set as default_period", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field" default_period="today+1"/>
            </search>
        `,
        context: { search_default_date_field: true },
    });

    expect(getFacetTexts()).toEqual(["Date: Mar 23"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today +1d"],
        ["date_field", "<", "today +2d"],
    ]);
});

test("relative option wins over the period options declared with it", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
            </search>
        `,
        context: { search_default_date_field: "year-1,this_month" },
    });
    await toggleSearchBarMenu();

    expect(isOptionSelected("Date", "This Month")).toBe(true);
    expect(isOptionSelected("Date", "2016")).toBe(false);
    expect(getFacetTexts()).toEqual(["Date: March"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =1d"],
        ["date_field", "<", "today =1d +1m"],
    ]);
});

test("filter by a date field using relative smart dates works", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Date");

    // Relative options appear before the period options
    expect(queryAllTexts`.o-dropdown--menu .o_item_option`.slice(0, 5)).toEqual([
        "Today",
        "This Week",
        "This Month",
        "This Quarter",
        "This Year",
    ]);

    // Select "This Month" → relative smart-date range anchored on the month start
    await toggleMenuItemOption("Date", "This Month");
    expect(isOptionSelected("Date", "This Month")).toBe(true);
    expect(getFacetTexts()).toEqual(["Date: March"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =1d"],
        ["date_field", "<", "today =1d +1m"],
    ]);

    // Switching to "This Week" replaces "This Month" (exclusive within relative group)
    await toggleMenuItemOption("Date", "This Week");
    expect(isOptionSelected("Date", "This Month")).toBe(false);
    expect(isOptionSelected("Date", "This Week")).toBe(true);
    expect(getFacetTexts()).toEqual(["Date: Week 12, Mar 19 - Mar 25"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =week_start"],
        ["date_field", "<", "today =week_start +1w"],
    ]);

    // Deselect "This Week" → no filter
    await toggleMenuItemOption("Date", "This Week");
    expect(isOptionSelected("Date", "This Week")).toBe(false);
    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);
});

test("period and relative options of a date filter are mutually exclusive", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Date");

    // Select a period option (a month auto-selects its year).
    await toggleMenuItemOption("Date", "March");
    expect(isOptionSelected("Date", "March")).toBe(true);
    expect(isOptionSelected("Date", "2017")).toBe(true);
    expect(getFacetTexts()).toEqual(["Date: March 2017"]);

    // Activating a relative option clears the period selection.
    await toggleMenuItemOption("Date", "This Month");
    expect(isOptionSelected("Date", "This Month")).toBe(true);
    expect(isOptionSelected("Date", "March")).toBe(false);
    expect(isOptionSelected("Date", "2017")).toBe(false);
    expect(getFacetTexts()).toEqual(["Date: March"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", ">=", "today =1d"],
        ["date_field", "<", "today =1d +1m"],
    ]);

    // Activating a period option again clears the relative selection.
    await toggleMenuItemOption("Date", "March");
    expect(isOptionSelected("Date", "March")).toBe(true);
    expect(isOptionSelected("Date", "This Month")).toBe(false);
    expect(getFacetTexts()).toEqual(["Date: March 2017"]);
});

test("filter by a date range matches the records overlapping the period", async () => {
    mockDate("2017-03-22T01:00:00"); // Wednesday

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field" end_date="date_field_end"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Date");

    // A record without an end date ends when it starts.
    await toggleMenuItemOption("Date", "March");
    expect(getFacetTexts()).toEqual(["Date: March 2017"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", "<=", "2017-03-31"],
        "|",
        ["date_field_end", ">=", "2017-03-01"],
        "&",
        ["date_field_end", "=", false],
        ["date_field", ">=", "2017-03-01"],
    ]);

    await toggleMenuItemOption("Date", "This Week");
    expect(getFacetTexts()).toEqual(["Date: Week 12, Mar 19 - Mar 25"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", "<", "today =week_start +1w"],
        "|",
        ["date_field_end", ">=", "today =week_start"],
        "&",
        ["date_field_end", "=", false],
        ["date_field", ">=", "today =week_start"],
    ]);

    // The relative option can still be shifted from its facet.
    await contains(`.o_searchview_facet [aria-label="Previous period"]`).click();
    expect(getFacetTexts()).toEqual(["Date: Week 11, Mar 12 - Mar 18"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["date_field", "<", "today =week_start"],
        "|",
        ["date_field_end", ">=", "today =week_start -1w"],
        "&",
        ["date_field_end", "=", false],
        ["date_field", ">=", "today =week_start -1w"],
    ]);
});

test("Inner filter: toggle", async () => {
    const searchBarMenu = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Foo">
                    <filter string="Abcd" name="abcd" domain="[('foo', '=', 'abcd')]"/>
                    <filter string="Qsdf" name="qsdf" domain="[('foo', '=', 'qsdf')]"/>
                </filter>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");
    expect(isItemSelected("Foo")).toBe(false);
    expect(`.o_item_option`).toHaveCount(2);

    await contains(`.o_item_option:eq(1)`).click();
    expect(isItemSelected("Foo")).toBe(true);
    expect(searchBarMenu.env.searchModel.domain).toEqual([["foo", "=", "qsdf"]]);

    await contains(`.o_item_option:eq(0)`).click();
    expect(isItemSelected("Foo")).toBe(true);
    expect(searchBarMenu.env.searchModel.domain).toEqual([
        "|",
        ["foo", "=", "abcd"],
        ["foo", "=", "qsdf"],
    ]);
});

test("Inner filter: domain is correctly combined with other filters", async () => {
    const searchBarMenu = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Foo">
                    <filter string="Abcd" name="abcd" domain="[('foo', '=', 'abcd')]"/>
                    <filter string="Qsdf" name="qsdf" domain="[('foo', '=', 'qsdf')]"/>
                </filter>
                <filter string="Bar" name="bar" domain="[('bar', '=', 'meow')]"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");
    await contains(`.o_item_option:eq(0)`).click();
    await contains(`.o_menu_item:eq(1)`).click();
    expect(isItemSelected("Foo")).toBe(true);
    expect(isItemSelected("Bar")).toBe(true);
    expect(searchBarMenu.env.searchModel.domain).toEqual([
        "|",
        ["foo", "=", "abcd"],
        ["bar", "=", "meow"],
    ]);

    await contains(`.o_menu_item:eq(1)`).click();
    await toggleMenuItem("Foo");
    expect(`.o_item_option`).toHaveCount(0);
    expect(isItemSelected("Foo")).toBe(true);
    expect(isItemSelected("Bar")).toBe(false);
    expect(searchBarMenu.env.searchModel.domain).toEqual([["foo", "=", "abcd"]]);
});

test("filter domains are correcly combined by OR and AND", async () => {
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Filter Group 1" name="f_1_g1" domain="[['foo', '=', 'f1_g1']]"/>
                <separator/>
                <filter string="Filter 1 Group 2" name="f1_g2" domain="[['foo', '=', 'f1_g2']]"/>
                <filter string="Filter 2 GROUP 2" name="f2_g2" domain="[['foo', '=', 'f2_g2']]"/>
            </search>
        `,
        context: {
            search_default_f_1_g1: true,
            search_default_f1_g2: true,
            search_default_f2_g2: true,
        },
    });
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["foo", "=", "f1_g1"],
        "|",
        ["foo", "=", "f1_g2"],
        ["foo", "=", "f2_g2"],
    ]);
    expect(getFacetTexts()).toEqual(["Filter Group 1", "Filter 1 Group 2\nor\nFilter 2 GROUP 2"]);
});

test("arch order of groups of filters preserved", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="1" name="coolName1" date="date_field"/>
                <separator/>
                <filter string="2" name="coolName2" date="date_field"/>
                <separator/>
                <filter string="3" name="coolName3" domain="[]"/>
                <separator/>
                <filter string="4" name="coolName4" domain="[]"/>
                <separator/>
                <filter string="5" name="coolName5" domain="[]"/>
                <separator/>
                <filter string="6" name="coolName6" domain="[]"/>
                <separator/>
                <filter string="7" name="coolName7" domain="[]"/>
                <separator/>
                <filter string="8" name="coolName8" domain="[]"/>
                <separator/>
                <filter string="9" name="coolName9" domain="[]"/>
                <separator/>
                <filter string="10" name="coolName10" domain="[]"/>
                <separator/>
                <filter string="11" name="coolName11" domain="[]"/>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    expect(`.o_filter_menu .o_menu_item`).toHaveCount(12);
    expect(queryAllTexts`.o_filter_menu .o_menu_item:not(.o_add_custom_filter)`).toEqual(
        "1,2,3,4,5,6,7,8,9,10,11".split(",")
    );
});

test("Open 'Custom Filter' dialog", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search></search>`,
    });
    await toggleSearchBarMenu();
    expect(queryAllTexts`.o_filter_menu .dropdown-item`).toEqual(["Custom Filter..."]);
    expect(".modal").toHaveCount(0);

    await openAddCustomFilterDialog();
    expect(".modal").toHaveCount(1);
    expect(".modal header").toHaveText("Custom Filter");
    expect(".modal .o_domain_selector").toHaveCount(1);
    expect(".modal .o_domain_selector .o_tree_editor_condition").toHaveCount(1);
    expect(queryAllTexts`.modal footer button`).toEqual(["Search", "Discard"]);
});

test("Default leaf in 'Custom Filter' dialog is based on ID (if no special fields on model)", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    expect(".modal .o_domain_selector .o_tree_editor_condition").toHaveCount(1);
    expect(".o_tree_editor_condition .o_model_field_selector_chain_part").toHaveCount(1);
    expect(getCurrentPath()).toBe("Id");
});

test("Default leaf in 'Custom Filter' dialog is based on first special field (if any special fields on model)", async () => {
    defineModels([class Country extends models.Model {}]);
    Foo._fields.country_id = fields.Many2one({ string: "Country", relation: "country" });
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    expect(".modal .o_domain_selector .o_tree_editor_condition").toHaveCount(1);
    expect(".o_tree_editor_condition .o_model_field_selector_chain_part").toHaveCount(1);
    expect(getCurrentPath()).toBe("Country");
});

test("Default connector is '|' (any)", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    expect(".modal .o_domain_selector .o_tree_editor_condition").toHaveCount(1);
    expect(".o_tree_editor_condition .o_model_field_selector_chain_part").toHaveCount(1);
    expect(getCurrentPath()).toBe("Id");
    expect(SELECTORS.connectorValue).toHaveCount(1);

    await addNewRule();
    expect(SELECTORS.connectorValue).toHaveCount(1);
    expect(SELECTORS.connectorValue).toHaveText("any");
    expect(".modal .o_domain_selector .o_tree_editor_condition").toHaveCount(2);
});

test("Add a custom filter", async () => {
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter string="Filter" name="filter" domain="[('foo', '=', 'abc')]"/>
            </search>
        `,
        context: {
            search_default_filter: true,
        },
    });
    expect(getFacetTexts()).toEqual(["Filter"]);
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "=", "abc"]]);

    await toggleSearchBarMenu();
    expect(".o_filter_menu .o_menu_item:not(.o_add_custom_filter)").toHaveCount(1);

    await openAddCustomFilterDialog();
    await addNewRule();
    await toggleConnector();
    await clickOnButtonAddBranch(-1);
    await clickOnButtonAddRule(-1);
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual(["Filter", "Id = ( )", "Id = ( )", "Id = ( )"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["foo", "=", "abc"],
        "&",
        ["id", "in", []],
        "&",
        ["id", "in", []],
        "|",
        ["id", "in", []],
        ["id", "in", []],
    ]);

    // open again the search menu -> the custom filter should not be displayed
    await toggleSearchBarMenu();
    expect(".o_filter_menu .o_menu_item:not(.o_add_custom_filter)").toHaveCount(1);
});

test("Add a custom filter containing an expression", async () => {
    serverState.debug = "1";

    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("foo", "in", [uid, 1, "a"])]`
    );
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Foo = uid or 1 or "a"`]);
    expect(searchBar.env.searchModel.domain).toEqual([
        ["foo", "in", [7, 1, "a"]], // uid = 7
    ]);
});

test("Add a custom filter containing a between operator", async () => {
    serverState.debug = "1";
    Foo._fields.int = fields.Integer({ string: "Int" });

    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("int", "between", [0, 10])]`
    );
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Int between 0 and 10`]);
    expect(searchBar.env.searchModel.domain).toEqual(["&", ["int", ">=", 0], ["int", "<=", 10]]);
});

test("consistent display of ! in debug mode", async () => {
    serverState.debug = "1";

    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `["!", "|", ("foo", "=", 1 ), ("id", "=", 2)]`
    );
    expect(SELECTORS.connectorValue).toHaveText("none");

    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`! ( Foo = 1 or Id = Missing record )`]);
    expect(searchBar.env.searchModel.domain).toEqual(["!", "|", ["foo", "=", 1], ["id", "=", 2]]);
});

test("display of (not) set in facets", async () => {
    Foo._fields.boolean = fields.Boolean();
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });

    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await openModelFieldSelectorPopover();
    await contains(".o_model_field_selector_popover_item_name:contains(Boolean)").click();
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Boolean ${label("set")}`]);
    expect(searchBar.env.searchModel.domain).toEqual([["boolean", "!=", false]]);

    await contains(".o_searchview_facet_label").click();
    await selectOperator("not set");
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Boolean ${label("not set")}`]);
    expect(searchBar.env.searchModel.domain).toEqual([["boolean", "=", false]]);
});

test("relative date and datetime fields facets display", async () => {
    serverState.debug = "1";
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });
    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);

    // Pick a datetime field and select relative range option
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await openModelFieldSelectorPopover();
    await contains(".o_model_field_selector_popover_item_name:contains(create_date)").click();
    await selectValue("relativeRange");

    // First test -5 months labels
    await contains(`${SELECTORS.valueEditor} input[type="number"]`).edit(-5, { instantly: true });
    await contains(`${SELECTORS.valueEditor} select:last`).select('"month"');
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual(["Created on is in last 5 months"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["create_date", ">=", "today -5m"],
        ["create_date", "<", "today"],
    ]);

    // Then test +6 weeks weeks labels
    await contains(".o_searchview_facet_label").click();
    await contains(`${SELECTORS.valueEditor} input[type="number"]`).edit(6, { instantly: true });
    await contains(`${SELECTORS.valueEditor} select:last`).select('"week"');
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual(["Created on is in next 6 weeks"]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["create_date", ">", "today +1d"],
        ["create_date", "<=", "today +6w +1d"],
    ]);
});

test("Add a custom filter: notification on invalid domain", async () => {
    serverState.debug = "1";
    mockService("notification", {
        add(message, options) {
            expect.step("notification");
            expect(message).toBe("Domain is invalid. Please correct it");
            expect(options).toEqual({ type: "danger" });
        },
    });

    onRpc("/web/domain/validate", () => false);
    await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });

    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(`[(uid, uid, uid)]`);
    await contains(".modal footer button").click();
    expect(".modal .o_domain_selector").toHaveCount(1);
    expect.verifySteps(["notification"]);
});

test("display names in facets", async () => {
    serverState.debug = "1";
    Partner._records = [
        { id: 1, name: "John" },
        { id: 2, name: "David" },
    ];
    Foo._rec_name = "foo";
    Foo._records = [{ id: 2, foo: "Paul" }];

    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("bar", "=", 1 ), ("bar", "in", [2, 5555]), ("bar", "!=", false), ("id", "=", 2)]`
    );
    await contains(".modal footer button").click();

    expect(getFacetTexts()).toEqual([
        "Bar = John",
        "Bar = David or Missing record",
        `Bar ${label("set")}`,
        "Id = Paul",
    ]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "&",
        ["bar", "=", 1],
        "&",
        ["bar", "in", [2, 5555]],
        "&",
        ["bar", "!=", false],
        ["id", "=", 2],
    ]);
});

test("display names in facets (with a property)", async () => {
    serverState.debug = "1";
    Partner._records = [{ id: 1, name: "John" }];

    onRpc("/web/domain/validate", () => true);
    onRpc("parent.model", "web_search_read", () => ({
        records: [
            {
                id: 1337,
                display_name: "First Parent",
                properties_definition: [
                    {
                        name: "m2o",
                        type: "many2one",
                        string: "M2O",
                        comodel: "partner",
                    },
                ],
            },
        ],
    }));

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("properties.m2o", "=", 1)]`
    );
    await contains(".modal footer button").click();

    expect(getFacetTexts()).toEqual(["Properties \u2794 M2O = John"]);
    expect(searchBar.env.searchModel.domain).toEqual([["properties.m2o", "=", 1]]);
});

test("group by properties", async () => {
    onRpc("web_search_read", () => {
        expect.step("definitionFetched");
        return {
            records: [
                {
                    id: 1337,
                    display_name: "First Parent",
                    properties_definition: [
                        {
                            name: "my_text",
                            type: "text",
                            string: "My Text",
                        },
                        {
                            name: "my_partner",
                            type: "many2one",
                            string: "My Partner",
                            comodel: "partner",
                        },
                        {
                            name: "my_datetime",
                            type: "datetime",
                            string: "My Datetime",
                        },
                    ],
                },
                {
                    id: 1338,
                    display_name: "Second Parent",
                    properties_definition: [
                        {
                            name: "my_integer",
                            type: "integer",
                            string: "My Integer",
                        },
                    ],
                },
            ],
        };
    });

    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter string="Properties" name="properties" context="{'group_by': 'properties'}"/>
            </search>
        `,
        hideCustomGroupBy: true,
        searchMenuTypes: ["groupBy"],
    });
    // definition is fetched only when we open the properties menu
    expect.verifySteps([]);

    await contains(".o_searchview_input").click();
    // definition is fetched only when we open the properties menu
    expect.verifySteps([]);
    expect(queryAllTexts`.o_menu_item`).toEqual(["Properties"]);

    await contains(".o_accordion_toggle").click();
    await animationFrame();
    // now that we open the properties we fetch the definition
    expect.verifySteps(["definitionFetched"]);
    expect(queryAllTexts`.o_accordion_values .dropdown-item`).toEqual([
        "My Text (First Parent)",
        "My Partner (First Parent)",
        "My Datetime (First Parent)",
        "My Integer (Second Parent)",
    ]);

    // open the datetime item
    await contains(queryAll`.o_accordion_values .dropdown-item`[2]).click();
    expect(queryAllTexts`.o_accordion_values .o_accordion_values .dropdown-item`).toEqual([
        "Year",
        "Quarter",
        "Month",
        "Week",
        "Day",
    ]);
    expect(searchBar.env.searchModel.groupBy).toEqual([]);
    expect(getFacetTexts()).toEqual([]);

    await contains(queryAll`.o_accordion_values .o_accordion_values .dropdown-item`[1]).click();
    await animationFrame();
    expect(searchBar.env.searchModel.groupBy).toEqual(["properties.my_datetime:quarter"]);
    expect(getFacetTexts()).toEqual(["My Datetime: Quarter"]);
});

test("shorten descriptions of long lists", async function () {
    serverState.debug = "1";
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    const values = new Array(500).fill(42525245);
    await contains(`.o_domain_selector_debug_container textarea`).edit(
        `[("id", "in", [${values}])]`
    );
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([
        "Id = Missing record or Missing record or Missing record or Missing record or ...",
    ]);
    expect(searchBar.env.searchModel.domain).toEqual([["id", "in", values]]);
});

test(`"in range" facets`, async () => {
    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search/>`,
    });
    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await openModelFieldSelectorPopover();
    await contains(
        ".o_model_field_selector_popover .o_model_field_selector_popover_item_name:contains(Birthday)"
    ).click();
    await addNewRule();
    await selectValue("dateRange");
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([
        "Birthday between 03/11/2019 and 03/11/2019 or Birthday is in Today",
    ]);
    expect(searchBar.env.searchModel.domain).toEqual([
        "|",
        "&",
        ["birthday", ">=", "2019-03-11"],
        ["birthday", "<=", "2019-03-11"],
        "&",
        ["birthday", ">=", "today"],
        ["birthday", "<", "today +1d"],
    ]);
});

test(`Custom filter with "&"" as value`, async function () {
    serverState.debug = "1";
    Foo._fields.active = fields.Boolean();

    onRpc("/web/domain/validate", () => true);
    const searchBar = await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `<search />`,
    });
    expect(getFacetTexts()).toEqual([]);
    expect(searchBar.env.searchModel.domain).toEqual([]);

    await toggleSearchBarMenu();
    await openAddCustomFilterDialog();
    await contains(`.o_domain_selector_debug_container textarea`).edit(`[("foo", "ilike", "&")]`);
    await contains(".modal footer button").click();
    expect(getFacetTexts()).toEqual([`Foo contains &`]);
    expect(searchBar.env.searchModel.domain).toEqual([["foo", "ilike", "&"]]);
});

test("lazy selection filter", async () => {
    const searchBar = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Selection" name="selection_filter">
                    <field name="selection"/>
                </filter>
            </search>
        `,
    });
    await toggleSearchBarMenu();
    expect(`.o_menu_item`).toHaveCount(2);
    expect(`.o_accordion_toggle`).toHaveText("Selection");
    await contains(`.o_accordion_toggle`).click();
    expect(`.o_accordion_values .o_item_option`).toHaveCount(3);
    expect(queryAllTexts(`.o_accordion_values .o_item_option`)).toEqual(["ABC", "DEF", "GHI"]);
    await toggleMenuItemOption("Selection", "ABC");
    expect(searchBar.env.searchModel.domain).toEqual([["selection", "=", "abc"]]);
});

test("lazy many2one filter", async () => {
    Partner._records = [
        { id: 1, name: "John" },
        { id: 2, name: "David" },
        { id: 3, name: "Bertrand" },
        { id: 4, name: "Christophe" },
        { id: 5, name: "Jean-Edouard" },
        { id: 6, name: "Serge" },
        { id: 7, name: "Amelie" },
        { id: 8, name: "Sarah" },
        { id: 9, name: "Tristan" },
        { id: 10, name: "Paul" },
    ];
    onRpc("partner", "web_search_read", ({ kwargs }) => {
        expect(kwargs.specification).toEqual({
            display_name: {},
            id: {},
        });
        expect(kwargs.domain).toEqual([["bar", "!=", false]]);
        expect.step(`web_search_read ${kwargs.limit} partners`);
    });
    const searchBar = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Bar" name="m2o">
                    <field name="bar" domain="[('bar', '!=', False)]"/>
                </filter>
            </search>
        `,
    });
    expect.verifySteps([]);
    await toggleSearchBarMenu();
    expect(`.o_menu_item`).toHaveCount(2);
    expect(`.o_accordion_toggle`).toHaveText("Bar");
    await contains(`.o_accordion_toggle`).click();
    expect.verifySteps(["web_search_read 8 partners"]);
    expect(`.o_accordion_values .o_item_option`).toHaveCount(9);
    expect(queryAllTexts(`.o_accordion_values .o_item_option`)).toEqual([
        "John",
        "David",
        "Bertrand",
        "Christophe",
        "Jean-Edouard",
        "Serge",
        "Amelie",
        "Sarah",
        "More...",
    ]);
    await toggleMenuItemOption("Bar", "Christophe");
    expect(searchBar.env.searchModel.domain).toEqual([["bar", "=", 4]]);
    await toggleMenuItemOption("Bar", "More...");
    expect.verifySteps(["web_search_read 16 partners"]);
    expect(`.o_accordion_values .o_item_option`).toHaveCount(10);
    expect(queryAllTexts(`.o_accordion_values .o_item_option`)).toEqual([
        "John",
        "David",
        "Bertrand",
        "Christophe",
        "Jean-Edouard",
        "Serge",
        "Amelie",
        "Sarah",
        "Tristan",
        "Paul",
    ]);
});

test("Date filters have 'Custom Date...' option, that opens prefilled domain editor", async () => {
    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter string="Date" name="date" date="date_field"/>
            </search>
        `,
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("Date");

    // "Custom Date..." appears at the bottom of the accordion
    expect(".o_accordion_values .o_add_custom_filter").toHaveText("Custom Date...");
    await contains(".o_accordion_values .o_add_custom_filter").click();

    expect(".modal").toHaveCount(1);
    expect(".modal header").toHaveText("Custom Filter");
    expect(".modal .o_domain_selector").toHaveCount(1);

    // Domain selector is pre-filled with the date field "is in" "Today"
    expect(getCurrentPath()).toBe("Date");
    expect(getCurrentOperator()).toBe("is in");
    expect(getCurrentValue()).toBe("Today");
});

test("'Custom Date...' of a date range filter is prefilled with today's bounds", async () => {
    mockDate("2017-03-22T01:00:00");

    await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchMenuTypes: ["filter"],
        searchViewId: false,
        searchViewArch: `
            <search>
                <filter string="Date" name="date" date="date_field" end_date="date_field_end"/>
            </search>
        `,
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("Date");
    await contains(".o_accordion_values .o_add_custom_filter").click();

    // The overlap cannot be expressed with the relative "is in" operator, which
    // works on a single field: the dialog gets the bounds of the current day,
    // as actual dates the value editors can read back.
    expect(".modal .o_domain_selector").toHaveCount(1);
    expect(getCurrentPath(0)).toBe("Date");
    expect(getCurrentValue(0)).toBe("03/22/2017");
    expect(getCurrentPath(1)).toBe("End Date");
    expect(getCurrentValue(1)).toBe("03/22/2017");
});

test("lazy many2one filter with multiple domains", async () => {
    Partner._records = [
        { id: 1, name: "John" },
        { id: 2, name: "David" },
    ];
    onRpc("partner", "web_search_read", ({ kwargs }) => {
        expect(kwargs.domain).toEqual([["bar", "!=", false]]);
        expect.step(`web_search_read`);
    });
    const searchBar = await mountWithSearch(SearchBarMenu, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Bar" name="m2o" domain="[('foo', '!=', 'a')]">
                    <field name="bar" domain="[('bar', '!=', False)]"/>
                </filter>
            </search>
        `,
    });
    expect.verifySteps([]);
    await toggleSearchBarMenu();
    expect(`.o_menu_item`).toHaveCount(2);
    expect(`.o_accordion_toggle`).toHaveText("Bar");
    await contains(`.o_accordion_toggle`).click();
    expect.verifySteps(["web_search_read"]);
    expect(`.o_accordion_values .o_item_option`).toHaveCount(2);
    expect(queryAllTexts(`.o_accordion_values .o_item_option`)).toEqual(["John", "David"]);
    await toggleMenuItemOption("Bar", "David");
    expect(searchBar.env.searchModel.domain).toEqual(["&", ["foo", "!=", "a"], ["bar", "=", 2]], {
        message:
            "domain on filter is combined with the option, field domain is applied to the option search",
    });
});

test("an active relative filter keeps its accordion state when reopening the menu", async () => {
    // This feature is well tested with default filter in other test, here we test only user interactions
    mockDate("2017-03-22T01:00:00"); // Wednesday
    await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `
            <search>
                <filter string="Date" name="date_field" date="date_field"/>
                <separator/>
                <filter string="Birthday" name="birthday" date="birthday"/>
            </search>
        `,
    });
    const dateRoot = () => queryOne`.o_menu_item:text(Date)`.parentElement;
    const dateOptions = () => queryAllTexts(".o_item_option", { root: dateRoot() });
    const birthdayOptions = () =>
        queryAll(".o_item_option", { root: queryOne`.o_menu_item:text(Birthday)`.parentElement });

    // Nothing is active yet: both date accordions are collapsed on open.
    await toggleSearchBarMenu();
    expect(dateOptions()).toHaveLength(0);
    expect(birthdayOptions()).toHaveLength(0);

    // Unfold "Date" and activate a relative option.
    await toggleMenuItem("Date");
    await toggleMenuItemOption("Date", "This Week");
    expect(isOptionSelected("Date", "This Week")).toBe(true);

    // Close and reopen the whole menu. Because a relative option is active, the
    // "Date" accordion should comes back unfolded, while "Birthday" stays collapsed.
    await toggleSearchBarMenu(); // close
    await toggleSearchBarMenu(); // reopen
    expect(isOptionSelected("Date", "This Week")).toBe(true);
    expect(dateOptions().slice(0, 5)).toEqual([
        "Today",
        "This Week",
        "This Month",
        "This Quarter",
        "This Year",
    ]);
    expect(birthdayOptions()).toHaveLength(0);

    // A manual collapse only lasts for the current menu session and does not
    // deactivate the filter (the facet stays).
    await toggleMenuItem("Date"); // collapse
    expect(dateOptions()).toHaveLength(0);
    expect(getFacetTexts()).toEqual(["Date: Week 12, Mar 19 - Mar 25"]);

    // Reopening re-mounts the accordions and forgets that manual collapse, so
    // the still-active relative filter unfolds "Date" again on its own.
    await toggleSearchBarMenu(); // close
    await toggleSearchBarMenu(); // reopen
    expect(dateOptions().slice(0, 5)).toEqual([
        "Today",
        "This Week",
        "This Month",
        "This Quarter",
        "This Year",
    ]);
    expect(isOptionSelected("Date", "This Week")).toBe(true);

    // Deactivate the filter
    await toggleMenuItemOption("Date", "This Week");
    await toggleSearchBarMenu(); // close
    await toggleSearchBarMenu(); // reopen
    expect(dateOptions()).toHaveLength(0); // Should not open with deactivated filter
    expect(birthdayOptions()).toHaveLength(0);
});

test("menu items keep reflecting a restored search state", async () => {
    // Switching view imports the exported state into a new search model, in
    // which the menu must stay in sync. The filter only comes from that state.
    const searchModel = JSON.stringify({
        nextGroupId: 2,
        nextGroupNumber: 2,
        nextId: 2,
        query: [],
        searchItems: {
            1: {
                id: 1,
                type: "filter",
                name: "foo",
                description: "Foo",
                domain: `[('foo', '=', 'qsdf')]`,
                groupId: 1,
                groupNumber: 1,
            },
        },
        sections: [],
    });
    await mountWithSearch(SearchBar, {
        resModel: "foo",
        searchViewId: false,
        searchMenuTypes: ["filter"],
        searchViewArch: `<search/>`,
        globalState: { searchModel },
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");
    expect(getFacetTexts()).toEqual(["Foo"]);
    expect(isItemSelected("Foo")).toBe(true);

    await toggleMenuItem("Foo");
    expect(getFacetTexts()).toEqual([]);
    expect(isItemSelected("Foo")).toBe(false);
});
