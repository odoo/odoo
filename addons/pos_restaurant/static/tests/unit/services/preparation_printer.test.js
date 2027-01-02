import { expect, test, waitUntil } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import {
    getFilledOrder,
    setupPosEnv,
    setupAndMountPosApp,
} from "@point_of_sale/../tests/unit/utils";
import { patch } from "@web/core/utils/patch";
import { BasePrinter } from "@point_of_sale/app/utils/printer/base_printer";
import { EpsonPrinter } from "@point_of_sale/app/utils/printer/epson_printer";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";
const Utils = { ...PosUiUtils, ...ResUiUtils };

definePosModels();

function buildChangeLine({
    uuid,
    product,
    quantity = 1,
    isCombo = false,
    comboParentUuid = undefined,
    name = product.display_name,
}) {
    return {
        uuid,
        product_id: product.id,
        name,
        basic_name: name,
        display_name: name,
        quantity,
        note: "",
        customer_note: "",
        attribute_value_names: [],
        pos_categ_id: product.pos_categ_ids[0]?.id ?? 0,
        pos_categ_sequence: product.pos_categ_ids[0]?.sequence ?? 0,
        pack_lot_lines: [],
        group: undefined,
        isCombo,
        combo_parent_uuid: comboParentUuid,
    };
}

test("preparation data includes table and customer note", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const table = store.models["restaurant.table"].get(2);
    const allCategoryIds = new Set(store.models["pos.category"].map((c) => c.id));
    order.table_id = table;
    order.setCustomerCount(5);
    order.lines[0].setCustomerNote("Updated customer note - orderline");

    const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
    const receipts = generator.generatePreparationData(allCategoryIds, {});

    expect(receipts.length).toBe(1);
    expect(receipts[0].extra_data.table_name).toBe(table.table_number);
    expect(receipts[0].extra_data.time).toBeOfType("string");
    expect(receipts[0].changes.title).toBe("NEW");
    expect(receipts[0].changes.data[0].customer_note).toBe("Updated customer note - orderline");
});

test("note update title is generated", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const allCategoryIds = new Set(store.models["pos.category"].map((c) => c.id));

    const line = order.lines[0];
    const manualOrderChange = {
        addedQuantity: [],
        removedQuantity: [],
        noteUpdate: [
            {
                ...buildChangeLine({
                    uuid: line.uuid,
                    product: line.product_id,
                    quantity: line.qty,
                    name: line.product_id.display_name,
                }),
                customer_note: "Updated customer note - orderline",
            },
        ],
    };

    const generator = store.ticketPrinter.getGenerator({ models: store.models, order });
    const receipts = generator.generatePreparationData(allCategoryIds, {
        orderChange: manualOrderChange,
    });

    expect(receipts).toHaveLength(1);
    expect(receipts[0].changes.title).toBe("NOTE UPDATE");
    expect(receipts[0].changes.data).toHaveLength(1);
    expect(receipts[0].changes.data[0].customer_note).toBe("Updated customer note - orderline");
});

test("only printers with matching categories are used", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);

    const category1 = store.models["pos.category"].get(1);
    const category2 = store.models["pos.category"].get(2);

    const printer1 = store.models["pos.printer"].create({
        name: "Printer 1",
        printer_type: "epson_epos",
        product_categories_ids: [category1],
    });
    const printer2 = store.models["pos.printer"].create({
        name: "Printer 2",
        printer_type: "epson_epos",
        product_categories_ids: [category2],
    });

    printer1._instance = new BasePrinter({ printer: printer1 });
    printer2._instance = new BasePrinter({ printer: printer2 });

    let printedBy = [];
    store.ticketPrinter.generateIframe = async () => ({
        contentWindow: {},
        contentDocument: {},
    });
    store.ticketPrinter.generateImage = async () => "mock-image";
    store.ticketPrinter.print = async ({ printer }) => {
        printedBy.push(printer.name);
        return { successful: true };
    };
    store.ticketPrinter.showPrinterErrorDialog = () => {};
    store.ticketPrinter.setIframeSizeFromPrinter = () => {};

    // Both printers print when order has lines matching both categories
    let result = await store.ticketPrinter.printOrderChanges({
        order,
        printers: [printer1, printer2],
    });
    expect(result).toBe(true);
    expect(printedBy.sort()).toEqual(["Printer 1", "Printer 2"]);

    // Only matching printer prints when order has lines for one category
    order.lines[1].delete();
    printedBy = [];
    result = await store.ticketPrinter.printOrderChanges({
        order,
        printers: [printer1, printer2],
    });
    expect(result).toBe(true);
    expect(printedBy).toEqual(["Printer 1"]);
});

