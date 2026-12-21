import { animationFrame } from "@odoo/hoot-dom";
import { getService, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { WebClient } from "@web/webclient/webclient";

/**
 * Return a product as the product configurator routes return it.
 *
 * @param {Object} values - The values to override.
 * @return {Object} - The product's information.
 */
export function makeConfiguratorProduct(values = {}) {
    return {
        id: 1,
        product_tmpl_id: 1,
        product_type: "consu",
        display_name: "Product",
        description_sale: false,
        price: 1,
        can_be_sold: true,
        quantity: 1,
        uom: { id: 1, display_name: "Units" },
        available_uoms: [{ id: 1, display_name: "Units" }],
        attribute_lines: [],
        exclusions: {},
        archived_combinations: [],
        ...values,
    };
}

/**
 * Open the product configurator the way adding a product to the cart does.
 *
 * @param {Object} params
 * @param {Object[]} params.products - The main product, in a list.
 * @param {Object[]} [params.optionalProducts] - The optional products.
 */
export async function openProductConfigurator({ products, optionalProducts = [] }) {
    onRpc("/website_sale/product_configurator/get_values", () => ({
        products,
        optional_products: optionalProducts,
        currency_id: 1,
    }));
    await mountWithCleanup(WebClient);
    // The cart service waits for the dialog to close, so don't await it.
    getService("cart").add({ productTemplateId: products[0].product_tmpl_id });
    await animationFrame();
}
