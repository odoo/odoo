import { test, expect, describe } from "@odoo/hoot";
import { advanceTime, animationFrame, waitFor, waitUntil } from "@odoo/hoot-dom";
import {
    contains,
    mountWithCleanup,
    MockServer,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { FloorScreen } from "@pos_restaurant/app/screens/floor_screen/floor_screen";
import * as Utils from "@pos_restaurant/../tests/unit/ui_utils";
import { mountPosApp } from "@pos_restaurant/../tests/unit/utils";

const { DateTime } = luxon;

describe.current.tags("desktop");

definePosModels();

const tableSelector = (table) => `.o_fp_table[data-table_id="${table.id}"]`;

function onTableLink() {
    onRpc("restaurant.table", "set_parent_id", function ({ args, kwargs }) {
        const tables = this.env["restaurant.table"];
        expect.step(`link ${args[0]} to ${kwargs.parent_id} (${kwargs.parent_side})`);
        tables.write(args[0], { parent_id: kwargs.parent_id, parent_side: kwargs.parent_side });
        const fields = tables._load_pos_data_fields();
        return { "restaurant.table": tables.read(args[0], fields, false) };
    });
}

async function linkTables(child, parent, position) {
    const { moveTo, drop } = await contains(tableSelector(child)).drag();
    await advanceTime(350);
    await moveTo(tableSelector(child), { position: { x: 20, y: 20 }, relative: true });
    await moveTo(tableSelector(parent));
    await animationFrame();
    await advanceTime(500);
    await moveTo(tableSelector(parent), { position, relative: true });
    await animationFrame();
    await drop();
}

test("test_tax_in_merge_table_order_line: merged lines keep their taxes", async () => {
    onTableLink();
    const store = await setupPosEnv();
    store.session.state = "opened";
    const table1 = store.models["restaurant.table"].get(2);
    const table4 = store.models["restaurant.table"].get(4);
    const testProduct = store.models["product.template"].get(5);
    const test2Product = store.models["product.template"].get(6);
    const destOrder = store.addNewOrder({ table_id: table1 });
    await store.addLineToOrder({ product_tmpl_id: testProduct, qty: 1 }, destOrder);
    const sourceOrder = store.addNewOrder({ table_id: table4 });
    await store.addLineToOrder({ product_tmpl_id: test2Product, qty: 1 }, sourceOrder);
    await store.syncAllOrders({ orders: [destOrder, sourceOrder] });
    store.setOrder(null);

    await mountWithCleanup(FloorScreen);
    await waitFor(tableSelector(table4));
    await linkTables(table4, table1, { x: 55, y: 5 });
    await waitUntil(() => destOrder.lines.length === 2 && sourceOrder.lines.length === 0);
    await animationFrame();

    expect.verifySteps([`link ${table4.id} to ${table1.id} (top)`]);
    const taxes = destOrder.lines.map((line) => [
        line.product_id.display_name,
        line.tax_ids.map((tax) => tax.id),
    ]);
    expect(taxes).toEqual([
        ["TEST", [1]],
        ["TEST 2", [2]],
    ]);
    await waitUntil(() => destOrder.lines.every((line) => line.isSynced));
    const serverLines = MockServer.env["pos.order.line"].search_read(
        [["order_id", "=", destOrder.id]],
        ["tax_ids"]
    );
    expect(serverLines.map((line) => line.tax_ids)).toEqual([[1], [2]]);
});

test("test_table_merging_with_pos_user: a cashier links tables but cannot edit the plan", async () => {
    onTableLink();
    const store = await setupPosEnv();
    patchWithCleanup(store.accessRight, {
        get loggedCashier() {
            return this.data.models["res.users"].get(3);
        },
    });
    const table1 = store.models["restaurant.table"].get(2);
    const table4 = store.models["restaurant.table"].get(4);
    await mountPosApp(store);
    await waitFor(tableSelector(table4));
    expect(".edit-plan").toHaveCount(0);

    await linkTables(table4, table1, { x: 55, y: 55 });
    await waitFor(`${tableSelector(table4)} .o_fp_table_number.opacity-50`);
    expect.verifySteps([`link ${table4.id} to ${table1.id} (bottom)`]);

    await Utils.clickTableById(table4.id);
    expect(store.getOrder().table_id.id).toBe(table1.id);
    expect(".pos-leftheader span.bg-info-subtle:contains('1 & 4')").toHaveCount(1);
});

test("test_table_merging_with_pos_user: a manager can edit the plan", async () => {
    const store = await setupPosEnv();
    await mountPosApp(store);
    await waitFor(".o_fp_table");
    expect(".edit-plan").toHaveCount(1);
});

test("test_release_table_clears_timer_badge", async () => {
    const store = await setupPosEnv();
    const table = store.models["restaurant.table"].get(4);
    const order = store.addNewOrder({ table_id: table });
    order.create_date = DateTime.now().minus({ minutes: 15 });
    const badge = `${tableSelector(table)} .table-timer-badge`;
    await mountPosApp(store);
    await waitFor(badge);
    expect(badge).toHaveText("15'");

    await Utils.clickTableById(table.id);
    await contains("button:contains('Release table')").click();
    await waitFor(".o_fp_canvas");
    expect(store.models["pos.order"].getBy("uuid", order.uuid)).toBeEmpty();
    expect(badge).toHaveCount(0);
});
