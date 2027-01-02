import { describe, expect, test } from "@odoo/hoot";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import {
    getFilledOrder,
    setupPosEnv,
    waitUntilOrdersSynced,
} from "@point_of_sale/../tests/unit/utils";
import { MockServer, patchWithCleanup } from "@web/../tests/web_test_helpers";

const { DateTime } = luxon;

definePosModels();

describe("restaurant pos_store.js", () => {
    test("restoreOrdersToOriginalTable", async () => {
        const store = await setupPosEnv();
        const table1 = store.models["restaurant.table"].get(1);
        const table2 = store.models["restaurant.table"].get(2);
        const sourceOrder = store.addNewOrder({ table_id: table1 });
        const product = store.models["product.template"].get(5);
        await store.addLineToOrder(
            {
                product_tmpl_id: product,
                qty: 3,
            },
            sourceOrder
        );
        const line = sourceOrder.lines[0];
        sourceOrder.uiState.unmerge = {
            [line.uuid]: {
                table_id: table2.id,
                quantity: 1,
            },
        };
        const newOrder = await store.restoreOrdersToOriginalTable(sourceOrder, table2);
        expect(newOrder.table_id.id).toBe(table2.id);
        expect(newOrder.lines.length).toBe(1);
    });

    test("postSyncAllOrders removes the empty local order merged on the same table", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        const order = store.addNewOrder({ table_id: table });
        await store.addLineToOrder(
            { product_tmpl_id: store.models["product.template"].get(5), qty: 1 },
            order
        );
        // Empty order left by the server merging it in the open order of the table
        const emptyOrder = store.createNewOrder({ table_id: table });
        store.setOrder(emptyOrder);
        await store.syncAllOrders({ orders: [order] });
        expect(order.isSynced).toBe(true);
        expect(Boolean(store.models["pos.order"].getBy("uuid", emptyOrder.uuid))).toBe(false);
        expect(store.getOrder().uuid).toBe(order.uuid);
    });

    test("addNewOrder keeps the table of an order paid from another device", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        const otherTable = store.models["restaurant.table"].get(3);
        const order = store.addNewOrder({ table_id: table });

        // Table order still open: a new order without table is a direct sale
        expect(Boolean(store.addNewOrder().table_id)).toBe(false);

        // Table order paid from another device while displayed: the new order stays on the table
        store.navigate("ProductScreen", { orderUuid: order.uuid });
        order.state = "paid";
        expect(store.addNewOrder().table_id.id).toBe(table.id);

        // An explicit table and refunds are kept as requested
        store.setOrder(order);
        expect(store.addNewOrder({ table_id: otherTable }).table_id.id).toBe(otherTable.id);
        store.setOrder(order);
        expect(Boolean(store.addNewOrder({ is_refund: true }).table_id)).toBe(false);
    });

    test("addNewOrder after a local payment does not reuse the paid table", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        const order = store.addNewOrder({ table_id: table });
        store.navigate("FeedbackScreen", { orderUuid: order.uuid });
        order.state = "paid";

        // e.g. orderDone() creating the next order when the default screen is the register
        expect(Boolean(store.addNewOrder().table_id)).toBe(false);

        // Not a restaurant: never inherits the table
        store.config.module_pos_restaurant = false;
        store.navigate("ProductScreen", { orderUuid: order.uuid });
        expect(Boolean(store.addNewOrder().table_id)).toBe(false);
    });

    test("fireCourse", async () => {
        const store = await setupPosEnv();
        store.addNewOrder();
        const course = store.addCourse();
        store.printCourseTicket = async () => true;
        const result = await store.fireCourse(course);
        expect(course.fired).toBe(true);
        expect(result).toBe(true);
    });

    test("setTable", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        const blankOrder = store.addNewOrder();
        expect(blankOrder.table_id).toBe(undefined);
        await store.setTable(table);
        expect(blankOrder.table_id.id).toBe(table.id);
        expect(store.getOrder().id).toBe(blankOrder.id);
    });

    test("computeTableCount", async () => {
        const store = await setupPosEnv();
        const order1 = store.addNewOrder();
        const table = store.models["restaurant.table"].get(2);
        expect(table.uiState.orderCount).toBe(0);
        order1.table_id = table;
        store.computeTableCount();
        expect(table.uiState.orderCount).toBe(1);
    });

    test("sync dirty order when unsetting table", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        const order = await getFilledOrder(store);
        order.table_id = table;
        expect(store.getPendingOrder().orderToCreate).toHaveLength(1);
        await store.unsetTable();
        await waitUntilOrdersSynced(store);
        expect(store.getPendingOrder().orderToCreate).toHaveLength(0);
        expect(order.isDirty()).toBe(false);
        //Update the order
        order.setInternalNote("Test note");
        expect(order.isDirty()).toBe(true);
        await store.unsetTable();
        await waitUntilOrdersSynced(store);
        expect(order.isDirty()).toBe(false);
        expect(store.getPendingOrder().orderToUpdate).toHaveLength(0);
    });

    test("getOrderChanges", async () => {
        const store = await setupPosEnv();
        const product = store.models["product.product"].get(5);
        product.display_name = "001 TEST";
        await getFilledOrder(store);
        const result = store.getOrderChanges();
        const [line] = Object.values(result.orderlines);
        expect(line.basic_name).toBe("TEST");
    });

    describe("class DevicesSynchronisation", () => {
        test("Synchronization for a filled table has arrived", async () => {
            // If a local order is already create on a table when another device send another order
            // for the same table, we merge the orderlines of the local order with the synced order.
            const store = await setupPosEnv();
            const sync = store.deviceSync;
            const table = store.models["restaurant.table"].get(2);
            const filledOrder = await getFilledOrder(store);
            const product1 = filledOrder.lines[0].product_id;
            const product2 = filledOrder.lines[1].product_id;
            filledOrder.table_id = table;

            expect(table.getOrder()).toBe(filledOrder);
            MockServer.env["pos.order"].create({
                config_id: store.config.id,
                session_id: store.session.id,
                table_id: table.id,
                lines: filledOrder.lines.map((line) => [
                    0,
                    0,
                    {
                        product_id: line.product_id.id,
                        price_unit: line.price_unit,
                        qty: 1,
                    },
                ]),
            });

            await sync.collect({
                static_records: {},
                session_id: 1,
                device_identifier: 0,
                records: {},
            });

            expect(store.models["pos.order"].length).toEqual(1);
            const order = store.models["pos.order"].get(1);
            expect(order.lines).toHaveLength(4);
            expect(table.getOrders()).toHaveLength(1);
            expect(order.lines[0].product_id).toEqual(product1);
            expect(order.lines[1].product_id).toEqual(product2);
            expect(order.lines[2].product_id).toEqual(product1);
            expect(order.lines[3].product_id).toEqual(product2);
            expect(order.lines[0].qty).toEqual(1);
            expect(order.lines[1].qty).toEqual(1);
            expect(order.lines[2].qty).toEqual(3);
            expect(order.lines[3].qty).toEqual(2);
            expect(order.lines[0].id).toBeOfType("number");
            expect(order.lines[1].id).toBeOfType("number");
            expect(order.lines[2].id).toBeOfType("string");
            expect(order.lines[3].id).toBeOfType("string");
            await store.syncAllOrders();
            expect(order.lines[0].id).toBeOfType("number");
            expect(order.lines[1].id).toBeOfType("number");
            expect(order.lines[2].id).toBeOfType("number");
            expect(order.lines[3].id).toBeOfType("number");
        });

        test("Orders must be downloaded by opening a table.", async () => {
            const store = await setupPosEnv();
            const filledOrder = await getFilledOrder(store);
            const table = store.models["restaurant.table"].get(2);
            MockServer.env["pos.order"].create({
                config_id: store.config.id,
                session_id: store.session.id,
                table_id: table.id,
                lines: filledOrder.lines.map((line) => [
                    0,
                    0,
                    {
                        product_id: line.product_id.id,
                        price_unit: line.price_unit,
                        qty: 1,
                    },
                ]),
            });

            // This function is called by setTable in pos_store, but it is not awaited.
            // So we need to await it here to ensure the test runs correctly.
            await store.deviceSync.readDataFromServer();
            expect(table.getOrder().id).toEqual(1);
        });

        test("Orders updated from another device must be synchronized directly.", async () => {
            const store = await setupPosEnv();
            const filledOrder = await getFilledOrder(store);
            const table = store.models["restaurant.table"].get(2);
            filledOrder.table_id = table;
            await store.syncAllOrders();

            expect(filledOrder.id).toBeOfType("number");
            expect(filledOrder.lines).toHaveLength(2);
            expect(filledOrder.table_id).toBe(table);
            MockServer.env["pos.order"].write([filledOrder.id], {
                lines: filledOrder.lines.map((line) => [
                    0,
                    0,
                    {
                        product_id: line.product_id.id,
                        price_unit: line.price_unit,
                        qty: 40,
                    },
                ]),
            });

            await store.deviceSync.readDataFromServer();
            expect(filledOrder.lines).toHaveLength(4);
            expect(filledOrder.lines[2].qty).toEqual(40);
            expect(filledOrder.lines[3].qty).toEqual(40);
            expect(filledOrder.lines[2].id).toBeOfType("number");
            expect(filledOrder.lines[3].id).toBeOfType("number");
        });

        test("Data from other devices overrides local data", async () => {
            const store = await setupPosEnv();
            const filledOrder = await getFilledOrder(store);
            const table = store.models["restaurant.table"].get(2);
            filledOrder.table_id = table;
            filledOrder.internal_note = "Hey give me a discount!";
            await store.syncAllOrders();

            expect(filledOrder.id).toBeOfType("number");
            expect(filledOrder.internal_note).toEqual("Hey give me a discount!");

            filledOrder.internal_note = "Hey give me a discount! But not too much!";
            MockServer.env["pos.order"].write([filledOrder.id], {
                internal_note: "Hey give me a discount!",
            });

            await store.deviceSync.readDataFromServer();
            expect(filledOrder.internal_note).toEqual("Hey give me a discount!");
        });

        test("There should only be one order per table.", async () => {
            const store = await setupPosEnv();
            const table = store.models["restaurant.table"].get(2);
            const date = DateTime.now().toFormat("yyyy-MM-dd HH:mm:ss");
            const filledOrder = await getFilledOrder(store);
            filledOrder.table_id = table;
            await store.syncAllOrders();

            let id = 1;
            let lineId = 1;
            const createOrderForTable = async () => {
                const orderId = `${id++}_string`;
                const lines = [
                    {
                        id: `${lineId++}_string`,
                        order_id: orderId,
                        product_id: 5,
                        qty: 1,
                        write_date: date,
                    },
                    {
                        id: `${lineId++}_string`,
                        order_id: orderId,
                        product_id: 6,
                        qty: 1,
                        write_date: date,
                    },
                ];
                const order = [
                    {
                        id: orderId,
                        lines: lines.map((line) => line.id),
                        write_date: date,
                        table_id: table.id,
                        pos_reference: "000-0-000000",
                        session_id: store.session.id,
                        config_id: store.config.id,
                    },
                ];
                const newData = {
                    "pos.order": order,
                    "pos.order.line": lines,
                };

                await store.deviceSync.processDynamicRecords(newData);
            };

            for (let i = 0; i < 8; i++) {
                await createOrderForTable();
                expect(table.getOrders()).toHaveLength(1);
                expect(table.getOrder().id).toBeOfType("number");
                expect(table.getOrder().lines).toHaveLength(4 + i * 2);
            }

            expect(store.models["pos.order"].length).toEqual(1);
        });
    });

    describe("categoryCount", () => {
        test("Normal flow", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            order.lines[0].note = '[{"text":"Test Note","colorIndex":0}]';
            order.lines[1].note =
                '[{"text":"Test 1","colorIndex":0},{"text":"Test 2","colorIndex":0}]';
            order.general_customer_note = '[{"text":"General Note","colorIndex":0}]';
            const changes = store.categoryCount;
            expect(changes).toEqual([
                { count: 3, name: "Category 1" },
                { count: 2, name: "Category 2" },
                { count: 1, name: "Message" },
            ]);
        });

        test("Unselected order", async () => {
            const store = await setupPosEnv();
            const order = await getFilledOrder(store);
            order.general_customer_note = '[{"text":"General Note","colorIndex":0}]';
            store.selectedOrderUuid = null;
            // without a selected order, `categoryCount` throws
            expect(() => store.categoryCount).toThrow();
            // explicitly specify the order to compute the changes for
            const changes = store.getCategoryCount(order);
            expect(changes).toEqual([
                { count: 3, name: "Category 1" },
                { count: 2, name: "Category 2" },
                { count: 1, name: "Message" },
            ]);
        });
    });

    test("getDefaultSearchDetails", async () => {
        const store = await setupPosEnv();
        const result = store.getDefaultSearchDetails();
        expect(result).toEqual({
            fieldName: "REFERENCE",
            searchTerm: "",
        });
    });

    test("findTable", async () => {
        const store = await setupPosEnv();
        const table1 = store.models["restaurant.table"].get(2);
        const floor = store.models["restaurant.floor"].get(2);
        store.currentFloor = floor;
        const result = store.findTable("1");
        expect(result.id).toBe(table1.id);
    });

    test("searchOrder", async () => {
        const store = await setupPosEnv();
        const floor = store.models["restaurant.floor"].get(2);
        store.currentFloor = floor;
        const found = store.searchOrder("2");
        expect(found).toBe(true);
        const notFound = store.searchOrder("999");
        expect(notFound).toBe(false);
    });

    test("getTableOrders", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        store.addNewOrder({ table_id: table });
        const orders = store.getTableOrders(table.id);
        expect(orders.length).toBe(1);
    });

    test("getActiveOrdersOnTable", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        store.addNewOrder({ table_id: table });
        store.addNewOrder({ table_id: table });
        const orders = await store.getActiveOrdersOnTable(table);
        expect(orders.length).toBe(2);
    });

    test("prepareOrderTransfer", async () => {
        const store = await setupPosEnv();
        const tableSrc = store.models["restaurant.table"].get(1);
        const tableDst = store.models["restaurant.table"].get(2);
        const order = store.addNewOrder({ table_id: tableSrc });
        store.alert = {
            dismiss: () => {},
        };
        const result = await store.prepareOrderTransfer(order, tableDst);
        expect(result).toBe(false);
        expect(order.table_id).toBe(tableDst);
        expect(store.getOrder()).toBe(order);
    });

    test("transferOrder", async () => {
        const store = await setupPosEnv();
        const date = DateTime.now();
        const tableSrc = store.models["restaurant.table"].get(1);
        const tableDst = store.models["restaurant.table"].get(2);
        const sourceOrder = store.addNewOrder({
            table_id: tableSrc,
            write_date: date,
            create_date: date,
        });
        const product1 = store.models["product.template"].get(5);
        await store.addLineToOrder(
            {
                product_tmpl_id: product1,
                qty: 2,
                write_date: date,
                create_date: date,
            },
            sourceOrder
        );
        const order = store.addNewOrder({
            table_id: tableDst,
            write_date: date,
            create_date: date,
        });
        await store.transferOrder(sourceOrder.uuid, tableDst);
        expect(sourceOrder.lines.length).toBe(0);
        expect(order.lines.length).toBe(1);
        expect(order.table_id.id).toBe(tableDst.id);
    });

    test("mergeOrders merges lines and courses", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const table1 = models["restaurant.table"].get(2);
        const table2 = models["restaurant.table"].get(3);
        const order1 = store.addNewOrder({ table_id: table1 });
        const course1 = store.addCourse();
        const product1 = models["product.template"].get(5);
        const line1 = await store.addLineToOrder({ product_tmpl_id: product1, qty: 1 }, order1);
        line1.course_id = course1;
        course1.line_ids = [line1];
        const order2 = store.addNewOrder({ table_id: table2 });
        const course2 = store.addCourse();
        const product2 = models["product.template"].get(6);
        const line2 = await store.addLineToOrder({ product_tmpl_id: product2, qty: 2 }, order2);
        line2.course_id = course2;
        course2.line_ids = [line2];
        order1.last_order_preparation_change.lines[line1.preparationKey] = {
            uuid: line1.uuid,
            product_id: product1.id,
            name: "Starter 1",
            quantity: 1,
        };
        order2.last_order_preparation_change.lines[line2.preparationKey] = {
            uuid: line2.uuid,
            product_id: product2.id,
            name: "Starter 2",
            quantity: 2,
        };
        const table1InternalNote = '[{"text":"Table 1 kitchen note","colorIndex":0}]';
        const table2InternalNote = '[{"text":"Table 2 kitchen note","colorIndex":0}]';
        order1.pushLastPrints({
            new: [{ product_id: 99, name: "Drink 1", quantity: 1 }],
            cancelled: [],
            noteUpdate: [],
        });
        order1.pushLastPrints({
            new: [],
            cancelled: [{ product_id: product1.id, name: "Starter 1", quantity: 1 }],
            noteUpdate: [],
            internal_note: table1InternalNote,
        });
        order2.pushLastPrints({
            new: [{ product_id: 100, name: "Drink 2", quantity: 1 }],
            cancelled: [],
            noteUpdate: [],
        });
        order2.pushLastPrints({
            new: [{ product_id: product2.id, name: "Starter 2", quantity: 2 }],
            cancelled: [],
            noteUpdate: [],
            internal_note: table2InternalNote,
        });
        await store.mergeOrders(order1, order2);
        expect(order2.lines.length).toBe(2);
        expect(order1.lines.length).toBe(0);
        expect(order1.table_id).toBe(undefined);
        expect(order2.table_id.id).toBe(table2.id);
        expect(order2.course_ids.length).toBe(1);
        expect(line2.course_id.id).toBe(course2.id);
        const lastPrint = order2.lastPrints.at(-1);
        expect(lastPrint).not.toBe(undefined);
        expect(lastPrint.new.length).toBe(1);
        expect(lastPrint.new[0].product_id).toBe(product2.id);
        expect(lastPrint.cancelled.length).toBe(1);
        expect(lastPrint.cancelled[0].product_id).toBe(product1.id);
        expect(lastPrint.internal_note).toBe(table2InternalNote);
    });

    test("mergeOrders sums guest counts", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const table1 = models["restaurant.table"].get(2);
        const table2 = models["restaurant.table"].get(3);
        const order1 = store.addNewOrder({ table_id: table1 });
        order1.setCustomerCount(3);
        const order2 = store.addNewOrder({ table_id: table2 });
        order2.setCustomerCount(5);
        await store.mergeOrders(order1, order2);
        expect(order2.getCustomerCount()).toBe(8);
    });

    test("unlinking tables restores lines in their own order's courses", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        store.config.use_course_allocation = true;
        const table1 = models["restaurant.table"].get(2);
        const table2 = models["restaurant.table"].get(3);
        const addProduct = async (order, productId) => {
            store.setOrder(order);
            const product = models["product.template"].get(productId);
            const allocation = store.autoCourseAllocation(product);
            const line = await store.addLineToCurrentOrder({ product_tmpl_id: product });
            store.cleanAutoCourseAllocation(line, allocation);
        };
        const order1 = store.addNewOrder({ table_id: table1 });
        await addProduct(order1, 6);
        await addProduct(order1, 5);
        const order2 = store.addNewOrder({ table_id: table2 });
        await addProduct(order2, 6);

        const linkedOrder = await store.mergeTableOrders(order1.uuid, table2);
        const restoredOrder = await store.restoreOrdersToOriginalTable(linkedOrder, table1);

        expect(restoredOrder.lines).toHaveLength(2);
        for (const line of restoredOrder.lines) {
            expect(restoredOrder.course_ids).toInclude(line.course_id);
        }
        expect(linkedOrder.lines).toHaveLength(1);
        expect(linkedOrder.courses.flatMap((course) => course.lines)).toEqual(linkedOrder.lines);
    });

    test("unlinking tables restores course names and drops emptied courses", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        store.config.use_course_allocation = true;
        const table1 = models["restaurant.table"].get(2);
        const table2 = models["restaurant.table"].get(3);
        const addProduct = async (order, productId) => {
            store.setOrder(order);
            const product = models["product.template"].get(productId);
            const allocation = store.autoCourseAllocation(product);
            const line = await store.addLineToCurrentOrder({ product_tmpl_id: product });
            store.cleanAutoCourseAllocation(line, allocation);
        };
        const order1 = store.addNewOrder({ table_id: table1 });
        await addProduct(order1, 6);
        await addProduct(order1, 5);
        const order2 = store.addNewOrder({ table_id: table2 });
        await addProduct(order2, 6);

        const linkedOrder = await store.mergeTableOrders(order1.uuid, table2);
        expect(linkedOrder.courses).toHaveLength(2);
        const restoredOrder = await store.restoreOrdersToOriginalTable(linkedOrder, table1);

        expect(linkedOrder.courses.map((course) => course.name)).toEqual(["Default Course 2"]);
        expect(restoredOrder.courses.map((course) => course.name)).toEqual([
            "Default Course 1",
            "Default Course 2",
        ]);

        // Automatic allocation finds the restored course again
        await addProduct(restoredOrder, 6);
        expect(restoredOrder.courses).toHaveLength(2);
        expect(restoredOrder.lines).toHaveLength(2);
    });

    test("linking tables merges courses matching their backend course", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        store.config.use_course_allocation = true;
        const table1 = models["restaurant.table"].get(2);
        const table2 = models["restaurant.table"].get(3);
        const addProduct = async (order, productId) => {
            store.setOrder(order);
            const product = models["product.template"].get(productId);
            const allocation = store.autoCourseAllocation(product);
            const line = await store.addLineToCurrentOrder({ product_tmpl_id: product });
            store.cleanAutoCourseAllocation(line, allocation);
        };
        // Product 5 belongs to "Default Course 1", product 6 to "Default Course 2".
        // Each course gets the next index of its own order, so the indexes differ.
        const order1 = store.addNewOrder({ table_id: table1 });
        await addProduct(order1, 5);
        await addProduct(order1, 6);
        const order2 = store.addNewOrder({ table_id: table2 });
        await addProduct(order2, 6);

        const linkedOrder = await store.mergeTableOrders(order1.uuid, table2);

        // Both product 6 lines end up in the same course, so they are merged into one
        const productsByCourse = linkedOrder.courses.map((course) => [
            course.name,
            course.lines.map((line) => [line.product_id.product_tmpl_id.id, line.qty]),
        ]);
        expect(productsByCourse).toEqual([
            ["Default Course 1", [[5, 1]]],
            ["Default Course 2", [[6, 2]]],
        ]);
    });

    test("mergeOrders keeps kitchen sent quantities when merging identical products", async () => {
        const store = await setupPosEnv();
        const table6 = store.models["restaurant.table"].get(2);
        const table7 = store.models["restaurant.table"].get(3);
        const product = store.models["product.template"].get(5);
        const destOrder = store.addNewOrder({ table_id: table6 });
        await store.addLineToOrder({ product_tmpl_id: product, qty: 2 }, destOrder);
        destOrder.updateLastOrderChange();
        const sourceOrder = store.addNewOrder({ table_id: table7 });
        await store.addLineToOrder({ product_tmpl_id: product, qty: 3 }, sourceOrder);
        sourceOrder.updateLastOrderChange();
        await store.mergeOrders(sourceOrder, destOrder);
        expect(destOrder.lines.length).toBe(1);
        expect(destOrder.lines[0].qty).toBe(5);
        expect(
            destOrder.last_order_preparation_change.lines[destOrder.lines[0].uuid].quantity
        ).toBe(5);
        expect(store.getOrderChanges(destOrder).nbrOfChanges).toBe(0);
    });

    test("mergeOrders reprices moved lines with the destination pricelist", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        const product = models["product.template"].get(5);
        const destOrder = store.addNewOrder({ table_id: models["restaurant.table"].get(2) });
        destOrder.setPricelist(models["product.pricelist"].get(1)); // fixed price 3
        const sourceOrder = store.addNewOrder({ table_id: models["restaurant.table"].get(3) });
        sourceOrder.setPricelist(models["product.pricelist"].get(3)); // 90% discount
        await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, sourceOrder);
        const manualLine = await store.addLineToOrder(
            { product_tmpl_id: models["product.template"].get(6), qty: 1 },
            sourceOrder
        );
        manualLine.price_type = "manual";
        manualLine.setUnitPrice(42);
        expect(sourceOrder.lines[0].price_unit).toBe(10);

        await store.mergeOrders(sourceOrder, destOrder);
        const [line, mergedManualLine] = destOrder.lines;
        expect(line.price_unit).toBe(3);
        expect(mergedManualLine.price_unit).toBe(42);
    });

    test("getCustomerCount", async () => {
        const store = await setupPosEnv();
        const table = store.models["restaurant.table"].get(2);
        store.addNewOrder({ table_id: table }).setCustomerCount(3);
        store.addNewOrder({ table_id: table }).setCustomerCount(6);
        const count = store.getCustomerCount(table.id);
        expect(count).toBe(9);
    });

    test("firstPage", async () => {
        const store = await setupPosEnv();
        expect(store.firstPage.page).toBe("LoginScreen");
    });

    describe("addCourse", () => {
        test("creates first course and selects it", async () => {
            const store = await setupPosEnv();
            const order = store.addNewOrder();
            const course = store.addCourse();
            expect(course.order_id).toBe(order);
            expect(order.getSelectedCourse()).toBe(course);
        });

        test("creates second course and assigns existing lines to first", async () => {
            const store = await setupPosEnv();
            const order = store.addNewOrder();
            const product = store.models["product.template"].get(5);
            await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order);
            const course1 = store.addCourse();
            const course2 = order.getSelectedCourse();
            expect(order.course_ids.length).toBe(2);
            expect(course1).not.toBe(course2);
            expect(order.lines[0].course_id).toBe(course1);
            expect(order.getOrderlines().length).toBe(1);
        });

        test("do not create second course if use_course_allocation", async () => {
            const store = await setupPosEnv();
            store.config.use_course_allocation = true;

            const order = store.addNewOrder();
            const product = store.models["product.template"].get(5);
            await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order);
            const course = store.addCourse();
            expect(order.course_ids.length).toBe(1);
            expect(course.order_id).toBe(order);
            expect(order.getSelectedCourse()).toBe(course);
            expect(order.getOrderlines().length).toBe(1);
        });
    });

    test("a popstate keeps the selected course of the current order", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder({ table_id: store.models["restaurant.table"].get(2) });
        store.navigate("ProductScreen", { orderUuid: order.uuid });
        store.addCourse();
        store.addCourse();
        expect(order.getSelectedCourse().name).toBe("Course 2");

        // On mobile, closing a popup goes back in the history (popstate)
        await store.router.popStateCallback();

        expect(order.getSelectedCourse().name).toBe("Course 2");
    });

    test("preparation receipt prints courses in their sequence order", async () => {
        const store = await setupPosEnv();
        const models = store.models;
        store.config.use_course_allocation = true;
        const order = store.addNewOrder({ table_id: models["restaurant.table"].get(2) });
        // Product 6 belongs to "Default Course 2", product 5 to "Default Course 1":
        // the second course is created first, so it gets the lowest course index.
        for (const productId of [6, 5]) {
            const product = models["product.template"].get(productId);
            const allocation = store.autoCourseAllocation(product);
            const line = await store.addLineToCurrentOrder({ product_tmpl_id: product });
            store.cleanAutoCourseAllocation(line, allocation);
        }
        const courseNames = ["Default Course 1", "Default Course 2"];
        expect(order.courses.map((course) => course.name)).toEqual(courseNames);

        const categoryIds = new Set(models["pos.category"].getAll().map((c) => c.id));
        const generator = store.ticketPrinter.getGenerator({ models, order });
        const [receipt] = generator.generatePreparationData(categoryIds, {});
        expect(receipt.changes.groupedData.map((group) => group.name)).toEqual(courseNames);
    });

    test("preparation receipt order_label", async () => {
        const store = await setupPosEnv();
        const pos_categories = store.models["pos.category"].getAll().map((c) => c.id);

        const order = await getFilledOrder(store);
        const partner = store.models["res.partner"].get(3);
        order.setPartner(partner);
        expect(order.floating_order_name).toBe(partner.name);

        const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
        const orderChange = generator.generatePreparationData(new Set([...pos_categories]), {});
        expect(orderChange[0].extra_data.order_label).toBe(partner.name);
        expect(orderChange[0].extra_data.table_name).toBeEmpty();
        expect(orderChange[0].extra_data.floor_name).toBeEmpty();

        const table = store.models["restaurant.table"].get(2);
        const tableOrder = await getFilledOrder(store, { table_id: table });
        tableOrder.setPartner(partner);
        expect(tableOrder.floating_order_name).not.toBe(partner.name);

        const tableGenerator = store.ticketPrinter.getGenerator({
            models: store.models,
            order: tableOrder,
        });
        const tableOrderChange = tableGenerator.generatePreparationData(
            new Set([...pos_categories]),
            {}
        );
        expect(tableOrderChange[0].extra_data.order_label).toBe(false);
        expect(tableOrderChange[0].extra_data.table_name).toBe(table.table_number);
        expect(tableOrderChange[0].extra_data.floor_name).toBe(table.floor_id.name);
    });

    test("name entered for a name-required preset shows as the prep ticket order_label", async () => {
        const store = await setupPosEnv();
        const pos_categories = store.models["pos.category"].getAll().map((c) => c.id);
        const preset = store.models["pos.preset"].get(3); // "Name Required Preset", identification: "name"

        const order = await getFilledOrder(store);
        order.setPreset(preset);
        expect(order.floating_order_name).toBeEmpty();

        patchWithCleanup(store.dialog, {
            add(component, props) {
                props.getPayload("Mitchell");
            },
        });
        await store.handleSelectNamePreset(order);
        expect(order.floating_order_name).toBe("Mitchell");

        const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
        const orderChange = generator.generatePreparationData(new Set([...pos_categories]), {});
        expect(orderChange[0].extra_data.order_label).toBe("Mitchell");
    });

    test("order synced from a trusted config updates its session_id to the current session", async () => {
        const store = await setupPosEnv();
        const currentSession = store.session;
        store.config.module_pos_restaurant = false;

        const otherConfigId = MockServer.env["pos.config"].create({});
        const otherSessionId = MockServer.env["pos.session"].create({
            config_id: otherConfigId.id,
        });
        const otherSession = MockServer.env["pos.session"].browse(otherSessionId);

        // Simulate Config A already knowing about Config B's session
        // (as happens via notify_synchronisation for trusted configs)
        store.deviceSync.processStaticRecords({ "pos.session": otherSession });

        const orderId = MockServer.env["pos.order"].create({
            session_id: otherSessionId,
            config_id: otherConfigId,
            lines: [],
        });
        await store.deviceSync.readDataFromServer();
        const order = store.models["pos.order"].get(orderId);
        expect(order.session_id.id).toBe(currentSession.id);
    });

    test("setTipOnOrder adds the tip to a course of a non-selected order", async () => {
        const store = await setupPosEnv();
        const [table1, table2] = store.models["restaurant.table"].getAll();
        const order = await getFilledOrder(store, { table_id: table1 });
        store.addCourse();
        const course = order.getSelectedCourse();
        await getFilledOrder(store, { table_id: table2 });
        expect(store.getOrder().uuid).not.toBe(order.uuid);

        const tipLine = await store.setTipOnOrder(order, 2);
        expect(tipLine.order_id.uuid).toBe(order.uuid);
        expect(tipLine.course_id?.uuid).toBe(course.uuid);
    });
});
