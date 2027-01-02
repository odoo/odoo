import { expect, test } from "@odoo/hoot";
import { animationFrame, waitFor } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import {
    setupAndMountPosApp,
    createTestProduct,
    createAttribute,
    createAttributeValue,
    createAttributeLine,
} from "@point_of_sale/../tests/unit/utils";
import * as Utils from "@point_of_sale/../tests/unit/ui_utils";
import { definePosStockModels } from "@pos_stock/../tests/unit/data/generate_model_definitions";

definePosStockModels();

test("product info popup shows the inventory of the selected line variant", async () => {
    patch(session, { nomenclature_id: 1 });
    // on hand quantity by variant id, as computed by get_product_info_pos
    const onHandByVariant = { 9490: 100, 9491: 200 };
    onRpc("product.template", "get_product_info_pos", ({ args }) => ({
        all_prices: { tax_details: [], price_with_tax: 0, price_without_tax: 0 },
        pricelists: [],
        suppliers: [],
        variants: [],
        optional_products: [],
        free_qty: 0,
        uom: "Units",
        warehouses: [
            {
                id: 1,
                name: "WH",
                available_quantity: onHandByVariant[args[4]],
                free_qty: 0,
                forecasted_quantity: 0,
                uom: "Units",
            },
        ],
    }));
    const store = await setupAndMountPosApp({ use_pricelist: false });

    const sizeAttr = createAttribute(store, "Size", "radio", "always");
    const small = createAttributeValue(store, sizeAttr, "Small", { id: 9495 });
    const large = createAttributeValue(store, sizeAttr, "Large", { id: 9496 });
    createTestProduct(store, {
        id: 9490,
        name: "Test Product",
        attributes: [createAttributeLine(store, sizeAttr, [small, large])],
        variants: [
            { id: 9490, barcode: "product_variant_0", values: [small] },
            { id: 9491, barcode: "product_variant_1", values: [large] },
        ],
    });
    await animationFrame();

    for (const [barcode, onHand] of [
        ["product_variant_0", "100"],
        ["product_variant_1", "200"],
    ]) {
        await Utils.scanBarcode(barcode);
        await Utils.clickControlButton("Info");
        await waitFor(".modal .section-inventory-body");
        expect(".modal .section-inventory-body .on-hand").toHaveText(onHand);
        await contains('.modal .btn-primary:contains("Close")').click();
        await animationFrame();
    }
});
