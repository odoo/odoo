import { animationFrame, test, expect, describe } from "@odoo/hoot";
import { getMockEnv, MockServer, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { getFilledOrder, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { getTemplate } from "@web/core/templates";
import { ConnectionLostError } from "@web/core/network/rpc";

definePosModels();

describe("data_service", () => {
    test("an unreachable server registers the receipt templates stored in indexedDB", async () => {
        const store = await setupPosEnv();
        const views = [{ id: "offline", key: "pos.offline_receipt", _template: "<div/>" }];
        patch(store.data.orm, {
            call: () => Promise.reject(new ConnectionLostError("/web/dataset/call_kw")),
        });
        const session = { ...store.models["pos.session"].getFirst().raw };
        patch(store.data, {
            getCachedServerDataFromIndexedDB: async () => ({
                "ir.ui.view": views,
                "pos.session": [session],
            }),
        });

        await store.data.initData();

        expect(getTemplate("pos.offline_receipt")).not.toBe(null);
    });

    test("a first opening that fails to load stops with the error of the server", async () => {
        const store = await setupPosEnv();
        // Nothing stored by an earlier opening
        patchWithCleanup(localStorage, { getItem: () => null });
        patchWithCleanup(store.data.orm, {
            call: () => Promise.reject(new ConnectionLostError("/web/dataset/call_kw")),
        });

        await expect(store.data.loadInitialData()).rejects.toThrow(ConnectionLostError);
    });

    test("a connection lost before the pos service starts is warned once", async () => {
        const store = await setupPosEnv();
        const dialogTitles = [];
        patchWithCleanup(store.data.dialog, {
            add: (Component, props) => dialogTitles.push(props.title.toString()),
        });
        patchWithCleanup(getMockEnv().services, { pos: undefined });

        expect.errors(2);
        Promise.reject(new ConnectionLostError("/pos/heartbeat"));
        await animationFrame();
        patchWithCleanup(getMockEnv().services, { pos: store });
        Promise.reject(new ConnectionLostError("/web/dataset/call_kw"));
        await animationFrame();

        expect(dialogTitles).toEqual(["Connection Lost"]);
        expect.verifyErrors([
            'Connection to "/pos/heartbeat" couldn\'t be established or was interrupted',
            'Connection to "/web/dataset/call_kw" couldn\'t be established or was interrupted',
        ]);
    });

    test("the receipt templates of the server replace the ones stored in indexedDB", async () => {
        const store = await setupPosEnv();
        const key = "point_of_sale.pos_order_receipt";
        const views = [{ id: "old", key, _template: "<div>old</div>" }];
        patch(store.data, {
            getCachedServerDataFromIndexedDB: async () => ({ "ir.ui.view": views }),
        });

        await store.data.initData();

        expect(getTemplate(key).outerHTML).not.toInclude("<div>old</div>");
    });

    test("a full local storage does not block the opening", async () => {
        const store = await setupPosEnv();
        patchWithCleanup(localStorage, {
            setItem() {
                throw new DOMException("The quota has been exceeded.", "QuotaExceededError");
            },
        });
        patchWithCleanup(window, { alert: (message) => expect.step(message) });
        patchWithCleanup(store.data.notification, {
            add: (message, options) => expect.step([message.toString(), options.type]),
        });

        const data = await store.data.loadInitialData();

        expect.verifySteps([
            [
                "The browser storage is full: new orders may not be created. Ask your administrator to free some space in this browser.",
                "warning",
            ],
        ]);
        expect(data["pos.config"]).toHaveLength(1);
    });

    test("localDeleteCascade", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const order = await getFilledOrder(store);

        expect(store.models["pos.order"].length).toBe(1);
        expect(store.models["pos.order.line"].length).toBe(2);
        data.localDeleteCascade(order);
        expect(store.models["pos.order"].length).toBe(0);
        expect(store.models["pos.order.line"].length).toBe(0);
    });

    test("getModelsLoadedWith a product: its own models, not the customers and orders", async () => {
        const store = await setupPosEnv();
        const models = store.data.getModelsLoadedWith("product.template");
        for (const model of [
            "product.template",
            "product.product",
            "product.template.attribute.line",
            "product.template.attribute.value",
            "product.attribute",
            "product.pricelist.item",
            "product.pricelist",
            "account.tax",
        ]) {
            expect(models).toInclude(model);
        }
        for (const model of ["pos.preset", "account.fiscal.position", "res.partner", "pos.order"]) {
            expect(models).not.toInclude(model);
        }
    });

    test("loading new products neither asks for nor sends the cached customers", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const requests = [];
        patch(data, {
            async callRelated(model, method, args, kwargs, needSync, waitForResult) {
                if (method === "load_data") {
                    requests.push(args[1]);
                }
                return super.callRelated(...arguments);
            },
        });
        const templateId = MockServer.env["product.template"].create({
            list_price: 10,
            name: "Not loaded yet",
        });

        await store.loadNewProducts([["id", "=", templateId]]);

        expect(requests.length).toBe(1);
        expect(requests[0].models).toInclude("product.product");
        expect(requests[0].models).not.toInclude("res.partner");
        expect(requests[0].models).not.toInclude("pos.order");
        expect(Object.keys(requests[0].records)).not.toInclude("res.partner");
    });

    test("loadRecordsFromPos does not read indexedDB for models filtered by a domain", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const requests = [];
        const cachedModelsRead = [];
        patch(data, {
            async getCachedServerIdsFromIndexedDB(models) {
                cachedModelsRead.push(models);
                return super.getCachedServerIdsFromIndexedDB(...arguments);
            },
            async callRelated(model, method, args) {
                if (method === "load_data") {
                    requests.push(args[1]);
                }
                return super.callRelated(...arguments);
            },
        });
        const templateId = MockServer.env["product.template"].create({
            list_price: 10,
            name: "Scanned product",
        });

        await store.loadNewProducts([["id", "=", templateId]]);

        expect(cachedModelsRead.length).toBe(1);
        expect(cachedModelsRead[0]).not.toInclude("product.template");
        expect(cachedModelsRead[0]).toInclude("product.product");
        expect(Object.keys(requests[0].records)).not.toInclude("product.template");

        cachedModelsRead.length = 0;
        await data.loadRecordsFromPos(["res.partner"], { "res.partner": [["id", "=", 1]] });
        expect(cachedModelsRead).toEqual([]);

        // missingRecursive also skips IndexedDB for models filtered by search_params.domain
        const missingPartner = MockServer.env["res.partner"].create({ name: "Missing partner" });
        const order = await getFilledOrder(store);
        await data.missingRecursive({
            "pos.order": [{ ...order.raw, id: 5001, partner_id: missingPartner }],
        });
        expect(cachedModelsRead.length).toBe(1);
        expect(cachedModelsRead[0]).not.toInclude("res.partner");
    });

    test("indexedDB is not read again for the write dates of what is already known", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const order = await getFilledOrder(store);
        const cachedData = { "ir.ui.view": [] };
        localStorage.setItem(`pos_data_params_${odoo.pos_config_id}`, "{}");
        patch(data, {
            getCachedServerDataFromIndexedDB: async () => cachedData,
            async getCachedServerIdsFromIndexedDB(models, cached) {
                expect.step({ models, cached: cached === cachedData });
                return super.getCachedServerIdsFromIndexedDB(...arguments);
            },
        });

        await data.missingRecursive({
            "pos.order": [{ ...order.raw, id: 5000 }],
            "pos.order.line": order.lines.map((line) => ({ ...line.raw, order_id: 5000 })),
        });
        expect.verifySteps([]);

        await data.initData();
        expect.verifySteps([{ models: [], cached: true }]);
    });

    test("syncInitialData only writes records returned by the server to indexedDB", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const written = [];
        patchWithCleanup(data, {
            async cleanOldModels() {},
            async synchronizeServerDataInIndexedDB(serverData) {
                written.push(serverData);
            },
        });
        patchWithCleanup(data.indexedDB, {
            delete() {},
        });

        const localData = {
            "res.partner": [
                { id: 1, name: "Cached Partner" },
                { id: 2, name: "Removed Partner" },
            ],
            "product.template": [{ id: 10, name: "Cached Product" }],
        };
        const serverData = {
            "res.partner": {
                records: [{ id: 3, name: "New Partner" }],
                to_remove: [2],
            },
            "product.template": {
                records: [],
                to_remove: [],
            },
        };

        await data.syncInitialData(serverData, localData);

        expect(written).toEqual([{ "res.partner": [{ id: 3, name: "New Partner" }] }]);
        expect(localData["res.partner"].map((r) => r.id)).toEqual([1, 3]);
        expect(localData["product.template"].map((r) => r.id)).toEqual([10]);

        written.length = 0;
        await data.syncInitialData(
            { "product.template": { records: [], to_remove: [] } },
            localData
        );
        expect(written).toEqual([]);
    });

    test("websocket reconnections don't duplicate the notification listeners", async () => {
        const store = await setupPosEnv();
        const bus = store.data.bus;
        let addedListeners = 0;
        patch(bus, {
            addChannel(channel) {
                if (channel === odoo.access_token) {
                    expect.step("addChannel");
                }
                return super.addChannel(...arguments);
            },
            subscribe() {
                addedListeners++;
                return super.subscribe(...arguments);
            },
            unsubscribe() {
                addedListeners--;
                return super.unsubscribe(...arguments);
            },
        });

        // Going offline then online again triggers a "BUS:CONNECT" event on each reconnection
        bus.handleMessage({ data: { type: "BUS:CONNECT" } });
        bus.handleMessage({ data: { type: "BUS:CONNECT" } });
        expect.verifySteps(["addChannel", "addChannel"]);
        expect(addedListeners).toBe(0);
    });
});

