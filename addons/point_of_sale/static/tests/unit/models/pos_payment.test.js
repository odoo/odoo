import { describe, expect, freezeTime, mockDate, test, waitUntil } from "@odoo/hoot";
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

test("isDone", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // done
    paymentline.payment_status = "done";
    expect(paymentline.isDone()).toBe(true);

    // pending
    paymentline.payment_status = "pending";
    expect(paymentline.isDone()).toBe(false);

    // no status
    paymentline.payment_status = null;
    expect(paymentline.isDone()).toBe(true);
});

test("isProcessing", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    const processingStatuses = [
        "waiting",
        "waitingCancel",
        "waitingCard",
        "waitingScan",
        "waitingCapture",
    ];

    for (const status of processingStatuses) {
        paymentline.payment_status = status;
        expect(paymentline.isProcessing()).toBe(true);
    }

    // non-processing status
    paymentline.payment_status = "done";
    expect(paymentline.isProcessing()).toBe(false);

    // no status
    paymentline.payment_status = null;
    expect(paymentline.isProcessing()).toBe(false);
});

test("handlePaymentResponse", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // Successful
    paymentline.payment_status = "waitingCard";
    const response = paymentline.handlePaymentResponse(true);
    expect(response).toBe(true);
    expect(paymentline.payment_status).toBe("done");

    // Failed
    paymentline.payment_status = "waitingCard";
    const responseFail = paymentline.handlePaymentResponse(false);
    expect(responseFail).toBe(false);
    expect(paymentline.payment_status).toBe("retry");
});

test("handlePaymentCancelResponse", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // Successful
    paymentline.payment_status = "waitingCancel";
    const response = paymentline.handlePaymentCancelResponse(true);
    expect(response).toBe(true);
    // We have only sent the cancel, it is not confirmed yet, status remains unchanged.
    expect(paymentline.payment_status).toBe("waitingCancel");

    // Failed - Terminal
    card.payment_method_type = "terminal";
    paymentline.payment_status = "waitingCancel";
    const responseFailTerminal = paymentline.handlePaymentCancelResponse(false);
    expect(responseFailTerminal).toBe(false);
    expect(paymentline.payment_status).toBe("waitingCard");

    // Failed - Cash machine
    card.payment_method_type = "cash_machine";
    paymentline.payment_status = "waitingCancel";
    const responseFailCashMachine = paymentline.handlePaymentCancelResponse(false);
    expect(responseFailCashMachine).toBe(false);
    expect(paymentline.payment_status).toBe("waitingCard");

    // Failed - External QR
    card.payment_method_type = "qr";
    paymentline.payment_status = "waitingScan";
    const responseFailNonTerminal = paymentline.handlePaymentCancelResponse(false);
    expect(responseFailNonTerminal).toBe(false);
    expect(paymentline.payment_status).toBe("waitingScan");

    // Failed - Other
    card.payment_method_type = "other";
    paymentline.payment_status = "waitingCancel";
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
    expect(paymentline.payment_status).toBe("retry");
});

test("canBeAdjusted", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // no payment interface + is cash
    card.type = "cash";
    card.payment_interface = false;
    expect(paymentline.canBeAdjusted()).toBe(false);

    // no payment interface + is not cash
    card.type = "bank";
    expect(paymentline.canBeAdjusted()).toBe(true);

    // payment interface payment that supports adjustments
    card.payment_interface = "fakePaymentInterface";
    paymentline.payment_method_metadata = { can_be_adjusted: true };
    expect(paymentline.canBeAdjusted()).toBe(true);

    // payment interface payment that does not support adjustments
    card.payment_interface = "fakePaymentInterface";
    paymentline.payment_method_metadata = {};
    expect(paymentline.canBeAdjusted()).toBe(false);
});

