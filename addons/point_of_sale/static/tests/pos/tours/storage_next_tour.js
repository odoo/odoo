/* global posmodel */

import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as OfflineUtil from "@point_of_sale/../tests/generic_helpers/offline_util";
import * as PartnerList from "@point_of_sale/../tests/pos/tours/utils/partner_list_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import { refresh, run, scan_barcode } from "@point_of_sale/../tests/generic_helpers/utils";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";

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
        // Every product and customer is indexed by the worker with the text the PoS
        // searches in memory (worker/search.js computes it from its tables, as
        // ProductTemplate.searchString and ResPartner.searchString)
        const indexes = { product_search: "product.template", partner_search: "res.partner" };
        const indexed = await storage.request("read_records", { models: Object.keys(indexes) });
        for (const [index, model] of Object.entries(indexes)) {
            const texts = new Map(indexed[index].map((row) => [row.id, row.text]));
            const wrong = posmodel.models[model]
                .filter((record) => typeof record.id === "number")
                .filter((record) => texts.get(record.id) !== record.searchString);
            if (!indexed[index].length || wrong.length) {
                throw new Error(
                    `${model} indexed with another text: ${wrong.map(
                        (r) => `${r.id}: ${texts.get(r.id)} / ${r.searchString}`
                    )}`
                );
            }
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

/** Drops these records from memory only: the local database does not follow */
async function dropFromMemory(records) {
    const { data } = posmodel;
    await data.serverCache.flush();
    data.serverCache._mark = () => {};
    // Nor does the screen ask the worker again: what it lists did not change
    data.loadingFromCache = true;
    records.forEach((record) => record.delete());
    data.loadingFromCache = false;
    delete data.serverCache._mark;
}

/** Drops a product and its pricelist rules from memory only, then has it loaded again */
async function reloadStoragePricedProduct() {
    const { data, models } = posmodel;
    const pricelist = models["product.pricelist"].find((p) => p.name === "Storage Pricelist");
    const find = () => models["product.template"].find((p) => p.name === "Storage Priced Product");
    const prices = () => {
        const variant = find().product_variant_ids[0];
        return [1, 5].map((qty) => find().getPrice(pricelist, qty, 0, false, variant)).join();
    };
    const variantId = find().product_variant_ids[0].id;
    const before = prices();

    const rules = models["product.pricelist.item"].filter(
        (rule) => rule.raw.product_tmpl_id === find().id
    );
    await dropFromMemory([...rules, find().product_variant_ids[0], find()]);
    if (rules.length !== 3 || find()) {
        throw new Error(`not dropped: ${rules.length} rules`);
    }
    pricelist.rulesByProductId = {};
    pricelist.rulesByTmplId = {};

    // The server is not asked
    data.callRelated = () => {
        throw new Error("the server was asked");
    };
    await data.missingRecursive({ "pos.order.line": [{ id: -1, product_id: variantId }] });
    delete data.callRelated;
    if (before !== "42,7" || prices() !== before) {
        throw new Error(`prices: ${before}, then ${prices()}`);
    }
}

// In the "new" storage engine: a product missing in memory comes from the local database, with
// its pricelist rules, online and offline
registry.category("web_tour.tours").add("StorageNextMissingRecordsTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            run(reloadStoragePricedProduct, "a missing product is read locally"),
            run(async () => {
                // Rather than the network of the page: the PoS only notices after 3 pings
                posmodel.data.network.offline = true;
                await reloadStoragePricedProduct();
                posmodel.data.network.offline = false;
            }, "also offline"),
            // Scanned: the product by its barcode, then by the one of its packaging, a customer
            run(async () => {
                const refuse = () => {
                    throw new Error("the server was asked");
                };
                posmodel.loadNewProducts = refuse;
                posmodel.data.searchRead = refuse;
                const { models } = posmodel;
                const named = (model, name) => models[model].find((r) => r.name === name);
                const templates = ["Storage Priced Product", "Storage Packed Product"].map((name) =>
                    named("product.template", name)
                );
                const variants = templates.flatMap((template) => [...template.product_variant_ids]);
                await dropFromMemory([
                    ...models["product.uom"].filter((uom) => variants.includes(uom.product_id)),
                    ...variants,
                    ...templates,
                    named("res.partner", "Storage Scanned Partner"),
                ]);
                if (
                    models["product.uom"].getBy("barcode", "STORAGE-PACK") ||
                    models["product.product"].getBy("barcode", "STORAGE-PRODUCT") ||
                    models["res.partner"].getBy("barcode", "042STORAGE")
                ) {
                    throw new Error("still in memory");
                }
            }, "drop the scanned records from memory"),
            scan_barcode("STORAGE-PRODUCT"),
            ProductScreen.orderLineHas("Storage Priced Product", "1"),
            scan_barcode("STORAGE-PACK"),
            ProductScreen.orderLineHas("Storage Packed Product", "6"),
            scan_barcode("042STORAGE"),
            ProductScreen.customerIsSelected("Storage Scanned Partner"),
        ].flat(),
});

