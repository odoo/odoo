import { test, expect } from "@odoo/hoot";
import { onRpc } from "@web/../tests/web_test_helpers";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { definePosStockModels } from "@pos_stock/../tests/unit/data/generate_model_definitions";

definePosStockModels();

test.tags("desktop");
test("[canBeMergedWith]: Base test", async () => {
    // // Test with lot tracking
    const store = await setupPosEnv();
    const lotOrder = await getFilledOrder(store);
    const [lotLine1, lotLine2] = lotOrder.lines;
    lotLine2.product_id = lotLine1.product_id; // same product
    lotLine2.product_id.tracking = "lot";
    lotLine2.setFullProductName("TEST"); // same name
    const lot1 = store.models["pos.pack.operation.lot"].create({
        lot_name: "LOT001",
        pos_order_line_id: lotLine1,
    });
    const lot2 = store.models["pos.pack.operation.lot"].create({
        lot_name: "LOT001",
        pos_order_line_id: lotLine2,
    });
    lotLine1.pack_lot_ids = [lot1];
    lotLine2.pack_lot_ids = [lot2];
    expect(lotLine1.canBeMergedWith(lotLine2)).toBe(true);
    lotLine1.merge(lotLine2);
    expect(lotLine1.qty).toBe(5);
    expect(lotLine1.pack_lot_ids.length).toBe(1);

    // Test with different lots, should not merge
    lot2.lot_name = "LOT002";
    expect(lotLine1.canBeMergedWith(lotLine2)).toBe(false);
});

test.tags("desktop");
test("Test serial number requirements", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const serial_line = order.lines[0];
    serial_line.product_id.tracking = "serial";
    expect(serial_line.hasValidProductLot()).toBe(false); // No SN set
    serial_line.setPackLotLines({
        modifiedPackLotLines: {},
        newPackLotLines: [
            {
                lot_name: "SN001",
            },
        ],
    });
    expect(serial_line.hasValidProductLot()).toBe(true);
    serial_line.qty = 2;
    expect(serial_line.hasValidProductLot()).toBe(false); // Only one SN set
    serial_line.setPackLotLines({
        modifiedPackLotLines: {},
        newPackLotLines: [
            {
                lot_name: "SN002",
            },
        ],
    });
    expect(serial_line.hasValidProductLot()).toBe(true);

    const lot_line = order.lines[1];
    lot_line.product_id.tracking = "lot";
    expect(lot_line.hasValidProductLot()).toBe(false);
    lot_line.setPackLotLines({
        modifiedPackLotLines: {},
        newPackLotLines: [
            {
                lot_name: "LOT001",
            },
        ],
    });
    expect(lot_line.hasValidProductLot()).toBe(true);
    lot_line.qty = 2;
    expect(lot_line.hasValidProductLot()).toBe(true); // One lot is enough
});

test.tags("desktop");
test("[setQuantity, setPricelist]: lot tracked lines keep their manual price", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const [lotLine1, lotLine2] = order.lines;
    lotLine2.product_id = lotLine1.product_id; // same product, different lots
    lotLine1.product_id.tracking = "lot";
    lotLine2.price_type = "manual";
    lotLine2.setUnitPrice(123);

    lotLine1.setQuantity(4);
    expect(lotLine2.price_unit).toBe(123);

    order.setPricelist(store.models["product.pricelist"].get(3)); // 90% discount
    expect(lotLine1.price_unit).toBe(10);
    expect(lotLine2.price_unit).toBe(123);
});

test.tags("desktop");
test("editLots auto-selects existing lot following FIFO/LIFO removal strategy", async () => {
    onRpc("pos.order.line", "get_existing_lots", () => [
        { id: 1, name: "1001", product_qty: 1, expiration_date: false },
        { id: 2, name: "1002", product_qty: 1, expiration_date: false },
    ]);
    const store = await setupPosEnv();
    store.pickingType.use_create_lots = false;
    const product = store.models["product.product"].get(26); // lot tracked
    const category = store.models["product.category"].get(1);
    product.product_tmpl_id.categ_id = category;

    for (const [removalId, expectedLot] of [
        [1, "1001"],
        [2, "1002"],
    ]) {
        category.removal_strategy_id = store.models["product.removal"].get(removalId);
        const lots = await store.editLots(product, []);
        expect(lots.newPackLotLines).toEqual([{ lot_name: expectedLot }]);
    }
});
