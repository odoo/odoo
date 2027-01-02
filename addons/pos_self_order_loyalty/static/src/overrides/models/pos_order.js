import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { patch } from "@web/core/utils/patch";

patch(PosOrder.prototype, {
    initState() {
        super.initState();
        this.uiState = {
            ...this.uiState,
            askedRewards: this.uiState.askedRewards || [],
        };
    },
    /**
     * The reward of a scanned code isn't claimed here: the self-order service claims it
     * (see applyCode), so that the customer can choose its product and attributes as with
     * the reward button. Multi-product rewards are included, the customer picks one.
     * @param {loyalty_program} program
     */
    _autoClaimSingleProductReward(program) {
        if (program.reward_ids.length !== 1 || program.applies_on === "future") {
            return;
        }
        const reward = program.reward_ids[0];
        if (reward.reward_type === "product") {
            this.uiState.codeRewardToClaim = reward;
        }
    },
    serializeForORM(opts = {}) {
        const data = super.serializeForORM(opts);
        // Its id is signed (a string), which the serialization drops, as for partner_id in pos_self_order
        data.delivery_partner_id = this.raw.delivery_partner_id || false;
        return data;
    },
    setPartner(partner) {
        let partnerToRemove = false;
        if (this.config._self_order_pos && partner != this.partner_id) {
            partnerToRemove = this.partner_id;
        }
        // The delivery address belongs to the customer who leaves
        const addressToRemove = partnerToRemove && this.delivery_partner_id;
        super.setPartner(...arguments);
        if (partnerToRemove) {
            this.delivery_partner_id = false;
            if (addressToRemove && addressToRemove !== partnerToRemove) {
                this.models["res.partner"].delete(addressToRemove);
            }
            this.models["loyalty.card"]
                .filter((card) => card.partner_id?.id === partnerToRemove.id)
                .forEach((card) => card.delete());
            this.models["res.partner"].delete(partnerToRemove);
        }
    },
});
