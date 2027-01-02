import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { Component, providePlugins, xml } from "@odoo/owl";
import { getService, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { CartAccessories } from "@website_sale/js/cart_lines/cart_accessories/cart_accessories";
import { CartPlugin } from "@website_sale/js/cart_plugin";

defineMailModels();

test("changing the pricelist updates the suggested products", async () => {
    class Parent extends Component {
        static components = { CartAccessories };
        static template = xml`<CartAccessories templateData="{}"/>`;
        setup() {
            providePlugins([CartPlugin]);
        }
    }
    onRpc("/shop/cart/accessories", () => {
        expect.step("load");
        return [];
    });

    await mountWithCleanup(Parent);
    await getService("cart").refreshCart({ lines: { pricelist_id: 2 } });

    await expect.waitForSteps(["load", "load"]);
});
