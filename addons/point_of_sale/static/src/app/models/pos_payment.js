import { registry } from "@web/core/registry";
import { Base } from "./related_models";
import { formatCurrency } from "@point_of_sale/app/models/utils/currency";
import { sortBy } from "@web/core/utils/arrays";
import { generateQRCodeDataUrl } from "@point_of_sale/utils";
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
            transactionId: this.transaction_id,
            amount: formatCurrency(this.amount_currency || this.getAmount(), this.currency),
            provider: this.payment_provider,
        };
    }

    /**
     * Kept in snake_case for consistency with existing model fields.
     * @returns {import("@pos_payment_method/payment_method").PaymentMethod}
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

    get useCashMachine() {
        return this.payment_method_id.useCashMachine;
    }

    get useQr() {
        return this.payment_method_id.useQr;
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
            const isDone = this.isDone();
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

    getPaymentStatus() {
        return this.payment_status;
    }

    setPaymentStatus(value) {
        this.payment_status = value;
    }

    isDone() {
        const status = this.getPaymentStatus();
        return status ? status === "done" : true;
    }

    isProcessing() {
        const status = this.getPaymentStatus();
        return status
            ? ["waiting", "waitingCancel", "waitingCard", "waitingScan", "waitingCapture"].includes(
                  status
              )
            : false;
    }

    isForceDoneAllowed() {
        return true;
    }

    isElectronic() {
        return Boolean(this.getPaymentStatus());
    }

    getRefundedOrder() {
        if (this.amount > 0) {
            return null;
        }
        return this.pos_order_id.refunded_order_id ?? null;
    }

    getRefundedPayment() {
        const refundedOrder = this.getRefundedOrder();
        if (!refundedOrder) {
            return null;
        }
        const eligiblePayments = refundedOrder.payment_ids.filter(
            (payment) =>
                payment.payment_provider === this.payment_provider &&
                payment.amount >= Math.abs(this.amount) &&
                payment.transaction_id
        );
        const sortedPayments = sortBy(eligiblePayments, "amount");
        return sortedPayments.length ? sortedPayments[0] : null;
    }

    _getPaymentCallback() {
        const { promise, resolve, reject } = Promise.withResolvers();
        const callback = (response) => {
            if (response.status === "paid") {
                const fieldsToUpdate = [
                    "card_no",
                    "card_brand",
                    "card_type",
                    "cardholder_name",
                    "payment_method_authcode",
                    "payment_method_issuer_bank",
                    "payment_method_payment_mode",
                    "payment_ref_no",
                ];
                for (const field of fieldsToUpdate) {
                    this[field] = response[field] ?? this[field];
                }
                if (response.metadata) {
                    this.payment_method_metadata = {
                        ...this.payment_method_metadata,
                        ...response.metadata,
                    };
                }
                this.transaction_id = response.final_transaction_id ?? this.transaction_id;
                if (response.final_amount) {
                    this.setAmount(response.final_amount);
                }
                this.handlePaymentResponse(true);
                resolve(response);
            } else if (response.status === "failed") {
                this.handlePaymentResponse(false);
                if (response.error) {
                    reject(new Error(response.error));
                } else {
                    resolve(false);
                }
            }
        };

        return { callback, promise };
    }

    async _startElectronicPayment(completionCallback) {
        const tippingEnabled = Boolean(this.config.iface_tipproduct && this.config.tip_product_id);
        const extraArgs = {
            partner_id: this.pos_order_id.partner_id?.id,
            phone_number: this.pos_order_id.partner_id?.phone,
            order_number: this.pos_order_id.tracking_number,
            order_uuid: this.pos_order_id.uuid,
            payment_uuid: this.uuid,
            shop_name: this.config.name,
            allow_tips: tippingEnabled && !this.config.set_tip_after_payment,
            allow_adjustments:
                (tippingEnabled && this.config.set_tip_after_payment) ||
                this.config.module_pos_restaurant,
        };
        if (this.amount_currency < 0) {
            const paymentToRefund = this.getRefundedPayment();
            if (paymentToRefund && this.payment_interface.supportsReversals()) {
                extraArgs.metadata = paymentToRefund.payment_method_metadata;
                return await this.payment_interface.startReversal(
                    Math.abs(this.amount_currency),
                    this.currency.id,
                    paymentToRefund.transaction_id,
                    extraArgs,
                    completionCallback
                );
            } else {
                return await this.payment_interface.startRefund(
                    Math.abs(this.amount_currency),
                    this.currency.id,
                    extraArgs,
                    completionCallback
                );
            }
        } else {
            return await this.payment_interface.startPayment(
                this.amount_currency,
                this.currency.id,
                extraArgs,
                completionCallback
            );
        }
    }

    // ----- Payment Request -----
    async pay() {
        this.setPaymentStatus("waiting");

        try {
            const { callback, promise } = this._getPaymentCallback();
            const response = await this._startElectronicPayment(callback);
            this.transaction_id = response.transaction_id;

            if (response.status === "pending") {
                if (response.qr_code_img) {
                    this.qr_code = response.qr_code_img;
                } else if (response.qr_code_data) {
                    this.qr_code = generateQRCodeDataUrl(response.qr_code_data, {
                        useThemeQr: true,
                    });
                }
                if (this.useQr) {
                    this.setPaymentStatus("waitingScan");
                } else if (this.useTerminal || this.useCashMachine) {
                    this.setPaymentStatus("waitingCard");
                }
            }

            return promise;
        } catch (error) {
            this.handlePaymentResponse(false);
            throw error;
        }
    }

    async resumePayment() {
        const { callback, promise } = this._getPaymentCallback();
        this.payment_interface.startListening(this.transaction_id, callback);
        return promise;
    }

    async capturePayment() {
        const { callback, promise } = this._getPaymentCallback();
        await this.payment_interface.capturePayment(
            this.amount_currency,
            this.currency.id,
            this.transaction_id,
            { metadata: this.payment_method_metadata },
            callback
        );
        return promise;
    }

    handlePaymentResponse(isPaymentSuccessful) {
        const status = isPaymentSuccessful ? "done" : "retry";
        this.qr_code = null;
        this.setPaymentStatus(status);
        return isPaymentSuccessful;
    }

    // ----- Payment Cancel -----
    async cancelPayment() {
        this.setPaymentStatus("waitingCancel");
        try {
            const result = await this.payment_interface.cancelTransaction(this.transaction_id);
            if (result.error) {
                throw new Error(result.error);
            }
            return this.handlePaymentCancelResponse(result.success ?? true);
        } catch (error) {
            this.handlePaymentCancelResponse(false);
            throw error;
        }
    }

    handlePaymentCancelResponse(isCancelSuccessful) {
        if (isCancelSuccessful) {
            return true;
        }
        if (this.useTerminal || this.useCashMachine) {
            this.setPaymentStatus("waitingCard");
        } else if (this.useQr) {
            this.setPaymentStatus("waitingScan");
        } else {
            this.setPaymentStatus("waiting");
        }

        return false;
    }

    // ----- Payment Force State -----
    forceDone() {
        this.payment_interface?.stopListening(this.transaction_id);
        if (this.isDone()) {
            return;
        }
        this.payment_interface?.cancelTransaction(this.transaction_id).catch((error) => {
            console.error(`Error cancelling transaction after force done: ${error}`);
        });
        this.is_forced = true;
        this.setPaymentStatus("done");
    }

    forceCancel() {
        this.payment_interface?.stopListening(this.transaction_id);
        if (this.isDone()) {
            return;
        }
        this.setPaymentStatus("retry");
    }

    canBeAdjusted() {
        if (this.payment_interface) {
            return Boolean(this.payment_method_metadata?.can_be_adjusted);
        }
        return this.payment_method_id.type !== "cash";
    }

    requiresCapture() {
        if (this.payment_interface) {
            return this.canBeAdjusted() || Boolean(this.payment_method_metadata?.requires_capture);
        }
        return false;
    }

    async adjustAmount(amount) {
        if (!this.payment_interface) {
            return;
        }

        const originalAmount = this.amount;
        this.setAmount(this.amount + amount);
        const { promise, callback } = this._getPaymentCallback();
        await this.payment_interface.adjustPayment(
            this.amount_currency,
            this.currency.id,
            this.transaction_id,
            { metadata: this.payment_method_metadata },
            callback
        );

        return promise.then((result) => {
            if (result.status !== "paid") {
                this.setAmount(originalAmount);
            }
            return result;
        });
    }
}

registry.category("pos_available_models").add(PosPayment.pythonModel, PosPayment);
