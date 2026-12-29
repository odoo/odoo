import { expect, test } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { FreeDeliveryWidget } from "@pos_self_order/app/components/free_delivery_widget/free_delivery_widget";
import { setupSelfPosEnv } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";

definePosSelfModels();

test("empty cart shows the minimum amount", async () => {
    await setupSelfPosEnv();
    await mountWithCleanup(FreeDeliveryWidget, { props: { missingAmount: 20, minAmount: 20 } });

    expect(".small").toHaveText("Free delivery from $ 20.00");
});

test("progress bar fills up towards the minimum", async () => {
    await setupSelfPosEnv();
    await mountWithCleanup(FreeDeliveryWidget, {
        props: { missingAmount: 5, minAmount: 20, showProgress: true },
    });

    expect(".progress-bar").toHaveStyle({ width: "75%" }, { inline: true });
});
