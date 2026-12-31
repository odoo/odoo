import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useBus, useService } from "@web/core/utils/hooks";
import { Component, onMounted, onWillUnmount, signal, useEffect, useProps, t } from "@odoo/owl";
import { ask } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { TipSelector } from "@point_of_sale/app/components/tip_selector/tip_selector";

export class TipScreen extends Component {
    static template = "point_of_sale.TipScreen";
    props = useProps({
        orderUuid: t.string(),
        finalizeValidation: t.function().optional(),
        fromPayment: t.boolean().optional(),
    });
    static components = { TipSelector };
    setup() {
        this.pos = usePos();
        this.settling = signal(false);
        // The order remembers this screen's props. Drop fromPayment so that reopening the
        // order later (ticket screen, table) doesn't show the tip screen on the customer display.
        delete this.currentOrder.getCurrentScreenData().props?.fromPayment;
        this.dialog = useService("dialog");
        this.state = this.currentOrder.uiState.TipScreen;
        this._totalAmount = this.currentOrder.priceIncl;

        useRouterParamsChecker(this.constructor.name);

        this.adjustableTipLine = this.currentOrder.adjustableTipLine;
        if (!this.adjustableTipLine) {
            this.goNextScreen();
            return;
        }

        useBus(this.pos.customerDisplay.actionBus, "tip", ({ detail }) =>
            this.onCustomerDisplayAction(detail)
        );

        // Also reruns when a display connects (or reloads), so it gets the tip screen too.
        useEffect(() => {
            if (!this.props.fromPayment || !this.pos.customerDisplay.hasConnectedDisplay) {
                return;
            }
            this.pos.customerDisplay.send({ tipScreen: this.customerDisplayPayload });
        });

        onWillUnmount(
            () => this.props.fromPayment && this.pos.customerDisplay.send({ tipScreen: false })
        );

        onMounted(async () => {
            await this.printTipReceipt();
        });
    }

    get customerDisplayPayload() {
        return {
            orderUuid: this.currentOrder.uuid,
            overallAmount: this.overallAmount,
            tipSubText: this.tipSubText,
            percentageTips: this.percentageTips,
            inputTipAmount: this.state.inputTipAmount,
            selectedPercentage: this.state.selectedPercentage,
            isSettling: this.settling(),
            maxTipAmount: this.maxTipAmount,
            maxTipPercentage: this.maxTipPercentage,
            currencyId: this.currentOrder.orderCurrency.id,
        };
    }

    onCustomerDisplayAction({ orderUuid, action, percentage, amount } = {}) {
        if (orderUuid !== this.currentOrder.uuid || this.settling()) {
            return;
        }
        // The customer is active on the display: don't lock the terminal meanwhile.
        this.pos.idleTimer?.reset();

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

        this.state.inputTipAmount = value;
        this.state.selectedPercentage = null;
        return true;
    }

    async settle(options = {}) {
        if (this.settling()) {
            return;
        }
        this.settling.set(true);
        try {
            await this.validateTip(options);
        } finally {
            this.settling.set(false);
        }
    }

    get tipAmount() {
        return this.pos.parseValidFloat(this.state.inputTipAmount) || 0;
    }

    get maxTipPercentage() {
        return Math.max(...this.tipPercentages);
    }

    get maxTipAmount() {
        return (this.maxTipPercentage / 100) * this.totalAmount;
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
        this.state.selectedPercentage = tip?.percentage ?? null;
        this.state.inputTipAmount = tip?.percentage
            ? this.pos.formatCurrency(tip.inputTipAmount, false)
            : "0";
    }

    async noTip() {
        if (this.settling()) {
            return;
        }
        this.selectTip();
        await this.settle();
    }

    async validateTip(options = {}) {
        if (!this.pos.config.module_pos_restaurant) {
            await this.props?.finalizeValidation?.();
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
        // From the display, the customer already confirmed a large tip there.
        if (amount > this.maxTipAmount && !options.fromDisplay) {
            const confirmed = await ask(this.dialog, {
                title: _t("Are you sure?"),
                body: _t(
                    "This tip is more than %s% of your order. Leave a tip of %s?",
                    this.maxTipPercentage,
                    this.pos.formatCurrency(amount)
                ),
            });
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
