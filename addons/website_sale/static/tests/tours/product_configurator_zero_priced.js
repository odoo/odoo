import { registry } from '@web/core/registry';
import configuratorTourUtils from '@sale/../tests/tours/product_configurator_tour_utils';
import websiteConfiguratorTourUtils from '@website_sale/../tests/tours/product_configurator_tour_utils';
import * as wsTourUtils from '@website_sale/../tests/tours/tour_utils';

registry
    .category('web_tour.tours')
    .add('website_sale.product_configurator_zero_priced', {
        steps: () => [
            ...wsTourUtils.addToCartFromProductPage(),
            // Assert that the "Zero-priced" variant of the optional product can't be sold.
            ...websiteConfiguratorTourUtils.assertOptionalProductZeroPriced(
                "Optional product (Zero-priced)"
            ),
            // Add the "Zero-priced" variant by selecting the "Nonzero-priced" variant, adding it,
            // and selecting the "Zero-priced" variant again.
            configuratorTourUtils.selectAttribute("Optional product", "Price", "Nonzero-priced"),
            configuratorTourUtils.addOptionalProduct("Optional product (Nonzero-priced)"),
            configuratorTourUtils.selectAttribute("Optional product", "Price", "Zero-priced"),
            // Assert that the "Zero-priced" variant of the optional product still can't be sold.
            ...websiteConfiguratorTourUtils.assertProductZeroPriced("Optional product (Zero-priced)"),
            configuratorTourUtils.assertFooterButtonsDisabled(),
        ],
    });
