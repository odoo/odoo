/* global posmodel */

import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import { inLeftSide } from "@point_of_sale/../tests/pos/tours/utils/common";
import { isSyncStatusConnected } from "@point_of_sale/../tests/pos/tours/utils/chrome_util";

export function nbOrdersIs(nb) {
    return [
        {
            trigger: `.ticket-screen .order-row:count(${nb})`,
        },
    ];
}
export function clickDiscard() {
    return {
        content: "go back",
        trigger: ".ticket-screen button.discard",
        run: "click",
    };
}
export function selectOrder(orderName) {
    return [
        {
            trigger: `.ticket-screen .order-row:contains(${orderName})`,
            run: "click",
        },
        {
            trigger: `.ticket-screen .order-row:contains(${orderName}).highlight`,
        },
    ];
}
export function selectOrderByPrice(price) {
    return [
        {
            trigger: `.ticket-screen .order-row:contains("${price}")`,
            run: "click",
        },
        {
            trigger: `.ticket-screen .order-row.active:contains("${price}")`,
        },
    ];
}
export function doubleClickOrder(orderName) {
    return [
        {
            trigger: `.ticket-screen .order-row:contains("${orderName}")`,
            run: "dblclick",
        },
    ];
}
export function loadSelectedOrder() {
    return [
        ProductScreen.clickReview(),
        {
            trigger: ".ticket-screen .pads .button.validation.load-order-button:not(.syncing)",
            run: "click",
        },
    ];
}
export function deleteOrder(orderName) {
    return [
        {
            isActive: ["mobile"],
            trigger: `.ticket-screen .order-row > div:contains("${orderName}")`,
            run: "click",
        },
        {
            isActive: ["mobile"],
            trigger: `.ticket-screen .order-row:has(div:contains("${orderName}")) .btn-danger`,
            run: "click",
        },
        {
            isActive: ["desktop"],
            trigger: `.ticket-screen .orders .order-row > td:contains("${orderName}") ~ td.text-end button.btn-hover-danger`,
            run: "click",
        },
    ];
}
export function selectFilter(name) {
    return [
        {
            trigger: `.ticket-screen .status-tabs button:contains("${name}")`,
            run: "click",
        },
        {
            trigger: `.ticket-screen .status-tabs button.active:contains("${name}")`,
        },
    ];
}
export function search(field, searchWord) {
    return [
        {
            trigger: ".pos-search-bar input",
            run: `edit ${
                field !== "Invoice Number"
                    ? searchWord
                    : "TSJ/" + new Date().getFullYear() + "/" + searchWord
            }`,
        },
        ...(searchWord
            ? [
                  suggestionIsOnTop(field),
                  {
                      trigger: `.pos-search-bar .search ul li:contains("${field}")`,
                      run: "click",
                  },
              ]
            : []),
    ];
}
export function removeSearch(field) {
    return [
        {
            trigger: `.pos-search-bar .o_searchview_facet:has(.o_searchview_facet_label:contains("${field}")) .o_facet_remove`,
            run: "click",
        },
        {
            trigger: `.pos-search-bar:not(:has(.o_searchview_facet_label:contains("${field}")))`,
        },
    ];
}
/**
 * A tour clicks the element directly, so it would not notice a suggestion that is
 * painted behind the order list. Assert it is the topmost element at its own center.
 */
export function suggestionIsOnTop(field) {
    return {
        content: `the "${field}" search suggestion must not be covered by another element`,
        // The startup loader stays in the DOM (invisible) for a second after hiding.
        trigger: `body:not(:has(.pos-loader)) .pos-search-bar .search ul li:contains("${field}")`,
        run: function () {
            const rect = this.anchor.getBoundingClientRect();
            // Toasts (e.g. the blocked invoice popup warning) overlay every screen by design.
            const topMost = document
                .elementsFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
                .find((el) => !el.closest(".o_notification_manager"));
            if (topMost !== this.anchor && !this.anchor.contains(topMost)) {
                throw new Error(
                    `The "${field}" search suggestion is hidden behind <${topMost?.tagName} class="${topMost?.className}">`
                );
            }
        },
    };
}
export function settleTips() {
    return [
        {
            trigger: ".ticket-screen .controls .settle-tips",
            run: "click",
        },
        isSyncStatusConnected(),
    ];
}
export function clickControlButton(name) {
    return [
        ProductScreen.clickReview(),
        {
            trigger: `.ticket-screen ${ProductScreen.controlButtonTrigger(name)}`,
            run: "click",
        },
    ];
}
export function confirmRefund() {
    return [
        ProductScreen.clickReview(),
        {
            trigger: ".ticket-screen .btn-primary.pay-order-button:not(.disabled)",
            run: "click",
        },
    ];
}
export function checkStatus(orderName, status) {
    return [
        {
            isActive: ["desktop"],
            trigger: `.ticket-screen tbody tr > td:contains("${orderName}") ~ td .badge:contains(${status})`,
        },
        {
            isActive: ["mobile"],
            trigger: `.ticket-screen .order-row > div:contains("${orderName}") ~ div .badge:contains(${status})`,
        },
    ];
}
/**
 * Check if the nth row contains the given string.
 * Note that 1st row is the header-row.
 * @param {boolean | undefined} viewMode true if in mobile view, false if in desktop, undefined if in both views.
 */
