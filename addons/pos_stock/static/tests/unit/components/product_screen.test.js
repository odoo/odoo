import { test, expect } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { definePosStockModels } from "../data/generate_model_definitions";

definePosStockModels();

test.tags("desktop");
test("test_lot_tracking_without_lot_creation", async () => {
    const store = await setupPosEnv();
    store.config.picking_type_id.use_create_lots = false;
    store.config.picking_type_id.use_existing_lots = false;
    store.addNewOrder();
    const order = store.getOrder();
    const productScreen = await mountWithCleanup(ProductScreen, {
        props: { orderUuid: order.uuid },
    });
    const lotProduct = store.models["product.template"].get(26);
    await productScreen.addProductToOrder(lotProduct);
    await productScreen.addProductToOrder(lotProduct);

    expect(order.displayPrice).toBe(20);
    expect(productScreen.total).toBe("$\u00a020.00");
    expect(productScreen.items).toBe("2");
});
