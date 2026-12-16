import { test, expect, describe } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { getFilledOrder, setupPosEnv, createPaymentLine } from "../utils";
import { mountPosApp } from "../ui_utils";
import { definePosModels } from "../data/generate_model_definitions";
import { ConnectionLostError, rpcBus } from "@web/core/network/rpc";
import {
    getStrNotes,
    filterChangeByCategories,
} from "@point_of_sale/app/models/utils/order_change";
import { downloadFile } from "@web/core/network/download";
import { prepareRoundingVals } from "../accounting/utils";
import { localization } from "@web/core/l10n/localization";
import { location } from "@web/core/browser/browser";
import { PosNumberBufferPlugin } from "@point_of_sale/app/plugins/pos_number_buffer_plugin";
import { patch } from "@web/core/utils/patch";
import {
    getService,
    makeServerError,
    MockServer,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { uuidv4 } from "@point_of_sale/utils";
import { PosConfig } from "@point_of_sale/app/models/pos_config";
import { RAW_SYMBOL } from "@point_of_sale/app/models/related_models/utils";
import DevicesSynchronisation from "@point_of_sale/app/utils/devices_synchronisation";

const { DateTime } = luxon;

definePosModels();

describe("pos_store.js", () => {
    test("setTip", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store); // Should have 2 lines
        expect(order.lines.length).toBe(2);

        await store.setTip(50);
        expect(order.is_tipped).toBe(true);
        expect(order.tip_amount).toBe(50);
        expect(order.lines.length).toBe(3); // 2 original lines + 1 tip line
    });

    test("a popstate after clickSaveOrder does not reopen the saved order", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        store.navigate("ProductScreen", { orderUuid: order.uuid });

        await store.clickSaveOrder();
        const newOrder = store.getOrder();
        expect(newOrder.uuid).not.toBe(order.uuid);
        expect(store.router.currentScreenParams().orderUuid).toBe(newOrder.uuid);
        await store.router.popStateCallback();

        expect(store.getOrder().uuid).toBe(newOrder.uuid);
    });

    test("loadScannedOrder only loads orders of this config and its trusted configs", async () => {
        const store = await setupPosEnv();
        const trustedConfig = MockServer.env["pos.config"].create({});
        const otherConfig = MockServer.env["pos.config"].create({});
        store.config[RAW_SYMBOL].trusted_config_ids = new Set([trustedConfig]);

        const cases = [
            { configId: store.config.id, state: "draft", found: true },
            { configId: trustedConfig, state: "draft", found: true },
            { configId: otherConfig, state: "draft", found: false },
            { configId: otherConfig, state: "paid", found: false },
        ];
        for (const { configId, state, found } of cases) {
            const uuid = uuidv4();
            MockServer.env["pos.order"].create({
                uuid,
                state,
                config_id: configId,
                session_id: store.session.id,
                lines: [],
            });

            const order = await store.loadScannedOrder(uuid);

            expect(order?.uuid).toBe(found ? uuid : undefined, {
                message: `${state} order of config ${configId}`,
            });
        }
    });

    test("openExistingOrder pushes the pending orders, then opens the order unless it is syncing", async () => {
        patch(PosConfig.prototype, {
            get isShareable() {
                return true;
            },
        });
        const store = await setupPosEnv();
        const currentOrder = store.addNewOrder();
        const order = store.addNewOrder();
        store.setOrder(currentOrder);
        const ordersWhenSyncing = [];
        patch(store, {
            async syncAllOrders() {
                ordersWhenSyncing.push(store.getOrder());
            },
        });

        store.syncingOrders.add(order.uuid);
        expect(await store.openExistingOrder(order)).toBe(false);
        expect(ordersWhenSyncing).toHaveLength(0);
        expect(store.getOrder()).toBe(currentOrder);

        store.syncingOrders.delete(order.uuid);
        expect(await store.openExistingOrder(order)).toBe(true);
        // The pending orders are pushed before leaving the current order
        expect(ordersWhenSyncing).toHaveLength(1);
        expect(ordersWhenSyncing[0]).toBe(currentOrder);
        expect(store.getOrder()).toBe(order);
        expect(store.router.currentScreen()).toBe("ProductScreen");
        expect(store.router.currentScreenParams()).toEqual({ orderUuid: order.uuid });
    });

    test("orderNoteFormat", async () => {
        const str = getStrNotes("string");
        expect(str).toBeOfType("string");
        expect(str).toBe("string");
        const json2str = getStrNotes([{ text: "json", colorIndex: 0 }]);
        expect(json2str).toBeOfType("string");
        expect(json2str).toBe("json");
    });

    test("connectNewData canceled order", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const order = await getFilledOrder(store);
        const serializedOrder = { ...order.raw };

        await store.deleteOrders([order]);
        serializedOrder.state = "cancel";
        let isListenerCalled = false;
        const listenerCleanup = models["pos.order"].addEventListener("update", (data) => {
            if (data.id === order.id) {
                const orderToRecompute = models["pos.order"].get(data.id);
                orderToRecompute.triggerRecomputeAllPrices();
                isListenerCalled = true;
            }
        });
        models.connectNewData({
            "pos.order": [serializedOrder],
        });
        order.model.triggerEvents("update", { id: order.id, fields: [] });
        const updatedOrder = models["pos.order"].get(order.id);
        expect(updatedOrder.state).toBe("cancel");
        expect(isListenerCalled).toBe(true);
        listenerCleanup();
    });

    test("sendOrderInPreparation clears change state when no prep changes", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        const productOutsidePrep = store.models["product.template"].get(14);
        const date = DateTime.now();

        await store.addLineToOrder(
            {
                product_tmpl_id: productOutsidePrep,
                qty: 1,
                write_date: date,
                create_date: date,
            },
            order
        );

        expect(order.hasChange).toBe(true);

        let printCalled = false;
        store.printChanges = async () => {
            printCalled = true;
            return true;
        };

        await store.sendOrderInPreparation(order);

        expect(printCalled).toBe(false);
        expect(order.hasChange).toBe(false);
    });

    test("sendOrderInPreparation retries only the failed preparation printer", async () => {
        const store = await setupPosEnv();
        const kitchen = store.models["pos.printer"].get(1);
        kitchen.name = "Kitchen";
        kitchen.product_categories_ids = [store.models["pos.category"].get(1)];
        const bar = store.models["pos.printer"].create({
            name: "Bar",
            product_categories_ids: [store.models["pos.category"].get(2)],
            printer_type: "epson_epos",
        });
        store.config.preparation_printer_ids = [kitchen, bar];
        await store.ticketPrinter.initPrinters();
        // 3 "TEST" for the kitchen and 2 "TEST 2" for the bar
        const order = await getFilledOrder(store);

        const printed = [];
        let barFailures = 1;
        let retry;
        patch(store.ticketPrinter, {
            async generateIframe(template, ticket) {
                return ticket;
            },
            setIframeSizeFromPrinter() {},
            async generateImage(ticket) {
                return ticket;
            },
            async print({ printer, image }) {
                if (printer === bar && barFailures-- > 0) {
                    return { successful: false, message: { body: "Bar is not reachable" } };
                }
                const lines = image.changes.data.map(
                    (line) => `${line.quantity} ${line.basic_name}`
                );
                printed.push(`${printer.name}: ${lines.join(", ")}`);
                return { successful: true };
            },
            showPrinterErrorDialog(message, retryFunction) {
                retry = retryFunction;
            },
        });

        await store.sendOrderInPreparation(order);
        expect(printed).toEqual(["Kitchen: 3 TEST"]);

        // The kitchen must not print its lines again, and the bar must print its own lines
        await retry();
        expect(printed).toEqual(["Kitchen: 3 TEST", "Bar: 2 TEST 2"]);

        expect(order.preparationChanges.quantity).toBe(0);
        // The changes printed on retry must not be printed again with the next ones
        await store.sendOrderInPreparation(order);
        expect(printed).toEqual(["Kitchen: 3 TEST", "Bar: 2 TEST 2"]);
    });

    test("reprintOrderChanges preserves the reprint data when retrying", async () => {
        const store = await setupPosEnv();
        const printer = store.models["pos.printer"].get(1);
        printer.product_categories_ids = [store.models["pos.category"].get(1)];
        store.config.preparation_printer_ids = [printer];
        await store.ticketPrinter.initPrinters();
        const order = await getFilledOrder(store);
        order.updateLastOrderChange();

        const printedLines = [];
        let printAttempts = 0;
        let retry;
        patch(store.ticketPrinter, {
            async generateIframe(template, ticket) {
                return ticket;
            },
            setIframeSizeFromPrinter() {},
            async generateImage(ticket) {
                return ticket;
            },
            async print({ image }) {
                printAttempts++;
                printedLines.push(
                    image.changes.data.map((line) => `${line.quantity} ${line.basic_name}`)
                );
                return printAttempts === 1
                    ? { successful: false, message: { body: "Printer is not reachable" } }
                    : { successful: true };
            },
            showPrinterErrorDialog(message, retryFunction) {
                retry = retryFunction;
            },
        });

        await store.ticketPrinter.reprintOrderChanges({ order });
        expect(printAttempts).toBe(1);
        expect(printedLines).toEqual([["3 TEST"]]);

        await retry();
        expect(printAttempts).toBe(2);
        expect(printedLines).toEqual([["3 TEST"], ["3 TEST"]]);
    });

    describe("syncAllOrders", () => {
        test("simple sync", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);

            expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
            expect(order.lines).toHaveLength(2);
            expect(order.lines[0].id).toBeOfType("string");
            expect(order.lines[1].id).toBeOfType("string");

            await store.syncAllOrders();
            // Object should be updated in place
            expect(store.getPendingOrder().orderToCreate).toHaveLength(0);
            expect(order.lines).toHaveLength(2);
            expect(order.lines[0].id).toBeOfType("number");
            expect(order.lines[1].id).toBeOfType("number");

            const noSync = await store.syncAllOrders();
            expect(noSync).toBe(undefined);
            expect(store.models["pos.order"].length).toBe(1);
        });

        test("sync specific order", async () => {
            const store = await setupPosEnv();
            const order1 = await getFilledOrder(store);
            const order2 = await getFilledOrder(store);

            expect(store.getPendingOrder().orderToCreate).toHaveLength(2);
            expect(order1.lines).toHaveLength(2);
            expect(order1.lines[0].id).toBeOfType("string");
            expect(order1.lines[1].id).toBeOfType("string");

            expect(order2.lines).toHaveLength(2);
            expect(order2.lines[0].id).toBeOfType("string");
            expect(order2.lines[1].id).toBeOfType("string");

            await store.syncAllOrders({ orders: [order1] });
            expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
            expect(order1.lines).toHaveLength(2);
            expect(order1.lines[0].id).toBeOfType("number");
            expect(order1.lines[1].id).toBeOfType("number");

            expect(order2.lines).toHaveLength(2);
            expect(order2.lines[0].id).toBeOfType("string");
            expect(order2.lines[1].id).toBeOfType("string");

            const data = await store.syncAllOrders();
            expect(data).toHaveLength(1);
            expect(store.getPendingOrder().orderToCreate).toHaveLength(0);
            expect(order2.lines).toHaveLength(2);
            expect(order2.lines[0].id).toBeOfType("number");
            expect(order2.lines[1].id).toBeOfType("number");
        });

        test("getChanges", async () => {
            const store = await setupPosEnv();
            const product = store.models["product.product"].get(5);
            product.display_name = "001 TEST";
            const order = await getFilledOrder(store);
            const result = order.getChanges();
            const [line] = Object.values(result.addedQuantity);
            expect(line.basic_name).toBe("001 TEST");
        });

        test("sync no network should not raise error", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);

            expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
            expect(order.lines).toHaveLength(2);
            expect(order.lines[0].id).toBeOfType("string");
            expect(order.lines[1].id).toBeOfType("string");

            store.data.network.offline = true;
            const data = await store.syncAllOrders();
            expect(data).toBeInstanceOf(ConnectionLostError);
            expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
            expect(order.lines).toHaveLength(2);
            expect(order.lines[0].id).toBeOfType("string");
            expect(order.lines[1].id).toBeOfType("string");
        });

        test("retry sync reserializes updated order lines", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);

            await store.syncAllOrders();

            order.lines[0].qty += 1;

            let syncCallCount = 0;
            let secondPayload;
            const originalCall = store.data.call.bind(store.data);
            store.data.call = async (model, method, args, kwargs) => {
                if (model === "pos.order" && method === "sync_from_ui") {
                    syncCallCount += 1;
                    if (syncCallCount === 1) {
                        const firstPayload = args[0][0];
                        expect(firstPayload.lines.length).toBeGreaterThan(0);
                        expect(firstPayload.lines[0][0]).toBe(1);
                        throw new Error("sync failure");
                    }
                    secondPayload = args[0][0];
                }
                return originalCall(model, method, args, kwargs);
            };

            await store.syncAllOrders({ orders: [order] });
            await store.syncAllOrders({ orders: [order] });

            expect(syncCallCount).toBe(2);
            expect(secondPayload.lines.length).toBeGreaterThan(0);
            expect(secondPayload.lines[0][0]).toBe(1);
        });

        test("order is synced again once a lost sync request is followed by a successful heartbeat", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);

            let syncCallCount = 0;
            const originalCall = store.data.call.bind(store.data);
            store.data.call = async (model, method, args, kwargs) => {
                if (model === "pos.order" && method === "sync_from_ui") {
                    syncCallCount += 1;
                    if (syncCallCount === 1) {
                        const error = new ConnectionLostError("/web/dataset/call_kw");
                        rpcBus.trigger("RPC:RESPONSE", {
                            data: { params: { model, method } },
                            settings: {},
                            error,
                        });
                        throw error;
                    }
                }
                return originalCall(model, method, args, kwargs);
            };

            await store.syncAllOrders({ orders: [order] });
            expect(store.data.network.offline).toBe(false);
            expect(order.isSynced).toBe(false);

            await advanceTime(1000);
            expect(syncCallCount).toBe(1);

            await advanceTime(10000);
            await advanceTime(1000);

            expect(syncCallCount).toBe(2);
            expect(order.isSynced).toBe(true);
            expect(store.getPendingOrder().orderToCreate).toHaveLength(0);
        });

        test("an updated order is synced again once a lost sync request is followed by a successful heartbeat", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            await store.syncAllOrders({ orders: [order] });
            expect(order.isSynced).toBe(true);
            await store.addLineToOrder(
                { product_tmpl_id: store.models["product.template"].get(5), qty: 1 },
                order
            );
            expect(order.isDirty()).toBe(true);

            let syncCallCount = 0;
            const originalCall = store.data.call.bind(store.data);
            store.data.call = async (model, method, args, kwargs) => {
                if (model === "pos.order" && method === "sync_from_ui") {
                    syncCallCount += 1;
                    if (syncCallCount === 1) {
                        const error = new ConnectionLostError("/web/dataset/call_kw");
                        rpcBus.trigger("RPC:RESPONSE", {
                            data: { params: { model, method } },
                            settings: {},
                            error,
                        });
                        throw error;
                    }
                }
                return originalCall(model, method, args, kwargs);
            };

            await store.syncAllOrders({ orders: [order] });
            expect(order.isDirty()).toBe(true);

            await advanceTime(10000);
            await advanceTime(1000);

            expect(syncCallCount).toBe(2);
            expect(order.isDirty()).toBe(false);
        });

        test("a pending order deletion is sent only once", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            await store.syncAllOrders({ orders: [order] });
            expect(order.isSynced).toBe(true);
            const orderId = order.id;

            const cancelCalls = [];
            const originalCall = store.data.call.bind(store.data);
            store.data.call = async (model, method, args, kwargs) => {
                if (model === "pos.order" && method === "cancel_order_from_pos") {
                    cancelCalls.push(args[0]);
                }
                return originalCall(model, method, args, kwargs);
            };

            store.removeOrder(order);
            await advanceTime(200);
            await store.syncAllOrders();

            expect(cancelCalls).toEqual([[orderId]]);
            expect(store.getOrderIdsToDelete()).toEqual([]);
        });

        test("a lost pending order deletion does not prevent orders from being synced", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            store.addPendingOrder([999], true);

            const originalCall = store.data.call.bind(store.data);
            store.data.call = async (model, method, args, kwargs) => {
                if (model === "pos.order" && method === "cancel_order_from_pos") {
                    throw new ConnectionLostError("/web/dataset/call_kw");
                }
                return originalCall(model, method, args, kwargs);
            };

            await store.syncAllOrders({ orders: [order] });
            expect(order.isSynced).toBe(true);
            expect(store.getOrderIdsToDelete()).toEqual([999]);
        });

        test("insync order should not be re-synced", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);

            expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
            expect(order.lines).toHaveLength(2);
            expect(order.lines[0].id).toBeOfType("string");
            expect(order.lines[1].id).toBeOfType("string");
            store.syncingOrders.add(order.uuid);

            const data = await store.syncAllOrders();
            expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
            expect(data).toBeEmpty();
            expect(order.lines).toHaveLength(2);
            expect(order.lines[0].id).toBeOfType("string");
            expect(order.lines[1].id).toBeOfType("string");
        });
    });

    test("addLineToCurrentOrder", async () => {
        const store = await setupPosEnv();
        store.setOrder(null);
        expect(store.getOrder()).toBe(undefined);
        // Should create order if none exist
        const product = store.models["product.product"].get(5);
        await store.addLineToCurrentOrder({ product_tmpl_id: product.product_tmpl_id });
        expect(store.getOrder()).not.toBe(undefined);
        expect(store.getOrder().lines.length).toBe(1);
        expect(store.getOrder().lines[0].product_id.id).toBe(product.id);
        expect(store.getOrder().lines[0].qty).toBe(1);
        await store.addLineToCurrentOrder({ product_tmpl_id: product.product_tmpl_id, qty: 3 }, {});
        expect(store.getOrder().lines[0].qty).toBe(4);
    });

    test("addLineToCurrentOrder keeps the given variant with a single-value dynamic attribute", async () => {
        const store = await setupPosEnv();
        store.setOrder(null);
        const variantM = store.models["product.product"].get(61);

        await store.addLineToCurrentOrder(
            { product_id: variantM, product_tmpl_id: variantM.product_tmpl_id },
            {},
            variantM.needToConfigure()
        );

        const orderLines = store.getOrder().lines;
        const addedProduct = orderLines.at(-1).product_id;
        expect(orderLines.length).toBe(1);
        expect(addedProduct.id).toBe(61);
        const iceCream = store.models["product.product"].get(153);

        await store.addLineToCurrentOrder(
            { product_id: iceCream, product_tmpl_id: iceCream.product_tmpl_id },
            {}
        );
        const lastOrderLine = store.getOrder().lines[1];
        const addedProduct1 = lastOrderLine.product_id;
        expect(store.getOrder().lines.length).toBe(2);
        expect(addedProduct1.id).toBe(153);
        expect(lastOrderLine.attribute_value_ids).toHaveLength(1);
        expect(lastOrderLine.attribute_value_ids[0].id).toBe(12);
        expect(lastOrderLine.attribute_value_ids[0].name).toBe("Male");
        expect(lastOrderLine.getFullProductName()).toBe("Single attribute");
    });

    test("addLineToCurrentOrder names the line with chosen and custom attribute values", async () => {
        const store = await setupPosEnv();
        store.setOrder(null);
        const cake = store.models["product.template"].get(51);

        await store.addLineToCurrentOrder({
            product_tmpl_id: cake,
            payload: {
                attribute_value_ids: [5, 7],
                attribute_custom_values: { 7: "Happy birthday" },
                price_extra: 0,
                qty: 1,
            },
        });
        expect(store.getOrder().lines[0].getFullProductName()).toBe(
            "Cake (Chocolate, Customization: Yes: Happy birthday)"
        );
    });

    test("getPreparationChangesNoPrepCateg", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
        const changes = generator.generatePreparationData(new Set([]), {});
        expect(changes.length).toBe(0);
    });

    test("orderContainsProduct", async () => {
        const store = await setupPosEnv();
        await getFilledOrder(store);
        const product1 = store.models["product.template"].get(5);
        const product2 = store.models["product.template"].get(6);
        const product3 = store.models["product.template"].get(8);
        expect(store.orderContainsProduct(product1)).toBe(true);
        expect(store.orderContainsProduct(product2)).toBe(true);
        expect(store.orderContainsProduct(product3)).toBe(false);
        const order = await store.addNewOrder();
        await store.addLineToOrder(
            {
                product_tmpl_id: product3,
                qty: 1,
            },
            order
        );

        expect(store.orderContainsProduct(product1)).toBe(true);
        expect(store.orderContainsProduct(product2)).toBe(true);
        expect(store.orderContainsProduct(product3)).toBe(true);
    });

    test("generateReceiptsDataToPrint", async () => {
        const store = await setupPosEnv();
        const pos_categories = store.models["pos.category"].map((c) => c.id);
        const order = await getFilledOrder(store);
        order.lines[1].setNote('[{"text":"Wait","colorIndex":0}]');
        order.lines[0].setCustomerNote("Test Orderline Customer Note");
        const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
        const orderChange = generator.generatePreparationData(new Set([...pos_categories]), {});
        const newChanges = orderChange[0].changes;
        expect(orderChange.length).toBe(1);
        expect(newChanges.title).toBe("NEW");
        expect(newChanges.data.length).toBe(2);
        expect(newChanges.data[0]).toEqual({
            uuid: order.lines[0].uuid,
            basic_name: "TEST",
            customer_note: "Test Orderline Customer Note",
            product_id: 5,
            attribute_value_names: [],
            quantity: 3,
            note: "",
            pos_categ_id: 1,
            pos_categ_sequence: 1,
            group: false,
            combo_line_ids: [],
            combo_parent_uuid: undefined,
            uom_is_base_unit: true,
        });
        expect(newChanges.data[1]).toEqual({
            uuid: order.lines[1].uuid,
            basic_name: "TEST 2",
            customer_note: "",
            product_id: 6,
            attribute_value_names: [],
            quantity: 2,
            note: "Wait",
            pos_categ_id: 2,
            pos_categ_sequence: 2,
            group: false,
            combo_line_ids: [],
            combo_parent_uuid: undefined,
            uom_is_base_unit: true,
        });
    });

    test("generateReceiptsDataToPrint keeps combo children on the split product ticket", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        await store.addLineToOrder(
            {
                product_tmpl_id: store.models["product.template"].get(7),
                payload: [
                    [
                        { combo_item_id: store.models["product.combo.item"].get(1), qty: 1 },
                        { combo_item_id: store.models["product.combo.item"].get(3), qty: 1 },
                    ],
                    [],
                ],
                qty: 2,
            },
            order
        );
        await store.addLineToOrder(
            {
                product_tmpl_id: store.models["product.template"].get(5),
                qty: 2,
            },
            order
        );

        const posCategories = store.models["pos.category"].map((c) => c.id);
        const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
        const tickets = generator.generatePreparationData(new Set(posCategories), {});
        const splitTickets = store.ticketPrinter._splitTicketsPerProduct(tickets, generator);

        expect(splitTickets).toHaveLength(4);
        expect(splitTickets[0].changes.data.map((line) => line.basic_name)).toEqual([
            "Product combo",
            "Wood chair",
            "Wood desk",
        ]);
        expect(splitTickets[1].changes.data.map((line) => line.basic_name)).toEqual([
            "Product combo",
            "Wood chair",
            "Wood desk",
        ]);
        expect(splitTickets[2].changes.data.map((line) => line.basic_name)).toEqual(["TEST"]);
        expect(splitTickets[3].changes.data.map((line) => line.basic_name)).toEqual(["TEST"]);
    });

    test("filterChangeByCategories", async () => {
        const store = await setupPosEnv();
        const allowedCategories = [1];

        const productA = store.models["product.product"].get(5);
        const productB = store.models["product.product"].get(6);
        productA.pos_categ_ids = [1];
        productB.pos_categ_ids = [2];

        const currentOrderChange = {
            addedQuantity: [
                {
                    uuid: "combo-parent-uuid",
                    combo_line_ids: [
                        { id: 1, product_id: productA.id },
                        { id: 2, product_id: productB.id },
                    ],
                },
                {
                    uuid: "combo-child-a-uuid",
                    combo_parent_uuid: "combo-parent-uuid",
                    product_id: productA.id,
                    combo_line_ids: false,
                },
                {
                    uuid: "combo-child-b-uuid",
                    combo_parent_uuid: "combo-parent-uuid",
                    product_id: productB.id,
                    combo_line_ids: false,
                },
                { uuid: "line1", product_id: productA.id, combo_line_ids: false },
                { uuid: "line2", product_id: productB.id, combo_line_ids: false },
            ],
            cancelled: [],
            noteUpdate: [],
        };

        const filtered = filterChangeByCategories(
            new Set(allowedCategories),
            currentOrderChange,
            store.models
        );

        const expectedUuids = ["combo-parent-uuid", "combo-child-a-uuid", "line1"];
        const actualUuids = filtered.addedQuantity.map((c) => c.uuid);

        expect(actualUuids.sort()).toEqual(expectedUuids.sort());
    });

    test("filterChangeByCategories on a combo after a print history round trip", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();

        await store.addLineToOrder(
            {
                product_tmpl_id: store.models["product.template"].get(7),
                payload: [
                    [{ combo_item_id: store.models["product.combo.item"].get(1), qty: 1 }],
                    [{ combo_item_id: store.models["product.combo.item"].get(3), qty: 1 }],
                ],
                qty: 1,
            },
            order
        );

        const parentLine = order.lines.find((l) => l.combo_line_ids.length);
        const childLines = parentLine.combo_line_ids;
        const childCategIds = childLines.flatMap((l) => l.product_id.parentPosCategIds);
        expect(childCategIds.length).toBeGreaterThan(0);

        const change = { addedQuantity: [order.dataMaker(parentLine, 1).data] };
        const restored = JSON.parse(JSON.stringify(change));

        expect(restored.addedQuantity[0].combo_line_ids).toEqual(
            childLines.map((l) => ({ id: l.id, product_id: l.product_id.id }))
        );

        const filtered = filterChangeByCategories(new Set(childCategIds), restored, store.models);
        expect(filtered.addedQuantity).toHaveLength(1);

        const otherCategId = store.models["pos.category"].find(
            (c) => !childCategIds.includes(c.id)
        ).id;
        expect(
            filterChangeByCategories(new Set([otherCategId]), restored, store.models).addedQuantity
        ).toEqual([]);
    });

    test("deleteOrders", async () => {
        const store = await setupPosEnv();
        const order1 = await getFilledOrder(store);
        await store.syncAllOrders();
        await store.deleteOrders([order1]);
        expect(store.models["pos.order"].getBy("uuid", order1.uuid)).toBeEmpty();
    });

    test("deleteOrders multiple orders", async () => {
        const store = await setupPosEnv();
        await getFilledOrder(store);
        store.addNewOrder();
        let openOrders = store.getOpenOrders();
        expect(openOrders.length).toBe(2);
        const deletedOrders = await store.deleteOrders(openOrders);
        expect(deletedOrders).toBe(true);
        openOrders = store.getOpenOrders();
        expect(openOrders.length).toBe(0);
    });

    test("productsToDisplay", async () => {
        const store = await setupPosEnv();
        store.selectedCategory = store.models["pos.category"].get(1);
        let products = store.productsToDisplay;

        expect(products.length).toBe(3);
        expect(products[1].id).toBe(51);
        expect(products[products.length - 1].id).toBe(19);
        expect(store.selectedCategory.id).toBe(1);
        store.selectedCategory = store.models["pos.category"].get(1);
        store.searchProductWord = "TEST";
        products = store.productsToDisplay;
        expect(products.length).toBe(4);
        expect(products[0].id).toBe(5);
        expect(products[1].id).toBe(6);
        expect(store.selectedCategory).toBe(undefined);
        store.searchProductWord = "TEST 2";
        products = store.productsToDisplay;
        expect(products.length).toBe(1);
        expect(products[0].id).toBe(6);
    });

    test("falls back to all products when the selected category becomes empty", async () => {
        const store = await setupPosEnv();
        const product = store.models["product.template"].get(12);
        const category = product.pos_categ_ids[0];
        let onSave;

        patch(store.action, {
            doAction(action, options) {
                if (action === "point_of_sale.product_template_action_edit_pos") {
                    onSave = options.props.onSave;
                }
            },
        });
        patch(store.data, {
            loadRecordsFromPos: async () => {
                store.models.connectNewData({
                    "product.template": [{ ...product.raw, pos_categ_ids: [] }],
                });
                return { "product.template.attribute.value": [] };
            },
        });

        store.setSelectedCategory(category.id);
        expect(store.selectedCategory.id).toBe(category.id);

        await store.editProduct(product);
        await onSave({ evalContext: { id: product.id } });

        expect(store.selectedCategory).toBe(undefined);
        expect(store.productsToDisplay.length).toBeGreaterThan(0);
    });

    test("productToDisplayByCateg", async () => {
        const store = await setupPosEnv();

        // Case 1: Grouping disabled
        store.config.iface_group_by_categ = false;
        let grouped = store.productToDisplayByCateg;
        expect(grouped.length).toBe(1); // Only one group
        expect(grouped[0][0]).toBe("0");
        expect(grouped[0][1].length).toBe(18); // 18 products in same group

        // Case 2: Grouping enabled
        store.config.iface_group_by_categ = true;
        grouped = store.productToDisplayByCateg;
        expect(grouped.length).toBe(6);
        // Confirm grouping structure
        for (const [catId, prods] of grouped) {
            expect(Array.isArray(prods)).toBe(true);
            expect(prods.length).toBeGreaterThan(0);
            for (const prod of prods) {
                if (catId === "0") {
                    expect(prod.pos_categ_ids.length).toBe(0);
                    continue;
                }
                const categoryIds = prod.pos_categ_ids.map((c) => c.id);
                expect(categoryIds).toInclude(parseInt(catId));
            }
        }

        // Case 3: Grouping with search filtering
        store.searchProductWord = "TEST";
        grouped = store.productToDisplayByCateg;
        expect(grouped.length).toBe(3);
        expect(grouped[0][1][0].name).toBe("TEST");
        expect(grouped[1][1][0].name).toBe("TEST 2");
        expect(grouped[2][1][0].name).toBe("Accounting Test Product 1");
        expect(grouped[2][1][1].name).toBe("Accounting Test Product 2");

        // Case 4: Grouping with category filtering
        store.searchProductWord = "";
        store.selectedCategory = store.models["pos.category"].get(1);
        grouped = store.productToDisplayByCateg;
        expect(grouped.length).toBe(1);
        expect(grouped[0][0]).toBe(1);
        expect(grouped[0][1][1].name).toBe("Cake");
        expect(grouped[0][1][2].name).toBe("Multi Category Product");

        // Case 5: Grouping with category 'Food' selected (parent of 'Burger' & 'Pizza')
        store.selectedCategory = store.models["pos.category"].get(3);
        grouped = store.productToDisplayByCateg;
        expect(grouped.length).toBe(3);
        expect(grouped[0][0]).toBe(3);
        expect(grouped[0][1][0].name).toBe("Club sandwich");
        expect(grouped[1][1][0].name).toBe("Bacon burger");
        expect(grouped[2][1][0].name).toBe("Pizza margarita");

        // Case 6: Grouping with special products excluded
        const specialProduct = store.models["product.template"].get(25);
        store.searchProductWord = "";
        store.selectedCategory = store.models["pos.category"].get(
            specialProduct.pos_categ_ids[0].id
        );

        grouped = store.productToDisplayByCateg;
        expect(grouped).toHaveLength(1);
        expect(grouped[0][1].map((p) => p.id)).not.toInclude(specialProduct.id);
    });

    test("productToDisplayByCateg follows the category sequence tree", async () => {
        const store = await setupPosEnv();
        store.config.iface_group_by_categ = true;
        const categories = store.models["pos.category"];
        const products = store.models["product.template"];
        const createCateg = (name, sequence, parent) =>
            categories.create({ name, sequence, parent_id: parent?.id });
        const rootA = createCateg("seq_root_a", -30);
        const rootB = createCateg("seq_root_b", -20);
        const childA2 = createCateg("seq_child_a2", 2, rootA);
        const childA1 = createCateg("seq_child_a1", 1, rootA);
        const childB1 = createCateg("seq_child_b1", 1, rootB);
        for (const categ of [rootA, rootB, childA2, childA1, childB1]) {
            products.create({
                name: `${categ.name}_product`,
                pos_categ_ids: [categ.id],
                active: true,
                available_in_pos: true,
            });
        }
        const expectedIds = [rootA, childA1, childA2, rootB, childB1].map((c) => c.id);
        const groupedIds = (grouped) =>
            grouped.map(([id]) => id).filter((id) => expectedIds.includes(id));

        expect(groupedIds(store.productToDisplayByCateg)).toEqual(expectedIds);

        store.selectedCategory = rootA;
        expect(groupedIds(store.productToDisplayByCateg)).toEqual([
            rootA.id,
            childA1.id,
            childA2.id,
        ]);
    });

    test("productToDisplayByCateg count", async () => {
        const store = await setupPosEnv();
        const createProductsAndCateg = (prefix, count) => {
            const categ = store.models["pos.category"].create({
                name: `${prefix}_categ`,
            });

            for (let i = 0; i < count; i++) {
                store.models["product.template"].create({
                    name: `${prefix}_${i}`,
                    pos_categ_ids: [categ.id],
                    active: true,
                    available_in_pos: true,
                });
            }

            return categ;
        };

        store.config.iface_group_by_categ = true;
        const test1 = createProductsAndCateg("producttest1", 100);
        const test2 = createProductsAndCateg("producttest2", 150);
        const grouped = store.productToDisplayByCateg;
        const byCateg = store.models["product.template"].getAllBy("pos_categ_ids");

        const test1Products = byCateg[test1.id];
        const test2Products = byCateg[test2.id];
        const groupedTest1 = grouped.find((data) => data[0] == test1.id)[1];
        const groupedTest2 = grouped.find((data) => data[0] == test2.id)[1];

        expect(test1Products).toHaveLength(100);
        expect(test2Products).toHaveLength(150);
        expect(groupedTest1).toHaveLength(100);
        expect(groupedTest2).toHaveLength(100);

        store.searchProductWord = "producttest1";
        const groupedSearchTest1 = store.productToDisplayByCateg;
        const groupedSearchTest1Prods = groupedSearchTest1.find((data) => data[0] == test1.id)[1];
        expect(groupedSearchTest1).toHaveLength(1);
        expect(groupedSearchTest1Prods).toHaveLength(100);

        store.searchProductWord = "producttest";
        const groupedSearchTest = store.productToDisplayByCateg;
        const groupedSearchTest1Prods2 = groupedSearchTest.find((data) => data[0] == test1.id)[1];
        const groupedSearchTest2Prods2 = groupedSearchTest.find((data) => data[0] == test2.id)[1];
        expect(groupedSearchTest).toHaveLength(2);
        expect(groupedSearchTest1Prods2).toHaveLength(100);
        expect(groupedSearchTest2Prods2).toHaveLength(100);

        store.searchProductWord = "";
        const productWoCategory = store.models["product.template"].readMany([15, 16]);
        const groupedSearchTest3 = store.productToDisplayByCateg;
        expect(groupedSearchTest3[groupedSearchTest3.length - 1][0]).toEqual("0");
        expect(groupedSearchTest3[groupedSearchTest3.length - 1][1]).toHaveLength(2);
        expect(groupedSearchTest3[groupedSearchTest3.length - 1][1].map((p) => p.id)).toEqual(
            productWoCategory.map((p) => p.id)
        );

        store.selectedCategory = test1;
        const groupedSearchTest4 = store.productToDisplayByCateg;
        expect(groupedSearchTest4).toHaveLength(1);
        expect(groupedSearchTest4[0][0]).toEqual(test1.id);
        expect(groupedSearchTest4[0][1]).toHaveLength(100);
    });

    test("onDeleteOrder", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        const deletedOrder = await store.onDeleteOrder(order);
        expect(deletedOrder).toBe(true);
        expect(store.models["pos.order"].getBy("uuid", order.uuid)).toBeEmpty();
    });

    test("onDeleteOrder keeps the router state in sync with the order it switches to", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        store.navigate("ProductScreen", { orderUuid: order.uuid });

        await store.onDeleteOrder(order);

        const newOrder = store.getOrder();
        expect(newOrder.uuid).not.toBe(order.uuid);
        expect(store.router.currentScreenParams().orderUuid).toBe(newOrder.uuid);
    });

    test("onDeleteOrder ignores a second deletion of the same order", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        let deleteCount = 0;
        patch(store, {
            async deleteOrders() {
                deleteCount++;
                return super.deleteOrders(...arguments);
            },
        });

        const [firstDeletion, secondDeletion] = await Promise.all([
            store.onDeleteOrder(order),
            store.onDeleteOrder(order),
        ]);
        expect(firstDeletion).toBe(true);
        expect(secondDeletion).toBe(false);
        expect(deleteCount).toBe(1);
        expect(store.isOrderDeleting(order, false)).toBe(false);
    });

    test("syncAllOrders skips an order being deleted", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);

        store.deletingOrders.add(order.uuid);
        await store.syncAllOrders();
        expect(order.isSynced).toBe(false);

        // An explicit sync of the order still goes through (e.g. sending the cancellation in preparation)
        await store.syncAllOrders({ orders: [order] });
        expect(order.isSynced).toBe(true);
    });

    test("setNextOrderRefs", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        await store.setNextOrderRefs(order);
        expect(order.pos_reference).toBeOfType("string");
        expect(order.pos_reference.length).toBeGreaterThan(1);
        expect(order.sequence_number).toBeOfType("integer");
        expect(order.tracking_number).toBeOfType("string");
        expect(order.tracking_number.length).toBeGreaterThan(2);
    });

    test("pending orders", async () => {
        const store = await setupPosEnv();
        let { orderToCreate, orderToUpdate, orderToDelete } = store.getPendingOrder();
        expect(orderToCreate).toHaveLength(0);
        expect(orderToUpdate).toHaveLength(0);
        expect(orderToDelete).toHaveLength(0);
        const order = await getFilledOrder(store);
        ({ orderToCreate, orderToUpdate, orderToDelete } = store.getPendingOrder());
        expect(order.id).toBe(orderToCreate[0].id);
        // After sync, order should be in 'orderToUpdate'
        await store.syncAllOrders({ orders: [order] });
        store.addPendingOrder([order.id]);
        ({ orderToCreate, orderToUpdate, orderToDelete } = store.getPendingOrder());
        expect(orderToCreate).toHaveLength(0);
        expect(orderToUpdate).toHaveLength(1);
        // Remove pending order
        store.addPendingOrder([order.id], true);
        ({ orderToCreate, orderToUpdate, orderToDelete } = store.getPendingOrder());
        expect(orderToUpdate).toHaveLength(0);
        expect(orderToDelete).toHaveLength(1);
        // Clear pending orders
        store.clearPendingOrder();
        ({ orderToCreate, orderToUpdate, orderToDelete } = store.getPendingOrder());
        expect(orderToDelete).toHaveLength(0);
    });

    test("getPaymentMethodFmtAmount", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        const cashPm = store.models["pos.payment.method"].find((pm) => pm.type === "cash");

        // Case 1: No rounding enabled
        expect(store.getPaymentMethodFmtAmount(cashPm, order)).toBeEmpty();

        // Case 2: Rounding enabled, not limited to cash
        const { cashPm: cash1, cardPm: card1 } = prepareRoundingVals(store, 0.05, "HALF-UP", false);
        expect(store.getPaymentMethodFmtAmount(cash1, order)).toBe("$ 595.00");
        expect(store.getPaymentMethodFmtAmount(card1, order)).toBe("$ 595.00");

        // Case 3: Rounding enabled, only for cash
        const { cashPm: cash2, cardPm: card2 } = prepareRoundingVals(store, 0.05, "HALF-UP", true);
        expect(store.getPaymentMethodFmtAmount(cash2, order)).toBe("$ 595.00");
        expect(store.getPaymentMethodFmtAmount(card2, order)).toBeEmpty();
    });

    test("displayQrCode", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        const card = store.models["pos.payment.method"].get(2);
        const paymentline = createPaymentLine(store, order, card);

        // No qr_code
        store.displayQrCode(paymentline);
        expect(store.qrCode).toBeEmpty();

        // With qr_code
        paymentline.qr_code = "Test QR Code";
        store.displayQrCode(paymentline);
        expect({ ...(store.qrCode || {}), closer: typeof store.qrCode?.closer }).toEqual({
            paymentline,
            closer: "function",
        });
    });

    test("closeQrCode", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        const card = store.models["pos.payment.method"].get(2);
        const paymentline = createPaymentLine(store, order, card);

        // no error if no qrCode
        store.closeQrCode();
        expect(store.qrCode).toBeEmpty();

        // close qrCode
        store.qrCode = { paymentline, closer: () => {} };
        store.closeQrCode();
        expect(store.qrCode).toBeEmpty();
    });

    test("getValidationOrderOptions", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);

        const fastPM = store.config.paymentMethods[0];
        const card = store.models["pos.payment.method"].get(2);
        // Card comes first in payment_method_ids but Cash has the lowest sequence
        expect(store.config.payment_method_ids[0]).toBe(card);
        expect(fastPM.name).toBe("Cash");
        const payLaterMethod = store.models["pos.payment.method"].find(
            (pm) => pm.type === "pay_later"
        );

        const getOpts = () => {
            const { pos, ...rest } = store.getValidationOrderOptions({ order });
            expect(pos).toBe(store);
            return rest;
        };
        const expectedWithoutFastPM = {
            orderUuid: order.uuid,
        };
        const expectedWithFastPM = {
            orderUuid: order.uuid,
            fastPaymentMethod: fastPM,
        };

        // No payment lines
        expect(getOpts()).toEqual(expectedWithFastPM);
        // Refund order
        order.is_refund = true;
        const paymentline = createPaymentLine(store, order, card);
        expect(getOpts()).toEqual(expectedWithoutFastPM);

        // No refund + positive payment
        order.is_refund = false;
        expect(getOpts()).toEqual(expectedWithoutFastPM);

        // No refund + negative payment
        paymentline.amount = -10;
        expect(getOpts()).toEqual(expectedWithoutFastPM);

        if (payLaterMethod) {
            order.payment_ids = [];
            const payLaterLine = createPaymentLine(store, order, payLaterMethod);
            payLaterLine.amount = -10;
            expect(getOpts()).toEqual(expectedWithFastPM);
        }

        // No refund + multiple payments
        createPaymentLine(store, order, card, { amount: -5 });
        expect(getOpts()).toEqual(expectedWithoutFastPM);
    });

    test("fast payment is never pay_later even when pay_later is first", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);

        const payLaterMethod = store.models["pos.payment.method"].find(
            (pm) => pm.type === "pay_later"
        );
        const cashMethod = store.models["pos.payment.method"].find((pm) => pm.name === "Cash");
        const cardMethod = store.models["pos.payment.method"].find((pm) => pm.name === "Card");

        store.config.payment_method_ids = [payLaterMethod.id, cashMethod.id, cardMethod.id];

        payLaterMethod.sequence = -1;
        cashMethod.sequence = 0;
        cardMethod.sequence = 1;

        const opts = store.getValidationOrderOptions({ order });
        expect(opts.fastPaymentMethod).not.toBe(undefined);
        expect(opts.fastPaymentMethod.type).not.toBe("pay_later");
        expect(opts.fastPaymentMethod).toBe(cashMethod);
    });

    test("autoValidateOrder", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        store.validateOrder = async () => "test_validated";

        // Should not be validated
        order.toBeValidate = () => false;
        expect(await store.autoValidateOrder(order)).toBe(false);

        // Should not autovalidate electronic payments
        order.toBeValidate = () => true;
        store.config.auto_validate_electronic_payment = false;
        expect(await store.autoValidateOrder(order)).toBe(false);

        // Is in refund process
        store.config.auto_validate_electronic_payment = true;
        order.isRefundInProcess = () => true;
        expect(await store.autoValidateOrder(order)).toBe(false);

        // Should be autovalidated
        order.isRefundInProcess = () => false;
        expect(await store.autoValidateOrder(order)).toBe("test_validated");
    });

    test("tip scenario with different decimal separators", async () => {
        const store = await setupPosEnv();
        const numberBuffer = getService(PosNumberBufferPlugin);
        const order = store.addNewOrder();

        const fakeState = { buffer: "", toStartOver: false, lastSet: false };
        numberBuffer.bufferHolderStack.push({
            scope: {},
            state: fakeState,
            config: { decimalPoint: false },
        });

        patch(localization, { decimalPoint: ".", thousandsSep: "," });
        numberBuffer._setUp();
        expect(numberBuffer.decimalPoint).toBe(".");

        localization.decimalPoint = ",";
        localization.thousandsSep = ".";
        numberBuffer._setUp();

        expect(numberBuffer.decimalPoint).toBe(",");

        for (const key of ["1", ",", "5", "0"]) {
            numberBuffer._updateBuffer(key);
        }
        expect(numberBuffer.get()).toBe("1,50");
        expect(numberBuffer.getFloat()).toBe(1.5);

        store.setOrder(order);
        await store.setTip(numberBuffer.getFloat());
        expect(order.is_tipped).toBe(true);
        expect(order.tip_amount).toBe(1.5);

        fakeState.buffer = "";
        localization.decimalPoint = ".";
        localization.thousandsSep = ",";
        numberBuffer._setUp();
        expect(numberBuffer.decimalPoint).toBe(".");

        for (const key of ["2", ".", "5"]) {
            numberBuffer._updateBuffer(key);
        }
        expect(numberBuffer.get()).toBe("2.5");
        expect(numberBuffer.getFloat()).toBe(2.5);

        store.setOrder(order);
        await store.setTip(numberBuffer.getFloat());
        expect(order.tip_amount).toBe(2.5);
    });

    describe("updateCustomerDisplayQrData", () => {
        test("sets, clears, and merges extra data", async () => {
            const store = await setupPosEnv();
            const qrCode = "https://example.com/qr-code";

            store.updateCustomerDisplayQrData(qrCode, { extra: { amount: 10 } });
            expect(store.customerDisplayQrData).toEqual({
                title: "Scan the QR for payment",
                qrCode,
                amount: 10,
            });

            store.updateCustomerDisplayQrData(null);
            expect(store.customerDisplayQrData).toBe(null);

            store.updateCustomerDisplayQrData("correct-qr", {
                extra: { qrCode: "stale-qr", amount: 10 },
            });
            expect(store.customerDisplayQrData).toEqual({
                title: "Scan the QR for payment",
                qrCode: "correct-qr",
                amount: 10,
            });

            // title overrides the default
            store.updateCustomerDisplayQrData(qrCode, { title: "Custom title" });
            expect(store.customerDisplayQrData).toEqual({ title: "Custom title", qrCode });
        });

        test("merges payment props, explicit qrCode wins", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            const paymentMethod = store.models["pos.payment.method"].get(1);
            const payment = createPaymentLine(store, order, paymentMethod, { qr_code: "stale-qr" });

            store.updateCustomerDisplayQrData("fresh-qr", { payment });

            expect(store.customerDisplayQrData).toEqual({
                title: "Scan the QR for payment",
                ...payment.getQrPopupProps(),
                qrCode: "fresh-qr",
            });
        });
    });

    describe("customerDisplayQrData", () => {
        test("falls back to the selected in-progress payment line", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            const paymentMethod = store.models["pos.payment.method"].get(1);
            const payment = createPaymentLine(store, order, paymentMethod, {
                qr_code: "data:image/png;base64,qr",
                payment_status: "waitingScan",
            });

            // Not selected
            order.selectPaymentline(undefined);
            expect(store.customerDisplayQrData).toBe(null);

            // Selected and in progress.
            order.selectPaymentline(payment);
            expect(store.customerDisplayQrData).toEqual({
                title: "Scan the QR for payment",
                ...payment.getQrPopupProps(),
            });

            // No longer in progress
            payment.payment_status = "done";
            expect(store.customerDisplayQrData).toBe(null);
        });

        test("an explicit value takes precedence over the fallback", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            const paymentMethod = store.models["pos.payment.method"].get(1);
            const payment = createPaymentLine(store, order, paymentMethod, {
                qr_code: "data:image/png;base64,qr",
                payment_status: "waitingScan",
            });
            order.selectPaymentline(payment);

            store._customerDisplayQrData = {
                title: "Custom",
                qrCode: "data:image/png;base64,explicit",
            };

            expect(store.customerDisplayQrData).toEqual({
                title: "Custom",
                qrCode: "data:image/png;base64,explicit",
            });
        });
    });

    describe("reloadData", () => {
        test("keeps a paid order that could not be synced", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            order.state = "paid";
            store.data.network.offline = true;
            patch(store.data, {
                async resetIndexedDB() {
                    expect.step("resetIndexedDB");
                    throw new Error("stop before leaving the page");
                },
            });
            patch(store.dialog, {
                add(component, props) {
                    expect.step(props.title);
                    props.cancel();
                },
            });

            await store.reloadData().catch(() => {});
            expect.verifySteps(["Reload Data"]);
            expect(store.models["pos.order"].get(order.id)).toBe(order);
            expect(order.isSynced).toBe(false);
        });

        const getPaidOrder = async (store) => {
            const order = await getFilledOrder(store);
            order.state = "paid";
            store.models["pos.payment"].create({
                amount: order.priceIncl,
                pos_order_id: order,
                payment_method_id: store.models["pos.payment.method"].find(
                    (m) => m.name === "Cash"
                ),
            });
            return order;
        };
        const reloadAndExport = async (store) => {
            let file;
            patch(store.data, {
                async resetIndexedDB() {
                    throw new Error("stop before leaving the page");
                },
            });
            patch(store.dialog, {
                add(component, props) {
                    props.confirm?.();
                },
            });
            patch(downloadFile, {
                _download(data) {
                    file = JSON.parse(data);
                },
            });
            await expect(store.reloadData()).rejects.toThrow("stop before leaving the page");
            return file;
        };

        test("exports the unsynced paid orders before reloading", async () => {
            const store = await setupPosEnv();
            const order = await getPaidOrder(store);
            store.data.network.offline = true;
            // Hoot stubs the IndexedDB layer, use the real synchronization
            patch(store.data, {
                synchronizeLocalDataInIndexedDB() {
                    return this._synchronizeLocalDataInIndexedDB();
                },
            });

            const file = await reloadAndExport(store);
            expect(file["pos.order"].map((o) => o.uuid)).toEqual([order.uuid]);
            expect(file["pos.order.line"].length).toBe(2);
            expect(file["pos.payment"].length).toBe(1);
        });

        test("exports the unsynced paid orders when IndexedDB fails", async () => {
            const store = await setupPosEnv();
            const order = await getPaidOrder(store);
            store.data.network.offline = true;
            patch(store.data, {
                synchronizeLocalDataInIndexedDB() {
                    return this._synchronizeLocalDataInIndexedDB();
                },
            });
            patch(store.data.indexedDB, {
                async create() {
                    return false;
                },
            });

            const file = await reloadAndExport(store);
            expect(file["pos.order"].map((o) => o.uuid)).toEqual([order.uuid]);
            expect(file["pos.order.line"].length).toBe(2);
            expect(file["pos.payment"].length).toBe(1);
        });

        test("an empty paid order does not block the reload", async () => {
            const store = await setupPosEnv();
            const order = store.addNewOrder();
            order.state = "paid";
            patch(store.data, {
                async resetIndexedDB() {
                    expect.step("resetIndexedDB");
                    throw new Error("stop before leaving the page");
                },
            });

            await expect(store.reloadData()).rejects.toThrow("stop before leaving the page");
            expect.verifySteps(["resetIndexedDB"]);
        });

        test("syncs a paid order before wiping local data", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            order.state = "paid";
            patch(store.data, {
                async resetIndexedDB() {
                    expect.step(`resetIndexedDB, synced: ${order.isSynced}`);
                    throw new Error("stop before leaving the page");
                },
            });

            await expect(store.reloadData()).rejects.toThrow("stop before leaving the page");
            expect.verifySteps(["resetIndexedDB, synced: true"]);
        });
    });

    describe("clickSaveOrder", () => {
        for (const iface_printbill of [true, false]) {
            test(`prints the bill of the saved order: ${iface_printbill}`, async () => {
                const store = await setupPosEnv();
                const order = await getFilledOrder(store);
                store.config.iface_printbill = iface_printbill;
                patch(store, { syncAllOrders() {} });
                patch(store.ticketPrinter, {
                    async printOrderReceipt({ order: printedOrder, printBillActionTriggered }) {
                        expect.step(
                            `print ${printedOrder === order} bill ${printBillActionTriggered}`
                        );
                    },
                });

                await store.clickSaveOrder();

                expect(store.getOrder()).not.toBe(order);
                expect.verifySteps(iface_printbill ? ["print true bill true"] : []);
            });
        }
    });

    test("closingSessionNotification does not reload every device at once", async () => {
        const store = await setupPosEnv();
        patch(location, { reload: () => expect.step("reload") });

        await store.closingSessionNotification({
            device_identifier: "other-device",
            session_id: store.session.id,
        });
        await advanceTime(5000);
        expect.verifySteps([]);
        expect(store.session.state).toBe("closed");

        // No next session opened yet, reloading would race to create it
        const sync = { static_records: {}, device_identifier: "other-device", session_id: false };
        await store.deviceSync.collect(sync);
        expect.verifySteps([]);

        // Another device already works on the next session
        await store.deviceSync.collect({ ...sync, session_id: store.session.id + 1 });
        expect.verifySteps(["reload"]);

        // Closing the dialog by any means, even from code like the screen saver, reloads
        store.dialog.closeAll();
        await animationFrame();
        expect.verifySteps(["reload"]);
    });
});

