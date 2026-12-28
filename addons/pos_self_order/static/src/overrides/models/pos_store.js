import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";
import { Domain } from "@web/core/domain";

patch(PosStore.prototype, {
    getSharedOrdersDomain() {
        const domain = super.getSharedOrdersDomain();
        if (!this.config.module_pos_restaurant) {
            return domain;
        }
        return Domain.or([
            domain,
            [
                ["company_id", "=", this.config.company_id.id],
                ["source", "=", "kiosk"],
            ],
        ]);
    },
    async redirectToQrForm() {
        const user_data = await this.data.call("pos.config", "get_pos_qr_order_data", [
            this.config.id,
        ]);
        return await this.action.doAction({
            type: "ir.actions.client",
            tag: "pos_qr_stands",
            params: { data: user_data },
        });
    },
});
