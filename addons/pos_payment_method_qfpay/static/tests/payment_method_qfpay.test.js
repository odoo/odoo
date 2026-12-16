import { beforeEach, describe, expect, mockFetch, test } from "@odoo/hoot";
import { defineModels, models, runTestScope } from "../../../web/static/tests/web_test_helpers";
import { PaymentMethodQfPay } from "../src/payment_method_qfpay";

describe.current.tags("headless");

class PosElectronicPayment extends models.ServerModel {
    _name = "pos.electronic.payment";

    init_payment_method() {
        return "1.2.3.4";
    }
}

defineModels([PosElectronicPayment]);

const mockFetches = [];
const receivedRequests = [];

const qfpayMockFetch = (url, init) => {
    if (url.startsWith("/web/dataset/call_kw/pos.electronic.payment/")) {
        return { result: { qfpay_payload: "mockPayload" } };
    }

    const requestNum = receivedRequests.length;
    receivedRequests.push(url);

    if (mockFetches[requestNum]) {
        return mockFetches[requestNum](url, init);
    }

    console.error("Received fetch but no mock defined!");
};

const mockQfpayRequest = (endpoint, result) => {
    mockFetches.push((url, init) => {
        if (!url.startsWith("https://1.2.3.4:9001/api/pos/")) {
            console.error(`URL ${url} does not match expected`);
            return;
        }
        if (init.method !== "POST") {
            console.error(`Expected POST request, got ${init.method}`);
            return;
        }
        const receivedEndpoint = url.replace("https://1.2.3.4:9001/api/pos/", "");
        if (receivedEndpoint !== endpoint) {
            console.error(`Expected endpoint '${endpoint}', got '${receivedEndpoint}'`);
            return;
        }
        if (init.body !== '"mockPayload"') {
            console.error(`Unexpected request body: ${init.body}`);
            return;
        }

        expect.step(endpoint);

        if (result instanceof Error) {
            throw result;
        }

        return new Response(JSON.stringify(result));
    });
    mockFetch(qfpayMockFetch);
};

beforeEach(() => {
    mockFetches.splice(0);
    receivedRequests.splice(0);
});

test("calls payment terminal to start payment", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodQfPay(1));
    mockQfpayRequest("trade", { respcd: "6000", data: "{}" });

    await paymentMethod.startPayment(5.0, 1, {}, () => {});

    expect.verifySteps(["trade"]);
});

test("calls payment terminal to reverse payment", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodQfPay(1));
    mockQfpayRequest("cancel", { respcd: "6000", data: "{}" });

    await paymentMethod.startReversal(5.0, 1, "TEST", {}, () => {});

    expect.verifySteps(["cancel"]);
});

test("calls payment terminal to cancel payment", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodQfPay(1));
    mockQfpayRequest("cancel_request", { respcd: "6000", data: "{}" });

    await paymentMethod.cancelTransaction("TEST");

    expect.verifySteps(["cancel_request"]);
});

test("throws error if terminal returns an error", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodQfPay(1));
    mockQfpayRequest("trade", { respcd: "-1", respmsg: "ERROR" });

    await expect(paymentMethod.startPayment(5.0, 1, {}, () => {})).rejects.toThrow(
        "Error: Error Code: -1\nError Message: ERROR"
    );

    expect.verifySteps(["trade"]);
});

test("throws certificate error if fetch fails", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodQfPay(1));
    mockQfpayRequest("trade", new TypeError("Failed to fetch"));

    await expect(paymentMethod.startPayment(5.0, 1, {}, () => {})).rejects.toThrow(
        "Failed to connect to the QFPay terminal. This might be a certificate issue.\nMake sure you imported the certificates provided by QFPay on this machine."
    );

    expect.verifySteps(["trade"]);
});

test("does not throw error on cancelled payment", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodQfPay(1));
    mockQfpayRequest("trade", { respcd: "6001", respmsg: "Cancelled" });

    await paymentMethod.startPayment(5.0, 1, {}, () => {});

    expect.verifySteps(["trade"]);
});
