
import { registry } from "@web/core/registry";


registry.category("web_tour.tours").add('autocomplete_tour', {
    steps: () => {
        const tourUtils = odoo.loader.modules.get("@website_sale/../tests/tours/tour_utils");
        return [
        ...tourUtils.addToCart({ productName: "A test product", expectUnloadPage: true }),
        tourUtils.goToCart(),
        tourUtils.goToCheckout(),
        { // Actual test
            content: 'Input in Street & Number field',
            trigger: 'input[name="street"]',
            run: "edit This is a test",
        }, {
            content: 'Check if results have appeared',
            trigger: '.js_autocomplete_result',
        }, {
            content: 'Input again in street field',
            trigger: 'input[name="street"]',
            run: "fill add more",
        }, {
            content: 'Click on the first result',
            trigger: ".dropdown-menu .js_autocomplete_result:first:contains(result 0)",
            run: "click",
        },
        // TODO: Make this step work in headless mode
        // {
        //     content: "Verify the autocomplete box disappeared",
        //     trigger: `body:not(:has(.dropdown-menu .js_autocomplete_result))`,
        // },
        { // Verify test data has been input
            content: 'Check Street & number have been set',
            trigger: "input[name=street]:value(/^42 A fictional Street$/)",
        }, {
            content: 'Check City is not empty anymore',
            trigger: 'input[name="city"]:value(/^A Fictional City$/)',
        }, {
            content: 'Check Zip code is not empty anymore',
            trigger: 'input[name="zip"]:value(/^12345$/)',
        }]
    }
});
