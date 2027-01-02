import { test, describe, expect, queryOne, click } from "@odoo/hoot";
import { mountWithCleanup, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { PaymentPage } from "@pos_self_order/app/pages/payment_page/payment_page";
import { setupSelfPosEnv, getFilledSelfOrder } from "../utils";
import { definePosSelfModels } from "../data/generate_model_definitions";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";

definePosSelfModels();

class MockPaymentInterface extends PaymentInterface {
    setup() {
        this.hasBeenCalled = false;
        this.hasBeenCancelled = false;
        this.amountPaid = 0;
        this.amountChange = 0;
    }
    sendPaymentRequest(line) {
        this.hasBeenCalled = true;
        if (line.useQr) {
            line.qr_code = "mock_qr_code";
            return false;
        }
        if (line.payment_method_id.payment_method_type === "cash_machine") {
            // Simulate cash payment with change returned
            this.amountPaid = line.amount;
            line.setAmount(line.amount + this.amountChange);
        }
        return true;
    }
    sendPaymentCancel(line) {
        this.hasBeenCancelled = true;
    }
}

class MockPaymentInterfaceWithError extends MockPaymentInterface {
    sendPaymentRequest(line) {
        this.hasBeenCalled = true;
        if (line.useQr) {
            throw new Error("Payment failed");
        }
        return false;
    }
}

const setupPaymentPage = async () => {
    const store = await setupSelfPosEnv();

    const paymentNoProvider = store.models["pos.payment.method"].create({
        name: "Card",
        payment_provider: null,
        payment_method_type: "none",
    });

    const paymentTerminal = store.models["pos.payment.method"].create({
        name: "Terminal",
        payment_provider: "mock_terminal",
        payment_method_type: "terminal",
    });
    paymentTerminal.payment_interface = new MockPaymentInterface();

    const paymentTerminalWithError = store.models["pos.payment.method"].create({
        name: "TerminalError",
        payment_provider: "mock_terminal",
        payment_method_type: "terminal",
    });
    paymentTerminalWithError.payment_interface = new MockPaymentInterfaceWithError();

    const paymentExternalQr = store.models["pos.payment.method"].create({
        name: "QR",
        payment_provider: "mock_qr",
        payment_method_type: "external_qr",
    });
    paymentExternalQr.payment_interface = new MockPaymentInterface();

    const paymentExternalQrWithError = store.models["pos.payment.method"].create({
        name: "QRError",
        payment_provider: "mock_qr",
        payment_method_type: "external_qr",
    });
    paymentExternalQrWithError.payment_interface = new MockPaymentInterfaceWithError();

    const paymentCashMachine = store.models["pos.payment.method"].create({
        name: "CashMachine",
        payment_provider: "mock_cash_machine",
        payment_method_type: "cash_machine",
    });
    paymentCashMachine.payment_interface = new MockPaymentInterface();

    await getFilledSelfOrder(store);
    const paymentPage = await mountWithCleanup(PaymentPage, {});

    return {
        paymentPage,
        store,
        paymentNoProvider,
        paymentTerminal,
        paymentTerminalWithError,
        paymentExternalQr,
        paymentExternalQrWithError,
        paymentCashMachine,
    };
};

const clickPaymentMethod = async (paymentMethod) => {
    const paymentMethodButton = queryOne(`button span:text(${paymentMethod.name})`);
    await click(paymentMethodButton);
};

const clickBackButton = async () => {
    const backButton = queryOne(`button:text(Back to cart)`);
    await click(backButton);
};

describe("startPayment", () => {
    test("succeeds if the backend returns no error", async () => {
        const { store, paymentNoProvider } = await setupPaymentPage();

        onRpc("/kiosk/payment/1/kiosk", () => true);
        await clickPaymentMethod(paymentNoProvider);

        expect(store.paymentError).toBe(false);
    });

    test("fails if the backend returns an error", async () => {
        const { store, paymentNoProvider } = await setupPaymentPage();

        onRpc("/kiosk/payment/1/kiosk", () => {
            throw new Error();
        });
        await clickPaymentMethod(paymentNoProvider);

        expect(store.paymentError).toBe(true);
    });

    test("succeeds if the payment terminal succeeds and backend returns no error", async () => {
        const { store, paymentTerminal } = await setupPaymentPage();

        onRpc("/kiosk/payment/1/kiosk", () => true);
        await clickPaymentMethod(paymentTerminal);

        expect(paymentTerminal.payment_interface.hasBeenCalled).toBe(true);
        expect(store.paymentError).toBe(false);
    });

    test("fails if the payment terminal fails", async () => {
        const { store, paymentTerminalWithError } = await setupPaymentPage();
        await clickPaymentMethod(paymentTerminalWithError);

        onRpc("/kiosk/payment/1/kiosk", () => true);
        await clickPaymentMethod(paymentTerminalWithError);

        expect(paymentTerminalWithError.payment_interface.hasBeenCalled).toBe(true);
        expect(store.paymentError).toBe(true);
    });

    test("fails if the payment terminal succeeds but the backend returns an error", async () => {
        const { store, paymentTerminal } = await setupPaymentPage();
        await clickPaymentMethod(paymentTerminal);

        onRpc("/kiosk/payment/1/kiosk", () => {
            throw new Error();
        });
        await clickPaymentMethod(paymentTerminal);

        expect(paymentTerminal.payment_interface.hasBeenCalled).toBe(true);
        expect(store.paymentError).toBe(true);
    });

    test("succeeds if the external QR code payment interface succeeds and backend returns no error", async () => {
        const { paymentPage, store, paymentExternalQr } = await setupPaymentPage();

        await clickPaymentMethod(paymentExternalQr);

        expect(paymentExternalQr.payment_interface.hasBeenCalled).toBe(true);
        expect(store.paymentError).toBe(false);
        await advanceTime(500); // Wait timeout fade out
        expect(paymentPage.state.qrCode).toBe("mock_qr_code");
    });

    test("fails if the external QR code payment interface fails", async () => {
        const { store, paymentExternalQrWithError } = await setupPaymentPage();

        await clickPaymentMethod(paymentExternalQrWithError);

        expect(paymentExternalQrWithError.payment_interface.hasBeenCalled).toBe(true);
        expect(store.paymentError).toBe(true);
    });

    test("succeeds if the cash machine payment interface succeeds", async () => {
        const { store, paymentCashMachine } = await setupPaymentPage();

        onRpc("/kiosk/payment/1/kiosk", () => true);
        await clickPaymentMethod(paymentCashMachine);

        expect(paymentCashMachine.payment_interface.hasBeenCalled).toBe(true);
        expect(store.paymentError).toBe(false);
    });

    test("cancels cash machine payment when Back is pressed", async () => {
        const { store, paymentCashMachine } = await setupPaymentPage();

        patchWithCleanup(store.dialog, {
            add: (component, { confirm }) => confirm(true),
        });

        // The cash machine payment is still in progress when Back is pressed
        patchWithCleanup(paymentCashMachine.payment_interface, {
            sendPaymentRequest: () => new Promise(() => {}),
        });
        onRpc("/kiosk/payment/1/kiosk", () => true);
        await clickPaymentMethod(paymentCashMachine);
        await clickBackButton();

        expect(paymentCashMachine.payment_interface.hasBeenCancelled).toBe(true);
    });

    test("sends the signed partner of the order to the backend", async () => {
        const { store, paymentNoProvider } = await setupPaymentPage();
        const signedPartnerId = "7-0123456789abcdef";
        const connectedData = store.models.connectNewData({
            "res.partner": [{ id: signedPartnerId, name: "Demo User" }],
        });
        store.currentOrder.partner_id = connectedData["res.partner"][0];

        let sentOrder;
        onRpc("/kiosk/payment/1/kiosk", async (request) => {
            const { params } = await request.json();
            sentOrder = params.order;
            return true;
        });
        await clickPaymentMethod(paymentNoProvider);

        expect(store.paymentError).toBe(false);
        expect(sentOrder.partner_id).toBe(signedPartnerId);
    });
});

test("shows Back on method selection and Back with Retry in the footer after a failure", async () => {
    const { paymentExternalQrWithError } = await setupPaymentPage();

    expect(".o_self_footer button:text(Back to cart)").toHaveCount(1);
    expect(".o_self_footer button:text(Retry)").toHaveCount(0);

    await clickPaymentMethod(paymentExternalQrWithError);
    await animationFrame();

    expect(".o_self_footer button:text(Back to cart)").toHaveCount(1);
    expect(".o_self_footer button:text(Retry)").toHaveCount(1);
});
