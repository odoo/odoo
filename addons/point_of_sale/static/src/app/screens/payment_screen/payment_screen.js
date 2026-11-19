import { _t } from "@web/core/l10n/translation";
import { parseFloat } from "@web/views/fields/parsers";
import { formatCurrency } from "@web/core/currency";
import { useErrorHandlers, useAsyncLockedMethod } from "@point_of_sale/app/hooks/hooks";
import { registry } from "@web/core/registry";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";

import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";
import { DatePickerPopup } from "@point_of_sale/app/components/popups/date_picker_popup/date_picker_popup";
import { ForcePaymentDialog } from "@point_of_sale/app/screens/payment_screen/force_payment_dialog/force_payment_dialog";

import { PaymentScreenPaymentLines } from "@point_of_sale/app/screens/payment_screen/payment_lines/payment_lines";
import { PaymentScreenStatus } from "@point_of_sale/app/screens/payment_screen/payment_status/payment_status";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { Component, onMounted } from "@odoo/owl";
import { Numpad, enhancedButtons } from "@point_of_sale/app/components/numpad/numpad";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

export class PaymentScreen extends Component {
    static template = "point_of_sale.PaymentScreen";
    static components = {
        Numpad,
        PaymentScreenPaymentLines,
        PaymentScreenStatus,
        PriceFormatter,
    };
    static props = {
        orderUuid: String,
    };

    setup() {
        this.pos = usePos();
        this.ui = useService("ui");
        this.dialog = useService("dialog");
        this.addOwnedDialog = useOwnedDialogs();
        this.invoiceService = useService("account_move");
        this.notification = useService("notification");
        this.payment_methods_from_config = this.configPaymentMethods || [];
        this.numberBuffer = useService("number_buffer");
        this.numberBuffer.use(this._getNumberBufferConfig);
        useRouterParamsChecker();
        useErrorHandlers();
        this.payment_interface = null;
        this.error = false;
        this.validateOrder = useAsyncLockedMethod(this.validateOrder);
        onMounted(this.onMounted);
    }

    get configPaymentMethods() {
        return this.pos.config.payment_method_ids.slice().sort((a, b) => a.sequence - b.sequence);
    }
    async validateOrder(isForceValidate = false) {
        const validation = new OrderPaymentValidation(this.validationOptions);
        await validation.validateOrder(isForceValidate);
    }

    onMounted() {
        const order = this.pos.getOrder();

        for (const payment of order.payment_ids) {
            const pmid = payment.payment_method_id.id;
            if (!this.pos.config.payment_method_ids.map((pm) => pm.id).includes(pmid)) {
                payment.delete({ backend: true });
            }
        }

        //Activate the invoice option for refund orders if the original order was invoiced.
        const currentOrder = this.currentOrder;
        if (currentOrder.isRefund) {
            this.pos.ensureRefundedOrderLoaded(currentOrder).then(() => {
                if (this.shouldInvoiceRefund(currentOrder)) {
                    currentOrder.setToInvoice(true);
                }
            });
        }
    }

    shouldInvoiceRefund(order) {
        return Boolean(order.refunded_order_id?.isToInvoice());
    }

    get validationOptions() {
        const opts = {
            pos: this.pos,
            orderUuid: this.currentOrder.uuid,
        };
        // Fast payment should be applied in the following cases:
        // 1. When there are no existing payment lines, but a payment method is configured.
        // 2. When the customer's due has been settled (i.e., a negative payment entry exists).
        //    In this case, the negative payment line is present in `paymentLines` but not shown in the UI,
        //    so `fastPayment` should still be triggered by passing `opts`.
        if (
            !this.paymentLines.length ||
            (!this.currentOrder.is_refund &&
                this.paymentLines.length === 1 &&
                this.paymentLines[0].payment_method_id.type === "pay_later" &&
                this.pos.currency.isNegative(this.paymentLines[0].amount))
        ) {
            opts.fastPaymentMethod = this.payment_methods_from_config[0];
        }
        return opts;
    }

