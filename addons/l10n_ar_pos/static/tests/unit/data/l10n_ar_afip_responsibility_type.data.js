import { patch } from "@web/core/utils/patch";
import { models } from "@web/../tests/web_test_helpers";
import { registerPosModel } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { PosSession } from "@point_of_sale/../tests/unit/data/pos_session.data";

export class L10nArAfipResponsibilityType extends models.ServerModel {
    _name = "l10n_ar.afip.responsibility.type";

    _load_pos_data_fields() {
        return ["name"];
    }

    _records = [{ id: 1, name: "Consumidor Final" }];
}

registerPosModel(L10nArAfipResponsibilityType);

patch(PosSession.prototype, {
    _load_pos_data_models() {
        return [...super._load_pos_data_models(...arguments), "l10n_ar.afip.responsibility.type"];
    },
});
