import { test, expect, describe } from "@odoo/hoot";
import { MockServer, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { getFilledOrder, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { getTemplate } from "@web/core/templates";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { showConnectionLostDialog } from "@point_of_sale/app/plugins/pos_data_plugin";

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

    test("getRelatedModels returns the model itself when it has no dependencies", async () => {
        const store = await setupPosEnv();
        const data = store.data;

        // pos.category has no declared dependencies in Python
        const related = data.getRelatedModels("pos.category");
        expect(related).toInclude("pos.category");
    });

    test("getRelatedModels for product.product includes its direct dependencies and reverse", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        // product.product → ['product.template.attribute.value', 'product.template']
        let related = data.getRelatedModels("product.product");
        expect(related).toInclude("product.product");
        expect(related).toInclude("product.template");
        expect(related).toInclude("product.template.attribute.value");

        related = data.getRelatedModels("product.template");
        expect(related).toInclude("product.template");
        expect(related).toInclude("product.product");
        expect(related).toInclude("product.template.attribute.value");
    });

    test("getRelatedModels traverses transitive dependencies", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        // product.product → product.template → account.tax (transitive)
        const related = data.getRelatedModels("product.product");
        expect(related).toInclude("account.tax");
    });

    test("getRelatedModels does not include unrelated models", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        // res.lang has no declared dependency on res.partner and no reverse dependency either
        const related = data.getRelatedModels("res.lang");
        expect(related).not.toInclude("res.partner");
    });

    test("loading a missing product.template also requests product.product", async () => {
        const store = await setupPosEnv();
        const data = store.data;

        const capturedRequests = [];
        patch(data, {
            async callRelated(model, method, args, kwargs, needSync, waitForResult) {
                if (method === "load_data") {
                    capturedRequests.push(args[1]);
                }
                return super.callRelated(...arguments);
            },
        });

        // product_tmpl_id points to a template not yet in the local store
        const fakeProductRecord = MockServer.env["product.template"].create({
            list_price: 10,
            name: "Missing Product",
        });

        await data.loadRecordsFromPos(["product.template"], {
            "product.template": [["id", "=", fakeProductRecord.id]],
        });

        expect(capturedRequests.length).toBeGreaterThan(0);
        const allRequestedModels = capturedRequests.flatMap((req) => req.models);
        expect(allRequestedModels).toInclude("product.product");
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
    test("a failed local write is reported once and stops the pruning", async () => {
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
        data.indexedDB.readAll = async () => {
            pruned = true;
            return {};
        };

        await data._synchronizeLocalDataInIndexedDB();
        await data._synchronizeLocalDataInIndexedDB();
        expect(data.network.storageFailed).toBe(true);
        expect(dialogCount).toBe(1);
        expect(pruned).toBe(false);

        data.indexedDB.create = async () => true;
        await data._synchronizeLocalDataInIndexedDB();
        expect(data.network.storageFailed).toBe(false);
        expect(pruned).toBe(true);
    });

    test("the local data pass returns what it writes", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);

        const result = await store.data._synchronizeLocalDataInIndexedDB();

        expect(result["pos.order"].map((o) => o.uuid)).toInclude(order.uuid);
        const lineUuids = result["pos.order.line"].map((l) => l.uuid);
        for (const line of order.lines) {
            expect(lineUuids).toInclude(line.uuid);
        }
    });

    test("a connection loss while checking the orders on the server keeps them", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        await store.syncAllOrders();
        expect(order.isSynced).toBe(true);

        patchWithCleanup(store.data, {
            async callRelated() {
                throw new ConnectionLostError();
            },
        });
        await store.data.checkAndDeleteMissingOrders({ "pos.order": [order] });

        expect(store.models["pos.order"].get(order.id)).toBe(order);
    });
});

describe("initial loading", () => {
    test("only the records sent by the server are written in the cache", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const written = [];
        patch(data, {
            async synchronizeServerDataInIndexedDB(serverData) {
                written.push(serverData);
            },
        });
        const localData = {
            "res.partner": [
                { id: 1, name: "Up to date" },
                { id: 2, name: "Outdated" },
                { id: 3, name: "Removed" },
            ],
        };
        const serverData = {
            "res.partner": { records: [{ id: 2, name: "Updated" }], to_remove: [3] },
        };

        await data.syncInitialData(serverData, localData);

        expect(written).toEqual([{ "res.partner": [{ id: 2, name: "Updated" }] }]);
        expect(localData["res.partner"].map((r) => r.id)).not.toInclude(3);
    });

    test("the cache is read once to send its write dates to the server", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        localStorage.setItem(`pos_data_params_${odoo.pos_config_id}`, "{}");
        patch(data, {
            async getCachedServerDataFromIndexedDB() {
                expect.step("read cache");
                return { "res.partner": [{ id: 7, write_date: "2026-01-01 10:00:00" }] };
            },
            async getCachedServerIdsFromIndexedDB() {
                expect.step("read cache again");
                return {};
            },
        });
        patch(data.orm, {
            async call(model, method, args) {
                expect.step(`${method} ${JSON.stringify(args[1].records)}`);
                // Stop the loading here: no usable cached session, the error is raised
                throw new ConnectionLostError("/web/dataset/call_kw");
            },
        });

        await expect(data.loadInitialData()).rejects.toThrow(ConnectionLostError);

        const writeDate = deserializeDateTime("2026-01-01 10:00:00").ts / 1000;
        expect.verifySteps(["read cache", `load_data {"res.partner":{"7":${writeDate}}}`]);
    });
});

