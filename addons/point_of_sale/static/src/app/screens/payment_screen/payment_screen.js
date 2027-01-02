import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { parseFloat } from "@web/views/fields/parsers";

import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ForcePaymentDialog } from "@point_of_sale/app/screens/payment_screen/force_payment_dialog/force_payment_dialog";

import { Component, onMounted, useProps, t, usePlugin } from "@odoo/owl";
import { Numpad, enhancedButtons } from "@point_of_sale/app/components/numpad/numpad";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { PaymentScreenPaymentLines } from "@point_of_sale/app/screens/payment_screen/payment_lines/payment_lines";
import { PaymentScreenStatus } from "@point_of_sale/app/screens/payment_screen/payment_status/payment_status";
import { PosNumberBufferPlugin } from "@point_of_sale/app/plugins/pos_number_buffer_plugin";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { localization } from "@web/core/l10n/localization";

export class PaymentScreen extends Component {
    static template = "point_of_sale.PaymentScreen";
    static components = {
        Numpad,
        PaymentScreenPaymentLines,
        PaymentScreenStatus,
        PriceFormatter,
    };
    props = useProps({
        orderUuid: t.string(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = this.pos.dialog;
        this.addOwnedDialog = useOwnedDialogs();
        this.invoiceService = useService("account_move");
        this.notification = this.pos.notification;
        this.payment_methods_from_config = this.configPaymentMethods || [];
        this.numberBuffer = usePlugin(PosNumberBufferPlugin);
        this.numberBuffer.use(this._getNumberBufferConfig);
        this.error = false;

        useRouterParamsChecker(this.constructor.name);
        onMounted(this.onMounted);
    }

    get isForcedToInvoice() {
        return false;
    }

    get configPaymentMethods() {
        return this.pos.config.paymentMethods;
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

    getNumpadButtons() {
        const colorClassMap = {
            [localization.decimalPoint]: "o_colorlist_numpad o_colorlist_color_6",
            Backspace: "o_colorlist_numpad o_colorlist_color_1",
            "+10": "o_colorlist_numpad o_colorlist_color_10",
            "+20": "o_colorlist_numpad o_colorlist_color_10",
            "+50": "o_colorlist_numpad o_colorlist_color_10",
            "-": "o_colorlist_numpad o_colorlist_color_3",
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

    showPaymentMethod(paymentMethod) {
        return (
            (paymentMethod.type !== "pay_later" || this.pos.accessRight.canAccessPaymentMethod) &&
            (!this.isRefundOrder ||
                !paymentMethod.payment_interface ||
                paymentMethod.payment_interface.supports_refunds ||
                false)
        );
    }

    get displayedPaymentMethods() {
        const groups = this.pos.paymentMethods.defaultGroups;
        const displayed = [];
        const seenProviders = new Set();
        for (const pm of this.payment_methods_from_config) {
            if (!this.showPaymentMethod(pm)) {
                continue;
            }
            if (!groups[pm.payment_provider]?.includes(pm)) {
                displayed.push(pm);
                continue;
            }
            const provider = pm.payment_provider;
            if (seenProviders.has(provider)) {
                continue;
            }
            seenProviders.add(provider);
            displayed.push(
                this.pos.paymentMethods.getDefault(provider) || this.getProviderButton(pm)
            );
        }
        return displayed;
    }

    getProviderButton(paymentMethod) {
        const provider = paymentMethod.payment_provider;
        return {
            id: `provider_${provider}`,
            isProvider: true,
            provider,
            name: paymentMethod._payment_provider_name,
            paymentMethod,
        };
    }

    async onClickProvider(provider) {
        const confirmed = await this.pos.paymentMethods.selectDefaults([provider]);
        const paymentMethod = confirmed && this.pos.paymentMethods.getDefault(provider);
        if (paymentMethod) {
            await this.addNewPaymentLine(paymentMethod);
        }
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
    get sortedPaymentLines() {
        return this.paymentLines
            .slice()
            .sort((a, b) => a.uiState.initStateDate - b.uiState.initStateDate);
    }
    get selectedPaymentLine() {
        return this.currentOrder.getSelectedPaymentline();
    }
    makeAnimation() {
        this.pos.addAnimation = true;
        setTimeout(() => (this.pos.addAnimation = false), 1000);
    }
    async addNewPaymentLine(paymentMethod, args = {}) {
        const { status: canSend, message } = paymentMethod.getPaymentInterfaceStates({
            order: this.currentOrder,
        });
        if (!canSend) {
            this.dialog.add(AlertDialog, { title: _t("Oh snap !"), body: message });
            return;
        }

        if (this.paymentLines.length === 0) {
            this.makeAnimation();
        }

        const pmCurrency = args.currency || this.pos.config.currency_id;
        if (this.paymentLines.length && this.paymentLines[0].currency !== pmCurrency) {
            this.dialog.add(AlertDialog, {
                title: _t("Oh snap !"),
                body: "Only one currency by order is allowed",
            });
            return;
        }

        const result = this.currentOrder.addPaymentline(paymentMethod, args);
        if (result.status) {
            this.numberBuffer.set(result.data.amount.toString());
            if (!this.isRefundOrder && paymentMethod.useBankQrCode) {
                const newPaymentLine = this.paymentLines.at(-1);
                this.sendPaymentRequest(newPaymentLine);
            }
            return true;
        } else {
            this.dialog.add(AlertDialog, {
                title: _t("Oh snap !"),
                body: result.data,
                size: result.size,
            });
            return false;
        }
    }
    updateSelectedPaymentline(amount = false) {
        if (!this.paymentLines.length) {
            const pm = this.payment_methods_from_config[0];
            this.currentOrder.addPaymentline(
                this.pos.paymentMethods.getDefault(pm.payment_provider) || pm
            );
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
        // disable changing amount on paymentlines with running or done payments on a payment interface
        const payment_interface = this.selectedPaymentLine.payment_interface;
        const hasCashPaymentMethod = this.payment_methods_from_config.some(
            (method) => method.type === "cash"
        );
        if (
            !hasCashPaymentMethod &&
            amount > this.currentOrder.remainingDue + this.selectedPaymentLine.amount
        ) {
            this.selectedPaymentLine.setAmount(0, this.selectedPaymentLine.currency);
            this.numberBuffer.set(this.currentOrder.remainingDue.toString());
            amount = this.currentOrder.remainingDue;
            this.showMaxValueError();
        }
        if (
            payment_interface &&
            !["pending", "retry"].includes(this.selectedPaymentLine.getPaymentStatus())
        ) {
            return;
        }
        if (amount === null) {
            this.deletePaymentLine(this.selectedPaymentLine.uuid);
        } else {
            this.selectedPaymentLine.setAmount(amount, this.selectedPaymentLine.currency);
        }
    }
    async toggleIsToInvoice() {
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
                    : this.pos.formatCurrency(tip.amount || amount || 0, undefined, {
                          noSymbol: true,
                      }),
            startingType: tip.type || "fixed",
            types: [
                { name: "fixed", symbol: this.pos.currency.symbol },
                { name: "percent", symbol: "%" },
            ],
            getPayload: (newValue, type) =>
                this.onNewTip({ newValue, type, currentTipAmount: tip.amount, change }),
            formatDisplayedValue: (value, type) => {
                if (type === "fixed") {
                    return this.pos.formatCurrency(this.pos.parseCurrency(value));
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
        let valueParsed = value;
        if (typeof value === "string") {
            valueParsed = type === "fixed" ? this.pos.parseCurrency(value) : parseFloat(value);
        }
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
    deletePaymentLine(uuid) {
        const line = this.paymentLines.find((line) => line.uuid === uuid);
        if (line.payment_method_id.useBankQrCode) {
            this.currentOrder.removePaymentline(line);
            this.numberBuffer.reset();
            return;
        }
        // If a paymentline with a payment terminal linked to
        // it is removed, the terminal should get a cancel
        // request.
<<<<<<< 473dd7f849bf039386e4f526bc87e1274759d559
        const finalizeDeletion = () => {
||||||| 0a682634173d8836a1ea364b0cc5c74acfaafa27
        if (["waiting", "waitingCard", "timeout"].includes(line.getPaymentStatus())) {
            line.setPaymentStatus("waitingCancel");
            line.payment_method_id.payment_terminal
                .sendPaymentCancel(this.currentOrder, uuid)
                .then(() => {
                    this.currentOrder.removePaymentline(line);
                    this.numberBuffer.reset();
                });
        } else if (line.getPaymentStatus() !== "waitingCancel") {
=======
        if (
            ["waiting", "waitingCard", "timeout"].includes(line.getPaymentStatus()) &&
            line.payment_method_id.payment_terminal
        ) {
            line.setPaymentStatus("waitingCancel");
            line.payment_method_id.payment_terminal
                .sendPaymentCancel(this.currentOrder, uuid)
                .then(() => {
                    this.currentOrder.removePaymentline(line);
                    this.numberBuffer.reset();
                });
        } else if (line.getPaymentStatus() !== "waitingCancel") {
>>>>>>> 286f375ce2eb3ae6f03e8d0bc515582ca6943a97
            this.currentOrder.removePaymentline(line);
            this.numberBuffer.reset();
        };
        const status = line.getPaymentStatus();
        const cancelableStatuses = ["waiting", "waitingCard", "waitingScan", "timeout"];
        if (cancelableStatuses.includes(status)) {
            line.cancelPayment(this.currentOrder).then((success) => {
                if (success) {
                    finalizeDeletion();
                } else {
                    line.setPaymentStatus(status);
                }
            });
        } else if (status !== "waitingCancel") {
            finalizeDeletion();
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

    async onClickValidate(args = {}) {
        await this.pos.validateOrder(args);
    }

    async sendPaymentRequest(line) {
        const paymentMethod = line.payment_method_id;
        const { status: canSend, message } = paymentMethod.getPaymentInterfaceStates({
            order: line.pos_order_id,
            paymentline: line,
        });

        if (!canSend) {
            this.dialog.add(AlertDialog, { title: _t("Oh snap !"), body: _t(message) });
            return;
        }

        this.numberBuffer.capture();
        let isPaymentSuccessful = false;
        if (line.payment_method_id.useBankQrCode) {
            const resp = await this.pos.showQR(line);
            isPaymentSuccessful = line.handlePaymentResponse(resp);
        } else {
            isPaymentSuccessful = await line.pay();
        }

        // Automatically validate the order when after an electronic payment,
        // the current order is fully paid and due is zero.
        if (isPaymentSuccessful) {
            await this.pos.autoValidateOrder();
        }
    }

    async sendPaymentCancel(line) {
        await line.cancelPayment(this.currentOrder);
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
            async () => {
                line.forceDone();
                await this.pos.autoValidateOrder();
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

    shouldShowTipOrder() {
        return (
            (this.pos.config.iface_tipproduct && this.pos.config.tip_product_id) ||
            this.pos.canOpenCashdrawer
        );
    }

    optionalButtonValues() {
        return (
            (this.pos.config.iface_tipproduct && this.pos.config.tip_product_id) ||
            this.pos.canOpenCashdrawer
        );
    }

    get orderTotalDue() {
        return this.currentOrder.paymentAmountInCurrency;
    }

    hasPaymentForCurrency(paymentMethod, currency) {
        return (
            this.currentOrder.orderCurrency === currency &&
            this.currentOrder.payment_ids.some(
                (payment) => payment.payment_method_id === paymentMethod
            )
        );
    }

    async onClickPaymentMethod(paymentMethod) {
        const availableCurrencies = paymentMethod.availableCurrencies;
        const orderCurrency = this.currentOrder.orderCurrency;
        if (
            this.paymentLines.length &&
            !availableCurrencies.some((currency) => currency.id === orderCurrency.id)
        ) {
            this.dialog.add(AlertDialog, {
                title: _t("Oh snap !"),
                body: "Only one currency by order is allowed",
            });
            return;
        }
        if (
            this.paymentLines.length ||
            !this.ui.isSmall() || // Desktop provides inline buttons for currency selection.
            availableCurrencies.length === 1
        ) {
            return this.addNewPaymentLine(paymentMethod, { currency: orderCurrency });
        }

        const currencyOptions = availableCurrencies.map((currency) => ({
            id: currency.id,
            label: currency.name,
            item: currency,
        }));
        const selectedCurrency = await makeAwaitable(this.dialog, SelectionPopup, {
            title: _t("Select currency"),
            list: currencyOptions,
            displayType: "pills",
            size: "md",
            bodyClass: "pb-4",
        });
        if (selectedCurrency) {
            return this.addNewPaymentLine(paymentMethod, { currency: selectedCurrency });
        }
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
