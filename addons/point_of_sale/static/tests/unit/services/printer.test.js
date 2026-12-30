import { test, expect, after, getFixture } from "@odoo/hoot";
import { registerTemplate } from "@web/core/templates";
import { getFilledOrder, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

definePosModels();

test("Preparation ticket: order note behavior and change detection", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const categoryIds = new Set(store.models["pos.category"].map((category) => category.id));

    const generatePreparationChanges = (currentOrder) => {
        const generator = store.ticketPrinter.getGenerator({
            models: store.models,
            order: currentOrder,
        });
        return generator.generatePreparationData(categoryIds, {});
    };
    // Case 1: Adding a general customer note with line changes
    {
        order.general_customer_note = "Order Customer Note";
        const changes = generatePreparationChanges(order);
        expect(changes).toHaveLength(1);
        expect(changes[0].extra_data.general_customer_note).toBe("Order Customer Note");
        expect(changes[0].changes.title).toBe("NEW");
    }
    // Case 2: Updating the general customer note alone
    {
        order.updateLastOrderChange();
        order.general_customer_note = "Updated Order Customer Note";
        const changes = generatePreparationChanges(order);
        expect(changes).toHaveLength(1);
        expect(changes[0].extra_data.general_customer_note).toBe("Updated Order Customer Note");
        expect(changes[0].changes).toMatchObject({
            data: [],
            title: "",
        });
    }
    // Case 3: Updating internal note should trigger with order Note Change
    {
        order.updateLastOrderChange();
        order.internal_note = "Order Internal Note";
        order.lines[0].customer_note = "Orderline customer note";
        const changes = generatePreparationChanges(order);
        expect(changes).toHaveLength(1);
        expect(changes[0].extra_data.internal_note).toBe("Order Internal Note");
        expect(changes[0].changes.title).toBe("NOTE UPDATE");
    }
});

const setupSinglePrinter = async () => {
    const store = await setupPosEnv();
    const printer = store.models["pos.printer"].get(3);
    printer.use_cashdrawer = true;
    store.config.update({ receipt_printer_ids: [printer] });
    patchWithCleanup(printer._instance, {
        openCashbox() {
            expect.step("cashbox opened");
        },
    });
    return { store, printer };
};

test("Cashdrawer: a single receipt printer becomes the default printer", async () => {
    const { store, printer } = await setupSinglePrinter();

    expect(store.ticketPrinter.defaultPrinter).toBe(null);
    expect(store.canOpenCashdrawer).toBe(true);

    await store.openCashbox();

    expect(store.ticketPrinter.defaultPrinter).toBe(printer);
    expect.verifySteps(["cashbox opened"]);
});

test("Cashdrawer: the default printer is restored after a refresh", async () => {
    const { store, printer } = await setupSinglePrinter();
    await store.openCashbox();

    expect(localStorage.getItem(store.ticketPrinter.printerStorageKey)).toBe(String(printer.id));

    store.ticketPrinter._defaultPrinter = null;
    store.ticketPrinter.initDefaultPrinter();

    expect(store.ticketPrinter.defaultPrinter).toBe(printer);
    expect.verifySteps(["cashbox opened"]);
});

test("printWithFallback tries the next printer, or shows the retry popup", async () => {
    const store = await setupPosEnv();
    const printer = store.models["pos.printer"].get(1);
    printer._instance = false;
    const iframe = document.createElement("iframe");
    iframe.srcdoc = '<html id="pos-receipt"><head></head><body>Receipt</body></html>';
    getFixture().appendChild(iframe);
    await new Promise((resolve) => (iframe.onload = resolve));
    patchWithCleanup(store.ticketPrinter, {
        showPrinterErrorDialog(message) {
            expect.step(message.body);
        },
    });
    const status = await store.ticketPrinter.printWithFallback({
        iframe,
        printer,
        fallbacks: [],
    });
    expect(status.successful).toBe(false);
    expect.verifySteps(["An unexpected error occurred while printing."]);

    // The next printer gets the receipt in its own style
    const receiptPrinter = store.models["pos.printer"].get(3);
    receiptPrinter._instance = await store.ticketPrinter.createPrinterInstance({
        printer_type: "epson_epos",
        printer_ip: "0.0.0.0",
        receipt_width: 200,
        receipt_font_size: 12,
    });
    patch(receiptPrinter._instance, {
        async sendPrintingJob() {
            expect.step("sent to the next printer");
            return { result: true };
        },
    });
    patch(store.ticketPrinter, {
        async generateImage() {
            return document.createElement("canvas");
        },
    });
    const fallbackStatus = await store.ticketPrinter.printWithFallback({
        iframe,
        printer,
        fallbacks: [receiptPrinter],
    });
    expect(fallbackStatus.successful).toBe(true);
    expect.verifySteps(["sent to the next printer"]);
    const style = iframe.contentDocument.getElementById("printer-receipt-style");
    expect(style.textContent).toInclude(
        "#pos-receipt { width: 200px !important; font-size: 12px !important; }"
    );
});

test("printWeb gives the focus back to the POS window after printing", async () => {
    const store = await setupPosEnv();
    const iframe = document.createElement("iframe");
    getFixture().appendChild(iframe);
    patchWithCleanup(store.ticketPrinter, {
        _print() {
            expect.step(document.activeElement === iframe ? "print from iframe" : "print");
        },
    });
    store.ticketPrinter.printWeb(iframe);
    expect.verifySteps(["print from iframe"]);
    expect(document.activeElement).not.toBe(iframe);
});

test("generateIframe decodes the receipt images synchronously", async () => {
    const store = await setupPosEnv();
    after(
        registerTemplate(
            "point_of_sale.test_receipt_image",
            "/point_of_sale",
            `<t t-name="point_of_sale.test_receipt_image"><img t-att-src="src"/></t>`
        )
    );
    const container = document.createElement("div");
    container.id = "receipt-iframe-container";
    getFixture().appendChild(container);
    const canvas = document.createElement("canvas");
    canvas.width = 600;
    canvas.height = 300;
    const iframe = await store.ticketPrinter.generateIframe("point_of_sale.test_receipt_image", {
        src: canvas.toDataURL(),
    });
    const [img] = iframe.contentDocument.images;
    expect(img.decoding).toBe("sync");
});
