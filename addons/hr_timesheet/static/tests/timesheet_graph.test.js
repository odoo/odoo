import { test } from "@odoo/hoot";
import { mountView, serverState } from "@web/../tests/web_test_helpers";

import { defineTimesheetModels } from "./hr_timesheet_models";
import { checkDatasets, selectMode } from "@web/../tests/views/graph/graph_test_helpers";

defineTimesheetModels();

test("hr.timesheet (graph): data are not multiplied by a company related factor (factor === 1)", async () => {
    serverState.companies[0].timesheet_uom_factor = 1;

    const graph = await mountView({
        resModel: "account.analytic.line",
        type: "graph",
    });

    checkDatasets(graph, "data", { data: [8] });
});

test("hr.timesheet (graph): data are multiplied by a company related factor (factor !== 1)", async () => {
    serverState.companies[0].timesheet_uom_factor = 0.125;

    const graph = await mountView({
        resModel: "account.analytic.line",
        type: "graph",
    });

    checkDatasets(graph, "data", { data: [1] });
});

test("hr.timesheet (graph): factor is only applied to the data points of the duration measures", async () => {
    serverState.companies[0].timesheet_uom_factor = 0.125;

    const graph = await mountView({
        resModel: "account.analytic.line",
        type: "graph",
        context: { graph_mode: "pie", graph_measure: ["unit_amount", "__count"] },
    });
    checkDatasets(graph, "data", [{ data: [1] }, { data: [3] }]);

    // switching the chart type processes the data points again without fetching them
    await selectMode("bar");
    checkDatasets(graph, "data", { data: [1] });
    await selectMode("pie");
    checkDatasets(graph, "data", [{ data: [1] }, { data: [3] }]);
});
