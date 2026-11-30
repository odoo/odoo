import { clickOnElement } from '@website/js/tours/tour_utils';

// -----------------------------------------------------------------------------
// Product page helpers
// -----------------------------------------------------------------------------

export function goToProductPage({
    productName,
    search = true,
    expectUnloadPage = true,
} = {}) {
    const steps = [];
    if (search) {
        steps.push(...searchProduct(productName));
    }
    steps.push({
        content: productName,
        trigger: `a:contains(${productName})`,
        run: "click",
        expectUnloadPage,
    });

    return steps;
}

export function increaseProductPageQuantity() {
    return {
        content: "Increase product quantity",
        trigger: '.css_quantity button:has(i[data-icon="add"])',
        run: "click",
    }
}

export function assertProductPagePrice(price) {
    return {
        content: "Check if the product price is correct",
        trigger: `.product_price .oe_price .oe_currency_value:text(${price})`,
    }
}

export function assertProductPageStrikeThroughPrice(price) {
    return {
        content: "Check if the product strike-through price is correct",
        trigger: `.product_price .oe_default_price .oe_currency_value:text(${price})`,
    }
}

export function addToCartFromProductPage({ productHasVariants = false } = {}) {
    const steps = [
        {
            content: "Add to cart",
            trigger: '.js_product button[name="add_to_cart"]',
            run: "click",
        },
        {
            content: "Check if the button is disabled",
            trigger: '.js_product button[name="add_to_cart"].pe-none',
        },
    ];
    if (productHasVariants) {
        steps.push(clickOnElement('Continue Shopping', 'button:contains("Continue Shopping")'));
    }
    return steps;
}

export function addToCart({
    productName,
    search = true,
    productHasVariants = false,
    expectUnloadPage = false,
} = {}) {
    return [
        ...goToProductPage({ productName, search, expectUnloadPage }),
        ...addToCartFromProductPage({ productHasVariants }),
    ];
}

// -----------------------------------------------------------------------------
// Checkout pages helpers
// -----------------------------------------------------------------------------

export function assertCartAmounts({ taxes = false, untaxed = false, total = false, delivery = false }) {
    let steps = [];
    if (taxes) {
        steps.push({
            content: 'Check if the tax is correct',
            trigger: `tr[name="o_order_total_taxes"]:contains(${taxes})`,
        });
    }
    if (untaxed) {
        steps.push({
            content: 'Check if the subtotal is correct',
            trigger: `tr[name="o_order_total_untaxed"]:contains(${untaxed})`,
        });
    }
    if (total) {
        steps.push({
            content: 'Check if the total is correct',
            trigger: `tr[name="o_order_total"]:contains(${total})`,
        });
    }
    if (delivery) {
        steps.push({
            content: 'Check if the delivery is correct',
            trigger: `tr[name='o_order_delivery']:contains(${delivery})`,
        });
    }
    return steps
}

export function assertCartContains({
    productName,
    backend,
    combinationName = false,
    description = false,
    uomName = false,
    price = false,
    quantity = false,
} = {}) {
    const baseTrigger = '#cart_products div.o_cart_product';
    const productTrigger = `${baseTrigger} h6:contains(${productName})`;
    const lineTrigger = `${baseTrigger}:has(h6:contains(${productName}))`;

    const steps = [{
        content: `Checking if ${productName} is in the cart`,
        trigger: `${backend ? ":iframe" : ""} ${productTrigger}`,
    }];

    if (combinationName) {
        const combinationTrigger = `${lineTrigger} span[class*=h6]:contains(${combinationName})`;
        steps.push({
            content: `Checking if ${combinationName} is the chosen combination in the cart`,
            trigger: `${backend ? ":iframe" : ""} ${combinationTrigger}`,
        })
    }

    if (description) {
        const descriptionTrigger = `${lineTrigger} div.text-muted>span:contains(${description})`;
        steps.push({
            content: `Checking if the cart line holds the expected description`,
            trigger: `${backend ? ":iframe" : ""} ${descriptionTrigger}`,
        })
    }

    // Currently unused
    if (uomName) {
        const uomTrigger = `${lineTrigger} span[class*=badge]:contains(${uomName})`;
        steps.push({
            content: `Checking if ${uomName} is the chosen unit of measure in the cart`,
            trigger: `${backend ? ":iframe" : ""} ${uomTrigger}`,
        })
    }

    if (quantity) {
        const quantityTrigger = `${lineTrigger} div.css_quantity input.quantity:value(${quantity})`;
        steps.push({
            content: `Checking if the cart line holds the expected quantity.`,
            trigger: `${backend ? ":iframe" : ""} ${quantityTrigger}`,
        })
    }

    if (price) {
        const priceTrigger = `${lineTrigger} h6[name='website_sale_cart_line_price']:contains(${price})`;
        steps.push({
            content: `Checking if the cart line holds the expected price.`,
            trigger: `${backend ? ":iframe" : ""} ${priceTrigger}`,
        })
    }

    return steps;
}

