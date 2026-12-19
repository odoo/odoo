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

    isExpired() {
        // If no expiration date is set, the card is not expired
        if (!this.expiration_date) {
            return false;
        }

        return DateTime.fromISO(this.expiration_date).endOf("day") < DateTime.now();
    }
}

/**
 * Return the card whose code matches `code`, ignoring case and surrounding whitespace.
 * mirror of *loyalty/models/loyalty_card.py* LoyaltyCard._search_by_code
 * @param {LoyaltyCard[]} cards
 * @param {string} code
 * @returns {LoyaltyCard|undefined}
 */
export function findCardByCode(cards, code) {
    code = code.trim().toLowerCase();
    return cards.find((card) => card.code.toLowerCase() === code);
}

registry.category("pos_available_models").add(LoyaltyCard.pythonModel, LoyaltyCard);
