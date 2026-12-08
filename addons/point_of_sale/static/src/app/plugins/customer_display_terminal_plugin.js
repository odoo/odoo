import { Plugin } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { getColorScheme } from "@point_of_sale/utils";
import { useWebRtc } from "@point_of_sale/app/webrtc/webrtc_plugin";

/**
 * Terminal half of the customer display: derives the payload from the current
 * order and dispatches it to the displays.
 *
 * The payloads go over WebRTC to the displays connected to this terminal, and
 * through the server to the ones whose channel isn't open.
 */
export class CustomerDisplayTerminalPlugin extends Plugin {
    network = useWebRtc("customer_display_terminal");
    // A counter rather than a time: the clock of the device can go back.
    sequence = 0;

    setup() {
        // Everything the terminal is given through `init`: the device
        // identifier, the models, the scale, the receipt data generator...
        // Kept in a single bag so new dependencies can be plugged in without
        // changing `init`'s signature.
        this.context = {};
    }

    /**
     * Joins the network of this terminal and its displays once the config is
     * known. A display that joins, or whose channel opens, gets the current
     * payload.
     *
     * @param {Object} [context] - what this terminal talks with and for:
     *   `identifier`, `configId`, `accessToken`, `models`, `scale`, `GeneratePrinterData`,
     *   `getQrData` and `requestUpdate`. Called again to hand over late dependencies.
     */
    init(context = {}) {
        Object.assign(this.context, context);
        const { configId, identifier, accessToken } = this.context;
        if (this.network.isStarted || !configId || !identifier || !accessToken) {
            return;
        }
        this.network.start({
            configId,
            identifier,
            accessToken,
            onDisplayNeedsUpdate: () => this.context.requestUpdate(),
        });
    }

    /**
     * Whether the terminal has everything it needs to derive a payload.
     */
    get isReady() {
        const { models, GeneratePrinterData } = this.context;
        return Boolean(models && GeneratePrinterData);
    }

    /**
     * Hook to extend the payload sent to the customer display.
     *
     * Override this method to customize the data derived from the order before
     * it is sent (e.g., add extra fields, metadata, or UI-specific flags).
     *
     * @param {Order} order - The current order instance.
     * @returns {Object} Data payload for the customer display.
     */
    _buildDisplayPayload(order) {
        const { models, GeneratePrinterData, getQrData } = this.context;
        const generator = new GeneratePrinterData({ models, order });

        const orderData = generator.generateReceiptData();
        const scale = this.context.scale;

        return {
            ...orderData,
            qrData: getQrData?.() || null,
            displayScreenSaver: false,
            paymentAmountInCurrency: order.paymentAmountInCurrency,
            amountSettlements: order.remainingDueAmount !== order.totalDue && {
                label: order.remainingDueLabel,
                amount: formatCurrency(Math.abs(order.remainingDueAmount), order.orderCurrency.id),
            },
            selectedLineUuid: order.uiState?.selected_orderline_uuid,
            displayTheme: getColorScheme(),
            scaleData: scale?.product && {
                productName: scale.product.name,
                unitPrice: scale.unitPriceString,
                totalPrice: scale.totalPriceString,
                netWeight: scale.netWeightString,
                grossWeight: scale.grossWeightString,
                tare: scale.tareWeightString,
                hardwareTare: scale.hardwareTare,
            },
        };
    }

    sendOrder(order) {
        if (!this.isReady) {
            return;
        }
        this.send(order ? this._buildDisplayPayload(order) : { clearData: true });
    }

    /**
     * Sends `payload` to the displays. `sequence` lets a display drop a payload
     * older than the last one it applied (e.g. a relayed copy arriving late).
     *
     * @param {Object} payload
     */
    send(payload) {
        this.network.broadcast(
            { type: "customer_display_update", payload, sequence: ++this.sequence },
            { replacePending: true }
        );
    }
}
