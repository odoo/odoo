import { test, expect } from "@odoo/hoot";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { definePosStockModels } from "@pos_stock/../tests/unit/data/generate_model_definitions";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

definePosStockModels();

test("splitting moves serial numbers but copies lots to both lines", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const serialLine = order.lines[0];
    serialLine.product_id.tracking = "serial";
    for (const lot_name of ["SN001", "SN002", "SN003"]) {
        store.models["pos.pack.operation.lot"].create({ lot_name, pos_order_line_id: serialLine });
    }
    const lotLine = order.lines[1];
    lotLine.product_id.tracking = "lot";
    store.models["pos.pack.operation.lot"].create({
        lot_name: "LOT001",
        pos_order_line_id: lotLine,
    });

    store.setOrder(order);
    const screen = await mountWithCleanup(SplitBillScreen, { props: { orderUuid: order.uuid } });
    screen.onClickLine(serialLine);
    screen.onClickLine(lotLine);
    const newOrder = await screen.createSplittedOrder();
    const newSerial = newOrder.lines.find((l) => l.product_id.id === serialLine.product_id.id);
    const newLot = newOrder.lines.find((l) => l.product_id.id === lotLine.product_id.id);

    // A serial identifies one unit: one moves to the new line, the rest stay.
    expect(newSerial.pack_lot_ids.map((l) => l.lot_name)).toEqual(["SN001"]);
    expect(serialLine.pack_lot_ids.map((l) => l.lot_name)).toEqual(["SN002", "SN003"]);
    // A lot covers the whole line: both lines keep it, each with its own record.
    expect(newLot.pack_lot_ids.map((l) => l.lot_name)).toEqual(["LOT001"]);
    expect(lotLine.pack_lot_ids.map((l) => l.lot_name)).toEqual(["LOT001"]);
    expect(newLot.pack_lot_ids[0]).not.toBe(lotLine.pack_lot_ids[0]);
});