test("check only matching categories product data printed and reprinted", async () => {
    // The preparation printers are configured to accept products with different categories.
    // This test ensures that the printer selection and reprint flow respect category filtering.
    const store = await setupAndMountPosApp();
    const printer = store.models["pos.printer"].create({
        name: "Preparation Printer",
        product_categories_ids: [4],
        printer_type: "epson_epos",
        use_type: "preparation",
    });
    Object.assign(store.config, {
        preparation_printer_ids: [1, printer.id],
    });
    await store.ticketPrinter.initPrinters();
    let printedData = [];
    const generateIframeFun = store.ticketPrinter.generateIframe;
    patch(store.ticketPrinter, {
        async generateIframe(...args) {
            const data = args[1];
            // Capture the generated preparation payload so the assertions validate the filtered
            // products independently from the printer UI rendering itself.
            printedData.push(
                data.changes.data.map((line) => ({
                    basic_name: line.basic_name,
                    quantity: line.quantity,
                }))
            );
            return await generateIframeFun(...args);
        },
        print() {
            return { successful: true };
        },
    });
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Steel desk");
    await Utils.clickOrderButton();
    await animationFrame();
    await Utils.clickPlanButton();
    // Printed for preparation printer with id 1 which contains same category as Steel desk
    expect(printedData).toHaveLength(1);
    expect(printedData[0]).toHaveLength(1);
    expect(printedData[0][0]).toMatchObject({
        basic_name: "Steel desk",
        quantity: 1,
    });
    printedData = [];
    await advanceTime(300);
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("Bacon burger");
    await Utils.clickOrderButton();
    await animationFrame();
    await Utils.clickPlanButton();
    // Printed for preparation printer with id 5 which contains same category as bacon burger
    expect(printedData).toHaveLength(1);
    expect(printedData[0]).toHaveLength(1);
    expect(printedData[0][0]).toMatchObject({
        basic_name: "Bacon burger",
        quantity: 1,
    });
    printedData = [];
    await advanceTime(300);
    await Utils.clickTable("1");
    await Utils.checkNoOrderButton();
    if (store.ui.isSmall()) {
        await Utils.clickBackButton();
    }
    await Utils.clickReprintButton();
    await waitUntil(() => printedData.length === 2);
    // Reprint both the order lines separately because of different categories
    expect(printedData).toHaveLength(2);
    expect(printedData[0]).toHaveLength(1);
    expect(printedData[0][0]).toMatchObject({
        basic_name: "Steel desk",
        quantity: 1,
    });
    expect(printedData[1]).toHaveLength(1);
    expect(printedData[1][0]).toMatchObject({
        basic_name: "Bacon burger",
        quantity: 1,
    });
});

test("preparation printers print in parallel, each printer in order", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const kitchen = store.models["pos.printer"].create({
        name: "Kitchen",
        printer_type: "epson_epos",
        product_categories_ids: [store.models["pos.category"].get(1)],
    });
    kitchen.is_split_per_product = true; // 3 tickets: one per product unit
    const bar = store.models["pos.printer"].create({
        name: "Bar",
        printer_type: "epson_epos",
        product_categories_ids: [store.models["pos.category"].get(2)],
    });
    kitchen._instance = new BasePrinter({ printer: kitchen });
    bar._instance = new BasePrinter({ printer: bar });

    // Prints hang until finishPrints() is called
    const { promise: printsDone, resolve: finishPrints } = Promise.withResolvers();
    const printedBy = [];
    store.ticketPrinter.generateIframe = async () => ({});
    store.ticketPrinter.setIframeSizeFromPrinter = () => {};
    store.ticketPrinter.generateImage = async () => "image";
    store.ticketPrinter.print = async ({ printer }) => {
        printedBy.push(printer.name);
        await printsDone;
        return { successful: true };
    };

    const printing = store.ticketPrinter.printOrderChanges({ order, printers: [kitchen, bar] });
    // Bar doesn't wait for Kitchen; Kitchen waits for its 1st ticket before sending the next
    await waitUntil(() => printedBy.length === 2);
    expect(printedBy).toEqual(["Kitchen", "Bar"]);

    finishPrints();
    await printing;
    expect(printedBy).toEqual(["Kitchen", "Bar", "Kitchen", "Kitchen"]);
});