const STARTS_WITHOUT = "pos.tests.starts_without_product";
const withoutProduct = sessionStorage.getItem(STARTS_WITHOUT);
// This file also runs in pages without the PoS
const posData = odoo.loader.modules.get("@point_of_sale/app/plugins/pos_data_plugin");
if (withoutProduct && posData) {
    // The PoS starts without this product in memory, though the local database keeps it; what
    // it asks to the server afterwards is noted
    window.storageLoads = [];
    patch(posData.PosDataPlugin.prototype, {
        async syncInitialData(data, localData) {
            await super.syncInitialData(...arguments);
            const templates = localData["product.template"];
            const dropped = templates.find(({ name }) => name === withoutProduct);
            window.storageDropped = dropped.id;
            localData["product.template"] = templates.filter((t) => t !== dropped);
            localData["product.product"] = localData["product.product"].filter(
                (variant) => variant.product_tmpl_id !== dropped.id
            );
        },
        callRelated(model, method) {
            if (method === "load_data") {
                window.storageLoads.push(JSON.stringify(arguments[2]));
            }
            return super.callRelated(...arguments);
        },
    });
}

/** Checks the product of the order came from the local database, not from the server */
function checkReopened(order) {
    const product = order?.lines[0]?.product_id;
    if (product?.product_tmpl_id?.name !== "Storage Reopened Product") {
        throw new Error(`the order lost its product: ${order?.lines.length} lines`);
    }
    if (!window.storageDropped || window.storageLoads.length) {
        throw new Error(`asked to the server: ${window.storageLoads}`);
    }
}

// In the "new" storage engine: an order reloaded with the page, or opened from the server, whose
// product is not in memory: the product comes from the local database
registry.category("web_tour.tours").add("StorageNextReopenedOrderTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickDisplayedProduct("Storage Reopened Product"),
            ProductScreen.orderLineHas("Storage Reopened Product", "1"),
            serverDataKept(),
            run(async () => {
                await posmodel.syncAllOrders({ orders: [posmodel.getOrder()] });
                await posmodel.data.synchronizeLocalDataInIndexedDB();
                sessionStorage.setItem(STARTS_WITHOUT, "Storage Reopened Product");
            }, "the order is on the server; the next start lacks its product"),
            refresh(),
            ProductScreen.orderLineHas("Storage Reopened Product", "1"),
            run(async () => {
                sessionStorage.removeItem(STARTS_WITHOUT);
                const order = posmodel.getOrder();
                checkReopened(order);

                // Now from the server, as an order of another device
                const { uuid } = order;
                const template = order.lines[0].product_id.product_tmpl_id;
                posmodel.addNewOrder();
                const lines = [...order.lines];
                await dropFromMemory([...lines, order, ...template.product_variant_ids, template]);
                if (posmodel.models["pos.order"].find((o) => o.uuid === uuid)) {
                    throw new Error("the order is still in memory");
                }
                const [reopened] = await posmodel.data.loadServerOrders([["uuid", "=", uuid]]);
                checkReopened(reopened);
            }, "its product came from the local database, also when it is opened again"),
        ].flat(),
});

