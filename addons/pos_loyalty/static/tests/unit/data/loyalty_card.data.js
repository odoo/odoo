import { patch } from "@web/core/utils/patch";
import { hootPosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { models } from "@web/../tests/web_test_helpers";

const { DateTime } = luxon;

export class LoyaltyCard extends models.ServerModel {
    _name = "loyalty.card";

    _load_pos_data_fields() {
        return [
            "partner_id",
            "code",
            "points",
            "points_display",
            "program_id",
            "expiration_date",
            "write_date",
            "source_pos_order_id",
        ];
    }

    _load_pos_data_read(records) {
        // EXISTING_CARD is only reachable through get_card_status, like cards not loaded by the PoS.
        return records.filter((card) => card.code !== "EXISTING_CARD");
    }

    get_card_status(code) {
        const cardId = this.search([["code", "=", code]]);
        const [card] = this.read(cardId, this._load_pos_data_fields(), false);
        const [program] = card
            ? this.env["loyalty.program"].read([card.program_id], ["program_type"], false)
            : [];
        const isValidGiftCard = program?.program_type === "gift_card" && !card.partner_id;
        return {
            status: isValidGiftCard || !card,
            "loyalty.card": card ? [card] : [],
            has_source_order: Boolean(card?.source_pos_order_id),
        };
    }

    _records = [
        {
            id: 1,
            code: "CARD001",
            points: 10,
            partner_id: 1,
            program_id: 1,
            expiration_date: DateTime.now().plus({ days: 1 }).toISODate(),
            write_date: DateTime.now().minus({ days: 1 }).toFormat("yyyy-MM-dd HH:mm:ss"),
        },
        {
            id: 2,
            code: "CARD002",
            points: 25,
            partner_id: 1,
            program_id: 2,
            expiration_date: DateTime.now().minus({ days: 1 }).toISODate(),
            write_date: DateTime.now().minus({ days: 2 }).toFormat("yyyy-MM-dd HH:mm:ss"),
        },
        {
            id: 3,
            code: "CARD003",
            points: 15,
            partner_id: 3,
            program_id: 3,
            write_date: DateTime.now().toFormat("yyyy-MM-dd HH:mm:ss"),
        },
        {
            id: 4,
            code: "CARD004",
            points: 3,
            partner_id: 1,
            program_id: 7,
            write_date: DateTime.now().minus({ days: 2 }).toFormat("yyyy-MM-dd HH:mm:ss"),
        },
        {
            id: 5,
            code: "EXISTING_CARD",
            points: 121,
            partner_id: false,
            program_id: 3,
            write_date: DateTime.now().minus({ days: 2 }).toFormat("yyyy-MM-dd HH:mm:ss"),
        },
    ];
}

patch(hootPosModels, [...hootPosModels, LoyaltyCard]);
