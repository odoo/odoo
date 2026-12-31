import { Component, onMounted, onPatched, signal, useOnChange, usePlugin } from "@odoo/owl";
import { OdooLogo } from "@point_of_sale/app/components/odoo_logo/odoo_logo";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { session } from "@web/session";
import { useService } from "@web/core/utils/hooks";
import { CustomerDisplayPlugin } from "@point_of_sale/customer_display/customer_display_plugin";
import { BadgeTag } from "@web/core/tags_list/badge_tag";
import { useTime } from "@point_of_sale/app/hooks/time_hook";
import { FeedbackPaymentSummary } from "@point_of_sale/app/components/feedback_payment_summary/feedback_payment_summary";
import { _t } from "@web/core/l10n/translation";
import { formatCurrency } from "@web/core/currency";
import { parseFloat } from "@web/views/fields/parsers";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { TipSelector } from "@point_of_sale/app/components/tip_selector/tip_selector";

export class CustomerDisplay extends Component {
    static template = "point_of_sale.CustomerDisplay";
    static components = {
        OdooLogo,
        MainComponentsContainer,
        BadgeTag,
        FeedbackPaymentSummary,
        TipSelector,
    };

    scrollableRef = signal.ref();
    customerDisplay = usePlugin(CustomerDisplayPlugin);
    tipInputDraft = signal(null);

    setup() {
        this.session = session;
        this.uiService = useService("ui");
        this.dialog = useService("dialog");
        this.customerDisplay.init({ bus: useService("bus_service") });

        this.time = useTime();

        // When the tip on the terminal changes, show it instead of the amount entered here,
        // and close the large tip confirmation if it was for another amount (the cashier
        // changed the tip, or the tip screen closed).
        useOnChange(
            () => [
                this.tipScreen?.orderUuid,
                this.tipScreen?.inputTipAmount,
                this.tipScreen?.selectedPercentage,
            ],
            (orderUuid, inputTipAmount) => {
                this.tipInputDraft.set(null);
                if (inputTipAmount !== this.confirmingTipAmount) {
                    this.closeTipConfirmation?.();
                }
            }
        );

        onMounted(() => this.scrollSelectedIntoView());
        onPatched(() => this.scrollSelectedIntoView());
    }

    scrollSelectedIntoView() {
        this.scrollableRef()
            ?.querySelector(".orderline.selected")
            ?.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    get order() {
        return this.customerDisplay.data();
    }

    get posWelcomeMessage() {
        return this.session.welcome_message || _t("Welcome");
    }

    get qrData() {
        return {
            ...this.order.qrData,
            ...this.order.onlinePaymentData,
        };
    }

    get tipScreen() {
        return this.order.tipScreen;
    }

    get tipInputValue() {
        return this.tipInputDraft() ?? this.tipScreen.inputTipAmount;
    }

    onTipInput(value) {
        // Shown until the terminal echoes it, and settled if Settle comes first.
        this.tipInputDraft.set(value);
        this.sendTipAction("input", { amount: value });
    }

    get tipSelectedPercentage() {
        return this.tipInputDraft() === null ? this.tipScreen.selectedPercentage || "" : "";
    }

    get tipCanSettle() {
        return Boolean(this.tipSelectedPercentage || this.tipInputValue);
    }

    onTipAction(action, values = {}) {
        const draft = this.tipInputDraft();
        this.tipInputDraft.set(null);
        if (action === "settle") {
            // Settle what the customer sees, even if the terminal changed it meanwhile.
            const { selectedPercentage, inputTipAmount, maxTipAmount } = this.tipScreen;
            if (draft === null && selectedPercentage) {
                values = { percentage: selectedPercentage };
            } else {
                values = { amount: draft ?? inputTipAmount };
                if (parseFloat(values.amount) > maxTipAmount) {
                    return this.confirmLargeTip(values.amount);
                }
            }
        }
        this.sendTipAction(action, values);
    }

    confirmLargeTip(amount) {
        const { currencyId, maxTipPercentage } = this.tipScreen;
        this.confirmingTipAmount = amount;
        this.closeTipConfirmation = this.dialog.add(
            ConfirmationDialog,
            {
                title: _t("Are you sure?"),
                body: _t(
                    "This tip is more than %s% of your order. Leave a tip of %s?",
                    maxTipPercentage,
                    formatCurrency(parseFloat(amount), currencyId)
                ),
                confirm: () => this.sendTipAction("settle", { amount }),
                cancel: () => {},
            },
            { onClose: () => (this.closeTipConfirmation = null) }
        );
    }

    sendTipAction(action, values = {}) {
        this.customerDisplay.sendAction("tip", {
            orderUuid: this.tipScreen.orderUuid,
            action,
            ...values,
        });
    }

    parseInternalNotes(noteStr) {
        if (!noteStr || typeof noteStr !== "string") {
            return [];
        }
        return JSON.parse(noteStr);
    }

    get configLogoSrc() {
        return `/web/image/pos.config/${this.session.config_id}/logo`;
    }
}
