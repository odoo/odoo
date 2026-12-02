import { animationFrame, expect, mockDate, queryAllTexts, test } from "@odoo/hoot";
import {
    contains,
    defineModels,
    editFavoriteName,
    fields,
    getService,
    makeMockServer,
    mockService,
    models,
    mountView,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
    saveFavorite,
    serverState,
    switchView,
    toggleMenuItem,
    toggleMenuItemOption,
    toggleSaveFavorite,
    toggleSearchBarMenu,
    validateSearch,
} from "@web/../tests/web_test_helpers";
import {
    checkDatasets,
    checkLabels,
    checkLegend,
    checkMeasure,
    checkModeIs,
    checkTooltip,
    checkYTicks,
    clickOnDataset,
    clickOnLegend,
    clickSort,
    getChart,
    getGraphModel,
    getGraphModelMetaData,
    getGraphRenderer,
    getModeButton,
    getScaleY,
    getYAxisLabel,
    selectMode,
    setupChartJsForTests,
} from "./graph_test_helpers";

import { onPatched } from "@odoo/owl";
import { DEFAULT_BG, getBorderWhite, getColors, lightenColor } from "@web/core/colors/colors";
import { Domain } from "@web/core/domain";
import { SampleServer } from "@web/model/sample_server";
import { GraphArchParser } from "@web/views/graph/graph_arch_parser";
import { GraphRenderer } from "@web/views/graph/graph_renderer";
import { WebClient } from "@web/webclient/webclient";

class Color extends models.Model {
    name = fields.Char();

    _records = [
        {
            id: 1,
            name: "black",
        },
        {
            id: 2,
            name: "red",
        },
    ];
}

class Product extends models.Model {
    name = fields.Char();

    _records = [
        {
            id: 100,
            name: "xphone",
        },
        {
            id: 200,
            name: "xpad",
        },
    ];
}

class Foo extends models.Model {
    bar = fields.Boolean({ default: false });
    color_id = fields.Many2one({ relation: "color" });
    color_ids = fields.Many2many({ relation: "color" });
    date = fields.Date();
    foo = fields.Integer();
    product_id = fields.Many2one({ relation: "product" });
    revenue = fields.Float();

    _records = [
        {
            id: 1,
            foo: 3,
            bar: true,
            product_id: 100,
            date: "2016-01-01",
            revenue: 1,
            color_ids: [2],
        },
        {
            id: 2,
            foo: 53,
            bar: true,
            product_id: 100,
            color_id: 2,
            date: "2016-01-03",
            revenue: 2,
            color_ids: [1],
        },
        {
            id: 3,
            foo: 2,
            bar: true,
            product_id: 100,
            date: "2016-03-04",
            revenue: 3,
            color_ids: [1, 2],
        },
        {
            id: 4,
            foo: 24,
            product_id: 100,
            date: "2016-03-07",
            revenue: 4,
            color_ids: [2],
        },
        {
            id: 5,
            foo: 4,
            product_id: 200,
            date: "2016-05-01",
            revenue: 5,
            color_ids: [1, 2],
        },
        {
            id: 6,
            foo: 63,
            product_id: 200,
        },
        {
            id: 7,
            foo: 42,
            product_id: 200,
        },
        {
            id: 8,
            foo: 48,
            product_id: 200,
            date: "2016-04-01",
            revenue: 8,
        },
    ];
    _views = {
        search: /* xml */ `
            <search>
                <filter name="false_domain" string="False Domain" domain="[(0, '=', 1)]" />
                <filter name="filter_with_context"
                    string="Filter With Context"
                    domain="[]"
                    context="{ 'graph_measure': 'foo', 'graph_mode': 'line', 'graph_groupbys': ['color_id'] }"
                />
                <filter name="group_by_color" string="Color" context="{ 'group_by': 'color_id' }" />
                <filter name="group_by_product" string="Product" context="{ 'group_by': 'product_id' }" />
            </search>
        `,
    };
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

    _records = [
        { id: 1, name: "USD", symbol: "$", position: "before" },
        { id: 2, name: "EUR", symbol: "€", position: "after" },
    ];
}

class User extends models.Model {
    _name = "res.users";

    name = fields.Char();

    has_group() {
        return true;
    }
}

defineModels([Foo, Color, Product, Currency, User]);

setupChartJsForTests();

function mockFilledTemporalReadGroup() {
    // the MockServer doesn't handle fill_temporal: simulate it with an empty day in the range
    onRpc("formatted_read_group", ({ kwargs }) => {
        expect.step(`fill_temporal: ${kwargs.context.fill_temporal}`);
        return ["2016-01-01", "2016-01-02", "2016-01-03"].map((day, index) => ({
            "date:day": [day, day],
            __extra_domain: [["date", "=", day]],
            __count: index === 1 ? 0 : 1,
        }));
    });
}

test('graph view with "class" attribute', async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph class="foobar-class"/>`,
    });
    expect(".o_graph_view").toHaveClass("foobar-class");
});

test("simple bar chart rendering", async () => {
    const view = await mountView({ type: "graph", resModel: "foo" });

    const { measure, mode, order, stacked } = getGraphModelMetaData(view);

    expect(".o_graph_view").toHaveClass("o_view_controller");
    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(measure).toBe("__count", {
        message: `the active measure should be "__count" by default`,
    });
    expect(mode).toBe("bar", { message: "should be in bar chart mode by default" });
    expect(order).toBe(null, { message: "should not be ordered by default" });
    expect(stacked).toBe(true, { message: "bar charts should be stacked by default" });

    checkLabels(view, ["Total"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label", "stack"], {
        backgroundColor: "#36A2EBFF",
        borderColor: undefined,
        data: [8],
        label: "Count",
        stack: "",
    });
    checkLegend(view, []);
    checkMeasure(view, "__count");
    checkTooltip(view, { lines: [{ label: "Total", value: "8" }] }, 0);
});

test("simple bar chart rendering with no data", async () => {
    Foo._records = [];

    const view = await mountView({ type: "graph", resModel: "foo" });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(".o_nocontent_help").toHaveCount(0);
    checkLabels(view, []);
    checkDatasets(view, [], []);
});

test("simple bar chart rendering (one groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false", "true"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: "#36A2EBFF",
        borderColor: undefined,
        data: [5, 3],
        label: "Count",
    });
    // No legend when there's only one groupBy: already shown in the measures button
    checkLegend(view, []);
    checkMeasure(view, "__count");
    checkTooltip(view, { lines: [{ label: "false", value: "5" }] }, 0);
    checkTooltip(view, { lines: [{ label: "true", value: "3" }] }, 1);
});

test("simple bar chart rendering (two groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false", "true"]);
    checkDatasets(
        view,
        ["backgroundColor", "borderColor", "data", "label"],
        [
            {
                backgroundColor: "#36A2EBFF",
                borderColor: undefined,
                data: [1, 3],
                label: "xphone",
            },
            {
                backgroundColor: "#FF6384FF",
                borderColor: undefined,
                data: [4, 0],
                label: "xpad",
            },
            {
                backgroundColor: "#343a40",
                borderColor: "rgba(0,0,0,.3)",
                data: [5, 3],
                label: "Sum",
            },
        ]
    );
    checkLegend(view, ["xphone", "xpad", "Sum"]);
    checkTooltip(view, { lines: [{ label: "false / xphone", value: "1" }] }, 0, 0);
    checkTooltip(view, { lines: [{ label: "true / xphone", value: "3" }] }, 1, 0);
    checkTooltip(view, { lines: [{ label: "false / xpad", value: "4" }] }, 0, 1);
    checkTooltip(view, { lines: [{ label: "true / xpad", value: "0" }] }, 1, 1);
});

test("bar chart many2many groupBy", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" type="measure" />
                <field name="color_ids" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["black", "red", "None"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: "#36A2EBFF",
        borderColor: undefined,
        data: [10, 13, 8],
        label: "Revenue",
    });
    checkLegend(view, []);
    checkMeasure(view, "revenue");
    checkTooltip(view, { lines: [{ label: "black", value: "10" }], title: "Revenue" }, 0);
    checkTooltip(view, { lines: [{ label: "red", value: "13" }], title: "Revenue" }, 1);
    checkTooltip(view, { lines: [{ label: "None", value: "8" }], title: "Revenue" }, 2);
});

test("differentiate many2many values with same label", async () => {
    Color._records.push({ id: 3, name: "red" });
    Foo._records.push({ color_ids: [3], revenue: 14 });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" type="measure" />
                <field name="color_ids" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["black", "red", "red (2)", "None"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: "#36A2EBFF",
        borderColor: undefined,
        data: [10, 13, 14, 8],
        label: "Revenue",
    });
    checkTooltip(view, { lines: [{ label: "black", value: "10" }], title: "Revenue" }, 0);
    checkTooltip(view, { lines: [{ label: "red", value: "13" }], title: "Revenue" }, 1);
    checkTooltip(view, { lines: [{ label: "red (2)", value: "14" }], title: "Revenue" }, 2);
    checkTooltip(view, { lines: [{ label: "None", value: "8" }], title: "Revenue" }, 3);
});

test("line chart rendering (no groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `<graph type="line" />`,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(getGraphModelMetaData(view).mode).toBe("line");
    checkLabels(view, ["", "Total", ""]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label", "stack"], {
        backgroundColor: "#9bd1f5",
        borderColor: "#36A2EBFF",
        data: [undefined, 8],
        label: "Count",
        stack: undefined,
    });
    checkLegend(view, []);
    checkMeasure(view, "__count");
    checkTooltip(view, { lines: [{ label: "Total", value: "8" }] }, 1);
});

test("line chart rendering (one groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="bar" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false", "true"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: "#9bd1f5",
        borderColor: "#36A2EBFF",
        data: [5, 3],
        label: "Count",
    });
    checkLegend(view, []);
    checkMeasure(view, "__count");
    checkTooltip(view, { lines: [{ label: "false", value: "5" }] }, 0);
    checkTooltip(view, { lines: [{ label: "true", value: "3" }] }, 1);
});

test("line chart rendering (two groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line" stacked="0">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false", "true"]);
    checkDatasets(
        view,
        ["backgroundColor", "borderColor", "data", "label"],
        [
            {
                backgroundColor: "#9bd1f5",
                borderColor: "#36A2EBFF",
                data: [1, 3],
                label: "xphone",
            },
            {
                backgroundColor: "#ffb1c2",
                borderColor: "#FF6384FF",
                data: [4, 0],
                label: "xpad",
            },
        ]
    );
    checkLegend(view, ["xphone", "xpad"]);
    checkTooltip(
        view,
        {
            lines: [
                { label: "false / xpad", value: "4" },
                { label: "false / xphone", value: "1" },
            ],
        },
        0
    );
    checkTooltip(
        view,
        {
            lines: [
                { label: "true / xphone", value: "3" },
                { label: "true / xpad", value: "0" },
            ],
        },
        1
    );
});

test("line chart many2many groupBy", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="revenue" type="measure" />
                <field name="color_ids" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["black", "red"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: "#9bd1f5",
        borderColor: "#36A2EBFF",
        data: [10, 13],
        label: "Revenue",
    });
    checkLegend(view, []);
    checkMeasure(view, "revenue");
    checkTooltip(view, { lines: [{ label: "black", value: "10" }], title: "Revenue" }, 0);
    checkTooltip(view, { lines: [{ label: "red", value: "13" }], title: "Revenue" }, 1);
});

test("Check if values in tooltip are correctly sorted when groupBy filter are applied", async () => {
    Foo._records = [
        { product_id: 100, foo: 1, revenue: 12 },
        { product_id: 100, foo: 2, revenue: 5 },
        { product_id: 100, foo: 3, revenue: 1.45e2 },
        { product_id: 100, foo: 4, revenue: -9 },
        { product_id: 200, foo: 5, revenue: 0 },
        { product_id: 200, foo: 6, revenue: -1 },
        { product_id: 200, foo: 7, revenue: Math.PI },
        { product_id: 200, foo: 8, revenue: 80.67 },
    ];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: `
                <graph type="line" stacked="0">
                    <field name="revenue" type="measure"/>
                    <field name="product_id"/>
                    <field name="foo"/>
                </graph>
            `,
    });
    checkTooltip(
        view,
        {
            lines: [
                { label: "xphone / 3", value: "145.00" },
                { label: "xphone / 1", value: "12.00" },
                { label: "xphone / 2", value: "5.00" },
                { label: "xphone / 5", value: "0.00" },
                { label: "xphone / 6", value: "0.00" },
                { label: "xphone / 7", value: "0.00" },
                { label: "xphone / 8", value: "0.00" },
                { label: "xphone / 4", value: "-9.00" },
            ],
            title: "Revenue",
        },
        0
    );
    checkTooltip(
        view,
        {
            lines: [
                { label: "xpad / 8", value: "80.67" },
                { label: "xpad / 7", value: "3.14" },
                { label: "xpad / 1", value: "0.00" },
                { label: "xpad / 2", value: "0.00" },
                { label: "xpad / 3", value: "0.00" },
                { label: "xpad / 4", value: "0.00" },
                { label: "xpad / 5", value: "0.00" },
                { label: "xpad / 6", value: "-1.00" },
            ],
            title: "Revenue",
        },
        1
    );
});

test("format total in hh:mm when measure is unit_amount", async () => {
    Foo._fields.unit_amount = fields.Float({ string: "Unit Amount" });
    Foo._records = [{ id: 1, unit_amount: 8 }];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="unit_amount" type="measure" widget="float_time" options="{'numeric': 1}" />
            </graph>
        `,
    });

    const { measure, fieldAttrs } = getGraphModelMetaData(view);

    expect(".o_graph_view").toHaveClass("o_view_controller");
    expect("div.o_graph_canvas_container canvas").toHaveCount(1);
    expect(measure).toBe("unit_amount", { message: `the measure should be "unit_amount"` });
    checkLegend(view, []);
    checkMeasure(view, "unit_amount");
    checkLabels(view, ["Total"]);
    expect(fieldAttrs[measure].widget).toBe("float_time", {
        message: "should be a float_time widget",
    });
    checkYTicks(view, ["0:00", "1:00", "2:00", "3:00", "4:00", "5:00", "6:00", "7:00", "8:00"]);
    checkTooltip(view, { title: "Unit Amount", lines: [{ label: "Total", value: "8:00" }] }, 0);
});

