import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import {
    setupAndMountPosApp,
    createTestProduct,
    createAttribute,
    createAttributeValue,
    createAttributeLine,
} from "@point_of_sale/../tests/unit/utils";
import * as Utils from "@point_of_sale/../tests/unit/ui_utils";
import { definePosStockModels } from "@pos_stock/../tests/unit/data/generate_model_definitions";
import { useServerNomenclature } from "@pos_stock/../tests/unit/utils";

definePosStockModels();

test("scan weighted product EAN-13 barcode (21.....{NNDDD})", async () => {
    await useServerNomenclature("barcodes.default_barcode_nomenclature");
    const store = await setupAndMountPosApp({ use_pricelist: false });
    createTestProduct(store, {
        id: 9460,
        name: "Wall Shelf Unit",
        price: 1.98,
        barcode: "2100005000000",
    });
    await animationFrame();

    await Utils.scanBarcode("2100005000000");
    const line = store.getOrder().getSelectedOrderline();
    expect(line.product_id.display_name).toBe("Wall Shelf Unit");
    expect(line.qty).toBe(0);
    expect(Utils.hasOrderline({ productName: "Wall Shelf Unit", price: "0.00" })).toBe(true);

    await Utils.scanBarcode("2100005080002");
    expect(store.getOrder().getSelectedOrderline().qty).toBe(8);
    expect(Utils.hasOrderline({ productName: "Wall Shelf Unit", quantity: "8" })).toBe(true);
});

test("scan GS1 barcodes with lots, quantities and default nomenclature fallback", async () => {
    await useServerNomenclature(
        "barcodes_gs1_nomenclature.default_gs1_nomenclature",
        "barcodes.default_barcode_nomenclature"
    );
    const store = await setupAndMountPosApp({ use_pricelist: false });
    createTestProduct(store, { id: 9470, name: "Product 1", barcode: "08431673020125" });
    createTestProduct(store, { id: 9471, name: "Product 2", barcode: "08431673020126" });
    // 3760171283370 can be parsed with GS1 rules but it's not GS1
    createTestProduct(store, { id: 9472, name: "Product 3", barcode: "3760171283370" });

    // Lot tracked template with 2 variants, only the first one has a GS1 barcode
    const sizeAttr = createAttribute(store, "Size", "radio", "always");
    const small = createAttributeValue(store, sizeAttr, "S", { id: 9480 });
    const large = createAttributeValue(store, sizeAttr, "L", { id: 9481 });
    const { template: variantTmpl, variant: variantS } = createTestProduct(store, {
        id: 9473,
        name: "GS1 Variant Product",
        tracking: "lot",
        barcode: "05123648695416",
        attributes: [createAttributeLine(store, sizeAttr, [small, large])],
    });
    variantS.product_template_attribute_value_ids = [small];
    variantS.product_template_variant_value_ids = [small];
    const variantL = store.models["product.product"].create({
        id: 9474,
        product_tmpl_id: variantTmpl,
        lst_price: 10,
        display_name: "GS1 Variant Product (L)",
        barcode: false,
        default_code: false,
        product_template_attribute_value_ids: [large],
        product_template_variant_value_ids: [large],
        product_tag_ids: [],
    });
    variantTmpl.product_variant_ids = [variantS, variantL];
    await animationFrame();

    const scanAndCheck = async (barcode, productName, qty) => {
        await Utils.scanBarcode(barcode);
        const line = store.getOrder().getSelectedOrderline();
        expect(line.product_id.product_tmpl_id.name).toBe(productName);
        expect(line.qty).toBe(qty);
        return line;
    };

    // GTIN (01) + lot (10) on a non tracked product
    await scanAndCheck("0108431673020125100000001", "Product 1", 1);
    await scanAndCheck("0108431673020125100000001", "Product 1", 2);
    // GTIN (01) + quantity (30)
    await scanAndCheck("0108431673020125305", "Product 1", 7);
    await scanAndCheck("01084316730201253010", "Product 1", 17);
    // Not GS1: fallback on the default nomenclature
    await scanAndCheck("08431673020126", "Product 2", 1);
    await scanAndCheck("08431673020126", "Product 2", 2);
    await scanAndCheck("3760171283370", "Product 3", 1);
    await scanAndCheck("3760171283370", "Product 3", 2);
    // GTIN (01) of a lot tracked variant + lot (10): added with the scanned lot, no popup
    const line = await scanAndCheck("010512364869541610784512", "GS1 Variant Product", 1);
    expect(line.product_id.id).toBe(variantS.id);
    expect(line.pack_lot_ids.map((lot) => lot.lot_name)).toEqual(["784512"]);
    expect(store.getOrder().lines).toHaveLength(4);
});
