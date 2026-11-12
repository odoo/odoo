import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useService } from "@web/core/utils/hooks";
import { Component, onMounted, useProps, t } from "@odoo/owl";
import { ask } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import { PriceFormatter } from "@point_of_sale/app/components/price_formatter/price_formatter";

export class TipScreen extends Component {
    static template = "point_of_sale.TipScreen";
    props = useProps({
        orderUuid: t.string(),
        finalizeValidation: t.function().optional(),
    });
    static components = {
        PriceFormatter,
    };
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

        onMounted(async () => {
            await this.printTipReceipt();
        });
    }

    get tipAmount() {
        return this.pos.parseValidFloat(this.state.inputTipAmount) || 0;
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
        this.selectTip();
        await this.validateTip();
    }

    async validateTip() {
        if (!this.pos.config.module_pos_restaurant) {
            await this.props?.finalizeValidation?.();
        }
        const amount = this.pos.parseValidFloat(this.state.inputTipAmount);
        const order = this.pos.getOrder();
        const serverId = order.isSynced && order.id;

        if (!serverId) {
            this.showError(
                _t("Unsynced order"),
                _t("This order is not yet synced to server. Make sure it is synced then try again.")
            );
            return;
        }

        if (!amount) {
            await this.pos.data.write("pos.order", [serverId], { is_tipped: true, tip_amount: 0 });
            if (this.adjustableTipLine.requiresCapture()) {
                await this.adjustableTipLine.capturePayment();
            }
            this.goNextScreen();
            return;
        }
        const maxTipPercentage = Math.max(...this.tipPercentages);
        const maxTipAmount = (maxTipPercentage / 100) * this.totalAmount;
        if (amount > maxTipAmount) {
            const confirmed = await ask(this.dialog, {
                title: _t("Are you sure?"),
                body: _t(
                    "%s is more than %s% of the order's total amount. Are you sure of this tip amount?",
                    this.pos.formatCurrency(amount),
                    maxTipPercentage
                ),
            });
            if (!confirmed) {
                return;
            }
        }

        order.state = "draft";
        await this.pos.setTip(amount);

        this.state.adjustmentInProgress = true;

        try {
            await this.adjustableTipLine.adjustAmount(amount);
        } catch (error) {
            const errorMessage = error?.data?.message ?? error?.message ?? error;
            this.showError(
                _t("%s payment adustment failed", this.adjustableTipLine.payment_method_id.name),
                errorMessage
            );
            await this.pos.setTip(0);
            this.state.adjustmentInProgress = false;
            return;
        }

        try {
            if (this.adjustableTipLine.requiresCapture()) {
                await this.adjustableTipLine.capturePayment();
            }
        } catch (error) {
            const errorMessage = error?.data?.message ?? error?.message ?? error;
            this.showError(
                _t("%s payment capture failed", this.adjustableTipLine.payment_method_id.name),
                errorMessage
            );
            return;
        } finally {
            this.state.adjustmentInProgress = false;
        }

        order.state = "paid";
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

    showError(title, body) {
        this.dialog.add(AlertDialog, {
            title,
            body,
        });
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
