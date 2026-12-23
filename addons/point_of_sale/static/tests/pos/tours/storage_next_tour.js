/* global posmodel */

import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as OfflineUtil from "@point_of_sale/../tests/generic_helpers/offline_util";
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

// In the "new" storage engine: "Reload Data" empties the local database
registry.category("web_tour.tours").add("StorageNextReloadDataTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Desk Organizer"),
            ProductScreen.orderLineHas("Desk Organizer", "1"),
            run(async () => {
                await posmodel.data.synchronizeLocalDataInIndexedDB();
                await posmodel.data.resetIndexedDB();
            }, "write the order, then empty the local database"),
            refresh(),
            ProductScreen.orderIsEmpty(),
        ].flat(),
});

/**
 * Waits for the server data and the orders to be written in the local database (rather than
 * WRITE_DELAY ms after the last change), and checks the server data is there.
 */
function serverDataKept() {
    return run(async () => {
        await posmodel.data.serverCache.flush();
        await posmodel.data.synchronizeLocalDataInIndexedDB();
        const storage = await posmodel.data.storage;
        const ids = await storage.request("read_ids", {
            models: ["product.product", "res.partner"],
        });
        if (!ids["product.product"].length || !ids["res.partner"].length) {
            throw new Error(`server data not kept: ${JSON.stringify(ids)}`);
        }
    }, "the server data is kept in the local database");
}

// In the "new" storage engine: the server data is kept, the PoS starts again from it, online
// (the server only sends what changed) and offline
registry.category("web_tour.tours").add("StorageNextServerCacheTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            serverDataKept(),
            refresh(),
            ProductScreen.clickDisplayedProduct("Desk Organizer"),
            ProductScreen.orderLineHas("Desk Organizer", "1"),
            serverDataKept(),
            OfflineUtil.setOfflineMode(true),
            refresh(),
            // Started from the local database alone: the order in progress and the products
            ProductScreen.orderLineHas("Desk Organizer", "1"),
            ProductScreen.clickDisplayedProduct("Letter Tray"),
            ProductScreen.orderLineHas("Letter Tray", "1"),
            OfflineUtil.setOnlineMode(),
        ].flat(),
});