test("Stacked button visible in the line chart", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });
    const model = getGraphModel(view);

    await selectMode("line");

    checkModeIs(view, "line");
    expect(model.metaData.stacked).toBe(true, { message: "graph should be stacked." });
    expect(getScaleY(view).stacked).toBe(true, {
        message: "The y axes should have stacked property set to true",
    });
    expect(`[name="switchStacked"]`).toHaveCount(1);

    await contains(`[name="switchStacked"]`).click();

    expect(model.metaData.stacked).toBe(false, {
        message: "graph should be a classic line chart.",
    });
    expect(getScaleY(view).stacked).toBe(undefined, {
        message: "The y axes should have stacked property set to undefined",
    });
});

test("switch labels target their own view when mounted twice", async () => {
    const arch = /* xml */ `
        <graph type="line">
            <field name="bar" />
            <field name="product_id" />
        </graph>
    `;
    const view1 = await mountView({ type: "graph", resModel: "foo", arch });
    const view2 = await mountView({ type: "graph", resModel: "foo", arch });

    await contains(`label:contains(Stacked):eq(1)`).click();

    expect(getGraphModel(view1).metaData.stacked).toBe(true);
    expect(getGraphModel(view2).metaData.stacked).toBe(false);
});

test("Stacked line prop click false", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    await contains(`[name="switchStacked"]`).click();

    expect(getGraphModel(view).metaData.stacked).toBe(false, {
        message: "graph should be a classic line chart.",
    });
    expect(!!getScaleY(view).stacked).toBe(false, {
        message:
            "the y axes should have a stacked property set to false since the stacked property in line chart is false.",
    });
    expect(getGraphRenderer(view).getElementOptions().line.fill).toBe(false, {
        message: "The fill property should be false since the stacked property is false.",
    });

    const expectedDatasets = [
        {
            backgroundColor: "#9bd1f5",
            borderColor: "#36A2EBFF",
            pointBackgroundColor: "#36A2EBFF",
        },
        {
            backgroundColor: "#ffb1c2",
            borderColor: "#FF6384FF",
            pointBackgroundColor: "#FF6384FF",
        },
    ];
    const keysToEvaluate = ["backgroundColor", "borderColor", "pointBackgroundColor"];
    checkDatasets(view, keysToEvaluate, expectedDatasets);
});

test("Stacked prop and default line chart", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    expect(getGraphModel(view).metaData.mode).toBe("line", {
        message: "should be in line chart mode.",
    });
    expect(getGraphModel(view).metaData.stacked).toBe(true, {
        message: "should be stacked by default.",
    });

    expect(getScaleY(view).stacked).toBe(true, {
        message:
            "the stacked property in y axes should be true when the stacked is enabled in line chart",
    });
    expect(getGraphRenderer(view).getElementOptions().line.fill).toBe(true, {
        message: "The fill property should be true to add backgroundColor in line chart.",
    });

    const expectedDatasets = [];
    const keysToEvaluate = ["backgroundColor", "borderColor", "pointBackgroundColor"];
    const datasets = getChart(view).data.datasets;
    const colors = getColors(undefined, "sm");
    for (let i = 0; i < datasets.length; i++) {
        const expectedColor = colors[i];
        expectedDatasets.push({
            backgroundColor: lightenColor(expectedColor, 0.5),
            borderColor: expectedColor,
            pointBackgroundColor: expectedColor,
        });
    }
    checkDatasets(view, keysToEvaluate, expectedDatasets);
});

test("Cumulative prop and default line chart", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line" stacked="0">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    expect(getGraphModel(view).metaData.mode).toBe("line", {
        message: "should be in line chart mode.",
    });
    expect(getGraphModel(view).metaData.cumulated).toBe(false, {
        message: "should not be cumulative by default.",
    });

    await contains(`[name="switchCumulated"]`).click();

    expect(getGraphModel(view).metaData.cumulated).toBe(true, {
        message: "should be in cumulative",
    });
    const expectedDatasets = [
        {
            data: [1, 4],
        },
        {
            data: [4, 4],
        },
    ];
    checkDatasets(view, ["data"], expectedDatasets);
});

test("Default cumulative prop", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line" stacked="0" cumulated="1">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    expect(getGraphModel(view).metaData.mode).toBe("line", {
        message: "should be in line chart mode.",
    });
    expect(getGraphModel(view).metaData.cumulated).toBe(true, {
        message: "should be in cumulative",
    });
    expect(getGraphModel(view).metaData.cumulatedStart).toBe(false, {
        message: "should have cumulated start opted-out",
    });
});

