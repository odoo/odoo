import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    makeConfiguratorProduct,
    openProductConfigurator,
} from "@website_sale/../tests/product_configurator/product_configurator_test_helpers";

defineMailModels();

const MAIN_PRODUCT =
    ".o_sale_product_configurator_table:not(.o_sale_product_configurator_table_optional)";
const OPTIONAL_PRODUCT = ".o_sale_product_configurator_table_optional";

test("shows the strikethrough price of the main and optional products", async () => {
    await openProductConfigurator({
        products: [
            makeConfiguratorProduct({
                display_name: "Main product",
                price: 55,
                strikethrough_price: 110,
            }),
        ],
        optionalProducts: [
            makeConfiguratorProduct({
                id: 2,
                product_tmpl_id: 2,
                display_name: "Optional product",
                price: 5.5,
                strikethrough_price: 10,
                parent_product_tmpl_id: 1,
            }),
        ],
    });

    expect(`${MAIN_PRODUCT} .oe_striked_price`).toHaveText("$ 110.00");
    expect(`${OPTIONAL_PRODUCT} .oe_striked_price`).toHaveText("$ 10.00");
});

test("updates the strikethrough price when changing the unit of measure", async () => {
    onRpc("/website_sale/product_configurator/update_combination", async (request) => {
        const { params } = await request.json();
        expect.step(`update_combination:${params.product_uom_id}`);
        return { price: 600, strikethrough_price: 1200 };
    });
    await openProductConfigurator({
        products: [
            makeConfiguratorProduct({
                display_name: "Packaged product",
                price: 100,
                strikethrough_price: 200,
                available_uoms: [
                    { id: 1, display_name: "Units" },
                    { id: 2, display_name: "Pack of 6" },
                ],
            }),
        ],
    });
    expect(`${MAIN_PRODUCT} .oe_striked_price`).toHaveText("$ 200.00");

    await contains(`${MAIN_PRODUCT} label:contains("Pack of 6")`).click();
    await animationFrame();

    expect.verifySteps(["update_combination:2"]);
    expect(`${MAIN_PRODUCT} .oe_striked_price`).toHaveText("$ 1,200.00");
});
