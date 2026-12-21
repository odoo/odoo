import { expect, test } from "@odoo/hoot";
import { animationFrame, click } from "@odoo/hoot-dom";
import { onRpc } from "@web/../tests/web_test_helpers";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";

setupInteractionWhiteList("website_sale.add_to_cart");

// The server only opens the configurator for a product's extra units when it isn't configured yet.
test("adds from a /shop tile as not configured, and from the product page as configured", async () => {
    onRpc("/website_sale/product_configurator/get_values", async (request) => {
        const { params } = await request.json();
        expect.step(`${params.product_template_id}:${params.is_product_configured}`);
        return false;
    });
    onRpc("/shop/cart/add", () => ({
        cart_quantity: 1,
        notifications: [],
        quantity: 1,
        tracking_info: [],
    }));
    await startInteractions(`
        <div class="oe_website_sale">
            <div id="products_grid">
                <div class="o_wsale_product_btn">
                    <button name="add_to_cart" data-product-template-id="1">Tile</button>
                </div>
            </div>
            <div class="js_product">
                <div id="add_to_cart_wrap">
                    <button name="add_to_cart" data-product-template-id="2">Product page</button>
                </div>
            </div>
        </div>
    `);

    await click("button:contains(Tile)");
    await animationFrame();
    await click("button:contains(Product page)");
    await animationFrame();

    expect.verifySteps(["1:false", "2:true"]);
});
