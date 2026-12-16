import { test, expect } from "@odoo/hoot";
import { setupPosEnv, createComboTemplate } from "@point_of_sale/../tests/unit/utils";
import { definePosStockModels } from "@pos_stock/../tests/unit/data/generate_model_definitions";

definePosStockModels();

test.tags("desktop");
test("test_combo_price_unchanged_with_serial_tracked_product", async () => {
    const store = await setupPosEnv();
    const { template: comboTemplate, combos } = createComboTemplate(store, {
        price: 5,
        combos: [
            {
                items: [{ product: store.models["product.product"].get(27) }],
            },
        ],
    });
    const order = store.addNewOrder();
    await store.addLineToOrder(
        {
            product_tmpl_id: comboTemplate,
            payload: [[{ combo_item_id: combos[0].combo_item_ids[0], qty: 1 }]],
            qty: 1,
        },
        order
    );
    const childLine = order.lines.find((line) => line.combo_parent_id);
    expect(childLine.price_unit).toBe(5);
    expect(order.priceIncl).toBe(5);

    childLine.editPackLotLines({
        modifiedPackLotLines: {},
        newPackLotLines: [{ lot_name: "1" }],
    });

    expect(childLine.pack_lot_ids.map((lot) => lot.lot_name)).toEqual(["1"]);
    expect(childLine.qty).toBe(1);
    expect(childLine.price_unit).toBe(5);
    expect(order.priceIncl).toBe(5);
});
