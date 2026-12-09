import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useService } from "@web/core/utils/hooks";
import { Component, onMounted, onWillUnmount, signal, useEffect, useProps, t } from "@odoo/owl";
import { ask } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { TipSelector } from "@point_of_sale/app/components/tip_selector/tip_selector";

export class TipScreen extends Component {
    static template = "point_of_sale.TipScreen";
    props = useProps({
        orderUuid: t.string(),
        finalizeValidation: t.function().optional(),
    });
    static components = { TipSelector };
    setup() {
        this.pos = usePos();
        this.dialog = useService("dialog");
        this.state = this.currentOrder.uiState.TipScreen;
        this._totalAmount = this.currentOrder.priceIncl;

        useRouterParamsChecker(this.constructor.name);

        this.adjustableTipLine = this.currentOrder.adjustableTipLine;
        if (!this.adjustableTipLine) {
            this.goNextScreen();
            return;
        }

        this.settlePromise = signal(null);
        this.displayConfirmation = signal(null);

        const stopListening = this.pos.customerDisplay.onAction("tip", (action) =>
            this.onCustomerDisplayAction(action)
        );

        // Also reruns when a display connects, so it gets the tip screen too.
        useEffect(() => {
            if (!this.pos.customerDisplay.hasConnectedDisplay) {
                return;
            }
            this.pos.customerDisplay.send({ tipScreen: this.customerDisplayPayload });
        });

        onWillUnmount(() => {
            stopListening();
            this.resolveDisplayConfirmation(false);
            this.pos.customerDisplay.send({ tipScreen: false });
        });

        onMounted(async () => {
            await this.printTipReceipt();
        });
    }

    get customerDisplayPayload() {
        return {
            orderUuid: this.currentOrder.uuid,
            overallAmount: this.overallAmount,
            tipSubText: this.tipSubText,
            percentageTips: this.percentageTips.map(({ percentage, amount }) => ({
                percentage,
                amount,
            })),
            inputTipAmount: this.state.inputTipAmount,
            selectedPercentage: this.state.selectedPercentage,
            isSettling: Boolean(this.settlePromise()),
            confirmation: this.displayConfirmation(),
            currencySymbol: this.currentOrder.orderCurrency.symbol,
        };
    }

    onCustomerDisplayAction({ orderUuid, action, percentage, amount }) {
        if (orderUuid !== this.currentOrder.uuid) {
            return;
        }

        // While settling, the customer can only answer the large tip confirmation.
        if (this.settlePromise() && action !== "confirm" && action !== "cancel_confirm") {
            return;
        }

        switch (action) {
            case "select":
            case "input":
                this.applyCustomerTip({ percentage, amount });
                break;
            case "no_tip":
                this.noTip();
                break;
            case "settle":
                if (this.applyCustomerTip({ percentage, amount }) && this.canSettle) {
                    this.settle({ fromDisplay: true });
                }
                break;
            case "confirm":
            case "cancel_confirm":
                this.resolveDisplayConfirmation(action === "confirm");
                break;
        }
    }

    applyCustomerTip({ percentage, amount }) {
        if (!percentage) {
            return this.setCustomTip(amount);
        }
        const tip = this.percentageTips.find((tip) => tip.percentage === percentage);
        if (tip) {
            this.selectTip(tip);
        }
        return Boolean(tip);
    }

    setCustomTip(amount) {
        const value = String(amount ?? "").trim();
        if (value && (!this.pos.isValidFloat(value) || this.pos.parseValidFloat(value) < 0)) {
            return false;
        }

        this.resolveDisplayConfirmation(false);
        this.state.inputTipAmount = value;
        this.state.selectedPercentage = null;
        return true;
    }

    async settle(options = {}) {
        if (this.settlePromise() && !(await this.takeOverSettle())) {
            return;
        }
        this.settlePromise.set(this.validateTip(options));
        try {
            await this.settlePromise();
        } finally {
            this.settlePromise.set(null);
        }
    }

    get tipAmount() {
        return this.pos.parseValidFloat(this.state.inputTipAmount) || 0;
    }

    /**
     * Cancels the settle waiting for the customer's confirmation, so the cashier can take
     * over. Returns false when the settle is saving instead, as it cannot be stopped.
     */
    async takeOverSettle() {
        if (!this.displayConfirmation()) {
            return false;
        }
        this.resolveDisplayConfirmation(false);
        await this.settlePromise();
        return true;
    }

    resolveDisplayConfirmation(confirmed) {
        const resolve = this.pendingDisplayConfirmation;
        if (!resolve) {
            return;
        }

        this.pendingDisplayConfirmation = null;
        this.displayConfirmation.set(null);
        resolve(confirmed);
    }

    get overallAmount() {
        return this.pos.formatCurrency(this.totalAmount + this.tipAmount);
    }

    get tipSubText() {
        if (this.state.selectedPercentage) {
            return _t("Includes a %s tip", this.state.selectedPercentage);
        }
        if (this.tipAmount > 0) {
            return _t("With %s tip Included", this.pos.formatCurrency(this.tipAmount));
        }
        return "";
    }