describe("offline start", () => {
    test("starting without connection warns the cashier once", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        patch(data.dialog, {
            add(component, props) {
                expect.step(props.title.toString());
            },
        });
        const localData = { "pos.session": [{ id: parseInt(odoo.pos_session_id) }] };

        expect(data.handleLoadingDataError(new ConnectionLostError(), localData)).toBe(localData);
        // e.g. the translations refreshed in the background fail as well
        data.handleLoadingDataError(new ConnectionLostError(), localData);

        expect(data.network.offline).toBe(true);
        expect.verifySteps(["Connection Lost"]);
    });

    test("a warning shown before the pos service exists is not shown again", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        let closeDialog;
        patch(data.dialog, {
            add(component, props, options) {
                expect.step(props.title.toString());
                closeDialog = options.onClose;
            },
        });
        const localData = { "pos.session": [{ id: parseInt(odoo.pos_session_id) }] };

        // e.g. the translations failing at start: the network state is not available yet
        showConnectionLostDialog(data.dialog, {});
        data.handleLoadingDataError(new ConnectionLostError(), localData);
        expect.verifySteps(["Connection Lost"]);

        // Once closed, the warning shows again on a next connection loss
        closeDialog();
        data.network.warningTriggered = false;
        data.handleLoadingDataError(new ConnectionLostError(), localData);
        expect.verifySteps(["Connection Lost"]);
    });
});

describe("offline operations queue", () => {
    // ORM operations made offline wait in network.unsyncData until syncData replays them
    const queueOfflineWrite = async (store, values) => {
        // ormWrite notifies the other devices without awaiting it: offline, that call fails apart
        patch(store.data.deviceSync, { dispatch: async () => {} });
        store.data.network.offline = true;
        await store.data.ormWrite("pos.config", [store.config.id], values);
        store.data.network.offline = false;
    };

    test("the queued operations are restored and replayed after a reload", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        await queueOfflineWrite(store, { name: "Renamed offline" });
        expect(data.network.unsyncData).toHaveLength(1);

        // Reload: the in-memory queue is gone and must be restored from the browser storage
        data.network.unsyncData.splice(0);
        data.restoreUnsyncData();

        expect(data.network.unsyncData).toHaveLength(1);
        expect(data.network.unsyncData[0].args[0]).toMatchObject({
            type: "write",
            model: "pos.config",
            ids: [store.config.id],
            values: { name: "Renamed offline" },
        });

        patch(data.orm, {
            async write(model, ids, values) {
                expect.step(`write ${values.name}`);
                return true;
            },
        });
        await data.syncData();

        expect.verifySteps(["write Renamed offline"]);
        expect(data.network.unsyncData).toHaveLength(0);
    });

    test("a corrupted stored queue is ignored instead of breaking the startup", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        for (const stored of ["{}", "42", '"text"', "not json"]) {
            localStorage.setItem(data.getUnsyncDataKey(), stored);
            data.restoreUnsyncData();
            expect(data.network.unsyncData).toHaveLength(0);
        }
    });

    test("an operation rejected by the server does not block the next ones", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        await queueOfflineWrite(store, { name: "Rejected" });
        await queueOfflineWrite(store, { name: "Accepted" });

        patch(data.orm, {
            async write(model, ids, values) {
                expect.step(`write ${values.name}`);
                if (values.name === "Rejected") {
                    // e.g. the record was deleted meanwhile: retrying will never succeed
                    throw new RPCError("Record does not exist or has been deleted.");
                }
                return true;
            },
        });
        await data.syncData();

        expect.verifySteps(["write Rejected", "write Accepted"]);
        // Policy to confirm with the team: rejected operations are logged and dropped
        expect(data.network.unsyncData).toHaveLength(0);
    });

    test("a connection loss during the replay keeps the remaining operations in order", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        await queueOfflineWrite(store, { name: "First" });
        await queueOfflineWrite(store, { name: "Second" });

        patch(data.orm, {
            async write(model, ids, values) {
                expect.step(`write ${values.name}`);
                throw new ConnectionLostError("/web/dataset/call_kw");
            },
        });
        await data.syncData().catch(() => {});

        // Still offline: stop at the first operation, retry everything at the next heartbeat
        expect.verifySteps(["write First"]);
        expect(data.network.unsyncData.map((op) => op.args[0].values.name)).toEqual([
            "First",
            "Second",
        ]);
    });
});