test("identical preparation tickets are rendered once", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const createPrinter = (name) =>
        store.models["pos.printer"].create({
            name,
            printer_type: "epson_epos",
            product_categories_ids: [store.models["pos.category"].get(1)],
        });
    const kitchen = createPrinter("Kitchen");
    const bar = createPrinter("Bar");
    const smallKitchen = createPrinter("Small Kitchen");
    smallKitchen.paper_size = 58; // same ticket, but a different image size
    for (const printer of [kitchen, bar, smallKitchen]) {
        printer._instance = new BasePrinter({ printer });
    }

    let renderCount = 0;
    const printedBy = [];
    store.ticketPrinter.generateIframe = async () => ({});
    store.ticketPrinter.setIframeSizeFromPrinter = () => {};
    store.ticketPrinter.generateImage = async () => `image ${++renderCount}`;
    store.ticketPrinter.print = async ({ printer, image }) => {
        printedBy.push([printer.name, image]);
        return { successful: true };
    };

    await store.ticketPrinter.printOrderChanges({ order, printers: [kitchen, bar, smallKitchen] });
    expect(printedBy).toEqual([
        ["Kitchen", "image 1"],
        ["Bar", "image 1"],
        ["Small Kitchen", "image 2"],
    ]);
});

/**
 * Mocks one physical printer device shared by the given printers: records who printed, in
 * which order, and the highest number of jobs the device received at the same time.
 */
function mockPrinterDevice(printers) {
    const device = { printedBy: [], inFlight: 0, maxInFlight: 0 };
    for (const printer of printers) {
        printer._instance = new EpsonPrinter({ printer });
        printer._instance.print = async () => {
            device.maxInFlight = Math.max(device.maxInFlight, ++device.inFlight);
            device.printedBy.push(printer.name);
            await new Promise((resolve) => setTimeout(resolve, 10));
            device.inFlight--;
            return { successful: true };
        };
    }
    return device;
}

test("printers sharing a device print one ticket at a time, printer after printer", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const createPrinter = (name, categoryId) =>
        store.models["pos.printer"].create({
            name,
            printer_type: "epson_epos",
            printer_ip: "192.168.1.10",
            product_categories_ids: [store.models["pos.category"].get(categoryId)],
        });
    const kitchen = createPrinter("Kitchen", 1);
    kitchen.is_split_per_product = true; // 3 tickets: one per product unit
    const bar = createPrinter("Bar", 2);
    const device = mockPrinterDevice([kitchen, bar]);
    store.ticketPrinter.generateIframe = async () => ({});
    store.ticketPrinter.setIframeSizeFromPrinter = () => {};
    store.ticketPrinter.generateImage = async () => "image";

    await store.ticketPrinter.printOrderChanges({ order, printers: [kitchen, bar] });
    // Kitchen tickets are not interleaved with Bar ones on the shared paper roll
    expect(device.printedBy).toEqual(["Kitchen", "Kitchen", "Kitchen", "Bar"]);
    expect(device.maxInFlight).toBe(1);
});

test("separate print flows on the same device never print at the same time", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const createPrinter = (name, categories) =>
        store.models["pos.printer"].create({
            name,
            printer_type: "epson_epos",
            printer_ip: "192.168.1.10",
            product_categories_ids: categories,
        });
    const kitchen = createPrinter("Kitchen", [store.models["pos.category"].get(1)]);
    const receiptPrinter = createPrinter("Receipt", []);
    const device = mockPrinterDevice([kitchen, receiptPrinter]);
    store.ticketPrinter.generateIframe = async () => ({});
    store.ticketPrinter.setIframeSizeFromPrinter = () => {};
    store.ticketPrinter.generateImage = async () => "image";

    // e.g. a customer receipt printed while the order is sent to the kitchen
    await Promise.all([
        store.ticketPrinter.printOrderChanges({ order, printers: [kitchen] }),
        store.ticketPrinter.print({ printer: receiptPrinter, image: "receipt" }),
    ]);
    expect(device.printedBy.sort()).toEqual(["Kitchen", "Receipt"]);
    expect(device.maxInFlight).toBe(1);
});

