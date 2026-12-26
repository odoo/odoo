import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { PaymentDPOPay } from "@pos_dpopay/app/utils/payment/payment_dpopay";

function createMockPosEnv({ paymentMode = "momo", rpcHandler }) {
    const alerts = [];
    const rpcCalls = [];

    const paymentMethod = {
        id: 42,
        name: paymentMode === "momo" ? "DPO Mobile Money" : "DPO Card",
        use_payment_terminal: "dpopay",
        dpopay_payment_mode: paymentMode,
    };

    const paymentLine = {
        cid: "line_1",
        amount: 1300,
        transaction_id: null,
        payment_status: "pending",
        payment_method_id: paymentMethod,
        pos_order_id: {
            currency: { iso_numeric: 404, decimal_places: 2 },
        },
        setPaymentStatus(status) {
            this.payment_status = status;
        },
        update(vals) {
            Object.assign(this, vals);
        },
    };

    const order = {
        uuid: "8ee9bf8e-c3d2-44bb-9eab-bf371bb109df",
        payment_ids: [paymentLine],
        getSelectedPaymentline() {
            return paymentLine;
        },
    };

    const pos = {
        env: {},
        config: { name: "NinjaZone Cafe" },
        router: { state: { current: "PaymentScreen" } },
        paymentTerminalInProgress: true,
        dialog: {
            add(_dialogClass, props) {
                alerts.push(props);
            },
        },
        getOrder() {
            return order;
        },
        getPendingPaymentLine() {
            return paymentLine;
        },
        data: {
            async call(model, method, args) {
                const [, payload, endpoint] = args;
                rpcCalls.push({ model, method, payload: { ...payload }, endpoint });
                return await rpcHandler(endpoint, payload, rpcCalls.length);
            },
        },
    };

    const terminal = new PaymentDPOPay(pos, paymentMethod);
    paymentMethod.payment_terminal = terminal;

    return { pos, order, paymentLine, paymentMethod, terminal, alerts, rpcCalls };
}

