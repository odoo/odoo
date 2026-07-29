import { registry } from '@web/core/registry';

registry.category('web_tour.tours').add('website_sale.contact_us_button', {
    steps: () => [
        {
            content: "Check that the red color attribute is selected",
            trigger: '.js_attribute_value:has([checked]):contains(red)',
        },
        {
            content: "Product price should be 20",
            trigger: '.product_price .oe_currency_value:contains(20.00)',
        },
        {
            content: '"Add to Cart" button should be visibile',
            trigger: '#add_to_cart_wrap',
        },
        {
            content: '"Contact Us" button should be hidden',
            trigger: '#contact_us_wrapper:not(:visible)',
        },
        {
            content: "Select attribute with price zero value",
            trigger: '.js_attribute_value:contains(blue) input',
            run: 'click',
        },
        {
            content: "Price should be hidden",
            trigger: '.product_price:not(:visible)',
        },
        {
            content: '"Add to Cart" button should be hidden',
            trigger: '#add_to_cart_wrap:not(:visible)',
        },
        {
            content: '"Contact Us" button should be visible',
            trigger: '#contact_us_wrapper',
        },
    ],
});

registry.category('web_tour.tours').add('website_sale.contact_us_button_mobile', {
    steps: () => [
        {
            content: "Check that the red color attribute is selected",
            trigger: '.js_attribute_value:has([checked]):contains(red)',
        },
        {
            content: "Sticky bar price should be 20",
            trigger: '.o_wsale_product_mobile_bar .product_price .oe_currency_value:contains(20.00)',
        },
        {
            content: 'Sticky bar "Add to Cart" button should be visible',
            trigger: '.o_wsale_mobile_bar_add_to_cart',
        },
        {
            content: 'Sticky bar "Contact Us" button should be hidden',
            trigger: '.o_wsale_mobile_bar_contact_us:not(:visible)',
        },
        {
            content: "Select attribute with price zero value",
            trigger: '.js_attribute_value:contains(blue) input',
            run: 'click',
        },
        {
            content: '"Contact Us" button should be visible',
            trigger: '#contact_us_wrapper',
        },
        {
            content: "Sticky bar price should be hidden",
            trigger: '.o_wsale_product_mobile_bar .product_price:not(:visible)',
        },
        {
            content: 'Sticky bar "Add to Cart" button should be hidden',
            trigger: '.o_wsale_mobile_bar_add_to_cart:not(:visible)',
        },
        {
            content: 'Sticky bar "Contact Us" link should mention the selected variant',
            trigger: '.o_wsale_mobile_bar_contact_us[href*="blue"]',
        },
        {
            content: "Select back the attribute with a price",
            trigger: '.js_attribute_value:contains(red) input',
            run: 'click',
        },
        {
            content: '"Add to Cart" button should be visible',
            trigger: '#add_to_cart_wrap',
        },
    ],
});
