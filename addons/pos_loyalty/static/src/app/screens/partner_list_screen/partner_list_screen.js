import { PartnerList } from "@point_of_sale/app/screens/partner_list/partner_list";
import { patch } from "@web/core/utils/patch";

patch(PartnerList.prototype, {
    setup() {
        super.setup(...arguments);
        // Load the loyalty cards of the partners shown on open so their balances
        // are displayed; freshly fetched partners are handled in onPartnersLoaded.
        this.pos.loadPartnerCards(this.initialPartners.map((partner) => partner.id));
    },
    /**
     * Show the balance column so each partner's loyalty points can be displayed.
     * @override
     */
    get isBalanceDisplayed() {
        return this.pos.models["loyalty.program"].length > 0 || super.isBalanceDisplayed;
    },
    async onPartnersLoaded(partners) {
        await super.onPartnersLoaded(partners);
        await this.pos.loadPartnerCards(partners.map((partner) => partner.id));
    },
});