test("Cumulative prop and cumulated start", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line" stacked="0" cumulated="1" cumulated_start="1">
                <field name="date" />
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="filter_after_march"
                    string="After March 2016"
                    domain="[['date', '>=', '2016-03-01']]"
                    />
            </search>
        `,
        context: {
            search_default_filter_after_march: 1,
        },
    });

    expect(getGraphModel(view).metaData.mode).toBe("line", {
        message: "should be in line chart mode",
    });
    expect(getGraphModel(view).metaData.cumulated).toBe(true, {
        message: "should be in cumulative",
    });
    expect(getGraphModel(view).metaData.cumulatedStart).toBe(true, {
        message: "should have cumulated start opted-in",
    });

    const expectedDatasets = [
        {
            data: [4, 4, 4],
        },
        {
            data: [0, 1, 2],
        },
    ];
    checkDatasets(view, ["data"], expectedDatasets);
});

test("bar chart: all dates switch is not visible when the x-axis is not a date", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
    });
    expect(`[name="switchAllDates"]`).toHaveCount(0);
});

test("bar chart: all dates switch is only visible in bar mode when grouped by date", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:month"],
        arch: /* xml */ `<graph/>`,
    });
    expect(`[name="switchAllDates"]`).toHaveCount(1);
    expect(`[name="switchAllDates"]`).not.toBeChecked();

    await selectMode("line");
    expect(`[name="switchAllDates"]`).toHaveCount(0);
    await selectMode("pie");
    expect(`[name="switchAllDates"]`).toHaveCount(0);
    await selectMode("bar");
    expect(`[name="switchAllDates"]`).toHaveCount(1);
});

test("bar chart: all dates switch is visible when grouped by datetime", async () => {
    Foo._fields.datetime = fields.Datetime();
    await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["datetime:month"],
        arch: /* xml */ `<graph/>`,
    });
    expect(`[name="switchAllDates"]`).toHaveCount(1);
});

test("bar chart: all dates switch displays empty dates", async () => {
    mockFilledTemporalReadGroup();
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:day"],
        arch: /* xml */ `<graph/>`,
    });
    expect.verifySteps(["fill_temporal: true"]);
    expect(getGraphModelMetaData(view).allDates).toBe(false);
    checkLabels(view, ["2016-01-01", "2016-01-03"]);
    checkDatasets(view, ["data"], { data: [1, 1] });

    await contains(`[name="switchAllDates"]`).click();
    expect(`[name="switchAllDates"]`).toBeChecked();
    expect(getGraphModelMetaData(view).allDates).toBe(true);
    checkLabels(view, ["2016-01-01", "2016-01-02", "2016-01-03"]);
    checkDatasets(view, ["data"], { data: [1, 0, 1] });

    await contains(`[name="switchAllDates"]`).click();
    expect(getGraphModelMetaData(view).allDates).toBe(false);
    checkLabels(view, ["2016-01-01", "2016-01-03"]);
    // toggling the switch doesn't reload the data
    expect.verifySteps([]);
});

test("bar chart: all dates can be activated through the context", async () => {
    mockFilledTemporalReadGroup();
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:day"],
        arch: /* xml */ `<graph/>`,
        context: { graph_all_dates: true },
    });
    expect.verifySteps(["fill_temporal: true"]);
    expect(`[name="switchAllDates"]`).toBeChecked();
    checkLabels(view, ["2016-01-01", "2016-01-02", "2016-01-03"]);
});

test("bar chart: all dates context key is saved in favorites", async () => {
    onRpc("create_filter", ({ args }) => {
        expect.step("create_filter");
        expect(args[0].context.graph_all_dates).toBe(true);
        return [1];
    });
    await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:day"],
        arch: /* xml */ `<graph/>`,
    });
    await contains(`[name="switchAllDates"]`).click();
    await toggleSaveFavorite();
    await editFavoriteName("All dates");
    await saveFavorite();
    expect.verifySteps(["create_filter"]);
});

test("bar chart: all dates with a sub-groupby doesn't display a 'None' dataset", async () => {
    // the MockServer doesn't handle fill_temporal: the empty day has no product
    onRpc("formatted_read_group", () => [
        {
            "date:day": ["2016-01-01", "2016-01-01"],
            product_id: [100, "xphone"],
            __extra_domain: [],
            __count: 1,
        },
        {
            "date:day": ["2016-01-02", "2016-01-02"],
            product_id: false,
            __extra_domain: [],
            __count: 0,
        },
        {
            "date:day": ["2016-01-03", "2016-01-03"],
            product_id: [200, "xpad"],
            __extra_domain: [],
            __count: 1,
        },
    ]);
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:day", "product_id"],
        arch: /* xml */ `<graph/>`,
        context: { graph_all_dates: true },
    });
    checkLabels(view, ["2016-01-01", "2016-01-02", "2016-01-03"]);
    checkDatasets(
        view,
        ["label", "data"],
        [
            { label: "xphone", data: [1, 0, 0] },
            { label: "xpad", data: [0, 0, 1] },
            { label: "Sum", data: [1, 0, 1] },
        ]
    );
    checkLegend(view, ["xphone", "xpad", "Sum"]);
});

test("displaying line chart with only 1 data point", async () => {
    // this test makes sure the line chart does not crash when only one data
    // point is displayed.
    Foo._records = Foo._records.filter((id) => id === 1);

    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `<graph type="line" stacked="0" />`,
    });

    expect("canvas").toHaveCount(1);
});

test("pie chart rendering (no groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `<graph type="pie" />`,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(getGraphModelMetaData(view).mode).toBe("pie");
    checkLabels(view, ["Total"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label", "stack"], {
        backgroundColor: ["#36A2EBFF"],
        borderColor: getBorderWhite(),
        data: [8],
        label: "",
        stack: undefined,
    });
    checkLegend(view, "Total");
    checkTooltip(view, { lines: [{ label: "Total", value: "8 (100.00%)" }] }, 0);
});

test("pie chart rendering (one groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="pie">
                <field name="bar" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false", "true"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data"], {
        backgroundColor: ["#36A2EBFF", "#FF6384FF"],
        borderColor: getBorderWhite(),
        data: [5, 3],
    });
    checkLegend(view, ["false", "true"]);
    checkTooltip(view, { lines: [{ label: "false", value: "5 (62.50%)" }] }, 0);
    checkTooltip(view, { lines: [{ label: "true", value: "3 (37.50%)" }] }, 1);
});

test("pie chart many2many groupby", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="pie">
                <field name="revenue" type="measure" />
                <field name="color_ids" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["black", "red", "None"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data"], {
        backgroundColor: ["#36A2EBFF", "#FF6384FF", "#4BC0C0FF"],
        borderColor: getBorderWhite(),
        data: [10, 13, 8],
    });
    checkLegend(view, ["black", "red", "None"]);
    checkTooltip(view, { lines: [{ label: "black", value: "10 (32.26%)" }], title: "Revenue" }, 0);
    checkTooltip(view, { lines: [{ label: "red", value: "13 (41.94%)" }], title: "Revenue" }, 1);
    checkTooltip(view, { lines: [{ label: "None", value: "8 (25.81%)" }], title: "Revenue" }, 2);
});

test("pie chart rendering (two groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="pie">
                <field name="bar" />
                <field name="product_id" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false / xphone", "false / xpad", "true / xphone"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: ["#36A2EBFF", "#FF6384FF", "#4BC0C0FF"],
        borderColor: getBorderWhite(),
        data: [1, 4, 3],
        label: "",
    });
    checkLegend(view, ["false / xphone", "false / xpad", "true / xphone"]);
    checkTooltip(view, { lines: [{ label: "false / xphone", value: "1 (12.50%)" }] }, 0);
    checkTooltip(view, { lines: [{ label: "false / xpad", value: "4 (50.00%)" }] }, 1);
    checkTooltip(view, { lines: [{ label: "true / xphone", value: "3 (37.50%)" }] }, 2);
});

test("pie chart rendering (no data)", async () => {
    Foo._records = [];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `<graph type="pie" />`,
    });

    checkLabels(view, ["No data"]);
    checkDatasets(
        view,
        ["backgroundColor", "borderColor", "data", "label"],
        [
            {
                backgroundColor: [DEFAULT_BG],
                borderColor: getBorderWhite(),
                data: [1],
                label: "",
            },
        ]
    );
    checkLegend(view, ["No data"]);
    checkTooltip(view, { lines: [{ label: "No data", value: "0 (100.00%)" }] }, 0);
});

test("pie chart rendering (mix of positive and negative values)", async () => {
    Foo._records = [
        { bar: true, revenue: 2 },
        { bar: false, revenue: -3 },
    ];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="pie">
                <field name="revenue" type="measure" />
                <field name="bar" />
            </graph>
        `,
    });

    expect(".o_view_nocontent").toHaveCount(0);
    expect(".o_graph_canvas_container").toHaveCount(1);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label", "stack"], {
        backgroundColor: ["#36A2EBFF"],
        borderColor: getBorderWhite(),
        data: [2],
        label: "",
        stack: undefined,
    });
});

test("pie chart toggling dataset hides label", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph type="pie"/>`,
    });
    checkLabels(view, ["Total"]);
    await clickOnLegend(view, "Total");
    expect(getChart(view).legend.legendItems[0].hidden).toBe(true);
});

test("mode props", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `<graph type="pie" />`,
    });

    expect(getGraphModelMetaData(view).mode).toBe("pie", {
        message: "should be in pie chart mode",
    });
    expect(getChart(view).config.type).toBe("pie");
});

test("field id not in groupBy", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="id" />
            </graph>
        `,
    });

    checkLabels(view, ["Total"]);
    checkDatasets(view, ["backgroundColor", "data", "label", "stack"], {
        backgroundColor: "#36A2EBFF",
        data: [8],
        label: "Count",
        stack: "",
    });
    checkLegend(view, []);
    checkMeasure(view, "__count");
});

test("props modifications", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="group_by_color" string="Color" context="{ 'group_by': 'color_id' }" />
            </search>
        `,
    });

    checkModeIs(view, "bar");
    expect(getYAxisLabel(view)).toBe("Count");

    await selectMode("line");

    checkModeIs(view, "line");

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Revenue");

    expect(getYAxisLabel(view)).toBe("Revenue");

    await toggleSearchBarMenu();
    await toggleMenuItem("Color");

    checkModeIs(view, "line");
    expect(getYAxisLabel(view)).toBe("Revenue");
});

test("switching mode", async () => {
    const view = await mountView({ type: "graph", resModel: "foo" });

    checkModeIs(view, "bar");

    await selectMode("bar"); // click on the active mode does not change anything

    checkModeIs(view, "bar");

    await selectMode("line");

    checkModeIs(view, "line");

    await selectMode("pie");

    checkModeIs(view, "pie");
});

test("switching measure", async () => {
    const view = await mountView({ type: "graph", resModel: "foo" });

    await contains(`.o_report_measures`).click();

    checkMeasure(view, "__count");

    await toggleMenuItem("Foo");

    checkMeasure(view, "foo");

    // in modes other than pie, the menu is closed after each selection
    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Revenue");

    checkMeasure(view, "revenue");
});

test("toggling pie measures and switching chart modes", async () => {
    onRpc("formatted_read_group", ({ kwargs }) => {
        expect.step(kwargs.aggregates.join(","));
    });
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph type="pie"><field name="product_id" /></graph>`,
    });

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Foo");
    checkMeasure(view, ["__count", "foo"]);
    checkDatasets(view, "data", [{ data: [4, 4] }, { data: [82, 157] }]);
    checkLegend(view, ["xphone", "xpad"]);
    checkTooltip(
        view,
        {
            title: "Measures",
            lines: [
                { label: "xphone / Foo", value: "82 (34.31%)" },
                { label: "xphone / Count", value: "4 (50.00%)" },
            ],
        },
        0
    );
    checkTooltip(
        view,
        { title: "Foo", lines: [{ label: "xphone / Foo", value: "82 (34.31%)" }] },
        0,
        1
    );

    // Other modes display only the first measure and preserve the pie selection.
    await contains(`.o_report_measures`).click();
    for (const mode of ["bar", "line"]) {
        await selectMode(mode);
        checkMeasure(view, ["__count", "foo"]);
        checkDatasets(view, ["label", "data"], { label: "Count", data: [4, 4] });
        expect(".o_report_measures").toHaveText("Count");
        await contains(`.o_report_measures`).click();
        expect(queryAllTexts(".o_menu_item.selected")).toEqual(["Count"]);
        await contains(`.o_report_measures`).click();
    }
    await selectMode("pie");
    checkDatasets(view, "data", [{ data: [4, 4] }, { data: [82, 157] }]);

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Count");
    checkMeasure(view, "foo");
    await toggleMenuItem("Foo"); // The last measure cannot be removed.
    checkMeasure(view, "foo");
    expect.verifySteps(["__count", "__count,foo:sum", "__count,foo:sum"]);
});

