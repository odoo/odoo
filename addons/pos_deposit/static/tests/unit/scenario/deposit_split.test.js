import { expect, test } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";

definePosModels();

const summary = (order) =>
    order.lines.map((line) => [
        line.product_id.display_name,
        line.qty,
        line.deposit_main_line_id?.order_id === order
            ? line.deposit_main_line_id.product_id.display_name
            : false,
    ]);

test("splitting an order splits each deposit with its product", async () => {
    const store = await setupPosEnv();
    store.config.module_pos_deposit = true;
    const order = store.addNewOrder();
    const productLine = await store.addLineToOrder(
        { product_tmpl_id: store.models["product.template"].get(5), qty: 3 },
        order
    );
    const screen = await mountWithCleanup(SplitBillScreen, {
        props: { orderUuid: order.uuid },
    });
    screen.onClickLine(productLine);

    const newOrder = await screen.createSplittedOrder();

    expect(summary(order)).toEqual([
        ["TEST", 2, false],
        ["Deposit", 2, "TEST"],
    ]);
    expect(summary(newOrder)).toEqual([
        ["TEST", 1, false],
        ["Deposit", 1, "TEST"],
    ]);
});
