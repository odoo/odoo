import { describe, expect, freezeTime, mockDate, test } from "@odoo/hoot";
import { definePosModels } from "../data/generate_model_definitions";
import {
    createOrderWithPrice,
    createPaymentLine,
    getFilledOrder,
    setupMultiCurrency,
    setupPosEnv,
} from "../utils";

const { DateTime } = luxon;

definePosModels();

test("uiState", async () => {
    mockDate("2025-01-09 12:00:00");
    freezeTime();

    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    expect(paymentline.uiState).toEqual({
        initStateDate: DateTime.fromISO("2025-01-09T13:00:00"),
    });
});

test("isSettled", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // done
    paymentline.payment_status = "done";
    expect(paymentline.isSettled).toBe(true);

    // pending
    paymentline.payment_status = "pending";
    expect(paymentline.isSettled).toBe(false);

    // no status
    paymentline.payment_status = null;
    expect(paymentline.isSettled).toBe(true);
});

test("isProcessing", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    const processingStatuses = [
        "waiting",
        "waiting_cancel",
        "waiting_card",
        "waiting_scan",
        "waiting_capture",
        "unknown",
    ];

    for (const status of processingStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isProcessing).toBe(true);
    }

    // non-processing status
    paymentline.payment_status = "done";
    expect(paymentline.isProcessing).toBe(false);

    // no status
    paymentline.payment_status = null;
    expect(paymentline.isProcessing).toBe(false);
});

test("isAmountEditable", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    const editableStatuses = [null, "pending", "failed"];
    const lockedStatuses = [
        "waiting",
        "waiting_cancel",
        "waiting_card",
        "waiting_scan",
        "waiting_capture",
        "unknown",
        "done",
    ];

    for (const status of editableStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isAmountEditable).toBe(true);
    }
    for (const status of lockedStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isAmountEditable).toBe(false);
    }
});

test("isDeletable", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    const deletableStatuses = [
        null,
        "pending",
        "failed",
        "waiting",
        "waiting_card",
        "waiting_scan",
        "waiting_capture",
        "unknown",
    ];
    const notDeletableStatuses = ["waiting_cancel", "done"];

    for (const status of deletableStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isDeletable).toBe(true);
    }
    for (const status of notDeletableStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isDeletable).toBe(false);
    }
});

test("isCancellable", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    const cancellableStatuses = [
        "waiting",
        "waiting_card",
        "waiting_scan",
        "waiting_capture",
        "unknown",
    ];
    const notCancellableStatuses = [null, "pending", "failed", "waiting_cancel", "done"];

    // without payment interface
    for (const status of cancellableStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isCancellable).toBe(false);
    }

    // with payment interface
    card.payment_interface = true;
    for (const status of cancellableStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isCancellable).toBe(true);
    }
    for (const status of notCancellableStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isCancellable).toBe(false);
    }
});

test("isRefund", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);
    // positive amount
    expect(paymentline.isRefund).toBe(false);

    // negative amount
    paymentline.amount = -10;
    expect(paymentline.isRefund).toBe(true);

    // zero amount
    paymentline.amount = 0;
    expect(paymentline.isRefund).toBe(false);
});

test("handlePaymentResponse", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // Successful
    paymentline.payment_status = "waiting_card";
    const response = paymentline.handlePaymentResponse(true);
    expect(response).toBe(true);
    expect(paymentline.payment_status).toBe("done");

    // Failed
    paymentline.payment_status = "waiting_card";
    const responseFail = paymentline.handlePaymentResponse(false);
    expect(responseFail).toBe(false);
    expect(paymentline.payment_status).toBe("failed");
});