describe("local persistence", () => {
    test("a failed local write is reported once per failure and stops the pruning", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        await getFilledOrder(store);
        let dialogCount = 0;
        patchWithCleanup(data.dialog, {
            add() {
                dialogCount++;
            },
        });
        let pruned = false;
        data.indexedDB.create = async () => false;
        data.indexedDB.readAllKeys = async () => {
            pruned = true;
            return {};
        };

        await data._synchronizeLocalDataInIndexedDB();
        await data._synchronizeLocalDataInIndexedDB();
        expect([...data.network.failedStorages]).toEqual(["IndexedDB"]);
        expect(dialogCount).toBe(1);
        expect(pruned).toBe(false);

        data.indexedDB.create = async () => true;
        await data._synchronizeLocalDataInIndexedDB();
        expect(data.network.failedStorages.size).toBe(0);
        expect(pruned).toBe(true);

        data.indexedDB.create = async () => false;
        await data._synchronizeLocalDataInIndexedDB();
        expect(dialogCount).toBe(2);
    });

    test("an empty local sync does not clear a previous IndexedDB failure", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        data.network.failedStorages.add("IndexedDB");
        data.indexedDB.create = async () => true;

        await data._synchronizeLocalDataInIndexedDB();
        expect([...data.network.failedStorages]).toEqual(["IndexedDB"]);
    });

    test("a local sync prunes the stale records and releases the stored paid orders", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const order = await getFilledOrder(store);
        order.state = "paid";
        data.localUnsyncedPaidOrderUuids().add(order.uuid);
        const idbOrders = new Map([["stale", { uuid: "stale" }]]);
        patchWithCleanup(data.indexedDB, {
            create: async (model, records) => {
                if (model === "pos.order") {
                    records.forEach((record) => idbOrders.set(record.uuid, record));
                }
                return true;
            },
            readAllKeys: async () => ({ "pos.order": [...idbOrders.keys()] }),
            readByKeys: async () => Object.fromEntries(idbOrders),
            delete: async (model, keys) => keys.forEach((key) => idbOrders.delete(key)),
        });

        await data._synchronizeLocalDataInIndexedDB();

        expect([...idbOrders.keys()]).toEqual([order.uuid]);
        expect(data.localUnsyncedPaidOrderUuids().size).toBe(0);
    });

    test("the reload dialog replaces the storage failure dialog", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const openDialogs = new Set();
        patchWithCleanup(data.dialog, {
            add(Component, props) {
                const title = props.title.toString();
                openDialogs.add(title);
                return () => openDialogs.delete(title);
            },
        });

        data.reportStorageFailure("IndexedDB", "write failed");
        data.showReloadDialog();
        data.network.failedStorages.clear();
        data.reportStorageFailure("IndexedDB", "write failed again");

        expect([...openDialogs]).toEqual(["Database Connection Lost"]);
    });

    test("a connection loss while checking the orders on the server keeps them", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        await store.syncAllOrders();
        expect(order.isSynced).toBe(true);

        store.data.network.offline = true;
        await store.data.checkAndDeleteMissingOrders({ "pos.order": [order] });

        expect(store.models["pos.order"].get(order.id)).toBe(order);
    });

    test("checking the orders on the server keeps their local changes", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        await store.syncAllOrders();
        order.lines[0].setQuantity(5);

        await store.data.checkAndDeleteMissingOrders({ "pos.order": [order] });

        expect(order.lines[0].qty).toBe(5);
        expect(order.isDirty()).toBe(true);
    });
});
