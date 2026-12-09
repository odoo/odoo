import { registry } from "@web/core/registry";
import { Base } from "@point_of_sale/app/models/related_models";

const { DateTime } = luxon;

export class LoyaltyCard extends Base {
    static pythonModel = "loyalty.card";

    initState() {
        super.initState();
        this.uiState = {
            hasSourceOrder: Boolean(this._has_source_order),
        };
    }

    setup(vals) {
        super.setup(vals);
        // uiState is not reinitialized when an existing record is updated
        if (this.uiState && "_has_source_order" in vals) {
            this.uiState.hasSourceOrder = Boolean(vals._has_source_order);
        }
    }

    isExpired() {
        // If no expiration date is set, the card is not expired
        if (!this.expiration_date) {
            return false;
        }

        return DateTime.fromISO(this.expiration_date).endOf("day") < DateTime.now();
    }
}

registry.category("pos_available_models").add(LoyaltyCard.pythonModel, LoyaltyCard);