    getNumpadButtons() {
        const colorClassMap = {
            [this.env.services.localization.decimalPoint]: "o_colorlist_item_numpad_color_6",
            Backspace: "o_colorlist_item_numpad_color_1",
            "+10": "o_colorlist_item_numpad_color_10",
            "+20": "o_colorlist_item_numpad_color_10",
            "+50": "o_colorlist_item_numpad_color_10",
            "-": "o_colorlist_item_numpad_color_3",
        };

        return enhancedButtons().map((button) => ({
            ...button,
            class: `${colorClassMap[button.value] || ""}`,
        }));
    }

    showMaxValueError() {
        this.dialog.add(AlertDialog, {
            title: _t("Maximum value reached"),
            body: _t(
                "The amount cannot be higher than the due amount if you don't have a cash payment method configured."
            ),
        });
    }
    get uiBackText() {
        return this.pos.config.set_tip_after_payment && this.currentOrder.toBeValidate()
            ? _t("Keep Open")
            : _t("Back");
    }
    get _getNumberBufferConfig() {
        const config = {
            // When the buffer is updated, trigger this event.
            // Note that the component listens to it.
            triggerAtInput: () => this.updateSelectedPaymentline(),
            useWithBarcode: true,
        };

        return config;
    }
    get currentOrder() {
        return this.pos.models["pos.order"].getBy("uuid", this.props.orderUuid);
    }
    get isRefundOrder() {
        return this.currentOrder.isRefund;
    }
    get paymentLines() {
        return this.currentOrder.payment_ids;
    }
    get selectedPaymentLine() {
        return this.currentOrder.getSelectedPaymentline();
    }
    makeAnimation() {
        this.pos.addAnimation = true;
        setTimeout(() => (this.pos.addAnimation = false), 1000);
    }
    async addNewPaymentLine(paymentMethod) {
        if (this.pos.paymentTerminalInProgress && paymentMethod.use_payment_terminal) {
            this.dialog.add(AlertDialog, {
                title: _t("Oh snap !"),
                body: _t("There is already an electronic payment in progress."),
            });
            return;
        }

        if (this.paymentLines.length === 0) {
            this.makeAnimation();
        }
        // original function: click_paymentmethods
        const result = this.currentOrder.addPaymentline(paymentMethod);
        if (result.status) {
            this.numberBuffer.set(result.data.amount.toString());
            if (!this.isRefundOrder && paymentMethod.payment_method_type === "qr_code") {
                const newPaymentLine = this.paymentLines.at(-1);
                this.sendPaymentRequest(newPaymentLine);
            }
            return true;
        } else {
            this.dialog.add(AlertDialog, {
                title: _t("Oh snap !"),
                body: result.data,
            });
            return false;
        }
    }
    updateSelectedPaymentline(amount = false) {
        if (this.paymentLines.every((line) => line.paid)) {
            this.currentOrder.addPaymentline(this.payment_methods_from_config[0]);
        }
        if (!this.selectedPaymentLine) {
            return;
        } // do nothing if no selected payment line
        if (amount === false) {
            if (this.numberBuffer.get() === null) {
                amount = null;
            } else if (this.numberBuffer.get() === "") {
                amount = 0;
            } else {
                amount = this.numberBuffer.getFloat();
            }
        }
        // disable changing amount on paymentlines with running or done payments on a payment terminal
        const payment_terminal = this.selectedPaymentLine.payment_method_id.payment_terminal;
        const hasCashPaymentMethod = this.payment_methods_from_config.some(
            (method) => method.type === "cash"
        );
        if (
            !hasCashPaymentMethod &&
            amount > this.currentOrder.remainingDue + this.selectedPaymentLine.amount
        ) {
            this.selectedPaymentLine.setAmount(0);
            this.numberBuffer.set(this.currentOrder.remainingDue.toString());
            amount = this.currentOrder.remainingDue;
            this.showMaxValueError();
        }
        if (
            payment_terminal &&
            !["pending", "retry"].includes(this.selectedPaymentLine.getPaymentStatus())
        ) {
            return;
        }
        if (amount === null) {
            this.deletePaymentLine(this.selectedPaymentLine.uuid);
        } else {
            this.selectedPaymentLine.setAmount(amount);
        }
    }
    disableInvoiceBtn() {
        return Boolean(this.currentOrder?.refunded_order_id?.isToInvoice());
    }
    async toggleIsToInvoice() {
        if (!this.pos.config.canInvoice) {
            this.notification.add(
                _t("To enable invoice creation, please add a journal for it in the settings."),
                { type: "warning" }
            );
            return;
        }

        this.currentOrder.setToInvoice(!this.currentOrder.isToInvoice());
    }
    async addTip() {
        const tip = this.pos.getTip();
        const change = Math.abs(this.currentOrder.change);
        const amount = tip.amount === 0 && change > 0 ? change : tip.amount;

        this.dialog.add(NumberPopup, {
            title: tip.amount > 0 ? _t("Change Tip") : _t("Add Tip"),
            startingValue:
                tip.type === "percent"
                    ? String(tip.value || 0)
                    : formatCurrency(tip.amount || amount || 0),
            startingType: tip.type || "fixed",
            types: [
                { name: "fixed", symbol: this.pos.currency.symbol },
                { name: "percent", symbol: "%" },
            ],
            getPayload: (newValue, type) =>
                this.onNewTip({ newValue, type, currentTipAmount: tip.amount, change }),
            formatDisplayedValue: (value, type) => {
                if (type === "fixed") {
                    return this.env.utils.formatCurrency(parseFloat(value), this.pos.currency);
                }
                if (type === "percent") {
                    return `${value} %`;
                }
                return value;
            },
        });
    }
    async onNewTip({ newValue, type, currentTipAmount, change }) {
        if (newValue === undefined) {
            return;
        }

        const tipAmount = this.computeNewTip({ value: newValue, type, currentTipAmount });
        await this.pos.setTip(tipAmount, type, newValue);

        const pLine =
            this.selectedPaymentLine &&
            (!this.selectedPaymentLine.isElectronic() ||
                this.selectedPaymentLine.getPaymentStatus() === "pending")
                ? this.selectedPaymentLine
                : false;

        if (!pLine || tipAmount === currentTipAmount) {
            this.notification.add(
                _t(
                    "The tip has been added to the order. However,the selected payment line does not allow tips to be added."
                )
            );
            return;
        }
        const tipDifference = tipAmount - (currentTipAmount || 0);
        const tipToAdd = change <= 0 ? tipDifference : Math.max(0, tipDifference - change);
        pLine.setAmount(pLine.getAmount() + tipToAdd);
    }
    computeNewTip({ value, type, currentTipAmount = 0 }) {
        const valueParsed = typeof value === "string" ? parseFloat(value) : value;
        if (isNaN(valueParsed)) {
            return 0;
        }
        let tip = valueParsed;
        if (type === "percent") {
            const total = this.currentOrder.priceIncl - currentTipAmount;
            tip = (total * valueParsed) / 100;
        }
        return this.pos.currency.round(tip);
    }
    async toggleShippingDatePicker() {
        this.dialog.add(DatePickerPopup, {
            title: _t("Select the shipping date"),
            defaultValue: this.currentOrder.shipping_date,
            getPayload: (shippingDate) => {
                this.currentOrder.shipping_date = shippingDate;
            },
        });
    }
    deletePaymentLine(uuid) {
        const line = this.paymentLines.find((line) => line.uuid === uuid);
        if (line.payment_method_id.payment_method_type === "qr_code") {
            this.currentOrder.removePaymentline(line);
            this.numberBuffer.reset();
            return;
        }
        // If a paymentline with a payment terminal linked to
        // it is removed, the terminal should get a cancel
        // request.
        const preCancelStatus = line.getPaymentStatus();
        if (["waiting", "waitingCard", "timeout"].includes(preCancelStatus)) {
            line.setPaymentStatus("waitingCancel");
            line.payment_method_id.payment_terminal
                .sendPaymentCancel(this.currentOrder, uuid)
                .then((success) => {
                    if (success) {
                        this.currentOrder.removePaymentline(line);
                        this.numberBuffer.reset();
                    } else {
                        line.setPaymentStatus(preCancelStatus);
                    }
                });
        } else if (line.getPaymentStatus() !== "waitingCancel") {
            this.currentOrder.removePaymentline(line);
            this.numberBuffer.reset();
        }
    }
    selectPaymentLine(uuid) {
        const line = this.paymentLines.find((line) => line.uuid === uuid);
        this.currentOrder.selectPaymentline(line);
        this.numberBuffer.reset();
    }

