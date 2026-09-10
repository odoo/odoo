import { beforeEach, expect, test } from "@odoo/hoot";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

const shopDesign = "o_wsale_products_opt_design_chips o_wsale_products_opt_layout_catalog";

beforeEach(() => {
    onRpc("ir.ui.view", "save", () => true);
    onRpc("/shop/config/website", async (request) => {
        const { params } = await request.json();
        expect.step(params);
    });
});

async function setupWishlistBuilder() {
    const { getEditor } = await setupWebsiteBuilder(`
        <main>
            <h1>My Wishlist</h1>
            <div
                class="o_wishlist_table ${shopDesign}"
                style="--o-wsale-wishlist-grid-gap: 16px;"
                data-wishlist-grid-columns="5"
                data-wishlist-mobile-columns="2"
                data-default-gap="16px"
                data-default-design-classes="${shopDesign}"
            />
        </main>
    `);
    await contains(":iframe h1").click();
    return getEditor();
}

test("a new wishlist design is saved without the unchanged gap", async () => {
    const editor = await setupWishlistBuilder();
    await contains("[data-label='Products Design'] .o_hb_select_toggle").click();
    await contains(".o_hb_select_dropdown_item:contains('Cards'):visible:first").click();
    const designClasses = [...editor.editable.querySelector(".o_wishlist_table").classList]
        .filter((className) => className.startsWith("o_wsale_products_opt_"))
        .join(" ");
    expect(":iframe .o_wishlist_table").toHaveClass("o_wsale_products_opt_design_cards");
    await editor.shared.savePlugin.save();
    expect.verifySteps([
        {
            wishlist_grid_columns: 5,
            wishlist_mobile_columns: 2,
            shop_opt_products_image_bg: false,
            wishlist_opt_products_design_classes: designClasses,
        },
    ]);
});

test("changing the wishlist columns doesn't save the design and gap of the shop", async () => {
    const editor = await setupWishlistBuilder();
    await contains("[data-label='Desktop'] .o_hb_select_toggle").click();
    await contains(".o_hb_select_dropdown_item:contains('4 Columns')").click();
    await editor.shared.savePlugin.save();
    expect.verifySteps([
        { wishlist_grid_columns: 4, wishlist_mobile_columns: 2, shop_opt_products_image_bg: false },
    ]);
});