export function login({login = 'admin', password = 'admin', redirectUrl = false} = {}) {
    const steps = [
        {
            trigger: `.oe_login_form input[name="login"]`,
            run: `edit ${login}`,
        },
        {
            trigger: `.oe_login_form input[name="password"]`,
            run: `edit ${password}`,
        },
    ];
    if (redirectUrl) {
        steps.push({
            trigger: `.oe_login_form input[name="redirect"]:not(:visible)`,
            run(helpers) {
                this.anchor.value = redirectUrl;
            },
        });
    }

    steps.push({
        content: "Submit login",
        trigger: `.oe_login_form button[type="submit"]`,
        run: "click",
        expectUnloadPage: true,
    });

    return steps;
}

export function fillAddressForm(
    adressParams = {
        name: "John Doe",
        phone: "123456789",
        email: "johndoe@gmail.com",
        street: "1 rue de la paix",
        city: "Paris",
        zip: "75000",
    },
    countryName="Belgium",
) {
    const steps = [
        {
            trigger: "#o_country_id",
            run: `selectByLabel ${countryName}`,
        }
    ];
    for (const arg of ["name", "phone", "email", "street", "city", "zip"]) {
        steps.push({
            content: `Address filling ${arg}`,
            trigger: `form.address_autoformat input[name=${arg}]`,
            run: `edit ${adressParams[arg]}`,
        });
    }
    steps.push({
        content: "Continue checkout",
        trigger: "a[name='website_sale_main_button']",
        run: "click",
        expectUnloadPage: true,
    });
    return steps;
}

export function goToCart({ quantity = 1, backend = false, expectUnloadPage = true } = {}) {
    return {
        content: "Go to cart",
        trigger: `${backend ? ":iframe" : ""} a sup.my_cart_quantity:text(${quantity})`,
        run: "click",
        expectUnloadPage,
    };
}

export function goToCheckout() {
    return {
        content: 'Checkout your order',
        trigger: 'a[href^="/shop/checkout"]',
        run: 'click',
        expectUnloadPage: true,
    };
}

export function selectDeliveryCarrier(provider) {
    return {
        content: `select ${provider} shipping`,
        trigger: `li[name=o_delivery_method]:contains(${provider}) input`,
        run: "click",
    };
}

export function confirmOrder() {
    return {
        content: 'Confirm',
        trigger: 'a[href^="/shop/payment"]',
        run: 'click',
        expectUnloadPage: true,
    };
}

export function pay({ expectUnloadPage = false, waitFinalizeYourPayment = false } = {}) {
    const steps = [
        {
            content: 'Pay',
            //Either there are multiple payment methods, and one is checked, either there is only one, and therefore there are no radio inputs
            trigger: 'button[name="o_payment_submit_button"]',
            run: "click",
            expectUnloadPage,
        },
    ];
    if (waitFinalizeYourPayment) {
        steps.push({
            trigger: "h1:contains(Please wait...)",
            expectUnloadPage: true,
        });
    }
    return steps;
}

export function payWithDemo() {
    return [{
        content: 'eCommerce: add card number',
        trigger: 'input[name="customer_input"]',
        run: "edit 4242424242424242",
    },
    ...pay({ expectUnloadPage: true }),
    {
        content: 'eCommerce: check that the payment is successful',
        trigger: '[name="order_confirmation"]:contains("Your payment has been processed.")',
    }]
}

