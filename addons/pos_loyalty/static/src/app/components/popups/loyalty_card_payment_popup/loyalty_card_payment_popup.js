import { Component, onMounted, proxy, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { deserializeDate, formatDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { PosPaymentMethod } from "@point_of_sale/app/models/pos_payment_method";
import { PartnerList } from "@point_of_sale/app/screens/partner_list/partner_list";
import { ask, makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { ConnectionLostError } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";

/**
 * Ask for the gift card or eWallet that pays with the payment method: a gift card by its code,
 * an eWallet by its code or among the eWallets of the customer.
 */
export class LoyaltyCardPaymentPopup extends Component {
    static template = "pos_loyalty.LoyaltyCardPaymentPopup";
    static components = { Dialog };
    props = useProps({
        paymentMethod: t.instanceOf(PosPaymentMethod),
        getPayload: t.function(),
        close: t.function(),
    });

    inputRef = signal.ref();

    setup() {
        this.pos = usePos();
        this.dialog = useService("dialog");
        this.state = proxy({ code: "", cards: [], loading: false, error: "" });
        this.unsoldCardIds = new Set();
        onMounted(() => {
            this.inputRef()?.focus();
            const partner = this.pos.getOrder()?.getPartner();
            if (this.isEWallet && partner) {
                this.loadPartnerCards(partner);
            }
        });
    }

    get isEWallet() {
        return this.props.paymentMethod.type === "ewallet";
    }

    get title() {
        return this.isEWallet ? _t("Pay with eWallet") : _t("Pay with Gift Card");
    }

    get codePlaceholder() {
        return this.isEWallet ? _t("Enter wallet code") : _t("Enter Code");
    }

    formatExpirationDate(card) {
        return card.expiration_date ? formatDate(deserializeDate(card.expiration_date)) : "";
    }

    /**
     * Load the cards of the program type that can pay, found by code or by partner, and remember
     * which ones are gift cards that no order sold.
     * @param {object} params - `code` or `partner_id`
     * @returns {Promise<object[]>} the loyalty.card records, with their current balance
     */
    async fetchCards(params) {
        this.state.error = "";
        if (this.pos.data.network.offline) {
            this.state.error = _t("Gift cards and eWallets can only be used online.");
            return [];
        }
        this.state.loading = true;
        try {
            const { cards: cardsData, unsold_card_ids } = await this.pos.data.call(
                "loyalty.card",
                "get_pos_payment_cards",
                [this.pos.config.id, this.props.paymentMethod.type],
                params
            );
            const payload = { "loyalty.card": cardsData };
            this.pos.data.synchronizeServerDataInIndexedDB(payload);
            this.pos.models.loadConnectedData(payload);
            this.unsoldCardIds = new Set(unsold_card_ids);
            return cardsData.map((cardData) => this.pos.models["loyalty.card"].get(cardData.id));
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.state.error = _t("The cards could not be loaded. Check the connection.");
            return [];
        } finally {
            this.state.loading = false;
        }
    }

    async onApply() {
        const code = this.state.code.trim();
        if (!code) {
            return;
        }
        const [card] = await this.fetchCards({ code });
        if (!card) {
            if (!this.state.error) {
                this.state.error = _t("No card with a balance was found for this code.");
            }
            return;
        }
        if (this.unsoldCardIds.has(card.id) && !(await this.confirmUnsoldGiftCard())) {
            return;
        }
        this.use(card);
    }

    confirmUnsoldGiftCard() {
        return ask(this.dialog, {
            title: _t("Unpaid gift card"),
            body: _t(
                "This gift card is not linked to any order. Do you really want to apply its reward?"
            ),
        });
    }

    onKeydownCode(ev) {
        if (ev.key === "Enter") {
            this.onApply();
        }
    }

    async onChooseCustomer() {
        // Not `pos.selectPartner`, which would change the customer of the order
        const partner = await makeAwaitable(this.dialog, PartnerList, { partner: null });
        if (partner) {
            await this.loadPartnerCards(partner);
        }
    }

    async loadPartnerCards(partner) {
        this.state.cards = await this.fetchCards({ partner_id: partner.id });
        if (!this.state.cards.length && !this.state.error) {
            this.state.error = _t("%s has no eWallet with a balance.", partner.name);
        }
    }

    use(card) {
        this.props.getPayload(card);
        this.props.close();
    }
}