test("pie measures with matching labels keep separate datasets and number formats", async () => {
    Foo._fields.revenue.string = "Count";
    Foo._records = [
        { id: 1, product_id: 100, revenue: 1.5 },
        { id: 2, product_id: 200, revenue: 2 },
    ];
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph type="pie"><field name="product_id" /></graph>`,
        // Invalid and duplicate entries are discarded from the context list.
        context: { graph_measure: ["__count", "revenue", "missing", "revenue"] },
        searchViewArch: `
            <search>
                <filter name="integer_values" string="Integer values" domain="[('product_id', '=', 200)]" />
            </search>`,
    });

    checkMeasure(view, ["__count", "revenue"]);
    checkDatasets(
        view,
        ["measure", "label", "data"],
        [
            { measure: "__count", label: "Count", data: [1, 1] },
            { measure: "revenue", label: "Count", data: [1.5, 2] },
        ]
    );
    checkTooltip(
        view,
        {
            title: "Measures",
            lines: [
                { label: "xpad / Count", value: "2.00 (57.14%)" },
                { label: "xpad / Count", value: "1 (50.00%)" },
            ],
        },
        1
    );

    // Reloading with integer values resets the decimal formatting for Revenue.
    await toggleSearchBarMenu();
    await toggleMenuItem("Integer values");
    checkTooltip(
        view,
        { title: "Count", lines: [{ label: "xpad / Count", value: "2 (100.00%)" }] },
        0,
        1
    );
});

test("process default view description", async () => {
    expect(new GraphArchParser().parse()).toEqual({
        fields: {},
        fieldAttrs: {},
        groupBy: [],
        measures: [],
    });
});

test("process simple arch (no field tag)", async () => {
    const { env } = await makeMockServer();
    const fooFields = env["foo"]._fields;

    const arch1 = /* xml */ `
        <graph order="ASC" disable_linking="1" type="line" />
    `;

    expect(new GraphArchParser().parse(arch1, fooFields)).toEqual({
        disableLinking: true,
        fields: fooFields,
        fieldAttrs: {},
        groupBy: [],
        measures: [],
        mode: "line",
        order: "ASC",
    });

    const arch2 = /* xml */ `
        <graph disable_linking="0" string="Title" stacked="False" />
    `;

    expect(new GraphArchParser().parse(arch2, fooFields)).toEqual({
        disableLinking: false,
        fields: fooFields,
        fieldAttrs: {},
        groupBy: [],
        measures: [],
        stacked: false,
        title: "Title",
    });
});

test("process arch with field tags", async () => {
    Foo._fields.fighters = fields.Text();

    const { env } = await makeMockServer();
    const fooFields = env["foo"]._fields;

    const arch = /* xml */ `
        <graph type="pie">
            <field name="revenue" type="measure" />
            <field name="date" interval="day" />
            <field name="foo" invisible="False" />
            <field name="bar" invisible="True" string="My invisible field" />
            <field name="id" />
            <field name="fighters" string="FooFighters" />
        </graph>
    `;

    expect(new GraphArchParser().parse(arch, fooFields)).toEqual({
        fields: fooFields,
        fieldAttrs: {
            bar: {
                isInvisible: true,
                options: {},
                string: "My invisible field",
            },
            date: {
                options: {},
            },
            fighters: {
                options: {},
                string: "FooFighters",
            },
            foo: {
                options: {},
            },
            revenue: {
                options: {},
            },
        },
        measure: "revenue",
        measures: ["revenue"],
        groupBy: ["date:day", "foo"],
        mode: "pie",
    });
});

test("process arch with non stored field tags of type measure", async () => {
    Foo._fields.revenue.store = false;

    const { env } = await makeMockServer();
    const fooFields = env["foo"]._fields;
    const arch = `
        <graph>
            <field name="product_id"/>
            <field name="revenue" type="measure"/>
            <field name="foo" type="measure"/>
        </graph>
    `;
    expect(new GraphArchParser().parse(arch, fooFields)).toEqual({
        fields: fooFields,
        fieldAttrs: {
            foo: {
                options: {},
            },
            product_id: {
                options: {},
            },
            revenue: {
                options: {},
            },
        },
        measure: "foo",
        measures: ["revenue", "foo"],
        groupBy: ["product_id"],
    });
});

test("displaying chart data with three groupbys", async () => {
    // this test makes sure the line chart shows all data labels (X axis) when
    // it is grouped by several fields
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="bar">
                <field name="product_id" />
                <field name="bar" />
                <field name="color_id" />
            </graph>
        `,
    });

    checkLabels(view, ["xphone", "xpad"]);
    checkLegend(view, ["false / None", "true / red", "true / None", "Sum"]);

    await selectMode("line");

    checkLabels(view, ["xphone", "xpad"]);
    checkLegend(view, ["false / None", "true / red", "true / None"]);

    await selectMode("pie");

    checkLabels(view, [
        "xphone / false / None",
        "xphone / true / red",
        "xphone / true / None",
        "xpad / false / None",
    ]);
    checkLegend(view, [
        "xphone / false / None",
        "xphone / true / red",
        "xphone / true / None",
        "xpad / false / None",
    ]);
});

test("no content helper", async () => {
    Foo._records = [];

    await mountView({
        type: "graph",
        resModel: "foo",
        noContentHelp: /* xml */ `
            <p class="abc">This helper should not be displayed in graph views</p>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(".o_view_nocontent").toHaveCount(0);
    expect(".abc").toHaveCount(0);
});

test("no content helper after update", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        noContentHelp: /* xml */ `
            <p class="abc">This helper should not be displayed in graph views</p>
        `,
        config: {
            views: [[false, "search"]],
        },
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(".o_view_nocontent").toHaveCount(0);
    expect(".abc").toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("False Domain");

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(".o_view_nocontent").toHaveCount(0);
    expect(".abc").toHaveCount(0);
});

test("display the provided no content helper when search has no matching data", async () => {
    Foo._records = [];

    await mountView({
        type: "graph",
        resModel: "foo",
        noContentHelp: /* xml */ `
            <p class="abc">This helper should be displayed</p>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    expect(".o_view_nocontent").toHaveCount(0);

    await toggleSearchBarMenu();
    await toggleMenuItem("color");

    expect(".o_graph_canvas_container canvas").toHaveCount(0);
    expect(".o_nocontent_help:contains(This helper should be displayed)").toHaveCount(1);
});

test("can reload with other group by", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="group_by_color" string="Color" context="{ 'group_by': 'color_id' }" />
            </search>
        `,
    });

    checkLabels(view, ["xphone", "xpad"]);

    await toggleSearchBarMenu();
    await toggleMenuItem("Color");

    checkLabels(view, ["red", "None"]);
});

test("save params succeeds", async () => {
    expect.assertions(4);

    const expectedContexts = [
        {
            graph_mode: "bar",
            graph_measure: ["__count"],
            graph_groupbys: ["product_id"],
            graph_order: null,
            graph_stacked: true,
            graph_all_dates: false,
            group_by: [],
        },
        {
            graph_mode: "bar",
            graph_measure: ["foo"],
            graph_groupbys: ["product_id"],
            graph_order: null,
            graph_stacked: true,
            graph_all_dates: false,
            group_by: [],
        },
        {
            graph_mode: "line",
            graph_measure: ["foo"],
            graph_cumulated: false,
            graph_groupbys: ["product_id"],
            graph_order: null,
            graph_stacked: true,
            graph_all_dates: false,
            group_by: [],
        },
        {
            graph_mode: "line",
            graph_measure: ["foo"],
            graph_cumulated: false,
            graph_groupbys: ["product_id", "color_id"],
            graph_order: null,
            graph_stacked: true,
            graph_all_dates: false,
            group_by: ["product_id", "color_id"],
        },
    ];

    let serverId = 1;
    onRpc("create_filter", ({ args }) => {
        expect(args[0].context).toEqual(expectedContexts.shift());
        return [serverId++];
    });

    await mountView({
        resModel: "foo",
        type: "graph",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
        searchViewId: false,
        searchViewArch: /* xml */ `
            <search>
                <filter name="false_domain" string="False Domain" domain="[(0, '=', 1)]" />
                <filter name="filter_with_context"
                    string="Filter With Context"
                    domain="[]"
                    context="{ 'graph_measure': 'foo', 'graph_mode': 'line', 'graph_groupbys': ['color_id'] }"
                    />
                <filter name="group_by_color" string="Color" context="{ 'group_by': 'color_id' }" />
                <filter name="group_by_product" string="Product" context="{ 'group_by': 'product_id' }" />
            </search>
        `,
    });

    await toggleSaveFavorite();
    await editFavoriteName("First Favorite");
    await saveFavorite();

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Foo");

    await toggleSaveFavorite();
    await editFavoriteName("Second Favorite");
    await saveFavorite();

    await selectMode("line");

    await toggleSaveFavorite();
    await editFavoriteName("Third Favorite");
    await saveFavorite();

    await toggleMenuItem("Product");
    await toggleMenuItem("Color");

    await editFavoriteName("Fourth Favorite");
    await saveFavorite();
});

test("correctly uses graph_ keys from the context", async () => {
    Foo._records.at(-1).color_id = 1;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
        context: {
            graph_measure: "foo",
            graph_mode: "line",
            graph_groupbys: ["color_id"],
        },
    });

    checkLabels(view, ["black", "red"]);
    checkLegend(view, []);
    checkMeasure(view, "foo");
    checkModeIs(view, "line");
    expect(getYAxisLabel(view)).toBe("Foo");
    expect(getGraphModelMetaData(view).mode).toBe("line");
});

test("correctly uses graph_ keys from the context (at reload)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="context" domain="[]" string="Context" context="{ 'graph_measure': 'foo', 'graph_mode': 'line' }" />
            </search>
        `,
    });

    checkLegend(view, []);
    checkMeasure(view, "__count");
    expect(getYAxisLabel(view)).toBe("Count");
    checkModeIs(view, "bar");

    await toggleSearchBarMenu();
    await toggleMenuItem("Context");

    checkLegend(view, []);
    checkMeasure(view, "foo");
    expect(getYAxisLabel(view)).toBe("Foo");
    checkModeIs(view, "line");
});

test("graph_ keys from the context do not override the user changes", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        context: { graph_measure: "foo", graph_mode: "bar" },
    });
    await selectMode("pie");
    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Revenue");
    checkModeIs(view, "pie");
    checkMeasure(view, ["foo", "revenue"]);
});

test("correctly use group_by key from the context", async () => {
    Foo._records.at(-1).color_id = 1;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="filter_with_context"
                    string="Filter With Context"
                    domain="[]"
                    context="{ 'graph_measure': 'foo', 'graph_mode': 'line', 'graph_groupbys': ['color_id'] }"
                    />
            </search>
        `,
        context: {
            search_default_filter_with_context: 1,
        },
    });

    checkLabels(view, ["black", "red"]);
    checkLegend(view, []);
    checkMeasure(view, "foo");
    checkModeIs(view, "line");
    expect(getYAxisLabel(view)).toBe("Foo");
    expect(getGraphModelMetaData(view).mode).toBe("line");
});

test("an invisible field should not be used as groupBy", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="foo" invisible="1" />
            </graph>
        `,
    });

    checkLabels(view, ["Total"]);
});