    paymentMethodImage(paymentMethod) {
        if (paymentMethod.image) {
            return `/web/image/pos.payment.method/${paymentMethod.id}/image`;
        } else if (paymentMethod.type === "cash") {
            return "/point_of_sale/static/src/img/money.png";
        } else if (paymentMethod.type === "pay_later") {
            return "/point_of_sale/static/src/img/pay-later.png";
        } else {
            return "/point_of_sale/static/src/img/card-bank.png";
        }
    }

    async sendPaymentRequest(line) {
        // Other payment lines can not be reversed anymore
        this.pos.paymentTerminalInProgress = true;
        this.numberBuffer.capture();
        this.paymentLines.forEach(function (line) {
            line.can_be_reversed = false;
        });

        let isPaymentSuccessful = false;
        if (line.payment_method_id.payment_method_type === "qr_code") {
            const resp = await this.pos.showQR(line);
            isPaymentSuccessful = line.handlePaymentResponse(resp);
        } else {
            isPaymentSuccessful = await line.pay();
        }

        // Automatically validate the order when after an electronic payment,
        // the current order is fully paid and due is zero.
        this.pos.paymentTerminalInProgress = false;
        const config = this.pos.config;
        const currentOrder = line.pos_order_id;
        if (
            isPaymentSuccessful &&
            currentOrder.toBeValidate() &&
            config.auto_validate_terminal_payment &&
            !currentOrder.isRefundInProcess()
        ) {
            this.validateOrder(false);
        }
    }
    async sendPaymentCancel(line) {
        const payment_terminal = line.payment_method_id.payment_terminal;
        line.setPaymentStatus("waitingCancel");
        const isCancelSuccessful = await payment_terminal.sendPaymentCancel(
            this.currentOrder,
            line.uuid
        );
        if (isCancelSuccessful) {
            line.setPaymentStatus("retry");
            this.pos.paymentTerminalInProgress = false;
        } else {
            line.setPaymentStatus("waitingCard");
        }
    }
    async sendPaymentReverse(line) {
        const payment_terminal = line.payment_method_id.payment_terminal;
        line.setPaymentStatus("reversing");

        const isReversalSuccessful = await payment_terminal.sendPaymentReversal(line.uuid);
        if (isReversalSuccessful) {
            line.setAmount(0);
            line.setPaymentStatus("reversed");
        } else {
            line.can_be_reversed = false;
            line.setPaymentStatus("done");
        }
    }
    confirmForceAction(line, body, action) {
        this.addOwnedDialog(ForcePaymentDialog, {
            title: _t("Warning"),
            body,
            line,
            confirmLabel: _t("Discard"),
            cancelLabel: _t("Validate"),
            cancel: action,
            dismiss: () => {},
        });
    }
    sendForceDone(line) {
        this.confirmForceAction(
            line,
            _t("Are you sure you want to force the ongoing payment?"),
            () => {
                line.forceDone();
                this.pos.paymentTerminalInProgress = false;
                const currentOrder = line.pos_order_id;
                if (
                    currentOrder.toBeValidate() &&
                    this.pos.config.auto_validate_terminal_payment &&
                    !currentOrder.isRefundInProcess()
                ) {
                    this.validateOrder(false);
                }
            }
        );
    }
    sendForceCancel(line) {
        this.confirmForceAction(
            line,
            _t("Are you sure you want to cancel the ongoing payment?"),
            () => line.forceCancel()
        );
    }
    async clickTableGuests() {
        this.pos.setCustomerCount();
    }
}

registry.category("pos_pages").add("PaymentScreen", {
    name: "PaymentScreen",
    component: PaymentScreen,
    route: `/pos/ui/${odoo.pos_config_id}/payment/{string:orderUuid}`,
    params: {
        orderUuid: true,
    },
});