    get canSettle() {
        return Boolean(this.state.selectedPercentage || this.state.inputTipAmount);
    }

    get totalAmount() {
        return this._totalAmount;
    }
    get currentOrder() {
        return this.pos.getOrder();
    }
    get tipPercentages() {
        const config = this.pos.config;
        return [config.tip_percentage_1, config.tip_percentage_2, config.tip_percentage_3];
    }
    get percentageTips() {
        return this.tipPercentages.map((tip) => {
            const tipAmount = (tip / 100) * this.totalAmount;
            return {
                percentage: `${tip}%`,
                amount: this.pos.formatCurrency(tipAmount),
                inputTipAmount: tipAmount,
            };
        });
    }

    selectTip(tip = null) {
        this.resolveDisplayConfirmation(false);
        this.state.selectedPercentage = tip?.percentage ?? null;
        this.state.inputTipAmount = tip?.percentage
            ? this.pos.formatCurrency(tip.inputTipAmount, false)
            : "0";
    }

    async noTip() {
        if (this.settlePromise() && !(await this.takeOverSettle())) {
            return;
        }
        this.selectTip();
        await this.settle();
    }

    async validateTip(options = {}) {
        if (!this.pos.config.module_pos_restaurant) {
            // Once per order: settling again (after a cancelled confirmation, or the cashier
            // taking over) must not reopen the cashbox or sync and invoice the order again.
            this.finalized ??= this.props.finalizeValidation?.();
            try {
                await this.finalized;
            } finally {
                if (!this.currentOrder.isSynced) {
                    // The sync failed (e.g. offline): the next settle retries it.
                    this.finalized = null;
                }
            }
        }
        const amount = this.pos.parseValidFloat(this.state.inputTipAmount);
        const order = this.pos.getOrder();
        const serverId = order.isSynced && order.id;

        if (!serverId) {
            this.dialog.add(AlertDialog, {
                title: _t("Unsynced order"),
                body: _t(
                    "This order is not yet synced to server. Make sure it is synced then try again."
                ),
            });
            return;
        }

        if (!amount) {
            await this.pos.data.write("pos.order", [serverId], { is_tipped: true, tip_amount: 0 });
            this.goNextScreen();
            return;
        }
        const maxTipPercentage = Math.max(...this.tipPercentages);
        const maxTipAmount = (maxTipPercentage / 100) * this.totalAmount;
        if (amount > maxTipAmount) {
            const params = {
                amount: this.pos.formatCurrency(amount),
                maxPercentage: maxTipPercentage,
            };
            let confirmed;
            if (options.fromDisplay) {
                confirmed = await new Promise((resolve) => {
                    this.pendingDisplayConfirmation = resolve;
                    this.displayConfirmation.set(params);
                });
            } else {
                confirmed = await ask(this.dialog, {
                    title: _t("Are you sure?"),
                    body: _t(
                        "%s is more than %s% of the order's total amount. Are you sure of this tip amount?",
                        params.amount,
                        params.maxPercentage
                    ),
                });
            }
            if (!confirmed) {
                return;
            }
        }

        order.state = "draft";
        await this.pos.setTip(amount);
        order.state = "paid";
        await this.adjustableTipLine.adjustAmount(amount);

        const serializedTipLine = order.getSelectedOrderline().serializeForORM();
        order.getSelectedOrderline().delete();
        delete serializedTipLine["record_dependencies"];
        delete serializedTipLine["relations_uuid_mapping"];
        const serverTipLine = await this.pos.data.create("pos.order.line", [serializedTipLine]);
        await this.pos.data.write("pos.order", [serverId], {
            is_tipped: true,
            tip_amount: serverTipLine[0].priceIncl,
        });

        this.goNextScreen();
    }
    goNextScreen() {
        this.pos.navigate("FeedbackScreen", {
            orderUuid: this.pos.getOrder().uuid,
        });
    }
    goPreviousScreen() {
        if (this.pos.config.module_pos_restaurant) {
            this.pos.navigate("FloorScreen");
        } else {
            this.pos.navigate("PaymentScreen", {
                orderUuid: this.pos.getOrder().uuid,
            });
        }
    }
    async printTipReceipt() {
        const order = this.currentOrder;
        const selectedPaymentLine = order.getSelectedPaymentline() || order.payment_ids[0];
        const receipts = [selectedPaymentLine?.ticket, selectedPaymentLine?.cashier_receipt].filter(
            Boolean
        );
        for (let i = 0; i < receipts.length; i++) {
            await this.pos.ticketPrinter.printTipReceipt({ order, name: receipts[i] });
        }
    }
}

registry.category("pos_pages").add("TipScreen", {
    name: "TipScreen",
    component: TipScreen,
    route: `/pos/ui/${odoo.pos_config_id}/tipping/{string:orderUuid}`,
    params: {
        orderUuid: true,
        orderFinalized: odoo.is_restaurant || false,
    },
});
