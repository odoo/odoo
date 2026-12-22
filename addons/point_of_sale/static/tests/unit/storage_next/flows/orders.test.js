import { describe, expect, test } from "@odoo/hoot";
import {
    getOrderModels,
    prepareOrderTables,
    UI_STATE_COLUMN,
} from "@point_of_sale/app/storage_next/flows/orders";

describe.current.tags("headless");

// As the server announces them, with more than the type
const RELATIONS = {
    "pos.order": {
        uuid: { name: "uuid", type: "char", compute: false },
        amount_total: { name: "amount_total", type: "monetary", compute: false },
        lines: {
            name: "lines",
            type: "one2many",
            relation: "pos.order.line",
            inverse_name: "order_id",
        },
    },
    "pos.order.line": {
        uuid: { name: "uuid", type: "char" },
        qty: { name: "qty", type: "float" },
    },
    "product.attribute.custom.value": {
        uuid: { name: "uuid", type: "char" },
        custom_value: { name: "custom_value", type: "char" },
    },
    // Not a model of the orders
    "product.product": { id: { name: "id", type: "integer" } },
};

test("the tables of the order models, from the fields the server announces", () => {
    expect(getOrderModels(RELATIONS)).toEqual([
        {
            name: "pos.order",
            key: "uuid",
            fields: {
                uuid: { type: "char" },
                amount_total: { type: "monetary" },
                lines: { type: "one2many" },
                [UI_STATE_COLUMN]: { type: "text" },
            },
        },
        {
            name: "pos.order.line",
            key: "uuid",
            fields: {
                uuid: { type: "char" },
                qty: { type: "float" },
                [UI_STATE_COLUMN]: { type: "text" },
            },
        },
        {
            name: "product.attribute.custom.value",
            key: "uuid",
            fields: {
                uuid: { type: "char" },
                custom_value: { type: "char" },
                [UI_STATE_COLUMN]: { type: "text" },
            },
        },
        // pos.payment, pos.prep.order and pos.prep.line: not sent by the server, left out
    ]);
});

test("sent to the worker as one sync_models request", async () => {
    const storage = {
        request: async (op, data) => {
            expect.step(`${op}: ${data.models.map((model) => model.name).join(", ")}`);
            return [];
        },
    };
    await prepareOrderTables(storage, RELATIONS);
    expect.verifySteps(["sync_models: pos.order, pos.order.line, product.attribute.custom.value"]);
});
