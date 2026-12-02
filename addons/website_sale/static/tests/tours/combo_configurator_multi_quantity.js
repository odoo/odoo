import { registry } from '@web/core/registry';
import comboConfiguratorTourUtils from '@sale/js/tours/combo_configurator_tour_utils';
import * as wsTourUtils from '@website_sale/js/tours/tour_utils';

registry
    .category('web_tour.tours')
    .add('website_sale.combo_configurator_multi_quantity', {
        steps: () => [
            ...wsTourUtils.addToCartFromProductPage(),
            comboConfiguratorTourUtils.assertComboItemCount("Drinks", 3),
            comboConfiguratorTourUtils.assertComboItemCount("Dessert", 2),
            comboConfiguratorTourUtils.assertFooterButtonsDisabled(),

            // Select 1 unit of Cola: Drinks (included_qty=2) isn't fully selected yet.
            comboConfiguratorTourUtils.selectComboItem("Cola"),
            comboConfiguratorTourUtils.assertComboItemSelected("Cola"),
            comboConfiguratorTourUtils.assertItemQuantity("Cola", 1),
            comboConfiguratorTourUtils.assertFooterButtonsDisabled(),

            // Bump Cola to 2 units via its own +/- buttons: Drinks is now fully selected with a
            // single, repeated item. Dessert (included_qty=1) still isn't selected.
            comboConfiguratorTourUtils.increaseItemQuantity("Cola"),
            comboConfiguratorTourUtils.assertItemQuantity("Cola", 2),
            comboConfiguratorTourUtils.assertFooterButtonsDisabled(),

            // Select Cake for Dessert: both combos are now fully selected.
            comboConfiguratorTourUtils.selectComboItem("Cake"),
            comboConfiguratorTourUtils.assertComboItemSelected("Cake"),
            comboConfiguratorTourUtils.assertSelectedComboItemCount(2),
            comboConfiguratorTourUtils.assertFooterButtonsEnabled(),

            // Dessert only allows 1 item (included_qty=1): selecting IceCream must replace Cake,
            // not add to it.
            comboConfiguratorTourUtils.selectComboItem("IceCream"),
            comboConfiguratorTourUtils.assertComboItemSelected("IceCream"),
            comboConfiguratorTourUtils.assertSelectedComboItemCount(2),
            comboConfiguratorTourUtils.assertFooterButtonsEnabled(),

            {
                content: "Proceed to checkout",
                trigger: 'button:contains(Go to Checkout)',
                run: 'click',
                expectUnloadPage: true,
            },

            // Assert that the cart reflects the mixed/multi-quantity selection: 2 Colas (a single
            // item picked twice) and 1 IceCream (replacing Cake), not 1 Fanta/Sprite/Cake.
            ...wsTourUtils.assertCartContains({ productName: "2 x Cola" }),
            ...wsTourUtils.assertCartContains({ productName: "IceCream" }),
        ],
    });
