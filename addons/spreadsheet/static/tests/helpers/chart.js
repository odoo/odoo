import { animationFrame } from "@odoo/hoot-mock";

import { helpers } from "@odoo/o-spreadsheet";
import { createModelWithDataSource } from "@spreadsheet/../tests/helpers/model";

/**
 * @typedef {import("@odoo/o-spreadsheet").Model} Model
 * @typedef {import("@spreadsheet").OdooSpreadsheetModel} OdooSpreadsheetModel
 */

/**
 *
 * @param {Model} model
 * @param {string} type
 */
export function insertChartInSpreadsheet(model, type = "bar", definition = {}) {
    const defaultDefinition = getChartDefinition(type);
    definition = {
        ...defaultDefinition,
        ...definition,
        dataSource: {
            ...defaultDefinition.dataSource,
            ...definition.dataSource,
            metaData: {
                ...defaultDefinition.dataSource.metaData,
                ...definition.dataSource?.metaData,
            },
            searchParams: {
                ...defaultDefinition.dataSource.searchParams,
                ...definition.dataSource?.searchParams,
            },
        },
    };
    model.dispatch("CREATE_CHART", {
        sheetId: model.getters.getActiveSheetId(),
        chartId: definition.id,
        figureId: helpers.UuidGenerator.smallUuid(),
        col: 0,
        row: 0,
        offset: {
            x: 10,
            y: 10,
        },
        definition,
    });
    return definition.id;
}
/**
 *
 * @param {Object} params
 * @param {function} [params.definition]
 * @param {function} [params.mockRPC]
 * @param {string} [params.type]
 * @param {import("./data").ServerData} [params.serverData]
 *
 * @returns { Promise<{ model: OdooSpreadsheetModel, env: Object }>}
 */
export async function createSpreadsheetWithChart(params = {}) {
    const { model, env } = await createModelWithDataSource(params);

    insertChartInSpreadsheet(model, params.type, params.definition);

    await animationFrame();
    return { model, env };
}

export function getChartDefinition(type) {
    return {
        dataSource: {
            type: "odoo",
            metaData: {
                groupBy: ["foo", "bar"],
                measure: "__count",
                order: null,
                resModel: "partner",
            },
            searchParams: {
                comparison: null,
                context: {},
                domain: [],
                groupBy: [],
                orderBy: [],
            },
            cumulatedStart: false,
        },
        stacked: true,
        cumulative: false,
        title: { text: "Partners" },
        background: "#FFFFFF",
        legendPosition: "top",
        verticalAxisPosition: "left",
        dataSourceId: helpers.UuidGenerator.smallUuid(),
        id: helpers.UuidGenerator.smallUuid(),
        type,
    };
}
