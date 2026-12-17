import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";
import * as tourUtils from "@sale/../tests/tours/tour_utils";
import configuratorTourUtils from "@sale/../tests/tours/product_configurator_tour_utils";

registry.category("web_tour.tours").add('sale_product_configurator_optional_products_tour', {
    steps: () => [
        ...stepUtils.goToAppSteps("sale.sale_menu_root", "Go to the Sales App"),
        ...tourUtils.createNewSalesOrder(),
        ...tourUtils.selectCustomer("Tajine Saucisse"),
        ...tourUtils.addProduct("Customizable Desk (TEST)"),
        {
            trigger: 'tr:has(div[name="o_sale_product_configurator_name"]:contains("Office Chair Black")) button:has(i[data-icon="add"])',
            run: "click",
        },
        configuratorTourUtils.assertPriceTotal("751.00"),
        {
            trigger: 'tr:has(div[name="o_sale_product_configurator_name"]:contains("Customizable Desk")) button:has(i[data-icon="add"])',
            run: "click",
        },
        configuratorTourUtils.assertPriceTotal("1,501.00"),
        {
            trigger: 'tr:has(div[name="o_sale_product_configurator_name"]:contains("Chair floor protection")) button:has(i[data-icon="add"])',
            run: "click",
        },
        configuratorTourUtils.assertPriceTotal("1,513.00"),
        {
            trigger: 'tr:has(div[name="o_sale_product_configurator_name"]:contains("Conference Chair")) button:has(i[data-icon="add"])',
            run: "click",
        },
        configuratorTourUtils.assertPriceTotal("1,529.50"),
        {
            trigger: 'tr:has(div[name="o_sale_product_configurator_name"]:contains("Conference Chair")) a:contains("Remove")',
            run: "click",
        },
        configuratorTourUtils.assertPriceTotal("1,513.00"),
        {
            trigger: 'tr:has(div[name="o_sale_product_configurator_name"]:contains("Conference Chair")) button:has(i[data-icon="add"])',
            run: "click",
        },
        configuratorTourUtils.assertPriceTotal("1,529.50"),
        {
            trigger: ".modal button:contains(Confirm)",
            run: "click",
        },
        ...tourUtils.clickSomewhereElse(),
        {
            trigger: 'div[name="sale_warning_text"]:contains("Conference Chair"):contains("sold")',
        },
        {
            trigger: 'tr.text-warning td[name="product_and_description"]:contains("Conference Chair")',
        },
        {
            trigger: 'tr:has(td.o_data_cell:contains("Customizable Desk")) td.o_data_cell:contains("2.0")',
        },
        {
            trigger: 'tr:has(td.o_data_cell:contains("Office Chair Black")) td.o_data_cell:contains("1.0")',
        },
        {
            trigger: 'tr:has(td.o_data_cell:contains("Conference Chair")) td.o_data_cell:contains("1.0")',
        },
        {
            trigger: 'tr:has(td.o_data_cell:contains("Chair floor protection")) td.o_data_cell:contains("1.0")',
        },
        ...stepUtils.saveForm()
    ],
});