test("a ticket that fails to render is reported, the other tickets still print", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const createPrinter = (name, categoryId) =>
        store.models["pos.printer"].create({
            name,
            printer_type: "epson_epos",
            product_categories_ids: [store.models["pos.category"].get(categoryId)],
        });
    const kitchen = createPrinter("Kitchen", 1);
    const bar = createPrinter("Bar", 2);
    kitchen._instance = new BasePrinter({ printer: kitchen });
    bar._instance = new BasePrinter({ printer: bar });

    let failRender = true; // the 1st render (Kitchen's ticket) fails
    const printedBy = [];
    let errorDialog;
    store.ticketPrinter.generateIframe = async () => ({});
    store.ticketPrinter.setIframeSizeFromPrinter = () => {};
    store.ticketPrinter.generateImage = async () => {
        if (failRender) {
            failRender = false;
            throw new Error("Render failed");
        }
        return "image";
    };
    store.ticketPrinter.print = async ({ printer }) => {
        printedBy.push(printer.name);
        return { successful: true };
    };
    store.ticketPrinter.showPrinterErrorDialog = (message, retry) => {
        errorDialog = { message, retry };
    };
    patch(console, { error: (_message, error) => expect.step(error.message) });

    const result = await store.ticketPrinter.printOrderChanges({ order, printers: [kitchen, bar] });
    expect(result).toBe(true);
    expect(printedBy).toEqual(["Bar"]);
    expect(errorDialog.message.body).toBe("Kitchen: An unexpected error occurred while printing.");
    expect.verifySteps(["Render failed"]);

    // Retrying prints the failed ticket on Kitchen only
    await errorDialog.retry();
    expect(printedBy).toEqual(["Bar", "Kitchen"]);
});

test("a print that never settles doesn't block the next prints of its device", async () => {
    const store = await setupPosEnv();
    const createPrinter = (name) =>
        store.models["pos.printer"].create({
            name,
            printer_type: "epson_epos",
            printer_ip: "192.168.1.10",
        });
    const kitchen = createPrinter("Kitchen");
    const receiptPrinter = createPrinter("Receipt");
    mockPrinterDevice([kitchen, receiptPrinter]);
    kitchen._instance.print = () => new Promise(() => {});

    const results = {};
    for (const printer of [kitchen, receiptPrinter]) {
        store.ticketPrinter.print({ printer, image: "image" }).then((result) => {
            results[printer.name] = result.successful;
        });
    }
    // The printer's own timeout comes first
    await advanceTime(kitchen._instance.timeout);
    expect(results).toEqual({});

    await advanceTime(60000);
    await advanceTime(1000);
    expect(results).toEqual({ Kitchen: false, Receipt: true });
});

test("the cashbox opens after the print in progress on the same device", async () => {
    const store = await setupPosEnv();
    const printer = store.models["pos.printer"].create({
        name: "Receipt",
        printer_type: "epson_epos",
        printer_ip: "192.168.1.10",
    });
    printer._instance = new EpsonPrinter({ printer });
    store.ticketPrinter.defaultPrinter = printer;

    const requests = [];
    printer._instance.sendPrintingJob = () => {
        const request = Promise.withResolvers();
        requests.push(request);
        return request.promise;
    };
    const printing = store.ticketPrinter.print({ printer, image: "receipt" });
    const opening = store.ticketPrinter.openCashbox();
    const nextPrinting = store.ticketPrinter.print({ printer, image: "receipt" });
    await animationFrame();
    expect(requests).toHaveLength(1);

    requests[0].resolve({ result: true });
    await printing;
    await animationFrame();
    expect(requests).toHaveLength(2);

    // The next print waits for the cashbox request to finish
    requests[1].resolve({ result: true });
    await opening;
    await animationFrame();
    expect(requests).toHaveLength(3);
    requests[2].resolve({ result: true });
    expect((await nextPrinting).successful).toBe(true);
});
