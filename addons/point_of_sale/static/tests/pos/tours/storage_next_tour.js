/* global posmodel */

import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import { refresh, run } from "@point_of_sale/../tests/generic_helpers/utils";
import { registry } from "@web/core/registry";

// In the "new" storage engine (storage_next): an order in progress survives a reload of the page
registry.category("web_tour.tours").add("StorageNextOrderSurvivesReloadTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Desk Organizer"),
            ProductScreen.clickDisplayedProduct("Letter Tray"),
            // The state of the interface comes back too: the selected line
            ProductScreen.clickOrderline("Desk Organizer"),
            // Written now, rather than 300 ms after the last change
            run(
                async () => await posmodel.data.synchronizeLocalDataInIndexedDB(),
                "write the order in the local database"
            ),
            refresh(),
            ProductScreen.orderLineHas("Desk Organizer", "1"),
            ProductScreen.orderLineHas("Letter Tray", "1"),
            ProductScreen.selectedOrderlineHas("Desk Organizer", "1"),
        ].flat(),
});
