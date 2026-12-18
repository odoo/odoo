/* global Sha1 */

import { expect, test } from "@odoo/hoot";
import { advanceTime, animationFrame, waitFor } from "@odoo/hoot-dom";
import { ConnectionLostError } from "@web/core/network/rpc";
import { contains, MockServer, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { getFilledOrder, setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as RazorpayUiUtils from "@pos_razorpay/../tests/unit/ui_utils";

const Utils = { ...PosUiUtils, ...RazorpayUiUtils };

definePosModels();

const RAZORPAY_CONFIG = { use_pricelist: false, payment_method_ids: [1, 2, 7] };

test("PosRazorpayTour: an authorized terminal payment validates the order", async () => {
    const store = await setupAndMountPosApp(RAZORPAY_CONFIG);
    const order = store.getOrder();

    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickPayButton();
    await waitFor(".payment-screen");

    await Utils.clickPaymentMethod("Razorpay");
    await Utils.clickPaymentAction("send");

    await waitFor(".feedback-screen");

    const payment = order.payment_ids[0];
    expect(payment.payment_status).toBe("done");
    expect(payment.card_no).toBe("1234");
    expect(payment.card_brand).toBe("VISA");
    expect(payment.transaction_id).toBe("250102070624795E020088174");
    expect(payment.razorpay_p2p_request_id).toBe("250102070607078E010040377");
    expect(payment.payment_ref_no).toMatch(
        Sha1.hash(
            `${store.config.id}/${order.uuid}/${payment.payment_method_id.id}/${store.config.currency_id.name}/${payment.amount}/1`
        )
    );
    expect(order.finalized).toBe(true);
});

test("PosRazorpayCancelTour: a cancelled payment can be retried", async () => {
    let waitingOnDevice = true;
    onRpc("pos.payment.method", "razorpay_fetch_payment_status", () => {
        if (waitingOnDevice) {
            waitingOnDevice = false;
            return { status: "RECEIVED" };
        }
    });

    const store = await setupAndMountPosApp(RAZORPAY_CONFIG);
    const order = store.getOrder();

    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickPayButton();
    await waitFor(".payment-screen");

    await Utils.clickPaymentMethod("Razorpay");
    await Utils.clickPaymentAction("send");

    await waitFor(".paymentline_status_title_waiting_card");
    await Utils.clickPaymentAction("cancel");

    await waitFor(".modal");
    expect(document.querySelector(".modal .modal-title").textContent).toInclude("Razorpay Error");
    expect(document.querySelector(".modal .modal-body").textContent).toInclude(
        "Razorpay POS transaction canceled successfully"
    );
    await contains(".modal .modal-footer .btn-primary").click();
    await animationFrame();

    expect(".payment-screen").toHaveCount(1);
    expect(order.payment_ids[0].payment_status).toBe("retry");

    await Utils.clickPaymentAction("retry");
    await waitFor(".feedback-screen");

    expect(order.payment_ids[0].payment_status).toBe("done");
    expect(order.finalized).toBe(true);
});

test("a connection loss while polling clears the inactivity timer", async () => {
    const store = await setupAndMountPosApp(RAZORPAY_CONFIG);
    const razorpay = store.models["pos.payment.method"].get(7);
    patchWithCleanup(razorpay.payment_interface, {
        _callRazorpay(data, action, line) {
            if (action === "razorpay_fetch_payment_status") {
                return this._handleOdooConnectionFailure(new ConnectionLostError("/rpc"), line);
            }
            return super._callRazorpay(...arguments);
        },
    });
    const order = await getFilledOrder(store);
    const line = order.addPaymentline(razorpay).data;

    expect(await line.pay()).toBe(false);
    expect(line.payment_status).toBe("force_done");

    await advanceTime(90000);
    expect(razorpay.payment_interface.payment_stopped).toBe(false);
});

test("PosRazorpayRefundTour: a paid order is refunded through the terminal", async () => {
    const store = await setupAndMountPosApp(RAZORPAY_CONFIG);

    await Utils.clickDisplayedProduct("TEST");
    await Utils.clickPayButton();
    await waitFor(".payment-screen");
    await Utils.clickPaymentMethod("Razorpay");
    await Utils.clickPaymentAction("send");
    await waitFor(".feedback-screen");

    await Utils.clickNextOrder();
    await waitFor(".product-screen");

    // The terminal references must reach the backend...
    const paidOrderId = store.models["pos.order"].find((o) => o.finalized).id;
    const [serverPayment] = MockServer.env["pos.payment"].search_read([
        ["pos_order_id", "=", paidOrderId],
    ]);
    expect(serverPayment.razorpay_p2p_request_id).toBe("250102070607078E010040377");
    expect(serverPayment.razorpay_reverse_ref_no).toBe("RR6A55BBEA34E2");

    // ...and be reloaded from it, as the refund needs them
    store.data.localDeleteCascade(store.models["pos.order"].get(paidOrderId));
    const [paidOrder] = await store.data.loadServerOrders([["id", "=", paidOrderId]]);
    expect(paidOrder.payment_ids[0].razorpay_p2p_request_id).toBe("250102070607078E010040377");
    expect(paidOrder.payment_ids[0].razorpay_reverse_ref_no).toBe("RR6A55BBEA34E2");

    await Utils.clickOrders();
    await waitFor(".ticket-screen");
    await Utils.selectTicketFilter("Paid");
    await animationFrame();
    await contains('.ticket-screen .order-row:contains("001")').click();
    await animationFrame();

    await Utils.sendBufferKeys("1");
    await animationFrame();

    if (Utils.isMobile()) {
        await Utils.clickTicketReviewButton();
        await Utils.clickTicketAction("Refund");
    } else {
        await contains('.ticket-screen .pads button:contains("Refund")').click();
        await animationFrame();
    }

    await waitFor(".payment-screen");

    const refundOrder = store.getOrder();
    await Utils.clickPaymentMethod("Razorpay");
    const refundPayment = Utils.razorpayPaymentLine(store);
    expect(refundPayment.amount).toBe(-paidOrder.payment_ids[0].amount);
    expect(refundPayment.uiState.transaction_id).toBe(paidOrder.payment_ids[0].transaction_id);
    expect(refundPayment.uiState.razorpay_p2p_request_id).toBe("250102070607078E010040377");

    await Utils.clickPaymentAction("refund");
    await waitFor(".feedback-screen");

    expect(refundPayment.payment_status).toBe("done");
    expect(refundPayment.card_no).toBe("1234");
    expect(refundOrder.finalized).toBe(true);
});
