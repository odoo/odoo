import { Component, onMounted, onWillStart, onWillUnmount, signal, useProps, t } from "@odoo/owl";
import { FeedbackPaymentSummary } from "@point_of_sale/app/components/feedback_payment_summary/feedback_payment_summary";
import { PrintPopup } from "@point_of_sale/app/components/popups/print_popup/print_popup";
import { SendReceiptPopup } from "@point_of_sale/app/components/popups/send_receipt_popup/send_receipt_popup";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useRouterParamsChecker } from "@point_of_sale/app/hooks/pos_router_hook";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class FeedbackScreen extends Component {
    static template = "point_of_sale.FeedbackScreen";
    static storeOnOrder = false;
    static components = { FeedbackPaymentSummary };
    props = useProps({
        orderUuid: t.string(),
        waitFor: t.object().optional(),
    });

    loading = signal(true);
    timeout = signal(null);

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = useService("dialog");
        if (new URLSearchParams(window.location.search).get("post_validate") == 1) {
            // This means we got here from a backend redirect, so waitFor is always undefined
            this.waitFor = Promise.withResolvers();
            onMounted(async () => {
                try {
                    const validation = new OrderPaymentValidation({
                        pos: this.pos,
                        orderUuid: this.props.orderUuid,
                    });
                    await validation.afterOrderValidation();
                } finally {
                    this.waitFor.resolve();
                }
            });
        }

        useRouterParamsChecker(this.constructor.name);
        onWillStart(() => {
            this.waiter();
        });

        onWillUnmount(() => {
            clearTimeout(this.timeout());
        });
    }

    async waiter() {
        try {
            if (this.props.waitFor) {
                await this.props.waitFor;
            }
        } finally {
            await this._afterWaitFinished();
        }
    }

    async _afterWaitFinished() {
        this.loading.set(false);

        if (this.isAutoSkip && !this.ignoreTimeout) {
            this.timeout.set(
                setTimeout(() => {
                    this.goNext();
                }, this.pos.feedbackScreenAutoSkipDelay)
            );
        }
    }

    get isAutoSkip() {
        return this.pos.config.autoPrint && this.currentOrder.payment_ids[0]?.payment_method_id;
    }

    get currentOrder() {
        return this.pos.models["pos.order"].getBy("uuid", this.props.orderUuid);
    }

    onClick(buttonClicked = false) {
        if (!buttonClicked && this.isAutoSkip && !this.ignoreTimeout) {
            // First click on the screen only stops the automatic skip
            this.stopAutomaticSkip();
            return;
        }
        if (this.loading()) {
            return;
        }
        this.goNext();
    }

    stopAutomaticSkip() {
        if (!this.isAutoSkip) {
            return;
        }
        clearTimeout(this.timeout());
        this.timeout.set(null);
        this.ignoreTimeout = true;
    }

    goNext() {
        if (this.isContinueSplitting()) {
            this.continueSplitting();
            return;
        }
        this.currentOrder.setScreenData({ name: "" });
        this.pos.searchProductWord = "";
        const { page, params } = this.pos.defaultPage;
        this.pos.navigate(
            page,
            page === "ProductScreen" ? { orderUuid: this.pos.getEmptyOrder().uuid } : params
        );
    }

    isContinueSplitting() {
        const splittedOrder = this.currentOrder.originalSplittedOrder;
        return Boolean(splittedOrder && !splittedOrder.finalized);
    }

    continueSplitting() {
        const originalOrderUuid = this.currentOrder.uiState.splittedOrderUuid;
        this.currentOrder.uiState.screen_data.value = "";
        this.pos.selectedOrderUuid = originalOrderUuid;
        const nextOrderScreen = this.pos.getOrder().getCurrentScreenData().name;
        this.pos.navigate(nextOrderScreen || "ProductScreen", {
            orderUuid: originalOrderUuid,
        });
    }

    get canPrintReceipt() {
        return true;
    }

    clickPrint() {
        this.stopAutomaticSkip();
        this.dialog.add(PrintPopup, {
            order: this.currentOrder,
        });
    }

    clickSend() {
        this.stopAutomaticSkip();
        if (this.pos.canSendReceipt) {
            this.dialog.add(SendReceiptPopup, {
                order: this.currentOrder,
            });
        }
    }

    clickEditPayment() {
        this.stopAutomaticSkip();
        this.pos.editPayment(this.currentOrder);
    }
}

registry.category("pos_pages").add("FeedbackScreen", {
    name: "FeedbackScreen",
    component: FeedbackScreen,
    route: `/pos/ui/${odoo.pos_config_id}/resume/{string:orderUuid}`,
    params: {},
});
