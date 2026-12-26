import { registry } from "@web/core/registry";
import { Base } from "./related_models";
import { formatMonetary } from "@web/views/fields/formatters";
const { DateTime } = luxon;

export class PosPayment extends Base {
    static pythonModel = "pos.payment";

    setup(vals) {
        super.setup(...arguments);
        if (!this.payment_date) {
            this.payment_date = DateTime.now();
        }
        this.amount = vals.amount || 0;
        this.ticket = vals.ticket || "";
    }

    initState() {
        super.initState();
        this.uiState = { initStateDate: DateTime.now() };
    }

    get config() {
        return this.models["pos.config"].get(odoo.pos_config_id);
    }

    get currency() {
        return this.foreign_currency_id || this.pos_order_id.currency;
    }

    get isDifferentCurrency() {
        return (
            this.foreign_currency_id &&
            this.foreign_currency_id.id !== this.pos_order_id.currency.id
        );
    }

    getQrPopupProps() {
        return {
            qrCode: this.qr_code,
            amount: formatMonetary(this.amount_currency || this.getAmount(), {
                currencyId: this.currency.id,
            }),
            provider: this.payment_provider,
        };
    }

    /**
     * Kept in snake_case for consistency with existing model fields.
     */
    get payment_interface() {
        return this.payment_method_id.payment_interface;
    }

    /**
     * Kept in snake_case for consistency with existing model fields.
     */
    get payment_provider() {
        return this.payment_method_id.payment_provider;
    }

    get useTerminal() {
        return this.payment_method_id.useTerminal;
    }

    get useQr() {
        return this.payment_method_id.useQr;
    }

    get useBankQrCode() {
        return this.payment_method_id.useBankQrCode;
    }

    get displayName() {
        return this.payment_method_id.name;
    }

    isSelected() {
        return this.pos_order_id?.uiState?.selected_paymentline_uuid === this.uuid;
    }

    setAmount(value, currency = this.pos_order_id.currency) {
        const order = this.pos_order_id;
        order.assertEditable();
        const orderCurrency = order.currency;

        if (currency.id !== orderCurrency.id) {
            this.amount_currency = currency.round(parseFloat(value) || 0);
            this.amount = orderCurrency.convert(this.amount_currency, currency);

            // When this line settles the order in the foreign currency, book the exact amount
            // due in the POS currency: the converted amount can be a few cents off.
            // A pending line is not counted yet in the remaining nor in the amount paid.
            // A line of 0 in the foreign currency stays at 0 in the POS currency.
            const isDone = this.isSettled;
            const remaining =
                order.getRemainingDueCurrency(currency) - (isDone ? 0 : this.amount_currency);
            if (this.amount_currency && currency.isZero(remaining)) {
                const paidByOthers = order.amountPaid - (isDone ? this.amount : 0);
                this.amount = orderCurrency.round(order.totalDue - paidByOthers);
            }
        } else {
            this.amount = orderCurrency.round(parseFloat(value) || 0);
            this.amount_currency = order.convertAmountToCurrency(this.amount, this.currency);
        }
    }

    getAmount() {
        return this.amount || 0;
    }

    get isSettled() {
        return !this.payment_status || this.payment_status === "done";
    }

    get isProcessing() {
        return [
            "waiting",
            "waiting_cancel",
            "waiting_card",
            "waiting_scan",
            "waiting_capture",
            "unknown",
        ].includes(this.payment_status);
    }

    isForceDoneAllowed() {
        return true;
    }

    get isCancellable() {
        return (
            Boolean(this.payment_interface) &&
            ["waiting", "waiting_card", "waiting_scan", "waiting_capture", "unknown"].includes(
                this.payment_status
            )
        );
    }

    get isDeletable() {
        return !["done", "waiting_cancel"].includes(this.payment_status);
    }

    get isAmountEditable() {
        return !this.payment_status || ["pending", "failed"].includes(this.payment_status);
    }

    get isRefund() {
        return this.amount < 0;
    }

    // ----- Payment Request -----
    async pay() {
        this.payment_status = "waiting";
        try {
            const success = await this.payment_interface.sendPaymentRequest(this);
            return this.handlePaymentResponse(success);
        } catch (error) {
            this.handlePaymentResponse(false);
            throw error;
        }
    }

    handlePaymentResponse(isPaymentSuccessful) {
        this.payment_status = isPaymentSuccessful ? "done" : "failed";
        return isPaymentSuccessful;
    }

    // ----- Payment Cancel -----
    async cancelPayment() {
        this.payment_status = "waiting_cancel";
        try {
            const success = await this.payment_interface.sendPaymentCancel(this);
            return this.handlePaymentCancelResponse(success);
        } catch (error) {
            this.handlePaymentCancelResponse(false);
            throw error;
        }
    }

    handlePaymentCancelResponse(isCancelSuccessful) {
        if (isCancelSuccessful) {
            this.payment_status = "failed";
        } else if (this.useTerminal) {
            this.payment_status = "waiting_card";
        } else if (this.useQr) {
            this.payment_status = "waiting_scan";
        } else {
            this.payment_status = "waiting";
        }

        return isCancelSuccessful;
    }

    // ----- Payment Force State -----
    forceDone() {
        if (this.isSettled) {
            return;
        }
        this.payment_interface?.onForceDone();
        this.is_forced = true;
        this.payment_status = "done";
    }

    forceCancel() {
        if (this.isSettled) {
            return;
        }
        this.payment_status = "failed";
    }

    /**
     * @param {object} - refundedPaymentLine
     * Override in dependent modules to update the refund payment line with the refunded payment line
     */
    updateRefundPaymentLine(refundedPaymentLine) {}

    canBeAdjusted() {
        if (this.payment_interface) {
            return this.payment_interface.canBeAdjusted(this.uuid);
        }
        return this.payment_method_id.type !== "cash" && !this.useBankQrCode;
    }

    async adjustAmount(amount) {
        if (this.payment_interface) {
            this.amount += amount;
            await this.payment_interface.sendPaymentAdjust(this.uuid);
        }
    }
}

registry.category("pos_available_models").add(PosPayment.pythonModel, PosPayment);