test("format values as float in case at least one value is not an number", async () => {
    Foo._records = [
        { bar: false, revenue: 1.5 },
        { bar: true, revenue: 2 },
    ];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" type="measure" />
                <field name="bar" />
            </graph>
        `,
    });

    checkDatasets(view, "data", { data: [1.5, 2] });
    checkLabels(view, ["false", "true"]);
    checkTooltip(view, { title: "Revenue", lines: [{ label: "false", value: "1.50" }] }, 0);
    checkTooltip(view, { title: "Revenue", lines: [{ label: "true", value: "2.00" }] }, 1);
});

test("the active measure description is the arch string attribute in priority", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" type="measure" string="Nirvana" />
                <field name="foo" type="measure" string="FooFighters" />
            </graph>
        `,
    });

    checkTooltip(view, { title: "FooFighters", lines: [{ label: "Total", value: "239" }] }, 0);

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Nirvana");

    checkTooltip(view, { title: "Nirvana", lines: [{ label: "Total", value: "23" }] }, 0);
});

test("reload graph with correct fields", async () => {
    expect.assertions(2);

    onRpc("formatted_read_group", ({ kwargs }) => {
        expect(kwargs.aggregates).toEqual(["__count", "foo:sum"]);
    });

    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="foo" type="measure" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="false_domain" string="False Domain" domain="[(0, '=', 1)]" />
            </search>
        `,
    });

    await toggleSearchBarMenu();
    await toggleMenuItem("False Domain");
});

test("initial groupby is kept when reloading", async () => {
    expect.assertions(8);

    onRpc("formatted_read_group", ({ kwargs }) => {
        expect(kwargs.groupby).toEqual(["product_id"]);
    });
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
                <field name="foo" type="measure" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="false_domain" string="False Domain" domain="[(0, '=', 1)]" />
            </search>
        `,
    });

    checkLabels(view, ["xphone", "xpad"]);
    checkLegend(view, []);
    checkMeasure(view, "foo");
    checkDatasets(view, "data", { data: [82, 157] });
    expect(getYAxisLabel(view)).toBe("Foo");

    await toggleSearchBarMenu();
    await toggleMenuItem("False Domain");
    expect(".o_graph_canvas_container").toHaveCount(0);
});

test("use a many2one as a measure should work (without groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" type="measure" />
            </graph>
        `,
    });

    checkLabels(view, ["Total"]);
    checkLegend(view, []);
    checkMeasure(view, "product_id");
    checkDatasets(view, "data", { data: [2] });
    expect(getYAxisLabel(view)).toBe("Product");
});

test("use a many2one as a measure should work (with groupBy)", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
                <field name="product_id" type="measure" />
            </graph>
        `,
    });

    checkLabels(view, ["false", "true"]);
    checkLegend(view, []);
    checkMeasure(view, "product_id");
    checkDatasets(view, "data", { data: [2, 1] });
});

test("use a many2one as a measure and as a groupby should work", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" type="measure" />
                <field name="product_id" />
            </graph>
        `,
    });

    checkLabels(view, ["xphone", "xpad"]);
    checkLegend(view, []);
    checkMeasure(view, "product_id");
    checkDatasets(view, "data", { data: [1, 1] });
    expect(getYAxisLabel(view)).toBe("Product");
});

test("differentiate many2one values with same label", async () => {
    Product._records.push({ id: 300, name: "xphone" });
    Foo._records.push({ product_id: 300 });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
            </graph>
        `,
    });

    checkLabels(view, ["xphone", "xpad", "xphone (2)"]);
});

test("not use a many2one as a measure by default", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        viewId: false,
    });

    await contains(`.o_report_measures`).click();

    expect(queryAllTexts(".o-dropdown--menu .o_menu_item")).toEqual(["Foo", "Revenue", "Count"]);
});

test.tags("desktop");
test("graph view crash when moving from search view using Down key", async () => {
    await mountView({ type: "graph", resModel: "foo" });

    await contains(".o_searchview input").press("ArrowDown");

    expect(".o_graph_view").toHaveCount(1);
});

test("graph measures should be alphabetically sorted (exception: 'Count' is last)", async () => {
    Foo._fields.bouh = fields.Integer();

    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="foo" type="measure" />
                <field name="bouh" type="measure" />
            </graph>
        `,
    });

    await contains(`.o_report_measures`).click();

    expect(queryAllTexts(".o-dropdown--menu .o_menu_item")).toEqual([
        "Bouh",
        "Foo",
        "Revenue",
        "Count",
    ]);
});

test("a many2one field can be added as measure in arch", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" type="measure" />
            </graph>
        `,
    });

    checkLegend(view, []);
    checkMeasure(view, "product_id");
    expect(getYAxisLabel(view)).toBe("Product");
});

test("non store fields defined on the arch are present in the measures", async () => {
    Foo._fields.revenue.store = false;
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id"/>
                <field name="revenue" type="measure"/>
                <field name="foo" type="measure"/>
            </graph>
        `,
    });

    await contains(`.o_report_measures`).click();
    expect(queryAllTexts(`.o_menu_item`)).toEqual(["Foo", "Revenue", "Count"]);
});

test("graph view `graph_measure` field in context", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        viewId: false,
        context: {
            graph_measure: "product_id",
        },
    });

    expect(getYAxisLabel(view)).toBe("Product");
    checkLegend(view, []);
    checkMeasure(view, "product_id");
    checkTooltip(view, { title: "Product", lines: [{ label: "Total", value: "2" }] }, 0);
});

test("`graph_measure` in context is prefered to measure in arch", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" type="measure" />
            </graph>
        `,
        context: {
            graph_measure: "product_id",
        },
    });

    expect(getYAxisLabel(view)).toBe("Product");
    checkLegend(view, []);
    checkMeasure(view, "product_id");
    checkTooltip(view, { title: "Product", lines: [{ label: "Total", value: "2" }] }, 0);
});

test("None should appear in bar, pie graph but not in line graph with multiple groupbys", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="date" />
                <field name="color_id" />
            </graph>
        `,
    });
    const someNone = () => getChart(view).data.labels.some((l) => /none/i.test(l));

    expect(someNone()).toBe(false);

    await selectMode("bar");

    expect(someNone()).toBe(true);

    await selectMode("pie");

    expect(someNone()).toBe(true);

    // None should not appear after switching back to line chart
    await selectMode("line");

    expect(someNone()).toBe(false);
});

test("an invisible field can not be found in the 'Measures' menu", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" invisible="1" />
            </graph>
        `,
    });

    checkTooltip(view, { lines: [{ label: "Total", value: "8" }] }, 0);

    await contains(`.o_report_measures`).click();

    expect(".o_menu_item:contains(Revenue)").toHaveCount(0, {
        message: `"Revenue" can not be found in the "Measures" menu`,
    });
});

test("graph view only keeps finer groupby filter option for a given groupby", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:year", "product_id", "date", "date:quarter"],
        arch: /* xml */ `<graph type="line" />`,
    });

    checkLabels(view, ["January 2016", "March 2016", "April 2016", "May 2016"]);
    checkLegend(view, ["xphone", "xpad"]);
    checkDatasets(
        view,
        ["label", "data"],
        [
            {
                label: "xphone",
                data: [2, 2, 0, 0],
            },
            {
                label: "xpad",
                data: [0, 0, 1, 1],
            },
        ]
    );
});

test("action name is displayed in breadcrumbs", async () => {
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Glou glou",
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [[false, "graph"]],
    });
    expect(".o_breadcrumb .active:first").toHaveText("Glou glou");
});