export function nthRowContains(n, string, viewMode) {
    return [
        {
            isActive: [viewMode ? "mobile" : "desktop"],
            trigger: `.ticket-screen .orders tbody .order-row:nth-child(${n}):contains("${string}")`,
        },
    ];
}
export function checkOrderDetailsDialog(orderRef, totalPayment, payments) {
    const steps = [
        {
            trigger: `.modal-content .field-details:contains("Order Reference"):contains(${orderRef})`,
        },
        {
            trigger: ".modal-content .field-details:contains('Origin')",
        },
        {
            trigger: `.modal-content h3:contains("Payment Info")`,
        },
        {
            trigger: `.modal-content .text-success:contains(${totalPayment})`,
        },
    ];
    for (const pm in payments) {
        steps.push({
            trigger: `.modal-content .row:has(.fw-medium:contains("${pm}")):has(.fw-medium:contains(${payments[pm]}))`,
        });
    }
    return steps;
}
export function nthRowIsHighlighted(n) {
    return [
        {
            trigger: ".ticket-screen .order-row.highlight",
        },
    ];
}
export function nthRowNotContains(n, string, viewMode) {
    return [
        {
            isActive: [viewMode ? "mobile" : "desktop"],
            trigger: `.ticket-screen .orders tbody .order-row:nth-child(${n}):not(:contains("${string}"))`,
        },
    ];
}
export function contains(string) {
    return [
        {
            trigger: `.ticket-screen .orders:contains("${string}")`,
        },
    ];
}
export function filterIs(name) {
    return [
        {
            trigger: `.ticket-screen .status-tabs button.active:contains("${name}")`,
        },
    ];
}
export function orderIsInvoiced(orderNumber) {
    return [
        {
            content: `wait for order ${orderNumber} to be invoiced`,
            // The order list is hidden on mobile once an order is selected.
            trigger: ".ticket-screen",
            async run({ waitUntil }) {
                // The number shown can be the order name or the end of the receipt number.
                const order = posmodel.models["pos.order"].find(
                    (o) => o.getName() === orderNumber || o.pos_reference?.endsWith(orderNumber)
                );
                if (!order) {
                    throw new Error(`Order ${orderNumber} not found`);
                }
                await waitUntil(() => order.is_singly_invoiced, { timeout: 10000 });
            },
        },
    ];
}
export function toRefundTextContains(text, product) {
    if (!product) {
        return inLeftSide({
            trigger: `.ticket-screen .qty .refund:contains("${text}")`,
        });
    }
    return inLeftSide({
        trigger: `.ticket-screen .product-name:contains("${product}"):has(.refund:contains("${text}"))`,
    });
}
export function toRefundQtyIs(qty) {
    return inLeftSide({
        content: `the quantity to refund is exactly ${qty}`,
        trigger: ".ticket-screen .qty .refund",
        run() {
            const shown = this.anchor.textContent.trim();
            if (shown !== qty) {
                throw new Error(`Expected ${qty} to refund, got ${shown}`);
            }
        },
    });
}
export function refundedNoteContains(text) {
    return inLeftSide({
        trigger: `.ticket-screen .refund-note:contains("${text}")`,
    });
}
export function noLinesToRefund() {
    return inLeftSide({
        content: "No lines are marked for to refund or refunding",
        trigger: ".ticket-screen:not(:has(.to-refund-highlight))",
    });
}
export function tipContains(amount) {
    return [
        {
            trigger: `.ticket-screen .tip-cell:contains("${amount}")`,
        },
    ];
}
export function back() {
    return {
        isActive: ["mobile"],
        trigger: ".back-button",
        run: "click",
    };
}

export function clickFilterButton(buttonText) {
    return [
        {
            trigger: `.filter-buttons button:contains("${buttonText}")`,
            run: "click",
        },
    ];
}
export function checkCameraIsOpen() {
    return {
        content: "Verify that the camera view is visible in the left pane.",
        trigger: ".ticket-screen .leftpane .o_crop_container",
    };
}

export function noOrderIsThere() {
    return {
        content: "No orders should be visible on the Ticket Screen",
        trigger: ".ticket-screen:not(:has(.order-row))",
    };
}

export function isReady() {
    return {
        content: "Wait for the Ticket Screen to be ready",
        trigger: ".ticket-screen:not(.loading-orders)",
    };
}

export function isShown() {
    return [
        {
            content: "ticket screen is shown",
            trigger: ".pos .ticket-screen",
        },
    ];
}

export function checkCustomerAddress(addressText) {
    return [
        {
            isActive: ["desktop"],
            trigger: `.ticket-screen tbody tr > td:contains("${addressText}")`,
        },
    ];
}

export function sendEmail(email, expectSuccess = true) {
    return [
        ...clickControlButton("Send"),
        {
            trigger: ".send-receipt-email-input",
            run: `edit ${email}`,
        },
        {
            trigger: `.modal-body [data-icon='send']`,
            run: "click",
        },
        ...(expectSuccess ? [{ trigger: `.o_notification_manager .o_notification_progress` }] : []),
        back(),
    ];
}
