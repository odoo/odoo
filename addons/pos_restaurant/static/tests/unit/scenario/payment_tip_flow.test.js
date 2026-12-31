import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, press, queryAllTexts, waitFor, waitUntil } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { contains, MockServer, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";
import { registry } from "@web/core/registry";

const Utils = { ...PosUiUtils, ...ResUiUtils };

definePosModels();
describe.current.tags("desktop");

const TIP_CONFIG = {
    iface_tipproduct: true,
    set_tip_after_payment: true,
    tip_percentage_1: 15,
    tip_percentage_2: 20,
    tip_percentage_3: 25,
};

async function setupTipApp() {
    // The route lets finalized orders in only with the `odoo.is_restaurant` flag of the page
    patchWithCleanup(registry.category("pos_pages").get("TipScreen").params, {
        orderFinalized: true,
    });
    return setupAndMountPosApp(TIP_CONFIG);
}

function serverOrder(order) {
    return MockServer.env["pos.order"].browse(order.id)[0];
}

function serverLines(order) {
    return MockServer.env["pos.order.line"]
        .browse(serverOrder(order).lines)
        .map((line) => [MockServer.env["product.product"].browse(line.product_id)[0].id, line.qty]);
}

async function payByCard() {
    await Utils.clickPayButton();
    await Utils.clickPaymentMethod("Card");
    await Utils.clickValidatePayment();
}

async function addTipFromPaymentScreen(amount) {
    await contains(".payment-screen .button:contains('Tip')").click();
    await contains(`.modal .numpad button:contains("${amount}")`).click();
    await press("Enter");
    await animationFrame();
}

async function openTicketFilter(filterName) {
    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    await Utils.selectTicketFilter(filterName);
}

test("PosResTipScreenTour: tip screen, tipping status, settle tips and tip during payment", async () => {
    const store = await setupTipApp();
    Utils.setFlatProductPrice(store, 100);

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST");
    await payByCard();
    const tableOrder = store.getOrder();
    expect(store.router.currentScreen()).toBe("TipScreen");
    expect(".tip-screen .total-amount").toHaveText("$100.00");
    expect(
        queryAllTexts(".tip-screen .percentage-amounts button").map((t) => t.replace(/\s+/g, " "))
    ).toEqual(["15% $15.00", "20% $20.00", "25% $25.00"]);
    await contains(".tip-screen .percentage:contains('20%')").click();
    expect(".tip-screen .custom-amount-form input").toHaveValue(20);
    expect(".tip-screen .total-amount").toHaveText("$120.00");
    await Utils.clickPlanButton();

    await contains(".floor-screen .new-order").click();
    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickDisplayedProduct("TEST");
    await payByCard();
    const floatingOrder = store.getOrder();
    expect(".tip-screen .total-amount").toHaveText("$200.00");
    await contains(".tip-screen .custom-amount-form input").edit("1");
    await Utils.clickPlanButton();

    await Utils.clickTable("4");
    await Utils.clickDisplayedProduct("TEST");
    const ongoingOrder = store.getOrder();
    await Utils.clickPlanButton();

    await openTicketFilter("Tipping");
    expect(".ticket-screen .order-row").toHaveCount(2);
    expect(".ticket-screen .order-row:contains(Tipping)").toHaveCount(2);
    expect(".ticket-screen .order-row:contains(001) .tip-cell").toHaveText("$ 20.00");
    expect(".ticket-screen .order-row:contains(002) .tip-cell").toHaveText("$ 1.00");
    await contains(".ticket-screen .settle-tips").click();
    await waitUntil(() => tableOrder.is_tipped && floatingOrder.is_tipped);
    expect(serverOrder(tableOrder).tip_amount).toBe(20);
    expect(serverOrder(floatingOrder).tip_amount).toBe(1);
    await animationFrame();
    expect(".ticket-screen .order-row").toHaveCount(0);

    await Utils.selectTicketFilter("Active");
    expect(".ticket-screen .order-row:contains(Ongoing)").toHaveCount(1);
    await Utils.selectTicketOrder("003");
    await Utils.loadSelectedOrder();
    expect(store.getOrder()).toBe(ongoingOrder);

    await Utils.clickPayButton();
    await addTipFromPaymentScreen("1");
    await Utils.clickPaymentMethod("Card");
    expect(".paymentline.selected .payment-amount").toHaveText("$101.00");
    await Utils.clickValidatePayment();
    expect(store.router.currentScreen()).toBe("FeedbackScreen");
    expect(ongoingOrder.tip_amount).toBe(1);
    await Utils.clickNextOrder();

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST");
    await payByCard();
    const noTipOrder = store.getOrder();
    await contains(".tip-screen .no-tip").click();
    await waitFor(".feedback-screen");
    expect(serverOrder(noTipOrder).is_tipped).toBe(true);
    expect(serverOrder(noTipOrder).tip_amount).toBe(0);
    await Utils.clickNextOrder();
    expect(store.router.currentScreen()).toBe("FloorScreen");
});

test("test_edit_payments_with_tip: edit a tipped payment, no edit after a tip on a paid order", async () => {
    const store = await setupTipApp();
    Utils.setFlatProductPrice(store, 100);

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickPayButton();
    await addTipFromPaymentScreen("1");
    await Utils.clickPaymentMethod("Cash");
    expect(".paymentline.selected .payment-amount").toHaveText("$101.00");
    await Utils.clickValidatePayment();
    const order = store.getOrder();
    const validationDate = order.date_order.toISO();

    mockDate("2019-03-12 10:00:00");
    await contains(".feedback-screen .edit-order-payment").click();
    await waitFor(".payment-screen");
    expect(".payment-screen .back-button").not.toBeEnabled();
    await addTipFromPaymentScreen("5");
    expect(".paymentline.selected .payment-amount").toHaveText("$105.00");
    await Utils.deletePaymentline({ name: "Cash" });
    await Utils.clickPaymentMethod("Card");
    await Utils.sendBufferKeys("2");
    await Utils.clickPaymentMethod("Cash");
    expect(".paymentline.selected .payment-amount").toHaveText("$103.00");
    await Utils.clickValidatePayment();
    expect(order.date_order.toISO()).toBe(validationDate);

    await openTicketFilter("Paid");
    await contains(`.ticket-screen .order-row:contains("001") .info-column button`).click();
    await waitFor(".modal");
    expect(".modal").toHaveText(/\$\s*105\.00/);
    expect(".modal").toHaveText(/Card\s*\$\s*2\.00/);
    expect(".modal").toHaveText(/Cash\s*\$\s*103\.00/);
    expect(".modal").toHaveText(/Table\s*Main Floor, Table 1/);
    await Utils.confirmDialog("Close");

    await Utils.clickPlanButton();
    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST");
    await payByCard();
    const tippedAfter = store.getOrder();
    await contains(".tip-screen .custom-amount-form input").edit("30");
    await contains(".tip-screen .next").click();
    await Utils.confirmDialog();
    await waitFor(".feedback-screen");
    expect(serverOrder(tippedAfter).tip_amount).toBe(30);
    expect(".feedback-screen .edit-order-payment").toHaveCount(0);
});

test("SplitBillScreenTour2: the split of a synced order is saved on the server", async () => {
    const store = await setupAndMountPosApp({ set_tip_after_payment: false });

    await Utils.clickTable("1");
    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickDisplayedProduct("TEST 2");
    await Utils.clickPlanButton();
    await Utils.clickTable("1");
    const order = store.getOrder();
    const [testLine, test2Line] = order.lines;
    const testId = testLine.product_id.id;
    const test2Id = test2Line.product_id.id;
    expect(serverLines(order)).toEqual([
        [testId, 2],
        [test2Id, 1],
    ]);

    await Utils.clickSplitButton();
    await Utils.clickSplitOrderline("TEST");
    await Utils.clickSplitOrderline("TEST 2");
    await Utils.clickSplitAction("Split");
    await waitFor(".product-screen");

    const splitOrder = store.getOrder();
    expect(serverLines(order)).toEqual([[testId, 1]]);
    expect(serverLines(splitOrder)).toEqual([
        [testId, 1],
        [test2Id, 1],
    ]);
});

for (const autoPrint of [true, false]) {
    const suffix = autoPrint ? "with" : "without";
    test(`test_fast_payment_validation_from_restaurant_product_screen_${suffix}_automatic_receipt_printing`, async () => {
        const store = await setupAndMountPosApp({
            use_order_printer: true,
            set_tip_after_payment: false,
            use_fast_payment: true,
            iface_print_auto: autoPrint,
        });
        const card = store.models["pos.payment.method"].get(2);
        store.config.fast_payment_method_ids = [card];
        store.config.preparation_printer_ids = [
            store.models["pos.printer"].create({
                name: "Prep Printer",
                printer_type: "epson_epos",
                use_type: "preparation",
                product_categories_ids: store.models["pos.category"].getAll(),
            }),
        ];
        await store.ticketPrinter.initPrinters();
        store.ticketPrinter.generateIframe = async () => ({
            contentWindow: {},
            contentDocument: { body: { innerHTML: "" } },
            style: {},
        });
        store.ticketPrinter.setIframeSizeFromPrinter = () => {};
        store.ticketPrinter.generateImage = async () => "mock-image";
        const printedReceipts = [];
        patchWithCleanup(store.ticketPrinter, {
            printOrderReceipt: async ({ order }) => printedReceipts.push(order.uuid),
        });

        const orderWithOneProduct = async () => {
            await Utils.clickTable("1");
            await Utils.clickDisplayedProduct("TEST");
            const order = store.getOrder();
            const [data] = store.ticketPrinter
                .getGenerator({ models: store.models, order })
                .generatePreparationData(new Set(store.config.printerCategories), {});
            expect(data.changes.title).toBe("NEW");
            expect(data.changes.data.map((line) => line.basic_name)).toEqual(["TEST"]);
            return order;
        };
        const expectPaidAndSent = async (order) => {
            await waitFor(".modal:contains(Prep Printer)");
            await Utils.confirmDialog();
            expect(order.state).toBe("paid");
            expect(order.payment_ids.map((p) => p.payment_method_id)).toEqual([card]);
            expect(serverOrder(order).state).toBe("paid");
        };

        const fastOrder = await orderWithOneProduct();
        await Utils.clickFastPaymentMethod("Card");
        await waitFor(".feedback-screen");
        await expectPaidAndSent(fastOrder);
        await Utils.clickNextOrder();

        const order = await orderWithOneProduct();
        await payByCard();
        await expectPaidAndSent(order);
        await Utils.clickNextOrder();
        await animationFrame();
        expect(store.router.currentScreen()).toBe("FloorScreen");
        expect(printedReceipts).toEqual(autoPrint ? [fastOrder.uuid, order.uuid] : []);
    });
}
