import { registry } from "@web/core/registry";
import { normalize } from "@web/core/l10n/utils";
import { Base } from "./related_models";

export class ResPartner extends Base {
    static pythonModel = "res.partner";
    static enableLazyGetters = false;

    setup(_vals) {
        super.setup(_vals);
        this._searchString = null;
        this._normalizedBarcode = null;
    }

    get company() {
        return this.config.company_id;
    }

    get config() {
        return this.models["pos.config"].getFirst();
    }

    get searchString() {
        this._searchString ??= normalize(
            [
                this.name,
                this.barcode,
                this.phone && this.phone.replace(/[+\s()-]/g, ""),
                this.email,
                this.vat,
                this.parent_name,
                this.address,
            ]
                .filter(Boolean)
                .join(" ")
        );
        return this._searchString;
    }

    exactMatch(searchWord) {
        this._normalizedBarcode ??= normalize(this.barcode || "");
        return this._normalizedBarcode === searchWord;
    }
}
registry.category("pos_available_models").add(ResPartner.pythonModel, ResPartner);