describe("pos_dpopay: PaymentDPOPay", () => {
    let responses;

    beforeEach(() => {
        responses = [];
    });

    test("preserves existing transaction_id when recovery finds an in-progress transaction", async () => {
        responses = [
            // 1. Recovery get-status -> still pending (complete: false, success: false)
            { complete: false, success: false },
            // 2. Resumed polling get-status -> completed!
            { complete: true, success: true, sourceid: "Ninj109df067c64" },
            // 3. get-result -> returns phone & ref without MNO
            {
                success: true,
                TransactionDate: "11/10/2026",
                TransactionTime: "16:24",
                dataMap: {
                    "Phone Number": "254700000123",
                    "Transaction Ref": "UJBPR9Y20M",
                },
            },
        ];

        const { paymentLine, terminal, rpcCalls } = createMockPosEnv({
            paymentMode: "momo",
            rpcHandler: () => responses.shift(),
        });
        paymentLine.transaction_id = "Ninj109df067c64";

        const requestPromise = terminal.sendPaymentRequest("line_1");

        // Advance 3s for WAIT_BEFORE_RESULT_FETCH after polling completes
        await advanceTime(3500);
        const result = await requestPromise;

        expect(Boolean(result)).toBe(true);
        // Must NOT overwrite transaction_id or send a duplicate start-transaction
        expect(paymentLine.transaction_id).toBe("Ninj109df067c64");
        expect(rpcCalls.map((c) => c.endpoint)).toEqual(["get-status", "get-status", "get-result"]);
        // Mobile Money fallback must NOT save "CARD" when MNO is omitted
        expect(paymentLine.payment_method_payment_mode).toBe("Mobile Money");
        expect(paymentLine.dpopay_mobile_money_phone).toBe("0123");
        expect(paymentLine.dpopay_transaction_ref).toBe("UJBPR9Y20M");
    });

    test("generates a new transaction_id on retry only when prior transaction definitively failed", async () => {
        responses = [
            // 1. Recovery get-status -> prior attempt completed unsuccessfully
            { complete: true, success: false },
            // 2. Terminal idle check -> idle
            { displayText: "NO TXN / SYSTEM IDLE" },
            // 3. New start-transaction -> accepted
            { responseCode: "00" },
            // 4. Polling get-status -> completed
            { complete: true, success: true },
            // 5. get-result -> stringified dataMap with MNO
            {
                success: true,
                TransactionDate: "11/10/2026",
                TransactionTime: "16:30:15",
                dataMap: JSON.stringify({
                    MNO: "Safaricom",
                    "Phone Number": "254711223344",
                    "Transaction Reference": "REF998877",
                }),
            },
        ];

        const { paymentLine, terminal, rpcCalls } = createMockPosEnv({
            paymentMode: "momo",
            rpcHandler: () => responses.shift(),
        });
        paymentLine.transaction_id = "Ninj109df000000";

        const requestPromise = terminal.sendPaymentRequest("line_1");
        await advanceTime(3500);
        const result = await requestPromise;

        expect(Boolean(result)).toBe(true);
        expect(paymentLine.transaction_id).not.toBe("Ninj109df000000");
        expect(paymentLine.transaction_id.startsWith("Ninj109df")).toBe(true);
        expect(rpcCalls.map((c) => c.endpoint)).toEqual([
            "get-status",
            "get-status",
            "start-transaction",
            "get-status",
            "get-result",
        ]);
        expect(paymentLine.payment_method_payment_mode).toBe("Safaricom Mobile Money");
        expect(paymentLine.dpopay_mobile_money_phone).toBe("3344");
        expect(paymentLine.dpopay_transaction_ref).toBe("REF998877");
    });

    test("retries transient 403 errors during get-status polling without aborting", async () => {
        responses = [
            // 1. Terminal idle check
            { displayText: "NO TXN / SYSTEM IDLE" },
            // 2. start-transaction
            { responseCode: "00" },
            // 3 & 4. Two transient 403 terminal disconnects during polling
            { errorMessage: "Terminal not ready", statusCode: 403, isTransient: true },
            { errorMessage: "Terminal not ready", statusCode: 403, isTransient: true },
            // 5. Terminal reconnects and reports complete
            { complete: true, success: true },
            // 6. get-result also hits 1 transient glitch, then succeeds on retry
            { errorMessage: "Read timed out", isTransient: true },
            {
                success: true,
                authCode: "721363",
                rrn: "000000001752",
                TransactionDate: "11/10/2026",
                TransactionTime: "16:40",
            },
        ];

        const { paymentLine, terminal, alerts } = createMockPosEnv({
            paymentMode: "card",
            rpcHandler: () => responses.shift(),
        });

        const requestPromise = terminal.sendPaymentRequest("line_1");

        // Advance through two 3s transient retry intervals + two 3s result waits
        for (let i = 0; i < 5; i++) {
            await advanceTime(3500);
        }
        const result = await requestPromise;

        expect(Boolean(result)).toBe(true);
        expect(alerts.length).toBe(0);
        expect(paymentLine.payment_method_payment_mode).toBe("CARD");
        expect(paymentLine.payment_method_authcode).toBe("721363");
        expect(paymentLine.dpopay_rrn).toBe("000000001752");
    });

    test("checks status once if timeout cancellation is rejected because customer already paid", async () => {
        let isTermialIdleChecked = false;
        let cancelRejected = false;
        const { paymentLine, terminal, rpcCalls } = createMockPosEnv({
            paymentMode: "momo",
            rpcHandler: (endpoint) => {
                if (endpoint === "get-status" && !isTermialIdleChecked) {
                    isTermialIdleChecked = true;
                    return { displayText: "NO TXN / SYSTEM IDLE" };
                }
                if (endpoint === "start-transaction") {
                    return { responseCode: "00" };
                }
                if (endpoint === "cancel-transaction") {
                    cancelRejected = true;
                    // Gateway rejects cancel with 403 because payment already completed
                    return { errorMessage: "Forbidden", statusCode: 403 };
                }
                if (endpoint === "get-status") {
                    // Still pending before timeout, then complete right after cancel fails
                    if (cancelRejected) {
                        return { complete: true, success: true };
                    }
                    return { complete: false, success: false };
                }
                if (endpoint === "get-result") {
                    return {
                        success: true,
                        TransactionDate: "11/10/2026",
                        TransactionTime: "16:50",
                        dataMap: { "Phone Number": "254799887766" },
                    };
                }
            },
        });

        const requestPromise = terminal.sendPaymentRequest("line_1");

        // Advance past the 3-minute (180,000 ms) inactivity timeout in 30s steps
        for (let i = 0; i < 7; i++) {
            await advanceTime(30000);
        }
        await advanceTime(3500);

        const result = await requestPromise;
        expect(Boolean(result)).toBe(true);
        expect(rpcCalls.slice(-3).map((c) => c.endpoint)).toEqual([
            "cancel-transaction",
            "get-status",
            "get-result",
        ]);
        expect(paymentLine.payment_status).not.toBe("retry");
        expect(paymentLine.dpopay_mobile_money_phone).toBe("7766");
    });
});