test("requiresCapture", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    // no payment interface
    card.payment_interface = false;
    expect(paymentline.requiresCapture()).toBe(false);

    // regular payment interface payment -> does not require capturing
    card.payment_interface = "fakePaymentInterface";
    paymentline.payment_method_metadata = {};
    expect(paymentline.requiresCapture()).toBe(false);

    // payment interface payment that can be adjusted -> does require capturing
    card.payment_interface = "fakePaymentInterface";
    paymentline.payment_method_metadata = { can_be_adjusted: true };
    expect(paymentline.requiresCapture()).toBe(true);

    // payment interface payment that cannot be adjusted but requires capture
    card.payment_interface = "fakePaymentInterface";
    paymentline.payment_method_metadata = { can_be_adjusted: false, requires_capture: true };
    expect(paymentline.requiresCapture()).toBe(true);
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
        adjustPayment: (_amount, _currency, _transactionId, _extraArgs, callback) =>
            callback({ status: "paid" }),
    };
    await paymentline.adjustAmount(20);
    expect(paymentline.getAmount()).toBe(30);

    // if adjustment fails, amount is unchanged
    card.payment_interface = {
        adjustPayment: (_amount, _currency, _transactionId, _extraArgs, callback) =>
            callback({ status: "failed" }),
    };
    await paymentline.adjustAmount(20);
    expect(paymentline.getAmount()).toBe(30);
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
        line.setPaymentStatus("pending");

        // Exactly the 9.10 Ⓐ due, typed while the terminal payment is pending:
        // 136.50 $ converted, booked as the 136.57 $ due
        line.setAmount(9.1, xta);
        line.setPaymentStatus("done");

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

test("getRefundedPayment", async () => {
    const store = await setupPosEnv();
    const originalOrder = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const originalPayment1 = createPaymentLine(store, originalOrder, card, {
        amount: 10,
        transaction_id: "T1",
    });
    const originalPayment2 = createPaymentLine(store, originalOrder, card, {
        amount: 15,
        transaction_id: "T2",
    });
    const refundedOrder = await getFilledOrder(store, { refunded_order_id: originalOrder.id });
    const refundPayment1 = createPaymentLine(store, refundedOrder, card, { amount: -10 });
    const refundPayment2 = createPaymentLine(store, refundedOrder, card, { amount: -14 });

    expect(refundPayment1.getRefundedPayment().transaction_id).toBe(
        originalPayment1.transaction_id
    );
    expect(refundPayment2.getRefundedPayment().transaction_id).toBe(
        originalPayment2.transaction_id
    );
});

test("pay", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.partner_id = { id: 123, phone: "1234" };
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);
    paymentline.setAmount(10);
    let finishStartPayment, finishPayment, startPaymentArgs;

    card.payment_method_type = "terminal";
    card.payment_interface = {
        startPayment: async (amount, currency, extraArgs, callback) => {
            startPaymentArgs = [amount, currency, extraArgs];
            await new Promise((resolve) => (finishStartPayment = resolve));
            finishPayment = () =>
                callback({ transaction_id: "abc", status: "paid", card_no: "1234" });
            return { status: "pending", transaction_id: "abc" };
        },
    };

    const payPromise = paymentline.pay();

    expect(startPaymentArgs[0]).toBe(paymentline.amount);
    expect(startPaymentArgs[1]).toBe(paymentline.currency.id);
    expect(startPaymentArgs[2]).toEqual({
        allow_adjustments: false,
        allow_tips: false,
        order_number: paymentline.pos_order_id.tracking_number,
        order_uuid: paymentline.pos_order_id.uuid,
        payment_uuid: paymentline.uuid,
        partner_id: 123,
        phone_number: "1234",
        shop_name: "Hoot",
    });

    // Immediately the status is set to 'waiting'
    expect(paymentline.getPaymentStatus()).toBe("waiting");

    // Once startPayment returns, the status is set to 'waitingCard'
    finishStartPayment();
    await waitUntil(() => paymentline.getPaymentStatus() === "waitingCard");
    expect(paymentline.transaction_id).toBe("abc");

    // When the payment is confirmed, the status is set to 'done' and the data updated
    finishPayment();
    await payPromise;
    expect(paymentline.getPaymentStatus()).toBe("done");
    expect(paymentline.card_no).toBe("1234");
});

test("pay: qr code", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    card.payment_method_type = "qr";
    card.payment_interface = {
        startPayment: async () => ({
            status: "pending",
            transaction_id: "abc",
            qr_code_data: "12345",
        }),
    };

    paymentline.pay();

    await waitUntil(() => paymentline.getPaymentStatus() === "waitingScan");
    expect(paymentline.qr_code.startsWith("data:image")).toBe(true);
});

test("resumePayment", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const paymentline = createPaymentLine(store, order, card);

    paymentline.transaction_id = "abc";
    card.payment_interface = {
        startListening: async (transactionId, callback) => {
            callback({ transaction_id: transactionId, status: "paid" });
        },
    };

    const result = await paymentline.resumePayment();
    expect(result).toEqual({ transaction_id: "abc", status: "paid" });
});
