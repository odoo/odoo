import { patch } from "@web/core/utils/patch";
import { hootPosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { models } from "@web/../tests/web_test_helpers";

const { DateTime } = luxon;

export class LoyaltyCard extends models.ServerModel {
    _name = "loyalty.card";

    _load_pos_data_fields() {
        return ["partner_id", "code", "points", "program_id", "expiration_date", "write_date"];
    }

    _get_card_entry(code, config_id) {
        const cardIds = this.search([["code", "=", code]]).slice(0, 1);
        if (!cardIds.length) {
            return null;
        }
        const [card] = this.read(cardIds, ["source_pos_order_id"], false);
        const [cardData] = this.read(cardIds, this._load_pos_data_fields(config_id), false);
        const [program] = this.env["loyalty.program"].read(
            this.env["loyalty.program"].search([["id", "=", cardData.program_id]]),
            ["program_type"],
            false
        );
        return { card, cardData, program };
    }

    get_card_status(code, config_id) {
        const entry = this._get_card_entry(code, config_id);
        if (!entry) {
            return { status: true, "loyalty.card": [] };
        }
        const { card, cardData, program } = entry;
        const inConfig = Boolean(program);
        const today = DateTime.now().toISODate();
        const isValidGiftCard =
            inConfig &&
            program.program_type === "gift_card" &&
            !cardData.partner_id &&
            cardData.points > 0 &&
            (!cardData.expiration_date || cardData.expiration_date >= today) &&
            !card.source_pos_order_id;
        return {
            status: isValidGiftCard,
            "loyalty.card": inConfig ? [cardData] : [],
        };
    }

    get_pos_payment_cards(config_id, program_type, { code, partner_id } = {}) {
        let domain;
        if (code) {
            domain = [["code", "=", code.trim()]];
        } else if (partner_id && program_type === "ewallet") {
            domain = [["partner_id", "=", partner_id]];
        } else {
            return { cards: [], unsold_card_ids: [] };
        }
        const programIds = this.env["loyalty.program"].search([
            ["program_type", "=", program_type],
        ]);
        const today = DateTime.now().toISODate();
        const cards = this.read(
            this.search([...domain, ["program_id", "in", programIds]]),
            [...this._load_pos_data_fields(config_id), "source_pos_order_id"],
            false
        ).filter(
            (card) => card.points > 0 && (!card.expiration_date || card.expiration_date >= today)
        );
        return {
            cards: cards.map(({ source_pos_order_id: _sourcePosOrderId, ...cardData }) => cardData),
            unsold_card_ids: cards
                .filter((card) => program_type === "gift_card" && !card.source_pos_order_id)
                .map((card) => card.id),
        };
    }

    get_card_data(code, config_id) {
        const entry = this._get_card_entry(code, config_id);
        if (!entry?.program) {
            return { "loyalty.card": [] };
        }
        return { "loyalty.card": [entry.cardData] };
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
    ];
}

patch(hootPosModels, [...hootPosModels, LoyaltyCard]);
