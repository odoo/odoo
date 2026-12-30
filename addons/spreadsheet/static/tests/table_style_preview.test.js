import { describe, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { owlPlugins } from "@odoo/o-spreadsheet";
import { undo } from "@spreadsheet/../tests/helpers/commands";
import { defineSpreadsheetModels } from "@spreadsheet/../tests/helpers/data";
import { createModelAndMountSpreadsheet } from "@spreadsheet/../tests/helpers/ui";

const { SidePanelPlugin } = owlPlugins;

describe.current.tags("desktop");
defineSpreadsheetModels();

test("preview of a custom table style follows a change of the style", async () => {
    const { env, model } = await createModelAndMountSpreadsheet();
    const setTableStyle = (tableStyleName, primaryColor) =>
        model.dispatch("CREATE_TABLE_STYLE", {
            primaryColor,
            tableStyleId: "custom",
            tableStyleName,
            templateName: "lightColoredText",
        });
    setTableStyle("Red", "#FF0000");
    const sheetId = model.getters.getActiveSheetId();
    model.dispatch("CREATE_TABLE", {
        config: { styleId: "custom" },
        ranges: [model.getters.getRangeDataFromXc(sheetId, "A1:B3")],
        sheetId,
        tableType: "static",
    });
    const [table] = model.getters.getCoreTables(sheetId);
    env.getPlugin(SidePanelPlugin).open("TableSidePanel", { table });
    await waitFor(".o-table-style-list-item[data-id='custom'][title='Red']");
    setTableStyle("Blue", "#0000FF");
    await waitFor(".o-table-style-list-item[data-id='custom'][title='Blue']");
    undo(model);
    await waitFor(".o-table-style-list-item[data-id='custom'][title='Red']");
    expect(".o-table-style-list-item[data-id='custom']").toHaveCount(1);
});
