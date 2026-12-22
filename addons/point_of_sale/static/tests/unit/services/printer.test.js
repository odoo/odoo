import { test, expect, after, getFixture } from "@odoo/hoot";
import { registerTemplate } from "@web/core/templates";
import { getFilledOrder, setupPosEnv } from "../utils";
import { renderOrderChangeReceipt } from "../receipt_utils";
import { definePosModels } from "../data/generate_model_definitions";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";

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

test("Preparation ticket: order note only prints on printers concerned by the order", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    // Burger is not in any preparation printer category
    await store.addLineToOrder(
        { product_tmpl_id: store.models["product.template"].get(12), qty: 1 },
        order
    );
    order.setInternalNote("No Dressing");
    await store.sendOrderInPreparation(order, { byPassPrint: true });
    expect(order.preparationChanges.internal_note).toBe(undefined);

    // The note stays pending and goes with the next product, of category 1
    await store.addLineToOrder(
        { product_tmpl_id: store.models["product.template"].get(5), qty: 1 },
        order
    );
    expect(order.preparationChanges.internal_note).toBe("No Dressing");
    const { changes } = renderOrderChangeReceipt(store, order, {}, [1]);
    expect(changes).toHaveLength(1);
    expect(changes[0].extra_data.internal_note).toBe("No Dressing");
    expect(renderOrderChangeReceipt(store, order, {}, [2]).changes).toHaveLength(0);
    expect(renderOrderChangeReceipt(store, order, { forcePrint: true }, [2]).changes).toHaveLength(
        1
    );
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

test("printWithFallback shows the retry popup when the printer has no instance", async () => {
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
