import { Component, onMounted, onPatched, signal, untrack, useEffect, usePlugin } from "@odoo/owl";
import { OdooLogo } from "@point_of_sale/app/components/odoo_logo/odoo_logo";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { session } from "@web/session";
import { useService } from "@web/core/utils/hooks";
import { CustomerDisplayPlugin } from "@point_of_sale/customer_display/customer_display_plugin";
import { BadgeTag } from "@web/core/tags_list/badge_tag";
import { useTime } from "@point_of_sale/app/hooks/time_hook";
import { FeedbackPaymentSummary } from "@point_of_sale/app/components/feedback_payment_summary/feedback_payment_summary";
import { _t } from "@web/core/l10n/translation";
import { debounce } from "@web/core/utils/timing";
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

        this.sendTipInput = debounce((orderUuid, amount) => {
            this.sentTipInput = amount;
            this.customerDisplay.sendAction("tip", { orderUuid, action: "input", amount });
        }, 100);

        // A tipInputDraft belongs to the tip screen of one order: drop it, and its pending
        // send, when that screen closes or changes order (e.g. the cashier goes back
        // while the customer is typing).
        let draftOrderUuid;
        useEffect(() => {
            const orderUuid = this.tipScreen?.orderUuid;
            if (orderUuid === draftOrderUuid) {
                return;
            }
            draftOrderUuid = orderUuid;
            untrack(() => {
                this.sendTipInput.cancel();
                this.tipInputDraft.set(null);
            });
        });

        // Once sent, the typed amount gives way to the terminal's next tip change: its echo
        // of that amount, or the cashier choosing another tip. Keep it while newer keys
        // are still waiting to be sent.
        let terminalTip;
        useEffect(() => {
            const tip = `${this.tipScreen?.inputTipAmount}|${this.tipScreen?.selectedPercentage}`;
            if (tip === terminalTip) {
                return;
            }
            terminalTip = tip;
            untrack(() => {
                if (this.tipInputDraft() === this.sentTipInput) {
                    this.tipInputDraft.set(null);
                }
            });
        });

        useEffect(() => {
            const confirmation = this.tipScreen?.confirmation;
            untrack(() => this.syncTipConfirmationDialog(confirmation));
        });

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
        this.tipInputDraft.set(value);
        this.sentTipInput = undefined;
        this.sendTipInput(this.tipScreen.orderUuid, value);
    }

    get tipSelectedPercentage() {
        return this.tipInputDraft() === null ? this.tipScreen.selectedPercentage || "" : "";
    }

    syncTipConfirmationDialog(confirmation) {
        if (!confirmation) {
            // Settled, cancelled or taken over from the terminal.
            this.closeTipConfirmationDialog?.();
            this.tipConfirmationAnswered = false;
            return;
        }
        // Already shown, or answered while the terminal has not handled the answer yet.
        if (this.closeTipConfirmationDialog || this.tipConfirmationAnswered) {
            return;
        }
        this.closeTipConfirmationDialog = this.dialog.add(
            ConfirmationDialog,
            {
                title: _t("Are you sure?"),
                body: _t(
                    "%s is more than %s% of the order's total amount. Are you sure of this tip amount?",
                    confirmation.amount,
                    confirmation.maxPercentage
                ),
                confirm: () => this.onTipAction("confirm"),
                cancel: () => this.onTipAction("cancel_confirm"),
            },
            {
                onClose: () => {
                    this.closeTipConfirmationDialog = null;
                    this.tipConfirmationAnswered = true;
                },
            }
        );
    }

    onTipAction(action, values = {}) {
        const draft = this.tipInputDraft();
        this.sendTipInput.cancel();
        this.tipInputDraft.set(null);
        if (action === "settle") {
            // Settle what the customer sees, even if the terminal changed it meanwhile.
            const { selectedPercentage, inputTipAmount } = this.tipScreen;
            if (draft !== null) {
                values = { amount: draft };
            } else if (selectedPercentage) {
                values = { percentage: selectedPercentage };
            } else {
                values = { amount: inputTipAmount };
            }
        }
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