test("clicking on bar charts triggers a do_action", async () => {
    expect.assertions(6);

    mockService("action", {
        doAction(actionRequest, options) {
            expect(actionRequest).toEqual({
                context: { allowed_company_ids: [1], lang: "en", tz: "taht", uid: 7 },
                domain: [["bar", "=", false]],
                name: "Foo Analysis",
                res_model: "foo",
                search_view_id: [67, "search"],
                target: "current",
                type: "ir.actions.act_window",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
            });
            expect(options).toEqual({ newWindow: false });
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        searchViewId: 67,
        arch: /* xml */ `
            <graph string="Foo Analysis">
                <field name="bar" />
            </graph>
        `,
    });

    checkModeIs(view, "bar");
    checkDatasets(view, ["domains"], {
        domains: [[["bar", "=", false]], [["bar", "=", true]]],
    });

    await clickOnDataset(view);
});

test("middle click on bar charts triggers a do_action", async () => {
    expect.assertions(6);

    mockService("action", {
        doAction(actionRequest, options) {
            expect(actionRequest).toEqual({
                context: { allowed_company_ids: [1], lang: "en", tz: "taht", uid: 7 },
                domain: [["bar", "=", false]],
                name: "Foo Analysis",
                res_model: "foo",
                search_view_id: [67, "search"],
                target: "current",
                type: "ir.actions.act_window",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
            });
            expect(options).toEqual({ newWindow: true });
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        searchViewId: 67,
        arch: /* xml */ `
            <graph string="Foo Analysis">
                <field name="bar" />
            </graph>
        `,
    });

    checkModeIs(view, "bar");
    checkDatasets(view, ["domains"], {
        domains: [[["bar", "=", false]], [["bar", "=", true]]],
    });

    await clickOnDataset(view, { ctrlKey: true });
});

test("Clicking on bar charts removes group_by and search_default_* context keys", async () => {
    expect.assertions(2);

    mockService("action", {
        doAction(actionRequest, options) {
            expect(actionRequest).toEqual({
                context: { allowed_company_ids: [1], lang: "en", tz: "taht", uid: 7 },
                domain: [["bar", "=", false]],
                name: "Foo Analysis",
                res_model: "foo",
                search_view_id: [67, "search"],
                target: "current",
                type: "ir.actions.act_window",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
            });
            expect(options).toEqual({ newWindow: false });
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        searchViewId: 67,
        arch: /* xml */ `
            <graph string="Foo Analysis">
                <field name="bar" />
            </graph>
        `,
        context: {
            search_default_user: 1,
            group_by: "bar",
        },
    });

    await clickOnDataset(view);
});

test.tags("mobile");
test("clicking on bar charts opens kanban on mobile if the action has a kanban view", async () => {
    expect.assertions(2);

    Foo._views[["list", 364]] = /* xml */ `<list />`;
    Foo._views[["form", 29]] = /* xml */ `<form />`;
    Foo._views[["kanban", 12]] = /* xml */ `<kanban />`;

    mockService("action", {
        doAction(actionRequest, options) {
            expect(actionRequest.views).toEqual([
                [12, "kanban"],
                [364, "list"],
                [29, "form"],
            ]);
            expect(options).toEqual({ newWindow: false });
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph string="Foo Analysis">
                <field name="bar" />
            </graph>
        `,
        config: {
            views: [
                [364, "list"],
                [29, "form"],
                [12, "kanban"],
            ],
        },
    });

    await clickOnDataset(view);
});

test.tags("mobile");
test("clicking on bar charts renders an ungrouped kanban on mobile", async () => {
    Foo._views.graph = /* xml */ `<graph><field name="bar" /></graph>`;
    Foo._views.kanban = /* xml */ `
        <kanban default_group_by="product_id">
            <templates><t t-name="card"><field name="foo" /></t></templates>
        </kanban>
    `;
    Foo._views.list = /* xml */ `<list><field name="foo" /></list>`;
    Foo._views.form = /* xml */ `<form><field name="foo" /></form>`;

    const webClient = await mountWithCleanup(WebClient);
    await getService("action").doAction({
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "graph"],
            [false, "kanban"],
            [false, "list"],
        ],
    });
    expect(".o_graph_view").toHaveCount(1);

    await clickOnDataset(webClient);
    await animationFrame();
    expect(".o_kanban_view").toHaveCount(1);
    expect(".o_list_view").toHaveCount(0);
    expect(".o_kanban_renderer").toHaveClass("o_kanban_ungrouped");
    expect(".o_kanban_group").toHaveCount(0);
});

test("clicking on a pie chart trigger a do_action with correct views", async () => {
    expect.assertions(6);

    Foo._views[["list", 364]] = /* xml */ `<list />`;
    Foo._views[["form", 29]] = /* xml */ `<form />`;

    mockService("action", {
        doAction(actionRequest, options) {
            expect(actionRequest).toEqual({
                context: { allowed_company_ids: [1], lang: "en", tz: "taht", uid: 7 },
                domain: [["bar", "=", false]],
                name: "Foo Analysis",
                res_model: "foo",
                search_view_id: [67, "search"],
                target: "current",
                type: "ir.actions.act_window",
                views: [
                    [364, "list"],
                    [29, "form"],
                ],
            });
            expect(options).toEqual({ newWindow: false });
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        searchViewId: 67,
        arch: /* xml */ `
            <graph string="Foo Analysis" type="pie">
                <field name="bar" />
            </graph>
        `,
        config: {
            views: [
                [364, "list"],
                [29, "form"],
            ],
        },
    });

    checkModeIs(view, "pie");
    checkDatasets(view, ["domains"], {
        domains: [[["bar", "=", false]], [["bar", "=", true]]],
    });

    await clickOnDataset(view);
});

test("middle click on a pie chart trigger a do_action with correct views", async () => {
    expect.assertions(6);

    Foo._views[["list", 364]] = /* xml */ `<list />`;
    Foo._views[["form", 29]] = /* xml */ `<form />`;

    mockService("action", {
        doAction(actionRequest, options) {
            expect(actionRequest).toEqual({
                context: { allowed_company_ids: [1], lang: "en", tz: "taht", uid: 7 },
                domain: [["bar", "=", false]],
                name: "Foo Analysis",
                res_model: "foo",
                search_view_id: [67, "search"],
                target: "current",
                type: "ir.actions.act_window",
                views: [
                    [364, "list"],
                    [29, "form"],
                ],
            });
            expect(options).toEqual({ newWindow: true });
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        searchViewId: 67,
        arch: /* xml */ `
            <graph string="Foo Analysis" type="pie">
                <field name="bar" />
            </graph>
        `,
        config: {
            views: [
                [364, "list"],
                [29, "form"],
            ],
        },
    });

    checkModeIs(view, "pie");
    checkDatasets(view, ["domains"], {
        domains: [[["bar", "=", false]], [["bar", "=", true]]],
    });

    await clickOnDataset(view, { ctrlKey: true });
});

test('graph view with attribute disable_linking="1"', async () => {
    mockService("action", {
        doAction() {
            throw new Error("should not perform a `doAction`");
        },
    });

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph disable_linking="1">
                <field name="bar" />
            </graph>
        `,
    });

    checkModeIs(view, "bar");
    checkDatasets(view, ["domains"], {
        domains: [[["bar", "=", false]], [["bar", "=", true]]],
    });

    await clickOnDataset(view);
});

test("graph view without invisible attribute on field", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
    });
    await contains(`.o_report_measures`).click();

    expect(".o_menu_item").toHaveCount(3, {
        message:
            "there should be three menu items in the measures dropdown (count, revenue and foo)",
    });
    expect(".o_menu_item:contains(Revenue)").toHaveCount(1);
    expect(".o_menu_item:contains(Foo)").toHaveCount(1);
    expect(".o_menu_item:contains(Count)").toHaveCount(1);
});

test("graph view with invisible attribute on field", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="revenue" invisible="1" />
            </graph>
        `,
    });
    await contains(`.o_report_measures`).click();

    expect(".o_menu_item").toHaveCount(2, {
        message: "there should be only two menu items in the measures dropdown (count and foo)",
    });
    expect(".o_menu_item:contains(Revenue)").toHaveCount(0);
});

test("graph view reserved word", async () => {
    // Check that the use of reserved words does not interfere with the view.
    Product._records.push({ id: 150, name: "constructor" });
    Foo._records.at(-1).product_id = 150;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph order="DESC">
                <field name="product_id" />
            </graph>
        `,
    });
    checkLabels(view, ["xphone", "xpad", "constructor"]);
    checkDatasets(view, ["data", "label"], [{ data: [4, 3, 1], label: "Count" }]);
});

test("graph view sort by measure", async () => {
    // change last record from foo as there are 4 records count for each product
    Product._records.push({ id: 150, name: "zphone" });
    Foo._records.at(-1).product_id = 150;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph order="DESC">
                <field name="product_id" />
            </graph>
        `,
    });

    expect("[data-icon='north']").toHaveCount(1);
    expect("[data-icon='south']").toHaveCount(1);

    checkLegend(view, []);
    checkMeasure(view, "__count");
    expect("[data-icon='south']").toHaveClass("active");
    checkDatasets(view, "data", { data: [4, 3, 1] });

    await clickSort("asc");

    expect("[data-icon='north']").toHaveClass("active");
    checkDatasets(view, "data", { data: [1, 3, 4] });

    await clickSort("desc");

    expect("[data-icon='south']").toHaveClass("active");
    checkDatasets(view, "data", { data: [4, 3, 1] });

    // again click on descending button to deactivate order
    await clickSort("desc");

    expect("[data-icon='south']").not.toHaveClass("active");
    checkDatasets(view, "data", { data: [4, 1, 3] });

    // set line mode
    await selectMode("line");
    expect("[data-icon='north']").toHaveCount(1);
    expect("[data-icon='south']").toHaveCount(1);

    checkLegend(view, []);
    checkMeasure(view, "__count");
    expect("[data-icon='south']").not.toHaveClass("active");
    checkDatasets(view, "data", { data: [4, 1, 3] });

    await clickSort("asc");

    expect("[data-icon='north']").toHaveClass("active");
    checkDatasets(view, "data", { data: [1, 3, 4] });

    await clickSort("desc");

    expect("[data-icon='south']").toHaveClass("active");
    checkDatasets(view, "data", { data: [4, 3, 1] });
});

test("graph view sort by measure for grouped data", async () => {
    // change last record from foo as there are 4 records count for each product
    Product._records.push({ id: 150, name: "zphone" });
    Foo._records.at(-1).product_id = 150;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" />
                <field name="bar" />
            </graph>
        `,
    });

    checkLegend(view, ["false", "true", "Sum"], "measure should be by count");
    checkDatasets(view, "data", [{ data: [1, 1, 3] }, { data: [3, 0, 0] }, { data: [4, 1, 3] }]);

    await clickSort("asc");

    expect("[data-icon='north']").toHaveClass("active");
    checkDatasets(view, "data", [{ data: [1, 3, 1] }, { data: [0, 0, 3] }, { data: [1, 3, 4] }]);

    await clickSort("desc");

    expect("[data-icon='south']").toHaveClass("active");
    checkDatasets(view, "data", [{ data: [1, 3, 1] }, { data: [3, 0, 0] }, { data: [4, 3, 1] }]);

    // again click on descending button to deactivate order
    await clickSort("desc");

    expect("[data-icon='south']").not.toHaveClass("active");
    checkDatasets(view, "data", [{ data: [1, 1, 3] }, { data: [3, 0, 0] }, { data: [4, 1, 3] }]);
});

test("graph view sort by measure for multiple grouped data", async () => {
    // change last record from foo as there are 4 records count for each product
    Product._records.push({ id: 150, name: "zphone" });
    Foo._records.at(-1).product_id = 150;
    Foo._records.splice(
        0,
        4,
        { id: 1, foo: 48, bar: false, product_id: 200, date: "2016-04-01" },
        { id: 2, foo: 49, bar: false, product_id: 200, date: "2016-04-01" },
        { id: 3, foo: 50, bar: true, product_id: 100, date: "2016-01-03" },
        { id: 4, foo: 50, bar: true, product_id: 200, date: "2016-01-03" }
    );

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="date" />
                <field name="product_id" />
            </graph>
        `,
    });

    checkLegend(view, ["xphone", "xpad", "zphone", "Sum"], "measure should be by count");
    checkDatasets(view, "data", [
        { data: [1, 0, 0, 0] },
        { data: [1, 2, 1, 2] },
        { data: [0, 1, 0, 0] },
        { data: [2, 3, 1, 2] },
    ]);

    await clickSort("asc");

    expect("[data-icon='north']").toHaveClass("active");
    checkDatasets(view, "data", [
        { data: [1, 1, 2, 2] },
        { data: [0, 1, 0, 0] },
        { data: [0, 0, 0, 1] },
        { data: [1, 2, 2, 3] },
    ]);

    await clickSort("desc");

    expect("[data-icon='south']").toHaveClass("active");
    checkDatasets(view, "data", [
        { data: [1, 0, 0, 0] },
        { data: [2, 1, 2, 1] },
        { data: [0, 1, 0, 0] },
        { data: [3, 2, 2, 1] },
    ]);

    // again click on descending button to deactivate order
    await clickSort("desc");

    expect("[data-icon='south']").not.toHaveClass("active");
    checkDatasets(view, "data", [
        { data: [1, 0, 0, 0] },
        { data: [1, 2, 1, 2] },
        { data: [0, 1, 0, 0] },
        { data: [2, 3, 1, 2] },
    ]);
});

test("empty graph view with sample data", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph sample="1">
                <field name="product_id" />
                <field name="date" />
            </graph>
        `,
        context: {
            search_default_false_domain: 1,
        },
        searchViewArch: /* xml */ `
            <search>
                <filter name="false_domain" string="False Domain" domain="[(0, '=', 1)]" />
            </search>
        `,
        noContentHelp: /* xml */ `<p class="abc">click to add a foo</p>`,
    });

    expect(".o_graph_view .o_content").toHaveClass("o_view_sample_data");
    expect(".o_view_nocontent").toHaveCount(1);
    expect(".o_graph_canvas_container canvas").toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleMenuItem("False Domain");

    expect(".o_graph_view .o_content").not.toHaveClass("o_view_sample_data");
    expect(".o_view_nocontent").toHaveCount(0);
    expect(".o_graph_canvas_container canvas").toHaveCount(1);
});