/** Checks how many customers are listed, and the last of them */
function partnersListed(count, last) {
    return {
        content: `${count} customers are listed, the last one is ${last}`,
        trigger: `.partner-list tbody:has(tr:nth-child(${count}):last-child:contains("${last}")) tr:first-child:contains("000 Client 001")`,
    };
}

function scrollPartners() {
    return {
        content: "scroll to the end of the customers",
        trigger: ".modal-body.partner-list",
        run: ({ anchor }) => {
            anchor.scrollTop = anchor.scrollHeight;
        },
    };
}

// In the "new" storage engine: the customer list without a word shows those of the local
// database, page by page, then asks the server for others
registry.category("web_tour.tours").add("StorageNextPartnerListTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            serverDataKept(),
            run(async () => {
                const { models } = posmodel;
                const clients = models["res.partner"].filter((p) => p.name?.startsWith("000 "));
                // The local database keeps these customers only: the list has an end
                const storage = await posmodel.data.storage;
                const { "res.partner": kept } = await storage.request("read_ids", {
                    models: ["res.partner"],
                });
                const ids = new Set(clients.map(({ id }) => id));
                await storage.request("write_records", {
                    deletes: { "res.partner": kept.map(([id]) => id).filter((id) => !ids.has(id)) },
                });
                if (clients.length !== 130) {
                    throw new Error(`${clients.length} customers in memory`);
                }
                await dropFromMemory(clients);
                window.partnersAsked = 0;
                posmodel.data.loadRecordsFromPos = async () => {
                    window.partnersAsked++;
                    return { "res.partner": [] };
                };
            }, "drop the customers from memory"),
            ProductScreen.clickPartnerButton(),
            partnersListed(100, "000 Client 100"),
            scrollPartners(),
            partnersListed(130, "000 Client 130"),
            run(() => {
                if (window.partnersAsked) {
                    throw new Error("the server was asked before the end of the list");
                }
            }, "the server is not asked for them"),
            scrollPartners(),
            run(async ({ waitUntil }) => {
                await waitUntil(() => window.partnersAsked, { timeout: 5000 });
            }, "at the end of the list, the server is asked for others"),
            PartnerList.clickPartner("000 Client 130"),
            ProductScreen.customerIsSelected("000 Client 130"),
        ].flat(),
});

/** Checks how many products are shown, the first and the last of them */
function bigCategoryShown(count, last) {
    return {
        content: `${count} products are shown, the last one is ${last}`,
        trigger: `.product-list:has(article.product:nth-child(${count}):last-child .product-name:contains("${last}")) article.product:first-child .product-name:contains("Storage Big 001")`,
    };
}

// In the "new" storage engine: a category whose products are only in the local database is
// shown, page by page, without the server
registry.category("web_tour.tours").add("StorageNextCategoryTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            serverDataKept(),
            // Listed by the worker from now on: it says which categories have products
            ProductScreen.clickSubcategory("Storage Other"),
            ProductScreen.productIsDisplayed("Storage Other Product"),
            run(async () => {
                const { models, data } = posmodel;
                const refuse = () => {
                    throw new Error("the server was asked");
                };
                posmodel.loadNewProducts = refuse;
                data.callRelated = refuse;
                for (let wait = 0; !data.productPages._answers.shown; wait += 50) {
                    if (wait > 5000) {
                        throw new Error("the worker did not list the products");
                    }
                    await new Promise((resolve) => setTimeout(resolve, 50));
                }
                const big = models["product.template"].filter((p) =>
                    p.name.startsWith("Storage Big")
                );
                if (big.length !== 130) {
                    throw new Error(`${big.length} products in memory`);
                }
                await dropFromMemory([...big.flatMap((p) => [...p.product_variant_ids]), ...big]);
                const category = models["pos.category"].find((c) => c.name === "Storage Big");
                if (category.associatedProducts.length || !category.hasProductsToShow) {
                    throw new Error("the category must be shown, without a product in memory");
                }
            }, "drop the products of a category from memory"),
            ProductScreen.clickSubcategory("Storage Big"),
            bigCategoryShown(100, "Storage Big 100"),
            {
                content: "scroll to the end of the products",
                trigger: ".rightpane .overflow-y-auto:has(.product-list)",
                run: ({ anchor }) => {
                    anchor.scrollTop = anchor.scrollHeight;
                },
            },
            bigCategoryShown(130, "Storage Big 130"),
            ProductScreen.clickDisplayedProduct("Storage Big 130"),
            ProductScreen.orderLineHas("Storage Big 130", "1"),
        ].flat(),
});

