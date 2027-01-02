import { expect, test } from "@odoo/hoot";
import { SERIALIZED_UI_STATE_PROP } from "@point_of_sale/app/models/related_models/utils";
import { getRelatedModelsInstance } from "../data/get_model_definitions";
import { makeMockServer } from "@web/../tests/web_test_helpers";
import { definePosModels } from "../data/generate_model_definitions";
import { getFilledOrder, setupPosEnv } from "../utils";

definePosModels();

test("newly created record", async () => {
    await makeMockServer();
    const models = getRelatedModelsInstance(false);
    const order = models["pos.order"].create({ amount_total: 10 });
    const line1 = models["pos.order.line"].create({
        order_id: order,
        qty: 1,
    });
    const line2 = models["pos.order.line"].create({
        order_id: order,
        qty: 2,
    });
    {
        const result = order.serializeForIndexedDB();
        expect(result.id).toBe(order.id);
        expect(result.amount_total).toBe(order.amount_total);
        expect(Array.isArray(result.lines)).toBe(true);
        expect(result.lines.length).toBe(2);
        expect(result.lines[0]).toBe(line1.id);
        expect(result.lines[1]).toBe(line2.id);
        expect(JSON.parse(result[SERIALIZED_UI_STATE_PROP])).toEqual({
            _dirty: true,
            _removals: [],
        });
    }

    {
        const result = line1.serializeForIndexedDB();
        expect(result.id).toBe(line1.id);
        expect(result.qty).toBe(1);
        expect(JSON.parse(result[SERIALIZED_UI_STATE_PROP])).toEqual({
            _dirty: true,
            _removals: [],
        });
    }
});

test("UIState serialization", async () => {
    await makeMockServer();
    const models = getRelatedModelsInstance(false);
    const order = models["pos.order"].create({ amount_total: 10 });
    order.uiState = { demoValue: 99 };

    const result = order.serializeForIndexedDB();
    expect(result.id).toBe(order.id);
    expect(result.amount_total).toBe(10);
    expect(result[SERIALIZED_UI_STATE_PROP]).not.toBeEmpty();
    expect(typeof result[SERIALIZED_UI_STATE_PROP]).toBe("string");
});

test("Restore serialized data", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.uiState = { demoValue: 999 };
    const serialized = order.serializeForIndexedDB();
    const serializedLines = order.lines.map((line) => line.serializeForIndexedDB());

    store.data.localDeleteCascade(order);
    const data = store.models.loadConnectedData({
        "pos.order": [serialized],
        "pos.order.line": serializedLines,
    });

    // UI state is restored
    expect(data["pos.order"][0].uiState.demoValue).toBe(999);
    // UIState must be excluded from the raw data
    expect(data["pos.order"][0].raw.uiState).toBeEmpty();
});

test("a line removed before a reload is still removed on the server", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    await store.syncAllOrders();
    const removedLineId = order.lines[0].id;
    order.removeOrderline(order.lines[0]);
    const stored = {
        "pos.order": [order.serializeForIndexedDB()],
        "pos.order.line": order.lines.map((line) => line.serializeForIndexedDB()),
    };

    // Reload: the removals kept in memory are gone, and the stored orders are loaded twice
    order.serializeForORM();
    store.data.localDeleteCascade(order);
    store.models.loadConnectedData(structuredClone(stored));
    const restoredOrder = store.models.loadConnectedData(stored)["pos.order"][0];

    expect(restoredOrder.serializeForORM().lines).toEqual([[3, removedLineId]]);
});
