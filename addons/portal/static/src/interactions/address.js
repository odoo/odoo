import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { redirect } from "@web/core/utils/urls";
import { Interaction } from "@web/public/interaction";

export class CustomerAddress extends Interaction {
    // /my/address & /my/account
    static selector = ".o_customer_address_fill";
    dynamicContent = {
        'select[name="country_id"]': { "t-on-change": this.debounced(this.onChangeCountry, 500) },
        "select[name='state_id']": { "t-on-change": this.onChangeState },
        "select[name='city_id']": { "t-on-change": this.onChangeCity },
        "input[name='zip']": { "t-on-input": this.onChangeZip.bind(this) },
        "#save_address": { "t-on-click.prevent": this.locked(this.saveAddress, true) },
    };

    setup() {
        this.http = this.services["http"];
        this.addressForm = this.el.querySelector("form.address_autoformat");
        this.errorsDiv = this.el.querySelector("#errors");
        this.addressType = this.addressForm["address_type"].value;
        this.useDeliveryAsBilling = this.addressForm.use_delivery_as_billing.value;
        this.countryCode = this.addressForm.dataset.companyCountryCode;

        // Required fields (defined server-side)
        this.requiredFields = this.addressForm.dataset.defaultRequiredFields.split(",");
        this.requiredFields.forEach((fieldName) => {
            this._markRequired(fieldName, true);
        });

        // Support for customizations and additional required fields
        this.alwaysRequiredFields = this.addressForm.required_fields.value.split(",");
        this.alwaysRequiredFields.forEach((fieldName) => {
            this._markRequired(fieldName, true);
        });

        // Update address fields layout based on fields requirement and visibility
        this._updateAddressLayout();
    }

    async onChangeCountry() {
        const countryId = parseInt(this.addressForm.country_id.value);
        if (!countryId) {
            return;
        }

        const data = await this.waitFor(
            rpc(`/my/address/country_info/${countryId}`, {
                address_type: this.addressType,
                use_delivery_as_billing: this.useDeliveryAsBilling,
                access_token: this.addressForm.access_token?.value,
            })
        );
        this.requiredFields = data.required_fields;

        this.addressForm.phone.placeholder = data.phone_code;
        const vatLabel = this._getInputLabel("vat");
        if (vatLabel) {
            // The label holds the warning icon too, so replace its text node, not its content
            vatLabel.firstChild.replaceWith(data.vat_label);
        }

        // manage fields order / visibility
        if (data.address_fields) {
            const cityField = this._getCityField();
            if (data.zip_before_city) {
                this._getInputDiv("zip").after(this._getInputDiv(cityField));
            } else {
                this._getInputDiv("zip").before(this._getInputDiv(cityField));
            }

            ["street", "zip", "state_id", "city", "city_id"].forEach((fname) => {
                if (data.address_fields.includes(fname)) {
                    if (data.selection && fname in data.selection) {
                        // Configure the options for relational fields
                        this._setFieldChoices(fname, data.selection[fname]);
                    }
                    if (!data.selection?.[fname]) {
                        this._showInput(fname);
                    }
                } else {
                    this._hideInput(fname);
                }
            });

            const countryCode = this._getSelectedCountryCode();
            this.addressForm.querySelectorAll("[data-country-code]").forEach((element) => {
                if (element.dataset.countryCode != countryCode) {
                    this._hideInput(element.name);
                } else {
                    this._showInput(element.name);
                }
            });
        }

        // add requirement on new required fields
        data.required_fields.forEach((fieldName) => {
            this._markRequired(fieldName, true);
        });
        this.addressForm.querySelectorAll(":required").forEach((element) => {
            // remove requirement on previously required fields
            if (
                !data.required_fields.includes(element.name) &&
                !this.alwaysRequiredFields.includes(element.name)
            ) {
                this._markRequired(element.name, false);
            }
        });

        this._updateAddressLayout();

        return data;
    }

    /*
     * Update address layout depending on fields requirements and visibility.
     */
    _updateAddressLayout() {
        const hasStates = this.addressForm.state_id.options.length > 1;
        const zipVisible = this._getInputDiv("zip").getClientRects().length > 0;

        const countryDiv = this._getInputDiv("country_id");
        const cityDiv = this._getInputDiv(this._getCityField());

        if (!hasStates && !zipVisible) {
            countryDiv.classList.replace("col-lg-12", "col-lg-6");
            cityDiv.classList.remove("col-md-8", "col-md-12");
            cityDiv.classList.add("col-lg-6");
            // Move country and city in single line if state and zip both are not visible
            countryDiv.after(cityDiv);
        } else {
            countryDiv.classList.toggle("col-lg-6", hasStates);
            countryDiv.classList.toggle("col-lg-12", !hasStates);

            cityDiv.classList.remove("col-lg-6");
            cityDiv.classList.toggle("col-md-8", zipVisible);
            cityDiv.classList.toggle("col-md-12", !zipVisible);
        }
    }