// In the "new" storage engine: a call queued offline survives a reload, and is replayed once
// back online
registry.category("web_tour.tours").add("StorageNextOutboxTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            OfflineUtil.setOfflineMode(true),
            run(async () => {
                const partner = posmodel.models["res.partner"].find(
                    (p) => p.name === "Storage Outbox Partner"
                );
                // Refused by the server once online (no such record): the next one must go on
                await posmodel.data.ormWrite("res.partner", [999999999], { name: "Nobody" });
                await posmodel.data.ormWrite("res.partner", [partner.id], {
                    name: "Renamed offline",
                });
                if (posmodel.data.network.unsyncData.length !== 2) {
                    throw new Error("the calls were not queued");
                }
                await posmodel.data.outbox.flush();
            }, "rename two customers offline, one of them unknown: the calls are queued"),
            refresh(),
            run(async () => {
                const queue = posmodel.data.network.unsyncData;
                if (queue.length !== 2 || queue[1].args[0].values.name !== "Renamed offline") {
                    throw new Error(`queue after the reload: ${JSON.stringify(queue)}`);
                }
            }, "the queued calls are back after the reload"),
            OfflineUtil.setOnlineMode(),
            {
                content: "the cashier is told about the refused call",
                trigger: ".o_notification:contains(A change made offline could not be applied)",
            },
            run(async () => {
                await posmodel.data.outbox.flush();
                const storage = await posmodel.data.storage;
                const { outbox } = await storage.request("read_records", { models: ["outbox"] });
                if (posmodel.data.network.unsyncData.length || outbox.length) {
                    throw new Error(`still queued: ${outbox.length}`);
                }
            }, "replayed once online: the outbox is empty"),
        ].flat(),
});

// In the "new" storage engine: the products are searched by the worker, in the full-text
// index of the local database, and found as in memory
registry.category("web_tour.tours").add("StorageNextProductSearchTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            // Shown before the search, not after
            ProductScreen.productIsDisplayed("Letter Tray"),
            ProductScreen.searchProduct("Desk Org"),
            // The field waits 500 ms before searching, then the worker answers
            run(async () => {
                const search = posmodel.data.productSearch;
                for (
                    let wait = 0;
                    JSON.parse(search._shown?.key || "{}").word !== "desk org";
                    wait += 50
                ) {
                    if (wait > 5000) {
                        throw new Error(
                            `not searched by the worker: ${JSON.stringify(search._shown)}`
                        );
                    }
                    await new Promise((resolve) => setTimeout(resolve, 50));
                }
                const desk = posmodel.models["product.template"].find(
                    (p) => p.name === "Desk Organizer"
                );
                if (!search._shown.result.includes(desk.id)) {
                    throw new Error(`Desk Organizer not found: ${search._shown.result}`);
                }
            }, "the worker found the products of the word"),
            ProductScreen.productIsDisplayed("Desk Organizer"),
            {
                content: "only the products of the word are shown",
                trigger: `.product-list:not(:has(.product-name:contains("Letter Tray")))`,
            },
            ProductScreen.clickDisplayedProduct("Desk Organizer"),
            ProductScreen.orderLineHas("Desk Organizer", "1"),
        ].flat(),
});