test("non empty graph view with sample data", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph sample="1">
                <field name="product_id" />
                <field name="date" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="false_domain" string="False Domain" domain="[(0, '=', 1)]" />
            </search>
        `,
        noContentHelp: /* xml */ `<p class="abc">click to add a foo</p>`,
    });

    expect(".o_content").not.toHaveClass("o_view_sample_data");
    expect(".o_view_nocontent").toHaveCount(0);
    expect(".o_graph_canvas_container canvas").toHaveCount(1);

    await toggleSearchBarMenu();
    await toggleMenuItem("False Domain");

    expect(".o_content").not.toHaveClass("o_view_sample_data");
    expect(".o_graph_canvas_container canvas").toHaveCount(0);
    expect(".o_view_nocontent").toHaveCount(1);
});

test("empty graph view without sample data after filter", async () => {
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="date" />
            </graph>
        `,
        domain: Domain.FALSE.toList(),
        noContentHelp: /* xml */ `<p class="abc">click to add a foo</p>`,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(0);
    expect(".o_view_nocontent").toHaveCount(1);
});

test.tags("desktop");
test("reload chart with switchView button keep internal state", async () => {
    Foo._views.list = /* xml */ `<list />`;

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Foo Action 1",
        res_model: "foo",
        type: "ir.actions.act_window",
        views: [
            [false, "graph"],
            [false, "list"],
        ],
    });

    expect(getModeButton("bar")).toHaveClass("active");

    await selectMode("line");

    expect(getModeButton("line")).toHaveClass("active");

    await switchView("graph");

    expect(getModeButton("line")).toHaveClass("active");
});

test("fallback on initial groupby when the groupby from control panel has 0 length", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="group_by_foo" string="Foo" domain="[]" context="{ 'group_by': 'foo'}" />
            </search>
        `,
        context: {
            search_default_group_by_foo: 1,
        },
    });

    checkLabels(view, ["2", "3", "4", "24", "42", "48", "53", "63"]);

    await toggleSearchBarMenu();
    await toggleMenuItem("Foo");

    checkLabels(view, ["xphone", "xpad"]);
});

test("change mode, stacked, or order via the graph buttons does not reload datapoints, change measure does", async () => {
    onRpc("formatted_read_group", ({ kwargs }) => {
        expect.step(kwargs.aggregates);
    });
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="product_id" />
            </graph>
        `,
    });

    checkModeIs(view, "line");

    await selectMode("bar");

    checkModeIs(view, "bar");
    expect(`[name="switchStacked"]`).toBeChecked();

    await contains(`[name="switchStacked"]`).click();

    expect(`[name="switchStacked"]`).not.toBeChecked();
    expect(`[data-tooltip="Ascending"]`).not.toHaveClass("active");

    await contains(`[data-tooltip="Ascending"]`).click();

    expect(`[data-tooltip="Ascending"]`).toHaveClass("active");

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Foo");

    expect.verifySteps([
        ["__count"], // first load
        ["__count", "foo:sum"], // reload due to change in measure
    ]);
});

test("concurrent reloads: add a filter, and directly toggle a measure", async () => {
    let def;
    onRpc("formatted_read_group", () => def?.promise);
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '&lt;', 6)]" />
            </search>
        `,
    });

    checkDatasets(view, ["data", "label"], {
        data: [4, 4],
        label: "Count",
    });

    // Set a domain (this reload is delayed)
    def = Promise.withResolvers();
    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");

    checkDatasets(view, ["data", "label"], {
        data: [4, 4],
        label: "Count",
    });

    // Toggle a measure
    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Foo");

    checkDatasets(view, ["data", "label"], {
        data: [4, 4],
        label: "Count",
    });

    def.resolve();
    await animationFrame();

    checkDatasets(view, ["data", "label"], {
        data: [82, 4],
        label: "Foo",
    });
});

test("concurrent reloads: add a filter with graph_mode, and directly toggle a measure", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        searchViewArch: `<search><filter name="pie" string="Pie" context="{'graph_mode': 'pie'}"/></search>`,
    });
    const def = Promise.withResolvers();
    onRpc("formatted_read_group", () => def.promise);
    await toggleSearchBarMenu();
    await toggleMenuItem("Pie");
    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Foo");
    def.resolve();
    await animationFrame();
    checkModeIs(view, "pie");
    checkMeasure(view, "foo");
});

test("change graph mode while loading a filter", async () => {
    let def;
    onRpc("formatted_read_group", () => def?.promise);
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph type="line">
                <field name="product_id" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="my_filter" string="My Filter" domain="[('id', '&lt;', 2)]" />
            </search>
        `,
    });

    checkDatasets(view, ["data", "label"], {
        data: [4, 4],
        label: "Count",
    });
    checkModeIs(view, "line");

    // Set a domain (this reload is delayed)
    def = Promise.withResolvers();
    await toggleSearchBarMenu();
    await toggleMenuItem("My Filter");

    checkDatasets(view, ["data", "label"], {
        data: [4, 4],
        label: "Count",
    });
    checkModeIs(view, "line");

    // Change graph mode
    await selectMode("bar");

    checkDatasets(view, ["data", "label"], {
        data: [4, 4],
        label: "Count",
    });
    checkModeIs(view, "line");

    def.resolve();
    await animationFrame();

    checkDatasets(view, ["data", "label"], {
        data: [1],
        label: "Count",
    });
    checkModeIs(view, "bar");
});

test("only process most recent data for concurrent groupby", async () => {
    let def;
    onRpc(() => def?.promise);
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="product_id" type="row" />
                <field name="foo" type="measure" />
            </graph>
        `,
        searchViewArch: /* xml */ `
            <search>
                <filter name="group_by_color" string="Color" context="{ 'group_by': 'color_id' }" />
                <filter name="group_by_date" string="Date" context="{ 'group_by': 'date' }" />
            </search>
        `,
    });

    checkLabels(view, ["xphone", "xpad"]);
    checkDatasets(view, "data", { data: [82, 157] });

    def = Promise.withResolvers();
    await toggleSearchBarMenu();
    await toggleMenuItem("Color");
    await toggleMenuItem("Color");
    await toggleMenuItem("Date");
    await toggleMenuItemOption("Date", "Month");

    checkLabels(view, ["xphone", "xpad"]);
    checkDatasets(view, "data", { data: [82, 157] });

    def.resolve();
    await animationFrame();

    checkLabels(view, ["January 2016", "March 2016", "April 2016", "May 2016", "None"]);
    checkDatasets(view, "data", { data: [56, 26, 48, 4, 105] });
});

test("fill_temporal is true by default", async () => {
    expect.assertions(1);

    onRpc("formatted_read_group", ({ kwargs }) => {
        expect(kwargs.context.fill_temporal).toBe(true, {
            message: "The observable state of fill_temporal should be true",
        });
    });

    await mountView({ type: "graph", resModel: "foo" });
});

test("fill_temporal can be changed throught the context", async () => {
    expect.assertions(1);

    onRpc("formatted_read_group", ({ kwargs }) => {
        expect(kwargs.context.fill_temporal).toBe(false, {
            message: "The observable state of fill_temporal should be false",
        });
    });

    await mountView({
        type: "graph",
        resModel: "foo",
        context: {
            fill_temporal: false,
        },
    });
});

test("group by a non stored, sortable field", async () => {
    // When a field is non-stored but sortable it's inherited
    // from a stored field, so it can be sortable
    Foo._fields.date.store = false;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:month"],
        arch: /* xml */ `<graph type="line" />`,
    });

    checkLabels(view, ["January 2016", "March 2016", "April 2016", "May 2016"]);
});

test("graph_groupbys should be also used after first load", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        viewId: false,
        groupBy: ["date:quarter"],
        irFilters: [
            {
                user_ids: [2],
                name: "Favorite",
                id: 1,
                context: JSON.stringify({
                    group_by: [],
                    graph_measure: "revenue",
                    graph_mode: "bar",
                    graph_groupbys: ["color_id"],
                }),
                sort: "[]",
                domain: "",
                is_default: false,
                model_id: "foo",
                action_id: false,
            },
        ],
    });

    checkModeIs(view, "bar");
    checkLabels(view, ["Q1 2016", "Q2 2016", "None"]);
    checkLegend(view, []);
    checkMeasure(view, "__count");

    await toggleSearchBarMenu();
    await toggleMenuItem("Favorite");

    checkModeIs(view, "bar");
    checkLabels(view, ["red", "None"]);
    checkLegend(view, []);
    checkMeasure(view, "revenue");
});

test("order='desc' on arch", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph order="desc">
                <field name="date" />
            </graph>
        `,
    });
    checkDatasets(view, ["data", "label"], {
        data: [2, 2, 2, 1, 1],
        label: "Count",
    });
});

test("order='asc' on arch", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph order="asc">
                <field name="date" />
            </graph>
        `,
    });
    checkDatasets(view, ["data", "label"], {
        data: [1, 1, 2, 2, 2],
        label: "Count",
    });
});

test("In the middle of a year, a graph view grouped by a date field with granularity 'year' should have a single group of SampleServer.MAIN_RECORDSET_SIZE records", async () => {
    mockDate("2023-06-15 08:00:00");

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph sample="1">
                <field name="date" interval="year" />
            </graph>
        `,
        domain: Domain.FALSE.toList(),
    });

    checkDatasets(view, ["data"], { data: [SampleServer.MAIN_RECORDSET_SIZE] });
});