test("handlePaymentCancelResponse", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // Successful
    paymentline.payment_status = "waiting_cancel";
    const response = paymentline.handlePaymentCancelResponse(true);
    expect(response).toBe(true);
    expect(paymentline.payment_status).toBe("failed");

    // Failed - Terminal
    card.payment_method_type = "terminal";
    paymentline.payment_status = "waiting_cancel";
    const responseFailTerminal = paymentline.handlePaymentCancelResponse(false);
    expect(responseFailTerminal).toBe(false);
    expect(paymentline.payment_status).toBe("waiting_card");

    // Failed - External QR
    card.payment_method_type = "external_qr";
    paymentline.payment_status = "waiting_scan";
    const responseFailNonTerminal = paymentline.handlePaymentCancelResponse(false);
    expect(responseFailNonTerminal).toBe(false);
    expect(paymentline.payment_status).toBe("waiting_scan");

    // Failed - Other
    card.payment_method_type = "other";
    paymentline.payment_status = "waiting_cancel";
    const responseFailOther = paymentline.handlePaymentCancelResponse(false);
    expect(responseFailOther).toBe(false);
    expect(paymentline.payment_status).toBe("waiting");
});

test("forceDone", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const data = { payment_status: "waiting" };
    const paymentline = createPaymentLine(store, order, card, data);

    expect(paymentline.is_forced).not.toBe(true);
    paymentline.forceDone();
    expect(paymentline.payment_status).toBe("done");
    expect(paymentline.is_forced).toBe(true);
});

test("force actions do nothing once the payment is done", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const data = { payment_status: "done", card_no: "1234" };
    const paymentline = createPaymentLine(store, order, card, data);

    paymentline.forceDone();
    paymentline.forceCancel();
    expect(paymentline.payment_status).toBe("done");
    expect(paymentline.card_no).toBe("1234");
});

test("forceCancel", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const data = { payment_status: "waiting" };
    const paymentline = createPaymentLine(store, order, card, data);

    paymentline.forceCancel();
    expect(paymentline.payment_status).toBe("failed");
});

test("canBeAdjusted", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // no payment interface + is cash
    card.type = "cash";
    card.payment_method_type = "none";
    expect(paymentline.canBeAdjusted()).toBe(false);

    // no payment interface + is bank qr code
    card.type = "bank";
    card.payment_method_type = "bank_qr_code";
    expect(paymentline.canBeAdjusted()).toBe(false);

    // no payment interface + is not cash or bank qr code
    card.payment_method_type = "none";
    expect(paymentline.canBeAdjusted()).toBe(true);

    // payment interface that supports adjustments
    card.payment_interface = { canBeAdjusted: () => true };
    expect(paymentline.canBeAdjusted()).toBe(true);

    // payment interface that does not support adjustments
    card.payment_interface = { canBeAdjusted: () => false };
    expect(paymentline.canBeAdjusted()).toBe(false);
});

test("adjustAmount", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // no payment interface
    card.payment_interface = null;
    paymentline.adjustAmount(20);
    expect(paymentline.getAmount()).toBe(10);

    // payment interface that supports adjustments
    card.payment_interface = {
        sendPaymentAdjust: (uuid) => {
            const newAmount = paymentline.getAmount() + 5;
            paymentline.setAmount(newAmount);
        },
    };
    paymentline.adjustAmount(20);
    expect(paymentline.getAmount()).toBe(35); // 10 + 20 + 5
});