/** Waits for the worker to answer the customer search of this pattern, with these customers */
function partnersFoundByWorker(pattern, names) {
    return run(async () => {
        const search = posmodel.data.partnerSearch;
        const found = () =>
            search._shown?.key.includes(`"pattern":"${pattern}"`) &&
            search._shown.result.partners.map((p) => p.name);
        for (let wait = 0; !found(); wait += 50) {
            if (wait > 5000) {
                throw new Error(`not searched by the worker: ${search._shown?.key}`);
            }
            await new Promise((resolve) => setTimeout(resolve, 50));
        }
        if (JSON.stringify(found()) !== JSON.stringify(names)) {
            throw new Error(`customers found: ${found()}`);
        }
    }, `the worker found the customers of "${pattern}"`);
}

// In the "new" storage engine: the customers are searched by the worker, by name or by phone
// number as typed, and the one picked is set on the order
registry.category("web_tour.tours").add("StorageNextPartnerSearchTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.clickPartnerButton(),
            PartnerList.searchCustomer("Storage Search"),
            partnersFoundByWorker("storage search", [
                "Storage Search Alpha",
                "Storage Search Beta",
            ]),
            PartnerList.checkCustomerShown("Storage Search Alpha"),
            // A number: found without its spaces
            PartnerList.searchCustomer("478 11 22"),
            partnersFoundByWorker("4781122", ["Storage Search Alpha"]),
            PartnerList.checkCustomerNotShown("Storage Search Beta"),
            PartnerList.clickPartner("Storage Search Alpha"),
            ProductScreen.customerIsSelected("Storage Search Alpha"),
        ].flat(),
});

/** Checks a condition of the PoS, with a message when it does not hold */
const check = (condition, message) => {
    if (!condition) {
        throw new Error(message);
    }
};

const findTemplate = (name) => posmodel.models["product.template"].find((p) => p.name === name);

/** The price of a product for the pricelist of the tour */
function catalogPrice(name) {
    const pricelist = posmodel.models["product.pricelist"].find((p) => p.name === "Catalog List");
    const template = findTemplate(name);
    return template.getPrice(pricelist, 1, 0, false, template.product_variant_ids[0]);
}

// In the "new" storage engine: the worker checks the catalog with the server, and the PoS
// follows, but for the order in progress
registry.category("web_tour.tours").add("StorageNextCatalogRefreshTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            serverDataKept(),
            ProductScreen.clickDisplayedProduct("Catalog Priced"),
            ProductScreen.orderLineHas("Catalog Priced", "1", "10"),
            run(async () => {
                const { data } = posmodel;
                check(catalogPrice("Catalog Priced") === 10, "first price");
                check(catalogPrice("Catalog Other") === 20, "first price of the other product");
                // On the server: a rule changed, one deleted, one created, a product gone, one
                // created. The PoS gets no notification
                await data.orm.call("pos.config", "storage_test_change_catalog", [[]]);
                const result = await data.refreshCatalog();
                check(result?.written && result.withdrawn && result.deleted, "nothing changed");

                check(
                    catalogPrice("Catalog Priced") === 15,
                    `price ${catalogPrice("Catalog Priced")}`
                );
                // Its pricelist was loaded again, not its rule
                check(
                    catalogPrice("Catalog Other") === 20,
                    `other ${catalogPrice("Catalog Other")}`
                );
                check(catalogPrice("Catalog Unruled") === 100, "deleted rule");
                check(catalogPrice("Catalog Ruled Later") === 7, "created rule");
                check(!findTemplate("Catalog Gone").canBeDisplayed, "gone, still shown");
                check(!findTemplate("Catalog Created"), "loaded before it is needed");
                check(
                    !posmodel.models["product.product"].getBy("barcode", "CATALOG-GONE"),
                    "gone, still scanned"
                );
                const again = await data.refreshCatalog();
                check(!again.written && !again.withdrawn && !again.deleted, JSON.stringify(again));
                // From now on, without the server
                posmodel.loadNewProducts = data.callRelated = () => {
                    throw new Error("the server was asked");
                };
            }, "the PoS follows the changes of the server"),
            // The order in progress keeps its price
            ProductScreen.orderLineHas("Catalog Priced", "1", "10"),
            ProductScreen.searchProduct("Catalog"),
            {
                content: "found in the local database, loaded, shown",
                trigger: `.product-list:not(:has(.product-name:contains("Catalog Gone"))) .product-name:contains("Catalog Created")`,
            },
            ProductScreen.clickDisplayedProduct("Catalog Created"),
            ProductScreen.orderLineHas("Catalog Created", "1", "33"),
        ].flat(),
});

