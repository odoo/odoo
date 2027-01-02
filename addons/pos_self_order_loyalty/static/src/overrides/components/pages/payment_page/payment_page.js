import { patch } from "@web/core/utils/patch";
import { PaymentPage } from "@pos_self_order/app/pages/payment_page/payment_page";
import { UserInputPopup } from "@pos_self_order_loyalty/app/components/popup/user_input_popup/user_input_popup";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { formatCurrency } from "@web/core/currency";

patch(PaymentPage.prototype, {
    setup() {
        super.setup(...arguments);
        this.dialog = useService("dialog");
    },
    canAutoSelectFirstMethod() {
        if (
            this.selfOrder.models["loyalty.program"].some((p) =>
                ["ewallet", "gift_card"].includes(p.program_type)
            )
        ) {
            return false;
        }
        return super.canAutoSelectFirstMethod(...arguments);
    },
    get showGiftCardButton() {
        return this.selfOrder.models["loyalty.program"].some((p) => p.program_type === "gift_card");
    },
    get showEwalletButton() {
        const isEwallet = this.selfOrder.models["loyalty.program"].some(
            (p) => p.program_type === "ewallet"
        );
        const partner = this.selfOrder.currentOrder.getPartner();
        return (
            partner &&
            isEwallet &&
            this.selfOrder.models["loyalty.card"].some(
                (c) => c.program_id.program_type === "ewallet" && c.partner_id?.id === partner.id
            )
        );
    },
    async scanCode(code) {
        // Same as a hardware scan on this page, see syncCodeAppliedOnPaymentPage
        await this.selfOrder._barcodeCouponCodeAction({ code: code });
    },
    useGiftCard() {
        this.dialog.add(UserInputPopup, {
            text: _t("Scan or fill in gift card code to use it."),
            getPayload: (code) => {
                this.scanCode(code);
            },
            inputPlaceholder: "1234-5678-9abc",
            useMobileScanner: true,
        });
    },
    useEwallet() {
        this.dialog.add(UserInputPopup, {
            text: _t("Scan or fill in eWallet code to use it."),
            getPayload: (code) => {
                this.scanCode(code);
            },
            inputPlaceholder: "1234-5678-9abc",
            useMobileScanner: true,
        });
    },
    cardTotal(type = "gift_card") {
        return this.selfOrder.currentOrder.lines
            .filter(
                (line) => line.is_reward_line && line.reward_id?.program_id?.program_type === type
            )
            .reduce((acc, line) => acc + line.displayPrice, 0);
    },
    cardTotalDisplay(type = "gift_card") {
        return formatCurrency(this.cardTotal(type), this.selfOrder.currency);
    },
    /** The gift card and eWallet lines paying the order, one per card. */
    get giftCardLines() {
        return this.selfOrder.currentOrder.lines.filter(
            (line) =>
                line.is_reward_line &&
                line.card_id &&
                line.reward_id?.program_id?.is_payment_program
        );
    },
    cardLabel(line) {
        // The end of the code is enough to tell the cards apart, without showing it whole
        const code = line.card_id.code || "";
        return `${line.reward_id.program_id.name} •••• ${code.slice(-4)}`;
    },
    async removeGiftCardLine(line) {
        if (this.selfOrder.syncingCode) {
            return; // a code is being applied: its sync would race with this one
        }
        try {
            this.selfOrder.syncingCode = true;
            await this.selfOrder.removePaymentCard(line.card_id);
        } finally {
            this.selfOrder.syncingCode = false;
        }
    },
});
