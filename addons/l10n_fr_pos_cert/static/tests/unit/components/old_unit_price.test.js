import { test, expect } from "@odoo/hoot";
import { animationFrame, queryOne } from "@odoo/hoot-dom";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { setupPosEnv, createTestProduct } from "@point_of_sale/../tests/unit/utils";
import { expectTicketData, renderReceipt } from "@point_of_sale/../tests/unit/receipt_utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

test("old unit price is shown in the order summary and on the receipt, with the hash", async () => {
    const store = await setupPosEnv();
    const kg = store.models["uom.uom"].find((uom) => uom.name === "kg");
    const { template } = createTestProduct(store, { price: 1.98, uomId: kg.id });
    const order = store.addNewOrder();
    const line = await store.addLineToOrder({ product_tmpl_id: template, qty: 1 }, order);
    const orderSummary = await mountWithCleanup(OrderSummary);
    expect(".oldPrice").toHaveCount(0);

    await orderSummary.setLinePrice(line, 5);
    await animationFrame();
    expect(line.displayPrice).toBe(5);
    expect(queryOne(".orderline.selected .oldPrice").textContent).toMatch(/1\.98\s*\/\s*kg/);

    order.state = "paid";
    order.l10n_fr_hash = "test_fr_hash";
    const { ticket } = renderReceipt(store, order);
    expectTicketData(ticket, {
        visibleInDom: ["test_fr_hash"],
        orderlines: [
            {
                name: "Test Product",
                cssRules: [
                    { css: "div[name='combo-unit-price']", text: "1.98" },
                    { css: "div[name='combo-unit-price']", text: "/ kg" },
                ],
            },
        ],
    });
});
