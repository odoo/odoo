import { Component, onMounted, useProps, proxy, signal, t } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { deserializeDateTime, serializeDate } from "@web/core/l10n/dates";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { debounce } from "@bus/workers/bus_worker_utils";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";
import { roundCurrency } from "@point_of_sale/app/models/utils/currency";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";

export class ManageGiftCardPopup extends Component {
    static template = "pos_loyalty.ManageGiftCardPopup";
    static components = { Dialog, DateTimeInput };
    props = useProps({
        title: t.string(),
        placeholder: t.string().optional(""),
        rows: t.number().optional(1),
        startingValue: t.string().optional(""),
        line: t.instanceOf(PosOrderline),
        getPayload: t.function(),
        close: t.function(),
    });

    inputRef = signal.ref();
    amountInputRef = signal.ref();

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = this.pos.dialog;
        this.state = proxy({
            lockGiftCardFields: false,
            loading: false,
            inputValue: this.props.startingValue,
            amountValue: this.props.line.prices.total_included.toString(),
            error: false,
            amountError: false,
            expirationDate: this.getDefaultExpirationDate(),
        });
        this.batchedGiftcardCodeKeydown = debounce(this.checkGiftCard.bind(this), 500);
        onMounted(this.onMounted);
    }

    /**
     * mirror of *loyalty/models/loyalty_program.py* LoyaltyProgram._get_gift_card_expiration_date
     */
    getDefaultExpirationDate() {
        const programs = this.pos.models["loyalty.program"];
        const program =
            programs.get(this.props.line.gift_card_vals?.program_id) ||
            programs.find((p) => p.program_type === "gift_card");
        if (program?.expire_after) {
            return luxon.DateTime.now().plus({ days: program.expire_after });
        }
        return program?.date_to || false;
    }

    onMounted() {
        // Removing the main "DateTimeInput" component's class "o_input" and
        // adding the CSS classes "form-control" and "form-control-lg" for styling the form input with Bootstrap.
        const expirationDateInput = document.querySelector(".o_exp_date_container").children[1];
        expirationDateInput.classList.remove("o_input");
        expirationDateInput.classList.add("form-control", "form-control-lg");
        this.inputRef()?.focus();
    }

    onKeydownGiftCardCode() {
        this.state.loading = true;
        this.batchedGiftcardCodeKeydown();
    }

    async checkGiftCard() {
        if (this.pos.data.network.offline) {
            this.state.lockGiftCardFields = false;
            this.state.loading = false;
            return true;
        }
        try {
            const code = this.state.inputValue.trim();
            const result = await this.pos.data.call("loyalty.card", "get_card_status", [
                code,
                this.pos.config.id,
            ]);

            if (!result.status) {
                this.dialog.add(AlertDialog, {
                    title: _t("Invalid Gift Card Code"),
                    body: _t(
                        "The code is invalid. Ensure that the spelling is right or if the gift card exists."
                    ),
                });
                this.state.error = true;
                this.state.inputValue = "";
                return false;
            }

            if (result["loyalty.card"].length > 0) {
                const giftCard = result["loyalty.card"][0];
                this.state.amountValue = roundCurrency(
                    giftCard.points?.toString() || "0",
                    this.pos.currency
                ).toString();
                this.state.lockGiftCardFields = true;

                if (giftCard.expiration_date) {
                    this.state.expirationDate = deserializeDateTime(giftCard.expiration_date);
                }
            } else {
                this.state.lockGiftCardFields = false;
            }
        } catch (error) {
            logPosMessage(
                "ManageGiftCardPopup",
                "checkGiftCard",
                "Error fetching gift card data",
                false,
                [error]
            );
            this.pos.notification.add(_t("An error occurred while checking the gift card."), {
                type: "danger",
            });
        } finally {
            this.state.error = false;
            this.state.loading = false;
        }

        return true;
    }

    async addBalance(ev) {
        if (!this.validateCode()) {
            return;
        }
        this.props.getPayload(
            this.state.inputValue,
            parseFloat(this.state.amountValue),
            this.state.expirationDate ? serializeDate(this.state.expirationDate) : false
        );
        this.props.close();
    }

    close() {
        this.props.close();
    }

    validateCode() {
        const { inputValue, amountValue } = this.state;
        if (inputValue.trim() === "") {
            this.state.error = true;
            return false;
        }
        if (amountValue.trim() === "") {
            this.state.amountError = true;
            return false;
        }
        return true;
    }

    onExpDateChange(date) {
        this.state.expirationDate = date;
    }
}