describe("setAmount", () => {
    // 1 Ⓐ = 15 $, see setupMultiCurrency
    const setup = async () => {
        const store = await setupPosEnv();
        const { xta } = setupMultiCurrency(store);
        const order = await createOrderWithPrice(store, 136.57);
        const card = store.models["pos.payment.method"].get(2);
        return { store, order, card, xta };
    };

    test("in the POS currency", async () => {
        const { store, order, card } = await setup();
        const line = createPaymentLine(store, order, card, { amount: 0 });

        line.setAmount("12.344");
        expect(line.amount).toBe(12.34);
        expect(line.amount_currency).toBe(12.34);

        line.setAmount("abc");
        expect(line.amount).toBe(0);
        expect(line.amount_currency).toBe(0);
    });

    test("in the POS currency on a foreign currency line", async () => {
        const { store, order, card, xta } = await setup();
        const line = createPaymentLine(store, order, card, {
            amount: 0,
            foreign_currency_id: xta.id,
        });

        line.setAmount(30);
        expect(line.amount).toBe(30);
        expect(line.amount_currency).toBe(2);
    });

    test("in a foreign currency", async () => {
        const { store, order, card, xta } = await setup();
        const line = createPaymentLine(store, order, card, {
            amount: 0,
            foreign_currency_id: xta.id,
        });

        line.setAmount("2.344", xta);
        expect(line.amount_currency).toBe(2.34);
        expect(line.amount).toBe(35.1);

        line.setAmount("abc", xta);
        expect(line.amount_currency).toBe(0);
        expect(line.amount).toBe(0);
    });

    test("in a foreign currency, settling the order books the amount left to pay", async () => {
        const { store, order, card, xta } = await setup();
        const line = createPaymentLine(store, order, card, {
            amount: 0,
            foreign_currency_id: xta.id,
        });

        // Not enough: converted amount
        line.setAmount(9.09, xta);
        expect(line.amount).toBe(136.35);

        // Exactly the 9.10 Ⓐ due: 136.50 $ converted, booked as the 136.57 $ due
        line.setAmount(9.1, xta);
        expect(line.amount).toBe(136.57);
        expect(order.amountPaid).toBe(136.57);

        // Too much: converted amount, the rest is change
        line.setAmount(9.11, xta);
        expect(line.amount).toBe(136.65);
        expect(order.change).toBe(-0.08);
    });

    test("in a foreign currency, settling the order on a pending line", async () => {
        const { store, order, card, xta } = await setup();
        const line = createPaymentLine(store, order, card, {
            amount: 0,
            foreign_currency_id: xta.id,
        });
        line.payment_status = "pending";

        // Exactly the 9.10 Ⓐ due, typed while the terminal payment is pending:
        // 136.50 $ converted, booked as the 136.57 $ due
        line.setAmount(9.1, xta);
        line.payment_status = "done";

        expect(line.amount).toBe(136.57);
        expect(order.remainingDue).toBe(0);
    });

    test("in a foreign currency, settling the order after other lines", async () => {
        const { store, order, card, xta } = await setup();
        createPaymentLine(store, order, card, { amount: 100 });
        const line = createPaymentLine(store, order, card, {
            amount: 0,
            foreign_currency_id: xta.id,
        });

        // Not enough: 36.57 $ left = 2.438 Ⓐ, rounded to 2.44 Ⓐ
        line.setAmount(2.43, xta);
        expect(line.amount).toBe(36.45);

        // Exactly the 2.44 Ⓐ due: 36.60 $ converted, booked as the 36.57 $ due
        line.setAmount(2.44, xta);
        expect(line.amount).toBe(36.57);
        expect(order.amountPaid).toBe(136.57);
        expect(order.change).toBe(0);
    });

    test("setAmount: config currency differs from company currency", async () => {
        // Company in USD, Sales Journal (hence config and order) in EUR at 0.87
        const store = await setupPosEnv();
        const usd = store.models["res.currency"].get(1);
        const eur = store.models["res.currency"].get(125);
        store.config.currency_id = eur;
        const cash = store.models["pos.payment.method"].get(1);
        cash.currency_ids = [usd, eur];
        const order = await getFilledOrder(store);
        expect(order.totalDue).toBe(595);

        expect(eur.convert(595)).toBe(595);
        expect(usd.convert(595)).toBe(683.91);

        const eurLine = createPaymentLine(store, order, cash, { foreign_currency_id: eur });
        eurLine.setAmount(595);
        expect(eurLine.amount).toBe(595);
        expect(eurLine.amount_currency).toBe(595);

        const usdLine = createPaymentLine(store, order, cash, { foreign_currency_id: usd });
        usdLine.setAmount(683.91, usd);
        expect(usdLine.amount).toBe(595);
        expect(usdLine.amount_currency).toBe(683.91);
    });
});
