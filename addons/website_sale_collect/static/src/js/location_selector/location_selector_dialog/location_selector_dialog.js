import { proxy, t } from "@odoo/owl";
import { patch } from '@web/core/utils/patch';
import { SelectMenu } from '@web/core/select_menu/select_menu';
import { _t } from '@web/core/l10n/translation';

import {
    LocationSelectorDialog,
    locationSelectorDialogProps,
} from '@website_sale_stock/js/location_selector/location_selector_dialog/location_selector_dialog';

patch(LocationSelectorDialog, {
    components: {
        ...LocationSelectorDialog.components,
        SelectMenu,
    },
});

Object.assign(locationSelectorDialogProps, {
    productId: t.number().optional(),
    isProductPage: t.boolean().optional(),
    uomId: t.number().optional(),
    countryCode: t.string().optional(),
    deliveryMethodType: t.string().optional(),
});

patch(LocationSelectorDialog.prototype, {
    setup() {
        super.setup();
        if (this.isClickAndCollect) {
            this.state = proxy({
                ...this.state,
                countries: [],
                selectedCountryData: {},
            });
        }
    },


    /**
     * @override method from `@website/components/location_selector/location_selector_component/location_selector_component`
     * The only location available for Click & Collect is already selected.
     */
    get isReadonly() {
        return this.isClickAndCollect && this.state.locations.length === 1;
    },

    get showSearchbar() {
        return super.showSearchbar && !this.isReadonly;
    },

    /**
     * Check if the location selector is on the Click & Collect delivery method.
     *
     */
    get isClickAndCollect() {
        return this.dialogProps.deliveryMethodType === 'in_store';
    },

    /**
     * @override of `delivery` to add the request params specific for Click & Collect.
     *
     * @returns {Object} - The request params for the location selector's endpoint.
     * @private
     */
    _getLocationsParams() {
        let params = super._getLocationsParams(...arguments);
        if (this.dialogProps.isProductPage) {
            params.product_id = this.dialogProps.productId;
            params.uom_id = this.dialogProps.uomId;
        }
        if (this.isClickAndCollect) {
            params.country_code = this.state.selectedCountryData.code ?? this.dialogProps.countryCode;
        }
        return params;
    },

    /**
     * Returns the warning if the country was changed for Click & Collect in checkout page.
     *
     * @return {String} Tax recomputation warning if a country was changed, empty string otherwise.
     */
    get taxRecomputationWarning() {
        if (
            this.isClickAndCollect &&
            !this.dialogProps.isProductPage &&
            this.dialogProps.countryCode !== this.state.selectedCountryData.code
        )
            return _t("This address may require to recompute taxes.");
        return "";
    },

    /**
     * Save the selectedCountry in the state.
     *
     * @param {Object} countryData - The data (image_url, code, name) of the selected country.
     *
     * @returns {void}
     */
    setSelectedCountry(countryData) {
        this.state.selectedCountryData = countryData;
        this._selectLocation();  // Reset the location if the country was changed.
    },

    /**
     * Filter locations by selected country for Click & Collect.
     *
     * @override method from `@website_sale_stock/static/src/js/location_selector_dialog`
     */
    get locations() {
        if (this.isClickAndCollect && this.state.selectedCountryData.code) {
            return this.state.locations.filter(
                (l) => l.country_code === this.state.selectedCountryData.code
            );
        }
        return super.locations;
    },

    /**
     * Set the countries on the location selector and set the first one as the selected country if
     * no country was selected previously for Click & Collect in checkout page.
     *
     * @override method from `@website_sale_stock/static/src/js/location_selector_dialog`
     */
    _updateLocations(locations) {
        if (!this.isClickAndCollect) {
            return super._updateLocations(...arguments);
        }
        this.state.locations = locations.pickup_location_data;
        this.state.countries = locations.country_data;
        if (this.state.countries.length && !this.state.selectedCountryData.code) {
            const matchingCountry = this.dialogProps.countryCode && this.state.countries.find(
                (country) => country.value.code === this.dialogProps.countryCode
            );
            this.state.selectedCountryData = matchingCountry
                ? matchingCountry.value
                : this.state.countries[0].value;
        }
    },
});
