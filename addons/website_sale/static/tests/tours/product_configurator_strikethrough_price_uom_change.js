import { registry } from '@web/core/registry';
import configuratorTourUtils from '@sale/js/tours/product_configurator_tour_utils';
import websiteConfiguratorTourUtils from '@website_sale/js/tours/product_configurator_tour_utils';

registry
    .category('web_tour.tours')
    .add('website_sale.product_configurator_strikethrough_price_uom_change', {
        steps: () => [
            {
                trigger: '.oe_product_cart:contains("Test Product")',
                run: `hover && click .oe_product_cart:contains("Test Product") button[name="add_to_cart"]`,
            },
            configuratorTourUtils.assertProductPrice("Test Product", '100.00'),
            websiteConfiguratorTourUtils.assertProductStrikethroughPrice(
                "Test Product", '200.00'
            ),
            configuratorTourUtils.setProductUoM("Test Product", "Pack of 6"),
            configuratorTourUtils.assertProductPrice("Test Product", '600.00'),
            websiteConfiguratorTourUtils.assertProductStrikethroughPrice(
                "Test Product", '1,200.00'
            ),
        ],
    });