export function payWithTransfer({
    redirect = false,
    expectUnloadPage = false,
    waitFinalizeYourPayment = false,
} = {}) {
    const first_step = {
        content: "Select `Wire Transfer` payment method",
        trigger: 'input[name="o_payment_radio"][data-payment-method-code="wire_transfer"]',
        run: "click",
    }
    if (!redirect) {
        return [
            first_step,
            ...pay({ expectUnloadPage, waitFinalizeYourPayment }),
            {
                content: "Last step",
                trigger:
                    '[name="order_confirmation"]:contains("Your order will be confirmed after payment is received.")',
                timeout: 30000,
            },
        ];
    } else {
        return [
            first_step,
            ...pay({ expectUnloadPage, waitFinalizeYourPayment }),
            {
                content: "Last step",
                trigger:
                    '[name="order_confirmation"]:contains("Your order will be confirmed after payment is received.")',
                timeout: 30000,
                run() {
                    window.location.href = '/contactus'; // Redirect in JS to avoid the RPC loop (20x1sec)
                },
                expectUnloadPage: true,
            },
            {
                content: "wait page loaded",
                trigger: 'h1:contains("Contact us")',
            },
        ];
    }
}

// -----------------------------------------------------------------------------
// Shop helpers
// -----------------------------------------------------------------------------

/**
 * Used to assert if the price attribute of a given product is correct on the /shop view
 */
export function assertProductPrice(attribute, value, productName) {
    return {
        content: `The ${attribute} of the ${productName} is ${value}`,
        trigger: `div:contains("${productName}") [data-oe-expression="template_price_vals['${attribute}']"] .oe_currency_value:contains("${value}")`,
    };
}

export function searchProduct(productName, { select = false, willOpenModel = false } = {}) {
    const searchInputTrigger = willOpenModel
        ? ".modal_shown form input[name='search']"
        : "form input[name='search']";

    const steps = [
        {
            content: "Click the Search bar",
            trigger: "form input[name='search']",
            run: "click",
        },
        {
            content: "Search for the product",
            trigger: searchInputTrigger,
            run: `edit ${productName}`,
        },
        {
            content: `Search ${productName}`,
            trigger: `${searchInputTrigger.replace(" input[name='search']", "")} .oe_search_button`,
            run: "click",
            expectUnloadPage: true,
        },
    ];
    if (select) {
        steps.push({
            content: `Select ${productName}`,
            trigger: `.oe_product_cart a:text(${productName})`,
            run: "click",
            expectUnloadPage: true,
        });
    }
    return steps;
}

export function pickPills(valueName) {
    return {
        content: `Pick pills attribute value ${valueName}`,
        trigger: `li.o_variant_pills label:contains("${valueName}")`,
        run: "click",
    };
}

/**
 * @param {boolean} [states.active] - Whether the pill should be selected.
 * @param {boolean} [states.available] - Whether the pill should be available (not
 *     `css_not_available`); an unavailable pill must remain clickable.
 */
export function assertPills(valueName, { active, available } = {}) {
    let pillsSelector = "li.o_variant_pills";
    const contentStates = [];
    if (active !== undefined) {
        pillsSelector += active ? ".active:has(input:checked)" : ":not(.active)";
        contentStates.push(active ? "active" : "not active");
    }
    if (available !== undefined) {
        pillsSelector += available
            ? ":not(.css_not_available)"
            : ".css_not_available:has(input:not([disabled]))";
        contentStates.push(available ? "available" : "not available");
    }
    return {
        content: `Check that pills attribute value ${valueName} is ${
            contentStates.join(" and ") || "displayed"
        }`,
        trigger: `${pillsSelector}:has(label:contains("${valueName}"))`,
    };
}

/**
 * Select a pricelist by its name.
 *
 * @param {string} pricelist - The pricelist name. E.g, Benelux.
 */
export function selectPriceList(pricelist) {
    return [
        {
            content: "Click on pricelist dropdown",
            trigger: `header div[name="pricelist_selector"] .dropdown-toggle`,
            run: "click",
        },
        {
            content: `Switch to ${pricelist}`,
            trigger: `header div[name="pricelist_selector"] .dropdown-item:contains(${pricelist})`,
            run: "click",
            expectUnloadPage: true,
        },
    ];
}

/**
 * Used for resolving indeterministic behavior of tours
 */
export function waitForInteractionToLoad() {
    return {
        content: "Wait for interaction to be ready",
        trigger: `body[is-ready=true]`,
    };
}
