import { Component, onPatched, signal, t, useOnChange, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useOwnedDialogs } from "@web/core/utils/hooks";
import { formatMonetary } from "@web/views/fields/formatters";
import { computeM2OProps, Many2One, many2OneProps } from "@web/views/fields/many2one/many2one";
import {
    buildM2OFieldDescription,
    many2OneFieldProps,
} from "@web/views/fields/many2one/many2one_field";
import { Many2XAutocomplete, many2XAutocompleteProps } from "@web/views/fields/relational_utils";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";

class CarrierRateAutocomplete extends Many2XAutocomplete {
    props = useProps({ ...many2XAutocompleteProps, searchMoreRates: t.function().optional() });

    async onSearchMore(request) {
        if (this.props.searchMoreRates) {
            return this.props.searchMoreRates();
        }
        return super.onSearchMore(request);
    }
}

class CarrierRateMany2One extends Many2One {
    static components = { ...super.components, Many2XAutocomplete: CarrierRateAutocomplete };
    props = useProps({ ...many2OneProps, searchMoreRates: t.function().optional() });

    get many2XAutocompleteProps() {
        return { ...super.many2XAutocompleteProps, searchMoreRates: this.props.searchMoreRates };
    }
}

/**
 * Delivery method field of the delivery method wizard, showing the cached rate of each carrier
 * in the dropdown, and the list of rates in "Search more" once they are loaded.
 */
export class CarrierRateMany2OneField extends Component {
    static template = "delivery.CarrierRateMany2OneField";
    static components = { Many2One: CarrierRateMany2One };
    props = useProps(many2OneFieldProps);
    rootRef = signal.ref();

    setup() {
        this.addDialog = useOwnedDialogs();

        // Open the dropdown once "Get all rates" is done, to show the loaded rates. The field is
        // readonly while loading, so its input may only exist after the next render.
        let openDropdown = false;
        useOnChange(
            () => [this.props.record.data.is_loading_prices],
            (isLoading) => {
                openDropdown = !isLoading && !this.openDropdown();
            },
            { initialRun: false }
        );
        onPatched(() => {
            if (openDropdown) {
                openDropdown = !this.openDropdown();
            }
        });
    }

    /**
     * @returns {boolean} whether the input was there to open the dropdown
     */
    openDropdown() {
        const input = this.rootRef()?.querySelector("input");
        if (!input) {
            return false;
        }
        input.focus();
        input.click();
        return true;
    }

    /**
     * The rates computed for the current weight of the wizard.
     */
    get rates() {
        const { rate_ids: rates, total_weight: weight } = this.props.record.data;
        return rates.records.filter((rate) => rate.data.weight === weight);
    }

    get m2oProps() {
        return {
            ...computeM2OProps(this.props),
            searchMoreRates: this.rates.length ? () => this.openRates() : undefined,
        };
    }

    getRate(carrierId) {
        return this.rates.find((rate) => rate.data.carrier_id.id === carrierId);
    }

    formatRate(rate) {
        if (rate.data.error_message) {
            return _t("Error");
        }
        if (rate.data.no_rate) {
            return _t("No rate");
        }
        return formatMonetary(rate.data.display_price, {
            currencyId: this.props.record.data.currency_id.id,
        });
    }

    /**
     * Open the list of rates instead of the list of carriers when "Search more" is clicked.
     */
    openRates() {
        const rates = this.rates;
        this.addDialog(SelectCreateDialog, {
            title: _t("Search: %s", this.props.record.fields[this.props.name].string),
            resModel: "choose.delivery.carrier.rate",
            domain: [["id", "in", rates.map((rate) => rate.resId)]],
            multiSelect: false,
            noCreate: true,
            onSelected: ([rateId]) => {
                const rate = rates.find((rate) => rate.resId === rateId);
                return this.props.record.update({ [this.props.name]: rate.data.carrier_id });
            },
        });
    }
}

registry.category("fields").add("delivery_carrier_rate_many2one", {
    ...buildM2OFieldDescription(CarrierRateMany2OneField),
    fieldDependencies: [
        { name: "currency_id", type: "many2one" },
        { name: "total_weight", type: "float" },
    ],
});