test("no class 'o_view_sample_data' when real data are presented", async () => {
    Foo._records = [];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph sample="1">
                <field name="date" />
            </graph>
        `,
    });

    expect(".o_graph_view .o_view_sample_data").toHaveCount(1);
    expect(getChart(view).data.datasets.length).toBeGreaterThan(0);

    await selectMode("line");

    expect(".o_graph_view .o_view_sample_data").toHaveCount(1);
    expect(getChart(view).data.datasets.length).toBeGreaterThan(0);

    await contains(`.o_report_measures`).click();
    await toggleMenuItem("Revenue");

    expect(".o_graph_view .o_view_sample_data").toHaveCount(0);
    expect(".o_graph_canvas_container").toHaveCount(0);
});

test("single chart rendering on search", async () => {
    patchWithCleanup(GraphRenderer.prototype, {
        setup() {
            super.setup();

            onPatched(() => expect.step("patched"));
        },
    });

    await mountView({
        type: "graph",
        resModel: "foo",
    });

    expect.verifySteps([]);

    await validateSearch();

    expect.verifySteps(["patched"]);
});

test("missing property field definition is fetched", async function () {
    Foo._fields.properties_definition = fields.PropertiesDefinition();
    Foo._fields.parent_id = fields.Many2one({ relation: "foo" });
    Foo._fields.properties = fields.Properties({
        definition_record: "parent_id",
        definition_record_field: "properties_definition",
    });
    onRpc(({ method, kwargs }) => {
        if (method === "formatted_read_group" && kwargs.groupby?.includes("properties.my_char")) {
            expect.step(JSON.stringify(kwargs.groupby));
            return [
                {
                    "properties.my_char": false,
                    __extra_domain: [["properties.my_char", "=", false]],
                    __count: 2,
                },
                {
                    "properties.my_char": "aaa",
                    __extra_domain: [["properties.my_char", "=", "aaa"]],
                    __count: 1,
                },
            ];
        } else if (method === "get_property_definition") {
            return {
                name: "my_char",
                type: "char",
            };
        }
    });
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph/>`,
        irFilters: [
            {
                user_ids: [2],
                name: "My Filter",
                id: 5,
                context: `{"group_by": ['properties.my_char']}`,
                sort: "[]",
                domain: "[]",
                is_default: true,
                model_id: "foo",
                action_id: false,
            },
        ],
    });
    expect.verifySteps([`["properties.my_char"]`]);
    checkLabels(view, ["None", "aaa"]);
    checkDatasets(
        view,
        ["data", "label"],
        [
            {
                data: [2, 1],
                label: "Count",
            },
        ]
    );
});

test("missing deleted property field definition is created", async function () {
    Foo._fields.properties_definition = fields.PropertiesDefinition();
    Foo._fields.parent_id = fields.Many2one({ relation: "foo" });
    Foo._fields.properties = fields.Properties({
        definition_record: "parent_id",
        definition_record_field: "properties_definition",
    });
    onRpc(({ method, kwargs }) => {
        if (method === "formatted_read_group" && kwargs.groupby?.includes("properties.my_char")) {
            expect.step(JSON.stringify(kwargs.groupby));
            return [
                {
                    "properties.my_char": false,
                    __extra_domain: [["properties.my_char", "=", false]],
                    __count: 2,
                },
                {
                    "properties.my_char": "aaa",
                    __extra_domain: [["properties.my_char", "=", "aaa"]],
                    __count: 1,
                },
            ];
        } else if (method === "get_property_definition") {
            return {};
        }
    });
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph/>`,
        irFilters: [
            {
                user_ids: [2],
                name: "My Filter",
                id: 5,
                context: `{"group_by": ['properties.my_char']}`,
                sort: "[]",
                domain: "[]",
                is_default: true,
                model_id: "foo",
                action_id: false,
            },
        ],
    });
    expect.verifySteps([`["properties.my_char"]`]);
    checkLabels(view, ["None", "aaa"]);
    checkDatasets(
        view,
        ["data", "label"],
        [
            {
                data: [2, 1],
                label: "Count",
            },
        ]
    );
});

test("display '0' for false group, when grouped by int field", async () => {
    Foo._records[0].foo = false;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["foo"],
        arch: /* xml */ `<graph type="pie" />`,
    });

    checkLabels(view, ["2", "4", "24", "42", "48", "53", "63", "0"]);
});

test("display the field's falsy_value_label for false group, if defined", async () => {
    Foo._fields.product_id.falsy_value_label = "I'm the false group";
    Foo._records[0].product_id = false;

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["product_id"],
        arch: /* xml */ `<graph type="bar" />`,
    });

    checkLabels(view, ["xphone", "xpad", "I'm the false group"]);
});

test.tags("desktop");
test("graph views make their control panel available directly", async () => {
    const def = Promise.withResolvers();
    onRpc("formatted_read_group", () => def?.promise);
    await mountView({
        type: "graph",
        resModel: "foo",
        arch: `<graph/>`,
    });

    expect(".o_graph_view").toHaveCount(1);
    expect(".o_graph_view .o_control_panel .o_searchview").toHaveCount(1);
    expect(".o_graph_view .o_graph_renderer").toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(".o_graph_view .o_graph_renderer").toHaveCount(1);
});

test.tags("desktop");
test("monetary chart rendering with multiple currencies", async () => {
    // simulate that the company currency is EUR
    serverState.companies[0].currency_id = 2;

    onRpc("/web/domain/validate", () => true);
    Foo._fields.amount = fields.Monetary({ currency_field: "currency_id" });
    Foo._fields.currency_id = fields.Many2one({ relation: "res.currency", default: 1 });
    Foo._records[0].amount = 500;
    Foo._records[1].amount = 300;
    Foo._records[2].amount = 200;
    Foo._records[3].amount = 400;
    Foo._records[3].currency_id = 2;
    Foo._records[4].amount = 700;
    Foo._records[4].currency_id = 2;
    Foo._records[5].amount = 100;
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
                <field name="amount" type="measure" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkLabels(view, ["false", "true"]);
    checkDatasets(view, ["backgroundColor", "borderColor", "data", "label"], {
        backgroundColor: "#36A2EBFF",
        borderColor: undefined,
        data: [1200, 1000],
        label: "Amount",
    });
    checkLegend(view, []);
    checkMeasure(view, "amount");
    // should display the sum in the company currency, i.e. EUR
    checkTooltip(view, { title: "Amount", lines: [{ label: "false", value: "1,200.00 €" }] }, 0);
    checkTooltip(view, { title: "Amount", lines: [{ label: "true", value: "1,000.00 €" }] }, 1);
});

test.tags("desktop");
test("monetary chart rendering with multiple currencies and a non-sum aggregator", async () => {
    serverState.companies[0].currency_id = 2;

    Foo._fields.amount = fields.Monetary({ currency_field: "currency_id", aggregator: "max" });
    Foo._fields.currency_id = fields.Many2one({ relation: "res.currency", default: 1 });
    Foo._records = [
        { id: 1, bar: true, amount: 500 },
        { id: 2, bar: false, amount: 400, currency_id: 2 },
        { id: 3, bar: false, amount: 100 },
    ];
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
                <field name="amount" type="measure" />
            </graph>
        `,
    });

    // the "false" group mixes currencies, so its maximum has no currency
    checkTooltip(view, { title: "Amount", lines: [{ label: "false", value: "400" }] }, 0);
    checkTooltip(view, { title: "Amount", lines: [{ label: "true", value: "$ 500.00" }] }, 1);
});

test.tags("desktop");
test("monetary chart rendering with a sum_currency aggregator", async () => {
    serverState.companies[0].currency_id = 2;

    Foo._fields.amount = fields.Monetary({
        currency_field: "currency_id",
        aggregator: "sum_currency",
    });
    Foo._fields.currency_id = fields.Many2one({ relation: "res.currency", default: 1 });
    Foo._records = [
        { id: 1, bar: true, amount: 500 },
        { id: 2, bar: false, amount: 400 },
        { id: 3, bar: false, amount: 100 },
    ];
    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="bar" />
                <field name="amount" type="measure" />
            </graph>
        `,
    });

    // sums are in the company currency, even for groups in a single other currency
    checkTooltip(view, { title: "Amount", lines: [{ label: "false", value: "500.00 €" }] }, 0);
    checkTooltip(view, { title: "Amount", lines: [{ label: "true", value: "500.00 €" }] }, 1);
});

test("graph renders percentage widget measures", async () => {
    Foo._fields.ratio = fields.Float({ string: "Ratio" });
    Foo._records = [{ id: 1, ratio: 0.3333333 }];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        arch: /* xml */ `
            <graph>
                <field name="ratio" type="measure" widget="percentage" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    checkMeasure(view, "ratio");
    checkTooltip(view, { title: "Ratio", lines: [{ label: "Total", value: "33.33%" }] }, 0);
});

test.tags("desktop");
test("monetary chart rendering with a single foreign currency", async () => {
    // simulate that the company currency is EUR
    serverState.companies[0].currency_id = 2;

    onRpc("formatted_read_group", ({ kwargs }) => {
        // FIXME: context.fill_temporal isn't handled in the MockServer
        expect(kwargs.context.fill_temporal).toBe(true);
        return [
            {
                "date:day": ["2016-01-01", "2016-01-01"],
                __extra_domain: [
                    ["date", ">=", "2016-01-01"],
                    ["date", "<", "2016-01-02"],
                ],
                __count: 1,
                "currency_id:array_agg_distinct": [1],
                "amount:sum_currency": 300 * 0.8, // in eur
                "amount:sum": 300,
            },
            {
                "date:day": ["2016-01-02", "2016-01-02"],
                __extra_domain: [
                    ["date", ">=", "2016-01-02"],
                    ["date", "<", "2016-01-03"],
                ],
                __count: 0,
                "currency_id:array_agg_distinct": [],
                "amount:sum_currency": 0,
                "amount:sum": 0,
            },
            {
                "date:day": ["2016-01-03", "2016-01-03"],
                __extra_domain: [
                    ["date", ">=", "2016-01-03"],
                    ["date", "<", "2016-01-04"],
                ],
                __count: 1,
                "currency_id:array_agg_distinct": [1],
                "amount:sum_currency": 400 * 0.8, // in eur
                "amount:sum": 400,
            },
        ];
    });

    onRpc("/web/domain/validate", () => true);
    Foo._fields.amount = fields.Monetary({ currency_field: "currency_id" });
    Foo._fields.currency_id = fields.Many2one({ relation: "res.currency", default: 1 });
    Foo._records = [
        {
            id: 1,
            foo: 3,
            bar: true,
            product_id: 100,
            date: "2016-01-01",
            revenue: 1,
            color_ids: [2],
            amount: 300,
        },
        {
            id: 2,
            foo: 53,
            bar: true,
            product_id: 100,
            color_id: 2,
            date: "2016-01-03",
            revenue: 2,
            color_ids: [1],
            amount: 400,
        },
    ];

    const view = await mountView({
        type: "graph",
        resModel: "foo",
        groupBy: ["date:day"],
        arch: `
            <graph>
                <field name="bar" />
                <field name="amount" type="measure" />
            </graph>
        `,
    });

    expect(".o_graph_canvas_container canvas").toHaveCount(1);
    // should display the sum in the records currency, i.e. USD
    checkTooltip(view, { title: "Amount", lines: [{ label: "2016-01-01", value: "$ 300.00" }] }, 0);
    checkTooltip(view, { title: "Amount", lines: [{ label: "2016-01-03", value: "$ 400.00" }] }, 1);
});
