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

    // ----- Payment Request -----
    async pay() {
        this.setPaymentStatus("waiting");
        try {
            const success = await this.payment_interface.sendPaymentRequest(this);
            return this.handlePaymentResponse(success);
        } catch (error) {
            this.handlePaymentResponse(false);
            throw error;
        }
    }

    handlePaymentResponse(isPaymentSuccessful) {
        const status = isPaymentSuccessful ? "done" : "retry";
        this.setPaymentStatus(status);
        return isPaymentSuccessful;
    }

    // ----- Payment Cancel -----
    async cancelPayment() {
        this.setPaymentStatus("waitingCancel");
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
            this.setPaymentStatus("retry");
        } else if (this.useTerminal) {
            this.setPaymentStatus("waitingCard");
        } else if (this.useQr) {
            this.setPaymentStatus("waitingScan");
        } else {
            this.setPaymentStatus("waiting");
        }

        return isCancelSuccessful;
    }

    // ----- Payment Force State -----
    forceDone() {
        if (this.isDone()) {
            return;
        }
        this.payment_interface?.onForceDone();
        this.is_forced = true;
        this.setPaymentStatus("done");
    }

    forceCancel() {
        if (this.isDone()) {
            return;
        }
        this.setPaymentStatus("retry");
    }

    /**
     * @param {object} - refundedPaymentLine
     * Override in dependent modules to update the refund payment line with the refunded payment line
     */
    updateRefundPaymentLine(refundedPaymentLine) {}

    /**
     * Duplicates this payment line, similar to the backend copy()
     *
     * @param {object} vals - Values overriding the copied ones.
     * @returns {PosPayment} The new payment line.
     */
    copy(vals = {}) {
        const excludedFields = [
            "id",
            "uuid",
            "create_date",
            "create_uid",
            "write_date",
            "write_uid",
        ];
        const copiedVals = {};
        for (const [name, field] of Object.entries(this.model.fields)) {
            if (
                excludedFields.includes(name) ||
                field.related ||
                field.compute ||
                ["one2many", "many2many"].includes(field.type)
            ) {
                continue;
            }
            copiedVals[name] = this[name];
        }
        return this.model.create({ ...copiedVals, ...vals });
    }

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