/** Only the hot set is in memory: the first products, every combo and what it needs */
function hotSetInMemory() {
    return run(() => {
        const names = posmodel.models["product.template"]
            .map(({ name }) => name)
            .filter((name) => name.startsWith("Hot "))
            .sort()
            .join();
        const expected = [
            "Hot Cold 19",
            "Hot Combo",
            ...[...Array(100).keys()].map(
                (number) => `Hot First ${String(number).padStart(2, "0")}`
            ),
        ];
        check(names === expected.join(), `in memory: ${names.replace(/Hot First \d+,?/g, "")}`);
        const combo = findTemplate("Hot Combo").combo_ids[0].combo_item_ids[0];
        check(combo.product_id.product_tmpl_id.name === "Hot Cold 19", "the product of the combo");
        // Values the server adds out of the fields, also once read from the local database
        check(Array.isArray(findTemplate("Hot First 00")._archived_combinations), "combinations");
        check(
            posmodel.models["product.product"].some((p) => p._is_pos_special_product),
            "special products"
        );
    }, "only the hot set is in memory");
}

/** Waits for the check of the catalog the PoS starts by itself */
function catalogChecked() {
    return run(async () => {
        const { data } = posmodel;
        for (let wait = 0; data.catalogDownload.isDue; wait += 50) {
            check(wait < 15000, "the catalog was not checked");
            await new Promise((resolve) => setTimeout(resolve, 50));
        }
        await data.serverCache.flush();
    }, "the catalog is checked in the background");
}

/** Sells products that are not in memory: one with its own price rule, one with the general one */
function sellColdProducts(second) {
    return [
        ProductScreen.clickSubcategory("Hot Category"),
        ProductScreen.productIsDisplayed("Hot Cold 01"),
        ProductScreen.clickDisplayedProduct("Hot Cold 01"),
        ProductScreen.orderLineHas("Hot Cold 01", "1", "42"),
        second,
        ProductScreen.orderLineHas("Hot Cold 02", "1", "9"),
    ].flat();
}

// In the "new" storage engine: the PoS starts with a part of the catalog in memory, at the first
// start, from its local database, and offline
registry.category("web_tour.tours").add("StorageNextHotSetTour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            hotSetInMemory(),
            catalogChecked(),
            // The memory did not grow
            hotSetInMemory(),
            sellColdProducts(scan_barcode("HOT-COLD-2")),
            refresh(),
            // The order in progress brought its products
            ProductScreen.orderLineHas("Hot Cold 01", "1", "42"),
            run(async () => {
                const { data, models } = posmodel;
                const inMemory = models["product.template"].filter(({ name }) =>
                    name.startsWith("Hot Cold")
                );
                check(inMemory.length === 3, `${inMemory.length} products after the reload`);
                for (const line of [...posmodel.getOrder().lines]) {
                    line.delete();
                }
                await data.synchronizeLocalDataInIndexedDB();
            }, "only the products of the order were added; empty it"),
            catalogChecked(),
            OfflineUtil.setOfflineMode(),
            refresh(),
            hotSetInMemory(),
            // Not scanned: the PoS asks the server for its barcode rules each time it starts
            sellColdProducts(ProductScreen.clickDisplayedProduct("Hot Cold 02")),
            OfflineUtil.setOnlineMode(),
        ].flat(),
});