describe("offline queue", () => {
    test("the queued orders are sent again after a reload", async () => {
        const store = await setupPosEnv();
        const queued = await getFilledOrder(store);
        // Retail drafts stay local until payment: not in the queue
        const localDraft = store.addNewOrder();
        await store.addLineToOrder(
            { product_tmpl_id: store.models["product.template"].get(5) },
            localDraft
        );
        const removed = await getFilledOrder(store);
        store.removeOrder(removed, false);

        // Reload: the in-memory queue is gone
        store.pendingOrder.create.clear();
        patchWithCleanup(DevicesSynchronisation.prototype, {
            async readDataFromServer() {
                // pos_restaurant saves the queue here when it merges the orders of a table
                this.pos.savePendingOrders();
            },
        });
        patchWithCleanup(store, { syncAllOrders: async () => {} });
        await store.processServerData();
        await store.afterProcessServerData();

        const toCreate = store.getPendingOrder().orderToCreate;
        expect(toCreate).toInclude(queued);
        expect(toCreate).not.toInclude(localDraft);
        expect(store.pendingOrder.create.has(removed.id)).toBe(false);
    });

    test("a queued order refused at start does not stop the start", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        patchWithCleanup(store, {
            async preSyncAllOrders() {
                throw new Error("fiscal device unreachable");
            },
        });

        expect.errors(1);
        await store.afterProcessServerData();
        await mountPosApp(store);
        await waitFor(".o_error_dialog");

        expect.verifyErrors(["fiscal device unreachable"]);
        expect(store.pendingOrder.create.has(order.id)).toBe(true);
    });

    test("the dirty flag is restored with the UI state, also for records without one", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        const dirtyState = order.serializeState();
        order.unmarkDirty();
        const cleanState = order.serializeState();

        order.restoreState(cleanState);
        expect(order.isDirty()).toBe(false);
        order.restoreState(dirtyState);
        expect(order.isDirty()).toBe(true);
        expect("_dirty" in order.uiState).toBe(false);

        // Known by the server, changed locally
        const customValue = store.models["product.attribute.custom.value"].create({
            id: 9999,
            custom_value: "Engraving",
            pos_order_line_id: order.lines[0],
        });
        expect(customValue.uiState).toBe(undefined);
        customValue.markDirty();
        const storedCustomValue = customValue.serializeForIndexedDB();

        customValue.delete();
        const restoredCustomValue = store.models.loadConnectedData({
            "product.attribute.custom.value": [storedCustomValue],
        })["product.attribute.custom.value"][0];

        expect(restoredCustomValue.isDirty()).toBe(true);
    });

    test("an order failing to sync does not stop the sync of the next ones", async () => {
        const store = await setupPosEnv();
        const first = await getFilledOrder(store);
        const second = await getFilledOrder(store);
        patchWithCleanup(store.deviceSync, { readDataFromServer: async () => ({}) });
        patchWithCleanup(store, {
            async preSyncAllOrders(orders) {
                if (orders[0] === first) {
                    throw new Error("fiscal module unreachable");
                }
                return super.preSyncAllOrders(...arguments);
            },
        });

        await expect(store.syncAllOrders({ orders: [first, second] })).rejects.toThrow(
            "fiscal module unreachable"
        );

        expect(first.isSynced).toBe(false);
        expect(second.isSynced).toBe(true);
    });

    test("a queue that cannot be saved does not stop the order operations", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        await store.syncAllOrders();
        let quotaExceeded = true;
        patchWithCleanup(localStorage, {
            setItem(key) {
                if (quotaExceeded && key === store.getPendingOrdersKey()) {
                    throw new Error("Quota exceeded");
                }
                return super.setItem(...arguments);
            },
        });

        store.data.network.offline = true;
        expect(await store.deleteOrders([order])).toBe(true);

        expect(store.models["pos.order"].get(order.id)).toBe(undefined);
        expect(store.pendingOrder.delete.has(order.id)).toBe(true);
        expect([...store.data.network.failedStorages]).toEqual(["localStorage"]);

        // Writing IndexedDB does not save the queue: the failure stays shown
        await store.data._synchronizeLocalDataInIndexedDB();
        expect([...store.data.network.failedStorages]).toEqual(["localStorage"]);

        quotaExceeded = false;
        store.savePendingOrders();
        expect(store.data.network.failedStorages.size).toBe(0);
    });

    test("a cancellation accepted while the orders are read does not reopen the order", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        await store.syncAllOrders();
        const orderId = order.id;
        store.data.network.offline = true;
        await store.deleteOrders([order]);
        store.data.network.offline = false;
        patchWithCleanup(store.data, {
            async call(model, method) {
                const result = await super.call(...arguments);
                if (method === "read_config_open_orders") {
                    // The order is read as open, then the server accepts its cancellation
                    store.pendingOrder.delete.delete(orderId);
                }
                return result;
            },
        });

        await store.deviceSync.readDataFromServer();

        expect(store.models["pos.order"].get(orderId)).toBe(undefined);
    });

    test("an order the server refuses to cancel is open again", async () => {
        const store = await setupPosEnv();
        const order = await getFilledOrder(store);
        await store.syncAllOrders();
        const orderId = order.id;
        store.data.network.offline = true;
        await store.deleteOrders([order]);
        store.data.network.offline = false;
        onRpc("pos.order", "cancel_order_from_pos", () => {
            throw makeServerError({ message: "Cancellation refused" });
        });
        patchWithCleanup(store.notification, {
            add: (message) => expect.step(message),
        });

        await store.syncAllOrders({ throw: true });

        expect.verifySteps([
            "The server refused to cancel some orders, they are open again: Cancellation refused",
        ]);
        expect(store.pendingOrder.delete.size).toBe(0);
        expect(store.models["pos.order"].get(orderId).state).toBe("draft");
    });
});