    _getCityField() {
        return this.requiredFields.includes("city_id") ? "city_id" : "city";
    }

    async onChangeState() {
        const data = await this.waitFor(
            rpc("/my/address/state_info", {
                country_id: parseInt(this.addressForm.country_id.value),
                state_id: parseInt(this.addressForm.state_id.value),
            })
        );
        if (data.cities) {
            this._setFieldChoices("city_id", data.cities);
        }

        return data;
    }

    /*
     * Auto-fill zip code according to chosen city
     */
    async onChangeCity() {
        const cityZipCode = this.addressForm.city_id.selectedOptions[0].dataset.zipcode;

        if (cityZipCode) {
            this.addressForm.zip.value = cityZipCode;
        }
    }

    /**
     * Overridable hook.
     */
    async onChangeZip() {}

    /**
     * Gets the field's grid column, which holds the floating label wrapper.
     *
     * @param {string} name the field's name
     * @returns {HTMLElement}
     */
    _getInputDiv(name) {
        const input = this.addressForm[name];
        return input.closest(".form-floating")?.parentElement ?? input.parentElement;
    }

    _getInputLabel(name) {
        const input = this.addressForm[name];
        return input?.parentElement.querySelector(`label[for='${input.id}']`);
    }

    _showInput(name) {
        // show parent div, containing label and input
        this._getInputDiv(name).style.display = "";
        this.addressForm[name].disabled = false;
    }

    _hideInput(name, clearValue = true) {
        // hide parent div, containing label and input
        this._getInputDiv(name).style.display = "none";
        if (!clearValue) {
            return;
        }
        // Make input field disabled to avoid sending empty value to the server
        this.addressForm[name].disabled = true;
        this.addressForm[name].value = "";
    }

    _markRequired(name, required) {
        const input = this.addressForm[name];
        if (input) {
            input.required = required;
        }
        this._getInputLabel(name)?.classList.toggle("label-optional", !required);
    }

    _setFieldChoices(name, data_list) {
        const selection = this.addressForm[name];
        // empty existing options, only keep the first-choice placeholder.
        selection.options.length = 1;

        if (!data_list.length) {
            this._hideInput(name);
            return;
        }
        this._showInput(name);
        // create new options and append them to the select element
        data_list.forEach((choice) => {
            const option = new Option(choice.name, choice.id);
            Object.keys(choice).forEach((key) => {
                if (!["name", "id"].includes(key) && choice[key]) {
                    option.dataset[key] = choice[key];
                }
            });
            selection.appendChild(option);
        });
    }

    /**
     * Disable the button, submit the form and add a spinner while the submission is ongoing.
     *
     * @param {Event} ev
     */
    async saveAddress(ev) {
        ev.preventDefault(); // avoid potential redirect if href set on link
        if (!this.addressForm.reportValidity()) {
            return;
        }

        const result = await this.waitFor(
            this.http.post(this.addressForm.dataset.submitUrl, new FormData(this.addressForm))
        );
        if (result.redirectUrl) {
            redirect(result.redirectUrl);
        } else {
            // Highlight missing/invalid form values
            this.el.querySelectorAll(".is-invalid").forEach((element) => {
                if (!result.invalid_fields.includes(element.name)) {
                    element.classList.remove("is-invalid");
                    element.removeAttribute("aria-invalid");
                }
            });
            result.invalid_fields.forEach((fieldName) => {
                this.addressForm[fieldName].classList.add("is-invalid");
            });

            // Display the error messages
            // NOTE: setCustomValidity is not used as we would have to reset the error msg on
            // input update, which is not worth catching for the rare cases where the
            // server-side validation will catch validation issues (now that required inputs
            // are also handled client-side)
            this._replaceErrorMessages(result.messages);
        }
    }

    _replaceErrorMessages(messages) {
        this.errorsDiv.replaceChildren();
        messages.forEach(this._renderErrorMessage.bind(this));
    }

    _renderErrorMessage(message) {
        const errorHeader = document.createElement("h5");
        errorHeader.classList.add("text-danger");
        errorHeader.appendChild(document.createTextNode(message));
        this.errorsDiv.appendChild(errorHeader);
    }

    /**
     * Gets the selected country code.
     *
     * Used in overrides.
     */
    _getSelectedCountryCode() {
        const country = this.addressForm.country_id;
        return country.value ? country.selectedOptions[0].dataset.code : "";
    }
}

registry.category("public.interactions").add("portal.customer_address", CustomerAddress);
