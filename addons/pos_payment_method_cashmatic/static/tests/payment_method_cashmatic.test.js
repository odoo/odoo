import { beforeEach, describe, expect, mockFetch, test } from "@odoo/hoot";
import { PaymentMethodCashmatic } from "@pos_payment_method_cashmatic/payment_method_cashmatic";
import { runTestScope } from "../../../web/static/tests/web_test_helpers";

describe.current.tags("headless");

const mockFetches = [];
const receivedRequests = [];

const cashmaticMockFetch = (url, init) => {
    if (url === "/web/dataset/call_kw/pos.electronic.payment/init_payment_method") {
        return {
            result: {
                cashmatic_ip: "mock-ip",
                cashmatic_username: "mockUser",
                cashmatic_password: "mockPassword",
                cashmatic_use_lna: false,
            },
        };
    }

    const requestNum = receivedRequests.length;
    receivedRequests.push(url);

    if (mockFetches[requestNum]) {
        return mockFetches[requestNum](url, init);
    }

    console.error("Received fetch but no mock defined!");
};

const mockCashmaticRequest = (operation, params, status = 200, result = "", code = 0) => {
    mockFetches.push((url, init) => {
        const parsedUrl = new URL(url);
        if (parsedUrl.host !== "mock-ip" || parsedUrl.pathname !== operation) {
            console.error(`URL ${url} does not match expected`);
            return;
        }
        const body = JSON.parse(init.body);
        for (const [paramKey, paramValue] of Object.entries(params)) {
            if (body[paramKey] !== paramValue) {
                console.error(
                    `Parameter '${paramKey}' does not match, expected '${paramValue}' but got '${body[paramKey]}'`
                );
                return;
            }
        }

        expect.step(operation);

        if (status instanceof Error) {
            throw status;
        }

        return new Response(
            JSON.stringify({
                code,
                message: typeof result === "string" ? result : "",
                data: typeof result === "object" ? result : null,
            }),
            { status }
        );
    });
    mockFetch(cashmaticMockFetch);
};

beforeEach(() => {
    mockFetches.splice(0);
    receivedRequests.splice(0);
});

test("startPayment makes expected calls", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest("/api/transaction/StartPayment", {
        amount: 5.0,
    });

    const result = await cashmatic.startPayment(5.0, 1, {});

    expect(result.transaction_id.endsWith("/1")).toBe(true);
    expect(result.status).toBe("pending");
    expect(cashmatic.amountInserted()).toBe(0);
    expect.verifySteps(["/api/transaction/StartPayment"]);
});

test("startRefund makes expected calls", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest("/api/transaction/StartWithdrawal", {
        amount: 5.0,
    });

    const result = await cashmatic.startRefund(5.0, 1, {});

    expect(result.transaction_id.endsWith("/1")).toBe(true);
    expect(result.status).toBe("pending");
    expect.verifySteps(["/api/transaction/StartWithdrawal"]);
});

test("cancelTransaction makes expected calls", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest("/api/transaction/CancelPayment", {});

    await cashmatic.cancelTransaction("TEST");

    expect.verifySteps(["/api/transaction/CancelPayment"]);
});

test("getTransactionStatus for pending transaction makes expected calls", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest("/api/device/ActiveTransaction", {}, 200, {
        operation: "processing",
        inserted: 500,
    });

    const result = await cashmatic.getTransactionStatus("TEST");

    expect(result.status).toBe("pending");
    expect(cashmatic.amountInserted()).toBe(5);
    expect.verifySteps(["/api/device/ActiveTransaction"]);
});

test("getTransactionStatus for finished transaction makes expected calls", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    let dialogMessage = null;
    cashmatic.dialog = {
        add: (component, props) => {
            dialogMessage = props.body;
        },
    };
    mockCashmaticRequest("/api/device/ActiveTransaction", {}, 200, {
        operation: "idle",
    });
    mockCashmaticRequest("/api/device/LastTransaction", {}, 200, {
        inserted: 650,
        dispensed: 100,
        notDispensed: 50,
    });

    const result = await cashmatic.getTransactionStatus("TEST");

    expect(result.status).toBe("paid");
    expect(result.final_amount).toBe(5.5);
    expect(cashmatic.amountInserted()).toBe(null);
    expect(dialogMessage).toBe(
        "The cash machine could not dispense 0.50. Please give the remaining amount to the customer manually."
    );
    expect.verifySteps(["/api/device/ActiveTransaction", "/api/device/LastTransaction"]);
});

test("API errors are thrown", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest(
        "/api/transaction/StartPayment",
        {
            amount: 5.0,
        },
        200,
        "ERROR",
        -1
    );

    await expect(cashmatic.startPayment(5.0, 1, {})).rejects.toThrow("ERROR");
    expect.verifySteps(["/api/transaction/StartPayment"]);
});

test("HTTP errors are thrown", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest(
        "/api/transaction/StartPayment",
        {
            amount: 5.0,
        },
        500
    );

    await expect(cashmatic.startPayment(5.0, 1, {})).rejects.toThrow("500");
    expect.verifySteps(["/api/transaction/StartPayment"]);
});

test("Network errors are thrown", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest(
        "/api/transaction/StartPayment",
        {
            amount: 5.0,
        },
        new TypeError("ERROR")
    );

    await expect(cashmatic.startPayment(5.0, 1, {})).rejects.toThrow("ERROR");
    expect.verifySteps(["/api/transaction/StartPayment"]);
});

test("Token is renewed automatically", async () => {
    const cashmatic = await runTestScope(() => new PaymentMethodCashmatic(1));
    mockCashmaticRequest(
        "/api/transaction/StartPayment",
        {
            amount: 5.0,
        },
        401
    );
    mockCashmaticRequest("/api/user/RenewToken", {}, 200, { token: "TOKEN" });
    mockCashmaticRequest("/api/transaction/StartPayment", {
        amount: 5.0,
    });

    await cashmatic.startPayment(5.0, 1, {});

    expect(cashmatic.token).toBe("TOKEN");
    expect.verifySteps([
        "/api/transaction/StartPayment",
        "/api/user/RenewToken",
        "/api/transaction/StartPayment",
    ]);
});
