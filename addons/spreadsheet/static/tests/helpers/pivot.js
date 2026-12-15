import { PivotArchParser } from "@web/views/pivot/pivot_arch_parser";
import { OdooPivot } from "@spreadsheet/pivot/odoo_pivot";
import { addEmptyGranularity } from "@spreadsheet/pivot/pivot_helpers";
import { getBasicPivotArch, getPyEnv } from "@spreadsheet/../tests/helpers/data";
import { createModelWithDataSource } from "@spreadsheet/../tests/helpers/model";
import { waitForDataLoaded } from "@spreadsheet/helpers/model";
import { constants } from "@odoo/o-spreadsheet";

const { PIVOT_INSERT_TABLE_STYLE_ID } = constants;

/**
 * @typedef {import("@spreadsheet").OdooSpreadsheetModel} OdooSpreadsheetModel
 * @typedef {import("@spreadsheet").Zone} Zone
 */

async function insertStaticPivot(model, pivotId, params) {
    const ds = model.getters.getPivot(pivotId);
    if (!(ds instanceof OdooPivot)) {
        throw new Error("The pivot data source is not an OdooPivot");
    }
    const [col, row] = params.anchor || [0, 0];
    await ds.load();
    const { cols, rows, measures, fieldsType } = ds.getExpandedTableStructure().export();
    const table = {
        cols,
        rows,
        measures,
        fieldsType,
    };
    model.dispatch("INSERT_PIVOT", {
        pivotId,
        sheetId: params.sheetId || model.getters.getActiveSheetId(),
        col,
        row,
        table,
    });
}

function insertDynamicPivot(model, pivotId, params) {
    const pivotFormulaId = model.getters.getPivotFormulaId(pivotId);
    const [col, row] = params.anchor || [0, 0];
    model.dispatch("UPDATE_CELL", {
        sheetId: params.sheetId || model.getters.getActiveSheetId(),
        col,
        row,
        content: `=PIVOT(${pivotFormulaId})`,
    });
}

/**
 * @param {OdooSpreadsheetModel} model
 * @param {string} pivotId
 * @param {object} params
 * @param {string} [params.arch]
 * @param {string} [params.resModel]
 * @param {object} [params.serverData]
 * @param {string} [params.sheetId]
 * @param {["static"|"dynamic"]} [params.pivotType]
 * @param {[number, number]} [params.anchor]
 */
export async function insertPivotInSpreadsheet(model, pivotId, params) {
    const archInfo = new PivotArchParser().parse(params.arch || getBasicPivotArch());
    const resModel = params.resModel || "partner";

    const pyEnv = getPyEnv();
    const pivot = {
        type: "ODOO",
        domain: [],
        context: {},
        measures: archInfo.activeMeasures.map((measure) => ({
            id: pyEnv[resModel]._fields[measure]?.aggregator
                ? `${measure}:${pyEnv[resModel]._fields[measure].aggregator}`
                : measure,
            fieldName: measure,
            aggregator: pyEnv[resModel]._fields[measure]?.aggregator,
        })),
        model: resModel,
        columns: addEmptyGranularity(archInfo.colGroupBys, pyEnv[resModel]._fields),
        rows: addEmptyGranularity(archInfo.rowGroupBys, pyEnv[resModel]._fields),
        name: "Partner Pivot",
        style: { tableStyleId: PIVOT_INSERT_TABLE_STYLE_ID },
        actionXmlId: params.actionXmlId,
    };
    model.dispatch("ADD_PIVOT", {
        pivotId,
        pivot,
    });
    if (params.pivotType === "static") {
        await insertStaticPivot(model, pivotId, params);
    } else {
        insertDynamicPivot(model, pivotId, params);
    }
}

/**
 * @param {object} params
 * @param {string} [params.arch]
 * @param {object} [params.serverData]
 * @param {function} [params.mockRPC]
 * @param {"dynamic"|"static"} [params.pivotType]
 * @param {boolean} [params.createMockApp]
 * @param {Array} [params.providedPlugins] owl plugins to provide
 * @param {Array} [params.owlPluginsConfig] config of the owl plugins
 * @param {string} [params.pivotId]
 * @returns {Promise<{ model: OdooSpreadsheetModel, env: object, pivotId: string, getPlugin: (plugin: any) => any }>}
 */
export async function createSpreadsheetWithPivot(params = {}) {
    const { model, env, getPlugin } = await createModelWithDataSource({
        mockRPC: params.mockRPC,
        serverData: params.serverData,
        createMockApp: params.createMockApp,
        providedPlugins: params.providedPlugins,
        owlPluginsConfig: params.owlPluginsConfig,
    });
    const arch = params.arch || getBasicPivotArch();
    const pivotId = params.pivotId || "PIVOT#1";
    await insertPivotInSpreadsheet(model, pivotId, {
        arch,
        pivotType: params.pivotType,
        actionXmlId: params.actionXmlId,
    });
    await waitForDataLoaded(model);
    return { model, env, pivotId, getPlugin };
}

/**
 * Return the zone that contains all the cells of the given data source
 *
 * TODO: Un-duplicate this once this or #50623 is merged
 *
 * @param model
 * @param {"pivot" | "list"} dataSourceType
 * @param {string} id
 * @returns {Zone}
 */
export function getZoneOfInsertedDataSource(model, dataSourceType, id) {
    const sheetId = model.getters.getActiveSheetId();
    const cells = model.getters.getCells(sheetId);
    const positions = cells.map((cell) => model.getters.getCellPosition(cell.id));

    let top = 0;
    let left = 0;
    let bottom = 0;
    let right = 0;
    for (const position of positions) {
        const cellDataSourceId =
            dataSourceType === "pivot"
                ? model.getters.getPivotIdFromPosition({ sheetId, ...position })
                : model.getters.getListIdFromPosition({ sheetId, ...position });
        if (id !== cellDataSourceId) {
            continue;
        }
        top = Math.min(top, position.row);
        left = Math.min(left, position.col);
        bottom = Math.max(bottom, position.row);
        right = Math.max(right, position.col);
    }
    return { top, bottom, left, right };
}
