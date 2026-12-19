import { patch } from '@web/core/utils/patch';
import { patchDynamicContent } from '@web/public/utils';
import { CustomerAddress } from '@portal/interactions/address';
import { rpc } from '@web/core/network/rpc';


patch(CustomerAddress.prototype, {
    setup() {
        super.setup();
        patchDynamicContent(this.dynamicContent, {
            'input[name="zip"]': { 't-on-input': this.onChangeZip.bind(this) },
            'select[name="city_id"]': { 't-on-change': this.onChangeCity.bind(this) },
        });
        this.elementState = this.addressForm.state_id;
        this.elementCities = this.addressForm.city_id;
    },

    /**
     * Overridable hook.
     */
    async onChangeZip() {},

    async onChangeCity() {},

    async onChangeState() {
        await this.waitFor(super.onChangeState());
        if (!this._getSelectedCountryEnforceCities()) return;

        const stateId = this.elementState.value;
        let choices = [];
        if (stateId)  {
            const data = await this.waitFor(rpc(`/my/address/state_info/${stateId}`, {}));
            choices = data.cities;
        }
        this._changeOption(this.elementCities, choices);
    },

    async _onChangeCountry(init=false) {
        const data = await this.waitFor(super._onChangeCountry(...arguments));

        let choices = [];
        let cityId;
        if (this._getSelectedCountryEnforceCities()) {
            const cityInput = this.addressForm.city;
            cityInput.value = '';
            this._hideInput('city');
            this._showInput('city_id');
            choices = data.cities || [];
            if (init) {
                // At first loading, keep the rendered cities (those of the selected state)
                // and the city
                cityId = this.elementCities.value;
                const ids = new Set(choices.map((city) => String(city.id)));
                const renderedCities = [...this.elementCities.options]
                    .filter((option) => option.value && !ids.has(option.value))
                    .map((option) => ({ ...option.dataset, id: option.value, name: option.text }));
                choices = [...choices, ...renderedCities];
            }
        } else {
            this._hideInput('city_id');
            this._showInput('city');
        }
        this._changeOption(this.elementCities, choices);
        if (cityId) {
            this.elementCities.value = cityId;
        }
    },

    _changeOption(selectElement, choices) {
        selectElement.options.length = 1;
        if (choices.length) {
            choices.forEach((choice) => {
                const option = new Option(choice.name, choice.id);
                Object.keys(choice).forEach((key) => {
                    if (!['name', 'id'].includes(key) && choice[key]) {
                        option.dataset[key] = choice[key];
                    }
                });
                selectElement.appendChild(option);
            });
        }
    },

    _getSelectedCountryEnforceCities() {
        const country = this.addressForm.country_id;
        return country.value ? country.selectedOptions[0].getAttribute('enforce-cities') : false;
    }
});
