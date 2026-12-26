import { usePlugin } from "@odoo/owl";
import { scrollTo } from "@html_builder/utils/scrolling";
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";

import { ReCaptcha } from "@google_recaptcha/js/recaptcha";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";
import { post } from "@web/core/network/http_service";
import { user } from "@web/core/user";
import { delay } from "@web/core/utils/concurrency";
import { session } from "@web/session";
import {
    clampDate,
    formatDate,
    formatDateTime,
    parseDate,
    parseDateTime,
    serializeDate,
    serializeDateTime,
} from "@web/core/l10n/dates";
import { getParsedDataFor } from "@website/js/utils";
import { location } from "@web/core/browser/browser";
import { generateHTMLId } from "@web/core/utils/strings";

const { DateTime } = luxon;

export class Form extends Interaction {
    static selector = ".s_website_form form, form.s_website_form"; // !compatibility
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _endMessage: () => this.el.parentNode.querySelector(".s_website_form_end_message"),
    };
    dynamicContent = {
        ".s_website_form_send, .o_website_form_send": {
            "t-on-click.prevent": this.locked(this.send, true),
        }, // !compatibility
        _root: {
            "t-on-submit.prevent": this.locked(this.send, true),
            "t-att-class": () => ({
                "d-none": this.isHidden,
            }),
        },
        _endMessage: {
            "t-att-class": () => ({
                "d-none": !this.isHidden,
            }),
        },
        "input[type=file]": { "t-on-change": this.changeFile },
        "input.o_add_files_button": { "t-on-click": this.clickAddFilesButton },
        ".o_file_delete": { "t-on-click": this.clickFileDelete },
        ".s_website_form_field": {
            "t-on-input": this.debounced(this.onFieldInput, 300),
            "t-att-class": (el) => ({ "d-none": !this.isFieldVisible(el) }),
        },
        // Do not disable inputs that are required for the model.
        ".s_website_form_field:not(.s_website_form_model_required) .s_website_form_input": {
            "t-att-disabled": (el) => {
                if (!this.isInputVisible(el)) {
                    this.disabledInputEls.add(el);
                    return true;
                }
                if (el.disabled && !this.disabledInputEls.has(el)) {
                    return true;
                }

                this.disabledInputEls.delete(el);
            },
        },
        ".s_website_form_datetime, .o_website_form_datetime, .s_website_form_date, .o_website_form_date":
            {
                "t-att-class": () => ({
                    s_website_form_datepicker_initialized: this.datepickerInitialized,
                }),
            },
    };

    setup() {
        this.bootstrap = usePlugin(BootstrapInstance);
        this.isHidden = false;
        this.datepickerInitialized = false;
        this.recaptcha = new ReCaptcha();
        this.initialValues = new Map();
        this.disabledStates = new Map();
        this.visibilityFunctionByFieldEl = new Map();
        this.visibilityFunctionByFieldName = new Map();
        this.disabledInputEls = new Set();
        this.inputEls = this.el.querySelectorAll(
            ".s_website_form_field.s_website_form_field_hidden_if .s_website_form_input"
        );
        this.dateFieldEls = this.el.querySelectorAll(
            ".s_website_form_datetime, .o_website_form_datetime, .s_website_form_date, .o_website_form_date"
        );
        this.disableDateTimePickers = [];
        this.preFillValues = {};
        this.lastFormData = this.getFormDataIncludingDisabledFields(this.el);
    }

    async willStart() {
        if (!this.el.classList.contains("s_website_form_no_recaptcha")) {
            this.recaptchaLoaded = true;
            await this.recaptcha.loadLibs();
        }
        // fetch user data (required by fill-with behavior)
        if (user.userId) {
            this.preFillValues =
                (
                    await this.services.orm.read(
                        "res.users",
                        [user.userId],
                        this.getUserPreFillFields()
                    )
                )[0] || {};
        }
        // Reset the form first, as it is still filled when coming back
        // after a redirect.
        this.resetForm();

        // Prepare visibility data and update field visibilities
        const visibilityFunctionsByFieldName = new Map();
        for (const fieldEl of this.el.querySelectorAll("[data-visibility-dependency]")) {
            const inputName = fieldEl.querySelector(".s_website_form_input").name;
            if (!visibilityFunctionsByFieldName.has(inputName)) {
                visibilityFunctionsByFieldName.set(inputName, []);
            }
            const func = this.buildVisibilityFunction(fieldEl);
            visibilityFunctionsByFieldName.get(inputName).push(func);
            this.visibilityFunctionByFieldEl.set(fieldEl, func);
        }
        for (const [name, funcs] of visibilityFunctionsByFieldName.entries()) {
            this.visibilityFunctionByFieldName.set(name, () => funcs.some((func) => func()));
        }
    }

    start() {
        if (this.prefillValues()) {
            this.el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        this.prepareDateFields();

        // Visibility might need to be adapted according to pre-filled values.
        this.lastFormData = this.getFormDataIncludingDisabledFields(this.el);
        this.updateContent();

        if (session.geoip_phone_code) {
            this.el.querySelectorAll(`input[type="tel"]`).forEach((telField) => {
                if (!telField.value) {
                    telField.value = "+" + session.geoip_phone_code;
                }
            });
        }
        // Check disabled states
        for (const inputEl of this.inputEls) {
            this.disabledStates[inputEl] = inputEl.disabled;
        }

        // Add the files zones where the file blocks will be displayed.
        this.el.querySelectorAll("input[type=file]").forEach((inputEl) => {
            const filesZoneEl = document.createElement("DIV");
            filesZoneEl.classList.add("o_files_zone", "row", "gx-1");
            inputEl.parentNode.insertBefore(filesZoneEl, inputEl);
        });
    }

    destroy() {
        // TODO Find out which event this is about.
        // this.$el.find("button").off("click");

        // Restore the "value" attributes the prefill overwrote before anything
        // else: the form reset and the default values below read them. Keep
        // the "data-for" values though, edit mode still uses them to keep the
        // form linked to its predefined server values (e.g., the default
        // `job_id` value on the application form for a given job).
        const dataForValues = getParsedDataFor(this.el.id, document) || {};
        const initialValuesToReset = new Map(
            [...this.initialValues.entries()].filter(
                ([input]) => !dataForValues[input.name] || input.name === "email_to"
            )
        );

        // Reset the initial default values.
        for (const [fieldEl, initialValue] of initialValuesToReset.entries()) {
            if (initialValue) {
                fieldEl.setAttribute("value", initialValue);
            } else {
                fieldEl.removeAttribute("value");
            }
        }

        // Empty inputs
        this.resetForm();

        // Apply default values
        this.el
            .querySelectorAll(`input[type="text"], input[type="email"], input[type="number"]`)
            .forEach((el) => {
                let value = el.getAttribute("value");
                if (value) {
                    if (el.classList.contains("datetimepicker-input")) {
                        const format =
                            el.closest(".s_website_form_field").dataset.type === "date"
                                ? formatDate
                                : formatDateTime;
                        value = format(DateTime.fromSeconds(parseInt(value)));
                    }
                    el.value = value;
                }
            });
        this.el.querySelectorAll("textarea").forEach((el) => (el.value = el.textContent));

        // Remove saving of the error colors
        for (const errorEl of this.el.querySelectorAll(".o_has_error")) {
            errorEl.classList.remove("o_has_error");
            for (const el of errorEl.querySelectorAll(".form-control, .form-select")) {
                el.classList.remove("is-invalid");
            }
        }

        // Remove the status message
        this.el.querySelector("#s_website_form_result, #o_website_form_result")?.replaceChildren(); // !compatibility

        // Restore disabled attribute
        for (const inputEl of this.inputEls) {
            inputEl.disabled = !!this.disabledStates.get(inputEl);
        }

        // All 'hidden if' fields start with d-none
        this.el
            .querySelectorAll(".s_website_form_field_hidden_if:not(.d-none)")
            .forEach((el) => el.classList.add("d-none"));

        for (const disableDateTimePicker of this.disableDateTimePickers) {
            disableDateTimePicker();
        }
    }

    get today() {
        return DateTime.now();
    }

    resolveDateCondition(value, isDateTime) {
        if (!value) {
            return undefined;
        }
        if (value === "today") {
            return isDateTime ? this.today.startOf("minute") : this.today.startOf("day");
        }
        return DateTime.fromSeconds(parseInt(value));
    }

    isDateTimeField(fieldEl) {
        return fieldEl.matches(".s_website_form_datetime, .o_website_form_datetime");
    }

    prepareDateFields() {
        for (const fieldEl of this.dateFieldEls) {
            const inputEl = fieldEl.querySelector("input");
            const defaultValue = inputEl.getAttribute("value");
            const isDateTime = this.isDateTimeField(fieldEl);
            const limits = this.getDateRequirementLimits(fieldEl);
            const picker = this.services.datetime_picker.create({
                target: inputEl,
                onChange: (value) => {
                    // The picker only restricts the day grid, so snap the
                    // picked value (its time of day in particular) back into
                    // the requirement's exact range.
                    if (isDateTime && value) {
                        const snapped = clampDate(value, limits.minDate, limits.maxDate);
                        if (!snapped.equals(value)) {
                            picker.state.value = snapped;
                        }
                    }
                    inputEl.dispatchEvent(new Event("input", { bubbles: true }));
                },
                pickerProps: {
                    showWeekNumbers: false,
                    type: isDateTime ? "datetime" : "date",
                    value: defaultValue ? DateTime.fromSeconds(parseInt(defaultValue)) : null,
                    minDate: isDateTime ? limits.minDate?.startOf("day") : limits.minDate,
                    maxDate: isDateTime ? limits.maxDate?.endOf("day") : limits.maxDate,
                },
            });
            this.disableDateTimePickers.push(picker.destroy.bind(picker));
            // Disable virtual keyboard to fix popover display issues on small
            // screens
            inputEl.setAttribute("inputmode", "none");
        }
        this.datepickerInitialized = true;
    }

    getDateRequirementLimits(fieldEl) {
        const { requirementComparator, requirementCondition, requirementBetween } =
            fieldEl.closest(".s_website_form_field").dataset;
        if (!requirementComparator) {
            return {};
        }
        const isDateTime = this.isDateTimeField(fieldEl);
        const step = isDateTime ? { seconds: 1 } : { days: 1 };

        const conditionDate = this.resolveDateCondition(requirementCondition, isDateTime);
        if (!conditionDate) {
            return {};
        }

        const betweenDate = this.resolveDateCondition(requirementBetween, isDateTime);
        switch (requirementComparator) {
            // Strict comparators exclude the boundary, so shift it by one step.
            case "after":
                return { minDate: conditionDate.plus(step) };
            case "before":
                return { maxDate: conditionDate.minus(step) };
            case "equal or after":
                return { minDate: conditionDate };
            case "equal or before":
                return { maxDate: conditionDate };
            case "between":
                return betweenDate && betweenDate >= conditionDate
                    ? { minDate: conditionDate, maxDate: betweenDate }
                    : {};
        }
        return {};
    }

    prefillValues() {
        // Display form values from tag having data-for attribute
        // It's necessary to handle field values generated on server-side
        // Because, using t-att- inside form make it non-editable
        // Data-fill-with attribute is given during registry and is used by
        // to know which user data should be used to prefill fields.
        let dataForValues = getParsedDataFor(this.el.id, document);
        const searchParams = new URLSearchParams(location.search);
        const shareableId = this.el.dataset.shareableId;
        const scopeId = searchParams.get("usp_pp");
        const urlParams =
            shareableId && (!scopeId || scopeId === shareableId)
                ? searchParams
                : new URLSearchParams();
        // On the "edit_translations" mode, a <span/> with a translated term
        // will replace the attribute value, leading to some inconsistencies
        // (setting again the <span> on the attributes after the editor's
        // cleanup, setting wrong values on the attributes after translating
        // default values...)
        if (dataForValues || Object.keys(this.preFillValues).length || urlParams.size) {
            dataForValues = dataForValues || {};
            const fieldEls = [...this.el.elements].filter(
                (el) =>
                    el.name &&
                    !["submit", "button", "reset", "file"].includes(el.type) &&
                    // The "Other" input shares its name with the select or
                    // radio group it belongs to. It is filled by
                    // `selectOtherOption()`, never on its own.
                    !el.classList.contains("o_other_input")
            );
            const acceptsUrlValue = (el) => {
                const wrapperEl = el.closest(".s_website_form_field");
                return (
                    wrapperEl.dataset.noPrefill !== "true" &&
                    el.type !== "hidden" &&
                    !wrapperEl.classList.contains("s_website_form_field_hidden") &&
                    !wrapperEl.classList.contains("s_website_form_dnone")
                );
            };
            for (const fieldEl of fieldEls) {
                const name = fieldEl.name;

                // In general, we want the data-for and prefill values to
                // take priority over set default values. The 'email_to'
                // field is however treated as an exception so that values
                // explicitly set by users are always used.
                if (name === "email_to" && fieldEl.value) {
                    continue;
                }

                // Resolve the value by priority:
                // data-for > data-fill-with > URL params.
                let newValue, isValueFromUrl;
                if (dataForValues[name]) {
                    newValue = dataForValues[name];
                } else if (this.preFillValues[fieldEl.dataset.fillWith]) {
                    newValue = this.preFillValues[fieldEl.dataset.fillWith];
                } else if (urlParams.has(name) && acceptsUrlValue(fieldEl)) {
                    newValue = urlParams.get(name).trim();
                    isValueFromUrl = true;
                }
                if (isValueFromUrl && newValue === "_other") {
                    continue;
                }
                if (newValue) {
                    newValue = String(newValue);
                    if (fieldEl.type === "checkbox" || fieldEl.type === "radio") {
                        const groupEls = fieldEls.filter((el) => el.name === name);
                        const isSoloCheckbox = fieldEl.type === "checkbox" && groupEls.length === 1;
                        if (isSoloCheckbox) {
                            const booleanValue = newValue.toLowerCase();
                            if (
                                ["true", "1", "on"].includes(booleanValue) ||
                                this.findChoice([fieldEl], newValue)
                            ) {
                                fieldEl.checked = true;
                            } else if (["false", "0", "off"].includes(booleanValue)) {
                                fieldEl.checked = false;
                            }
                        } else {
                            const values = isValueFromUrl ? urlParams.getAll(name) : [newValue];
                            const matchedEls = values.map((v) =>
                                this.findChoice(groupEls, v.trim())
                            );
                            const hasNativeMatch = matchedEls.some(Boolean);
                            if (isValueFromUrl && hasNativeMatch) {
                                fieldEl.checked = matchedEls.includes(fieldEl);
                            } else if (matchedEls.includes(fieldEl)) {
                                fieldEl.checked = true;
                            } else if (
                                fieldEl.type === "radio" &&
                                fieldEl.value === "_other" &&
                                !hasNativeMatch
                            ) {
                                this.selectOtherOption(fieldEl, newValue);
                            }
                        }
                    } else if (fieldEl.classList.contains("datetimepicker-input")) {
                        const dateTime = DateTime.fromISO(newValue);
                        if (dateTime.isValid) {
                            // The picker reads its initial value from the
                            // "value" attribute, so the prefilled value has to
                            // be written there. Keep the original one to
                            // restore it on destroy, or it would become the
                            // default value of the field.
                            this.initialValues.set(fieldEl, fieldEl.getAttribute("value"));
                            fieldEl.setAttribute("value", Math.floor(dateTime.toSeconds()));
                        }
                    } else if (fieldEl.nodeName === "SELECT") {
                        const optionEl = this.findChoice([...fieldEl.options], newValue);
                        if (optionEl) {
                            fieldEl.value = optionEl.value;
                        } else if (fieldEl.querySelector("option[value='_other']")) {
                            this.selectOtherOption(fieldEl, newValue);
                        }
                    } else {
                        // Hidden inputs reflect their value to the "value"
                        // attribute, so prefilling one (e.g. "email_to") writes
                        // the attribute. Keep the original to restore it on
                        // destroy, or the prefilled value would be saved as the
                        // field's default and stop being dynamic.
                        this.initialValues.set(fieldEl, fieldEl.getAttribute("value"));
                        fieldEl.value = newValue;
                    }
                }
            }
            return fieldEls.some((el) => urlParams.has(el.name) && acceptsUrlValue(el));
        }
        return false;
    }

    /**
     * Finds the choice matching a prefill value, by label (case insensitive)
     * first, then by value (e.g. a record id). The "Other" choice is ignored.
     *
     * @param {(HTMLOptionElement|HTMLInputElement)[]} choiceEls The choices.
     * @param {string} value The prefill value.
     * @returns {HTMLOptionElement|HTMLInputElement|undefined} The matching
     *      choice, if any.
     */
    findChoice(choiceEls, value) {
        const els = choiceEls.filter((el) => el.value !== "_other");
        const lowerValue = value.toLowerCase();
        const getLabel = (el) => (el.nodeName === "OPTION" ? el.label : el.labels[0]?.textContent);
        return (
            els.find((el) => getLabel(el)?.trim().toLowerCase() === lowerValue) ||
            els.find((el) => el.value === value)
        );
    }

    /**
     * Selects the "Other" choice of a select or radio field, fills its
     * ".o_other_input" with the unmatched value and notifies the "add other
     * option" interaction so that input gets visible.
     *
     * @param {HTMLSelectElement|HTMLInputElement} fieldEl The select element or
     *      the "Other" radio element.
     * @param {string} value The value matching none of the field's choices.
     */
    selectOtherOption(fieldEl, value) {
        if (fieldEl.nodeName === "SELECT") {
            fieldEl.value = "_other";
        } else {
            fieldEl.checked = true;
        }
        const otherInputEl = fieldEl
            .closest(".s_website_form_field")
            .querySelector(".o_other_input");
        otherInputEl.value = value;
        fieldEl.dispatchEvent(new Event("change", { bubbles: true }));
    }

    async send() {
        this.el.querySelector("#s_website_form_result, #o_website_form_result")?.replaceChildren(); // !compatibility
        this.removeErrorMessages();
        if (!this.checkErrorFields({})) {
            this.updateStatus("error", _t("Please fill in the form correctly."));
            return false;
        }

        // Prepare form inputs
        // Set a placeholder name to input fields without
        // a label to allow FormData to function correctly
        for (const [i, inputEl] of this.el
            .querySelectorAll(".s_website_form_input:is(:not([name]), [name=''])")
            .entries()) {
            inputEl.setAttribute("name", "unknown_field_" + (i + 1));
        }

        const formFields = [];
        // List of placeholder values to ignore for submission
        const valuesToIgnore = ["_other"];
        new FormData(this.el).forEach((value, key) => {
            if (valuesToIgnore.includes(value)) {
                return;
            }
            const inputElement = this.el.querySelector(`[name="${CSS.escape(key)}"]`);
            if (
                inputElement &&
                inputElement.type !== "file" &&
                !this.hasOnlyPhonePrefix(inputElement, value)
            ) {
                formFields.push({ name: key, value: value });
            }
        });
        let outerIndex = 0;
        for (const inputEl of this.el.querySelectorAll("input[type=file]:not([disabled])")) {
            let index = 0;
            for (const file of inputEl.files) {
                // Index field name as ajax won't accept arrays of files
                // when aggregating multiple files into a single field value
                formFields.push({
                    name: `${inputEl.name}[${outerIndex}][${index}]`,
                    value: file,
                });
                index++;
            }
            outerIndex++;
        }

        // Serialize form inputs into a single object
        // Aggregate multiple values into arrays
        const formValues = {};
        formFields.forEach((input) => {
            if (input.name in formValues) {
                // If a value already exists for this field,
                // we are facing a x2many field, so we store
                // the values in an array.
                if (Array.isArray(formValues[input.name])) {
                    formValues[input.name].push(input.value);
                } else {
                    formValues[input.name] = [formValues[input.name], input.value];
                }
            } else {
                if (input.value !== "") {
                    formValues[input.name] = input.value;
                }
            }
        });

        // force server date format usage for existing fields
        for (const fieldEl of this.el.querySelectorAll(
            ".s_website_form_field:not(.s_website_form_custom)"
        )) {
            for (const dateEl of fieldEl.querySelectorAll(
                ".s_website_form_date, .s_website_form_datetime"
            )) {
                const inputEl = dateEl.querySelector("input");
                const { value } = inputEl;
                if (!value) {
                    continue;
                }

                formValues[inputEl.getAttribute("name")] = dateEl.matches(".s_website_form_date")
                    ? serializeDate(parseDate(value))
                    : serializeDateTime(parseDateTime(value));
            }
        }

        if (this.recaptchaLoaded) {
            const tokenObj = await this.waitFor(this.recaptcha.getToken("website_form"));
            if (tokenObj.token) {
                formValues["recaptcha_token_response"] = tokenObj.token;
            } else if (tokenObj.error) {
                this.updateStatus("error", tokenObj.error);
                return false;
            }
        }

        if (odoo.csrf_token) {
            formValues.csrf_token = odoo.csrf_token;
        }

        const formData = new FormData();
        for (const [key, value] of Object.entries(formValues)) {
            formData.append(key, value);
        }

        // Post form and handle result
        return post(
            this.el.getAttribute("action") +
                (this.el.dataset.force_action || this.el.dataset.model_name),
            formData
        )
            .then(async (resultData) => {
                if (!resultData.id) {
                    // Failure, the server didn't return the created record ID
                    this.updateStatus("error", resultData.error ? resultData.error : false);
                    if (resultData.error_fields) {
                        // If the server return a list of bad fields, show these fields for users
                        this.checkErrorFields(resultData.error_fields);
                    }
                } else {
                    // Success, redirect or update status
                    let successMode = this.el.dataset.successMode;
                    let successPage = this.el.dataset.successPage;
                    if (!successMode) {
                        successPage = this.el.dataset.success_page; // !compatibility
                        successMode = successPage ? "redirect" : "nothing";
                    }
                    switch (successMode) {
                        case "redirect": {
                            let hashIndex = successPage.indexOf("#");
                            if (hashIndex > 0) {
                                // URL containing an anchor detected: extract
                                // the anchor from the URL if the URL is the
                                // same as the current page URL so we can scroll
                                // directly to the element (if found) later
                                // instead of redirecting.
                                // Note that both currentUrlPath and successPage
                                // can exist with or without a trailing slash
                                // before the hash (e.g. "domain.com#footer" or
                                // "domain.com/#footer"). Therefore, if they are
                                // not present, we add them to be able to
                                // compare the two variables correctly.
                                let currentUrlPath = window.location.pathname;
                                if (!currentUrlPath.endsWith("/")) {
                                    currentUrlPath = currentUrlPath + "/";
                                }
                                if (!successPage.includes("/#")) {
                                    successPage = successPage.replace("#", "/#");
                                    hashIndex++;
                                }
                                if (
                                    [successPage, "/" + session.lang_url_code + successPage].some(
                                        (link) => link.startsWith(currentUrlPath + "#")
                                    )
                                ) {
                                    successPage = successPage.substring(hashIndex);
                                }
                            }
                            if (successPage.charAt(0) === "#") {
                                const successAnchorEl = document.getElementById(
                                    successPage.substring(1)
                                );
                                if (successAnchorEl) {
                                    // Check if the target of the link is a modal.
                                    if (successAnchorEl.classList.contains("modal")) {
                                        // Trigger a "hashChange" event to
                                        // notify the popup widget to show the
                                        // popup.
                                        window.location.href = successPage;
                                    } else {
                                        await this.waitFor(
                                            scrollTo(successAnchorEl, {
                                                duration: 500,
                                                extraOffset: 0,
                                            })
                                        );
                                    }
                                }
                                break;
                            }
                            window.location.href = successPage;
                            return;
                        }
                        case "message": {
                            // Prevent double-clicking on the send button and
                            // add a upload loading effect (delay before success
                            // message)
                            await this.waitFor(delay(400));

                            this.isHidden = true;
                            break;
                        }
                        default: {
                            // Prevent double-clicking on the send button and
                            // add a upload loading effect (delay before success
                            // message)
                            await this.waitFor(delay(400));

                            this.updateStatus("success");
                            break;
                        }
                    }

                    this.resetForm();
                }
            })
            .catch((error) => {
                this.updateStatus(
                    "error",
                    error.message && error.message === "Content too large"
                        ? _t(
                              "Your upload is too large for the server to accept. Please choose smaller files."
                          )
                        : ""
                );
            });
    }

    /**
     * Resets a form.
     */
    resetForm() {
        this.el.reset();

        // Remove previous error messages.
        this.removeErrorMessages();
        // For file inputs, remove the files zone, restore the file input
        // and remove the files list.
        this.el.querySelectorAll("input[type=file]").forEach((inputEl) => {
            const fieldEl = inputEl.closest(".s_website_form_field");
            fieldEl.querySelectorAll(".o_files_zone").forEach((el) => el.remove());
            fieldEl.querySelectorAll(".o_add_files_button").forEach((el) => el.remove());
            inputEl.classList.remove("d-none");
            delete inputEl.fileList;
        });
    }

    checkErrorFields(errorFields) {
        let formValid = true;
        let firstInvalidInput = null;
        // Loop on all fields
        for (const fieldEl of this.el.querySelectorAll(".form-field, .s_website_form_field")) {
            // !compatibility
            // FIXME that seems broken, "for" does not contain the field
            // but this is used to retrieve errors sent from the server...
            // need more investigation.
            const fieldName = fieldEl.querySelector(".col-form-label")?.getAttribute("for");

            // Validate inputs for this field
            const inputEls = [
                ...fieldEl.querySelectorAll(
                    ".s_website_form_input:not(#editable_select), .o_website_form_input:not(#editable_select)"
                ),
            ]; // !compatibility
            inputEls.forEach((el) => el.removeAttribute("aria-errormessage"));
            const invalidInputs = inputEls.filter((inputEl) => {
                // Special check for multiple required checkbox for same
                // field as it seems checkValidity forces every required
                // checkbox to be checked, instead of looking at other
                // checkboxes with the same name and only requiring one
                // of them to be valid.
                if (inputEl.required && inputEl.type === "checkbox") {
                    // Considering we are currently processing a single
                    // field, we can assume that all checkboxes in the
                    // inputs variable have the same name
                    // TODO should be improved: probably do not need to
                    // filter neither on required, nor on checkbox and
                    // checking the validity of the group of checkbox is
                    // currently done for each checkbox of that group...
                    const checkboxes = inputEls.filter(
                        (el) => el.required && el.type === "checkbox"
                    );
                    return !checkboxes.some((checkbox) => checkbox.checkValidity());

                    // Special cases for dates and datetimes
                    // FIXME this seems like dead code, the inputs do not use
                    // those classes, their parent does (but it seemed to work
                    // at some point given that https://github.com/odoo/odoo/commit/75e03c0f7692a112e1b0fa33267f4939363f3871
                    // was made)... need more investigation (if restored,
                    // consider checking the date inputs are not disabled before
                    // saying they are invalid (see checkValidity used here))
                } else if (inputEl.matches(".s_website_form_date, .o_website_form_date")) {
                    // !compatibility
                    const date = parseDate(inputEl.value);
                    if (!date || !date.isValid) {
                        return true;
                    }
                } else if (this.isDateTimeField(inputEl)) {
                    // !compatibility
                    const date = parseDateTime(inputEl.value);
                    if (!date || !date.isValid) {
                        return true;
                    }
                } else if (inputEl.type === "file" && !this.isFileInputValid(inputEl)) {
                    return true;
                } else if (
                    inputEl.required &&
                    !inputEl.disabled &&
                    this.hasOnlyPhonePrefix(inputEl)
                ) {
                    return true;
                } else if (this.requirementFunction(fieldEl) === false) {
                    this.updateStatusInline(
                        fieldEl.dataset.errorMessage || this.defaultMessage(fieldEl),
                        inputEl
                    );
                    return true;
                } else if (inputEl.hasAttribute("maxlength") && inputEl.hasAttribute("minlength")) {
                    const maxChars = inputEl.maxLength;
                    const minChars = inputEl.minLength;
                    const valueLength = inputEl.value.length;
                    if (
                        (valueLength || inputEl.required) &&
                        (valueLength > maxChars || valueLength < minChars)
                    ) {
                        this.updateStatusInline(
                            _t(
                                "Value of this field does not lie within character limit.(Min: %(minChars)s, Max: %(maxChars)s)",
                                { maxChars, minChars }
                            ),
                            inputEl
                        );
                        return true;
                    }
                }

                // Note that checkValidity also takes care of the case where
                // the input is disabled, in which case, it is considered
                // valid (as the data will not be sent anyway).
                // This takes care of conditionally-hidden fields (whose
                // inputs are disabled while they are hidden) which should
                // not require validation while they are hidden. Indeed,
                // their purpose is to be able to enter additional data when
                // some condition is fulfilled. If such a field is required,
                // it is only required when visible for example.
                return !inputEl.checkValidity();
            });

            // Update field color if invalid or erroneous
            const controlEls = fieldEl.querySelectorAll(
                ".form-control, .form-select, .form-check-input"
            );
            fieldEl.classList.remove("o_has_error");
            for (const controlEl of controlEls) {
                controlEl.classList.remove("is-invalid");
                controlEl.removeAttribute("aria-invalid");
            }
            if (invalidInputs.length || errorFields[fieldName]) {
                fieldEl.classList.add("o_has_error");
                const isCheckboxGroup =
                    inputEls.filter((el) => el.required && el.type === "checkbox").length > 1;
                for (const controlEl of controlEls) {
                    controlEl.classList.add("is-invalid");
                    controlEl.setAttribute("aria-invalid", "true");
                    if (!controlEl.hasAttribute("aria-errormessage")) {
                        const message =
                            isCheckboxGroup && controlEl.type === "checkbox"
                                ? _t("Please select at least one option.")
                                : controlEl.validationMessage;
                        this.updateStatusInline(message, controlEl, true);
                    }
                }
                if (typeof errorFields[fieldName] === "string") {
                    // update error message and show it.
                    this.bootstrap
                        .getOrCreateInstance(Popover, fieldEl, {
                            content: errorFields[fieldName],
                            trigger: "hover",
                            container: "body",
                            placement: "top",
                        })
                        .show();
                }
                if (!firstInvalidInput) {
                    firstInvalidInput = invalidInputs[0] || controlEls[0];
                }
                formValid = false;
            }
        }
        // Highlight the first invalid field
        if (firstInvalidInput) {
            firstInvalidInput.focus();
            const viewportHeight = document.defaultView.innerHeight;
            const inputHeight = firstInvalidInput.getBoundingClientRect().height;
            scrollTo(firstInvalidInput, { forcedOffset: viewportHeight / 2 - inputHeight / 2 });
        }
        return formValid;
    }

    updateStatus(status, message) {
        const resultEl = this.el.querySelector("#s_website_form_result, #o_website_form_result"); // !compatibility

        if (status === "error" && !message) {
            message = _t("An error has occurred, the form has not been sent.");
        }

        const renderedEls = this.renderAt(
            `website.s_website_form_status_${status}`,
            {
                message: message,
            },
            resultEl,
            "afterend",
            undefined,
            false
        );
        // Handle cleanup manually to keep s_website_form_result in DOM.
        this.registerCleanup(() => {
            for (const el of renderedEls) {
                const renderedResultEl = el.matches("#s_website_form_result")
                    ? el
                    : el.querySelector("#s_website_form_result");
                renderedResultEl.replaceChildren();
            }
        });
        resultEl.remove();
    }
    /**
     * Renders the error message just below the respective input field
     * to clearly indicate the erroneous field.
     *
     * @param {string} message The error message to be displayed.
     * @param {HTMLElement} inputEl The input field where the error message
     *      should be displayed.
     * @param {boolean} hidden Whether the error message should be visually hidden (screen reader).
     */
    updateStatusInline(message, inputEl, hidden = false) {
        const errorMessageId = generateHTMLId();
        inputEl.setAttribute("aria-errormessage", errorMessageId);

        if (inputEl.parentElement.classList.contains("date")) {
            this.renderAt(
                "website.s_website_form_status_custom_error",
                {
                    id: errorMessageId,
                    message,
                    hidden,
                },
                inputEl.parentElement,
                "afterend"
            );
        } else {
            this.renderAt(
                "website.s_website_form_status_custom_error",
                {
                    id: errorMessageId,
                    message,
                    hidden,
                },
                inputEl.parentElement,
                "beforeend"
            );
        }
    }

    /**
     * Checks if the input is a phone holding only the country code that was
     * prefilled from the visitor's location, i.e. nothing was entered.
     *
     * @param {HTMLElement} inputEl
     * @param {string} [value] the value to check instead of the input's one,
     *     e.g. the one of another input with the same name
     * @returns {boolean}
     */
    hasOnlyPhonePrefix(inputEl, value = inputEl.value) {
        return (
            inputEl.type === "tel" &&
            !!session.geoip_phone_code &&
            value.trim() === `+${session.geoip_phone_code}`
        );
    }

    /**
     * Checks if the file input is valid: if the number of files uploaded
     * and their size do not exceed the limits that were set.
     *
     * @param {HTMLElement} inputEl an input of type file
     * @returns {Boolean} true if the input is valid, false otherwise.
     */
    isFileInputValid(inputEl) {
        // Note: the `maxFilesNumber` and `maxFileSize` data-attributes may
        // not always be present, if the Form comes from an older version
        // for example.

        // Checking the number of files.
        const maxFilesNumber = inputEl.dataset.maxFilesNumber;
        if (maxFilesNumber && inputEl.files.length > maxFilesNumber) {
            // Store information to display the error message later.
            const errorMessage = _t(
                "You have uploaded too many files(Maximum %s files).",
                maxFilesNumber
            );
            this.updateStatusInline(errorMessage, inputEl);
            return false;
        }
        // Checking the files size.
        const maxFileSize = inputEl.dataset.maxFileSize; // in megabytes.
        const bytesInMegabyte = 1_000_000;
        if (maxFileSize) {
            for (const file of Object.values(inputEl.files)) {
                if (file.size / bytesInMegabyte > maxFileSize) {
                    const errorMessage = _t(
                        "Please fill in the form correctly. The file “%(fileName)s” is too large. (Maximum %(max)s MB)",
                        { fileName: file.name, max: maxFileSize }
                    );
                    this.updateStatusInline(errorMessage, inputEl);
                    return false;
                }
            }
        }
        // Checking the files type.
        const allowedMimetypes = inputEl.accept ? inputEl.accept.split(",") : [];
        if (allowedMimetypes.length) {
            const allowedMimeTypesLabels = {
                "image/*": "Image files",
                "application/pdf": "PDF files",
                "application/*": "Document files",
                "video/*": "Video files",
                "audio/*": "Audio files",
            };
            const invalidFiles = Object.values(inputEl.files)
                .map((file) => {
                    const mimetype = file.type;
                    if (
                        mimetype &&
                        !allowedMimetypes.includes(mimetype) &&
                        !allowedMimetypes.includes(mimetype.split("/")[0] + "/*")
                    ) {
                        return file.name; // return invalid file name
                    }
                    return null;
                })
                .filter(Boolean);
            if (invalidFiles.length) {
                const errorMessage = _t(
                    "The following file(s) have invalid type: %(fileNames)s. Allowed type(s): %(allowedMimeTypesLabels)s.",
                    {
                        fileNames: invalidFiles,
                        allowedMimeTypesLabels: allowedMimetypes.map(
                            (mimetype) => allowedMimeTypesLabels[mimetype]
                        ),
                    }
                );
                this.updateStatusInline(errorMessage, inputEl);
                return false;
            }
        }
        return true;
    }

    /**
     * Gets the user's field needed to be fetched to pre-fill the form.
     *
     * @returns {string[]} List of user's field that have to be fetched.
     */
    getUserPreFillFields() {
        return ["name", "phone", "email", "parent_name"];
    }

    /**
     * Compares the value with the comparable (and the between) with
     * comparator as a means to compare
     *
     * @param {string} comparator The way that value and comparable have
     *      to be compared
     * @param {string} [value] The value of the field
     * @param {string} [comparable] The value to compare
     * @param {string} [between] The maximum date value in case comparator
     *      is between or !between
     * @returns {boolean}
     */
    compareTo(comparator, value = "", comparable = "", between) {
        // Value can be null when the compared field is supposed to be
        // visible, but is not yet retrievable from the FormData() because
        // the field was conditionally hidden. It can be considered empty.
        if (value === null) {
            value = "";
        }
        const isContains = (comparable, value) => {
            try {
                comparable = JSON.parse(comparable);
            } catch {
                // not a JSON, keep original value
            }
            if (Array.isArray(comparable) && Array.isArray(value)) {
                return comparable.some((comp) => value.includes(comp));
            }
            return value.includes(comparable);
        };

        switch (comparator) {
            case "contains":
                return isContains(comparable, value);
            case "!contains":
                return !isContains(comparable, value);
            case "substring":
            case "!substring": {
                const words = JSON.parse(comparable).map(({ requirement_text }) =>
                    requirement_text.trim().toLowerCase()
                );
                // Pass if no words.
                if (!words.length) {
                    return true;
                }
                // substring: at least one word must be included.
                // !substring: no word must be included.
                return comparator === "substring"
                    ? words.some((w) => value.trim().toLowerCase().includes(w))
                    : words.every((w) => !value.trim().toLowerCase().includes(w));
            }
            case "domain": {
                const domains = JSON.parse(comparable).map(({ requirement_text }) =>
                    requirement_text.trim().toLowerCase()
                );
                if (!domains.length) {
                    return true;
                }
                return domains.some((domain) => value.toLowerCase().endsWith("@" + domain));
            }
            case "equal":
            case "selected":
                return value === comparable;
            case "!equal":
            case "!selected":
                return value !== comparable;
            case "set":
                return value;
            case "!set":
                return !value;
            case "greater":
                return parseFloat(value) > parseFloat(comparable);
            case "less":
                return parseFloat(value) < parseFloat(comparable);
            case "greater or equal":
                return parseFloat(value) >= parseFloat(comparable);
            case "less or equal":
                return parseFloat(value) <= parseFloat(comparable);
            case "fileSet":
                return value.name !== "";
            case "!fileSet":
                return value.name === "";
        }

        const isDateTime = value.includes(":");
        const format = isDateTime ? localization.dateTimeFormat : localization.dateFormat;
        const xYearAgo = new Date();
        if (!isDateTime) {
            xYearAgo.setHours(0, 0, 0, 0);
        }
        // Date & Date Time comparison requires formatting the value
        const dateTime = DateTime.fromFormat(value, format);
        // If invalid, any value other than "NaN" would cause certain
        // conditions to be broken.
        value = dateTime.isValid ? dateTime.toUnixInteger() : NaN;

        const comparableDate = this.resolveDateCondition(comparable, isDateTime);
        comparable = comparableDate ? comparableDate.toUnixInteger() : NaN;
        between = parseInt(between) || "";
        switch (comparator) {
            case "dateEqual":
                return value === comparable;
            case "date!equal":
                return value !== comparable;
            case "before":
                return value < comparable;
            case "after":
                return value > comparable;
            case "equal or before":
                return value <= comparable;
            case "between":
                return value >= comparable && value <= between;
            case "!between":
                return !(value >= comparable && value <= between);
            case "equal or after":
                return value >= comparable;
            case "lessyears":
                xYearAgo.setFullYear(new Date().getFullYear() - comparable);
                value = new Date(value * 1000);
                return value > xYearAgo;
        }
    }

    /**
     * @param {HTMLElement} fieldEl the field we want to have a function
     *      that calculates its visibility
     * @returns {function} the function to be executed when we want to
     *      recalculate the visibility of fieldEl
     */
    buildVisibilityFunction(fieldEl) {
        const dependencyName = fieldEl.dataset.visibilityDependency;
        const comparator = fieldEl.dataset.visibilityComparator;
        const between = fieldEl.dataset.visibilityBetween;
        const dependencyEl = this.el.querySelector(
            `.s_website_form_input[name="${CSS.escape(dependencyName)}"]`
        );
        const visibilityCondition = fieldEl.dataset.visibilityCondition;
        const containerEl = dependencyEl.closest(".s_website_form_field");

        const isMultiValueDependency =
            ["contains", "!contains"].includes(comparator) &&
            (["checkbox", "radio"].includes(dependencyEl.type) ||
                dependencyEl.nodeName === "SELECT" ||
                containerEl?.dataset.type === "record");

        return () => {
            // To be visible, at least one field with the dependency name must be visible.
            const dependencyVisibilityFunction =
                this.visibilityFunctionByFieldName.get(dependencyName);
            const dependencyIsVisible =
                !dependencyVisibilityFunction || dependencyVisibilityFunction();
            if (!dependencyIsVisible) {
                return false;
            }

            const currentValueOfDependency = isMultiValueDependency
                ? this.lastFormData.getAll(dependencyName)
                : this.lastFormData.get(dependencyName);
            return this.compareTo(
                comparator,
                currentValueOfDependency,
                visibilityCondition,
                between
            );
        };
    }

    /**
     * @param {HTMLElement} formEl the form from which we want to retrieve
     *      the FormData, including the disabled fields.
     * @returns {FormData} a FormData object containing also disabled fields
     */
    getFormDataIncludingDisabledFields(formEl) {
        const disabledFields = formEl.querySelectorAll(
            "input:disabled, select:disabled, textarea:disabled"
        );
        disabledFields.forEach((element) => {
            element.removeAttribute("disabled");
        });
        const formData = new FormData(formEl);
        disabledFields.forEach((element) => {
            element.setAttribute("disabled", true);
        });
        return formData;
    }

    /**
     * @private
     * @param {HTMLElement} fieldEl The field whose validity needs
     *      to be verified according to the requirements.
     * @returns {boolean} A boolean indicating the validity of fieldEl
     *      based on the set requirements.
     */
    requirementFunction(fieldEl) {
        const {
            requirementCondition: condition,
            requirementComparator: comparator,
            requirementBetween: between,
        } = fieldEl.dataset;
        let value = fieldEl.querySelector(".s_website_form_input").value;
        if (!condition && comparator) {
            return true;
        }
        if (["between", "!between"].includes(comparator) && !between) {
            return true;
        }
        if (!value.trim()) {
            return true;
        }
        if (fieldEl.dataset.type === "email" && ["substring", "!substring"].includes(comparator)) {
            value = value.split("@")[0];
        }
        return this.compareTo(comparator, value, condition, between);
    }

    isFieldVisible(fieldEl) {
        const isVisible = this.visibilityFunctionByFieldEl.get(fieldEl);
        return isVisible ? !!isVisible() : true;
    }

    isInputVisible(inputEl) {
        // The "Other" input shares its name with its select/radio field, so it
        // must stay disabled while hidden, otherwise its value is submitted
        // along with the selected option.
        if (inputEl.matches(".o_other_input.d-none")) {
            return false;
        }
        return this.isFieldVisible(inputEl.closest(".s_website_form_field"));
    }

    /**
     * Creates a block containing the file name and a cross to delete it.
     *
     * @param {Object} fileDetails the details of the file being uploaded
     * @param {HTMLElement} filesZoneEl the zone where the file blocks are
     *      displayed
     */
    createFileBlock(fileDetails, filesZoneEl) {
        this.renderAt(
            "website.file_block",
            { fileName: fileDetails.name },
            filesZoneEl,
            "beforeend",
            (els) => (els[0].fileDetails = fileDetails)
        );
    }

    /**
     * Creates the file upload button (= a button to replace the file input,
     * in order to modify its text content more easily).
     *
     * @param {HTMLElement} inputEl the file input
     */
    createAddFilesButton(inputEl) {
        const addFilesButtonEl = document.createElement("INPUT");
        addFilesButtonEl.classList.add("o_add_files_button", "form-control");
        addFilesButtonEl.type = "button";
        addFilesButtonEl.value = inputEl.hasAttribute("multiple")
            ? _t("Add Files")
            : _t("Replace File");
        inputEl.parentNode.insertBefore(addFilesButtonEl, inputEl);
        inputEl.classList.add("d-none");
    }

    /**
     * Calculates the visibility of the fields at each input event on the
     * form (this method should be debounced in the start).
     */
    onFieldInput() {
        // Implicitly updates DOM.
        // Generates a new snapshot of the current form data, including disabled
        // fields, which is necessary for visibility calculations.
        this.lastFormData = this.getFormDataIncludingDisabledFields(this.el);
    }

    /**
     * Called when files are uploaded: updates the button text content,
     * displays the file blocks (containing the files name and a cross to
     * delete them) and manages the files.
     *
     * @param {Event} ev
     */
    changeFile(ev) {
        const fileInputEl = ev.currentTarget;
        const fieldEl = fileInputEl.closest(".s_website_form_field");
        const uploadedFiles = fileInputEl.files;
        const addFilesButtonEl = fieldEl.querySelector(".o_add_files_button");

        // The zone where the file blocks are displayed.
        const filesZoneEl = fieldEl.querySelector(".o_files_zone");
        // Update the button text content.
        if (!addFilesButtonEl) {
            this.createAddFilesButton(fileInputEl);
        }

        // Create a list to keep track of the files.
        if (!fileInputEl.fileList) {
            fileInputEl.fileList = new DataTransfer();
        }

        // If only one file can be uploaded, delete the previous file.
        if (!fileInputEl.hasAttribute("multiple") && uploadedFiles.length > 0) {
            fileInputEl.fileList = new DataTransfer();
            const fileBlockEl = fieldEl.querySelector(".o_file_block");
            if (fileBlockEl) {
                fileBlockEl.remove();
            }
        }

        // Add the uploaded files if they are not already there.
        for (const newFile of uploadedFiles) {
            if (
                ![...fileInputEl.fileList.files].some(
                    (file) =>
                        newFile.name === file.name &&
                        newFile.size === file.size &&
                        newFile.type === file.type
                )
            ) {
                fileInputEl.fileList.items.add(newFile);
                const fileDetails = { name: newFile.name, size: newFile.size, type: newFile.type };
                this.createFileBlock(fileDetails, filesZoneEl);
            }
        }
        // Update the input files.
        fileInputEl.files = fileInputEl.fileList.files;
    }

    /**
     * Called when a file is deleted by clicking on the cross on the block
     * describing it.
     *
     * @param {Event} ev
     */
    clickFileDelete(ev) {
        const fileBlockEl = ev.currentTarget.closest(".o_file_block");
        const fieldEl = fileBlockEl.closest(".s_website_form_field");
        const fileInputEl = fieldEl.querySelector("input[type=file]");
        const fileDetails = fileBlockEl.fileDetails;
        const addFilesButtonEl = fieldEl.querySelector(".o_add_files_button");

        // Create a new file list containing the remaining files.
        const newFileList = new DataTransfer();
        for (const file of Object.values(fileInputEl.fileList.files)) {
            if (
                file.name !== fileDetails.name ||
                file.size !== fileDetails.size ||
                file.type !== fileDetails.type
            ) {
                newFileList.items.add(file);
            }
        }
        // Update the input lists and remove the file block.
        Object.assign(fileInputEl, { fileList: newFileList, files: newFileList.files });
        fileBlockEl.remove();

        // Restore the file input if there are no files uploaded and update
        // the fields visibility.
        if (!newFileList.files.length) {
            fileInputEl.classList.remove("d-none");
            addFilesButtonEl.remove();
        }
    }

    /**
     * Detects when the fake input file button is clicked to simulate a
     * click on the real input.
     *
     * @param {MouseEvent} ev
     */
    clickAddFilesButton(ev) {
        const fileInputEl = ev.target.parentNode.querySelector("input[type=file]");
        fileInputEl.click();
    }
    /**
     * Removes the error message displayed below the input field
     * when the form is submitted with errors or for resetting the form.
     */
    removeErrorMessages() {
        this.el.querySelectorAll(".s_website_form_custom_error").forEach((error) => {
            error.remove();
        });
    }
    /**
     * Generates an error message for requirement set on field if validation fails.
     * @param {HTMLElement} fieldEl The field for which the error message needs
     * to be generated.
     *
     * @returns {string} The default error message.
     */
    defaultMessage(fieldEl) {
        let {
            requirementComparator: comparator,
            requirementCondition: condition,
            requirementBetween: between,
            type,
        } = fieldEl.dataset;
        if (["substring", "!substring", "domain"].includes(comparator)) {
            condition = JSON.parse(condition).map(({ requirement_text }) => {
                if (comparator == "domain") {
                    return "@" + requirement_text.trim().toLowerCase();
                }
                return requirement_text.trim().toLowerCase();
            });
            condition = formatList(condition, { style: "or" });
        }
        const textMessages = {
            contains: _t("This field must include keyword %s.", condition),
            "!contains": _t("This field must not include keyword %s.", condition),
            substring: _t("This field must contain one of the keyword(s): '%s'", condition),
            "!substring": _t("This field must not include the keyword(s): '%s'", condition),
            greater: _t("Invalid: field is not greater than %s.", condition),
            less: _t("Invalid: field is not less than %s.", condition),
            "greater or equal": _t("Invalid: field is not greater than or equal to %s.", condition),
            "less or equal": _t("Invalid: field is not less than or equal to %s.", condition),
            domain: _t("This field must have one of these email domain(s): %s.", condition),
        };

        if (condition && textMessages[comparator]) {
            return textMessages[comparator];
        }

        if (["date", "datetime"].includes(type)) {
            const format = type === "date" ? localization.dateFormat : localization.dateTimeFormat;
            const start = formatDate(this.resolveDateCondition(condition, type === "datetime"), {
                format,
            });
            const end = formatDate(DateTime.fromSeconds(parseInt(between)), { format });

            const dateMessages = {
                dateEqual: _t(
                    "Entered date or time is not correct! It must be %(start)s (%(format)s).",
                    { start, format }
                ),
                "date!equal": _t(
                    "Entered date or time is not correct! It must not be %(start)s (%(format)s).",
                    { start, format }
                ),
                before: _t(
                    "Entered date or time is not correct! It must be before %(start)s (%(format)s).",
                    { start, format }
                ),
                after: _t(
                    "Entered date or time is not correct! It must be after %(start)s (%(format)s).",
                    { start, format }
                ),
                "equal or before": _t(
                    "Entered date or time is not correct! It must be before or equal to %(start)s (%(format)s).",
                    { start, format }
                ),
                "equal or after": _t(
                    "Entered date or time is not correct! It must be after or equal to %(start)s (%(format)s).",
                    { start, format }
                ),
                between: _t(
                    "Entered date or time is not correct! It must be within %(start)s and %(end)s (%(format)s).",
                    { start, end, format }
                ),
                "!between": _t(
                    "Entered date or time is not correct! It must not be within %(start)s and %(end)s (%(format)s).",
                    { start, end, format }
                ),
            };

            if (condition && dateMessages[comparator]) {
                return dateMessages[comparator];
            }
        }

        return _t("An error has occurred, the form has not been sent.");
    }
}

registry.category("public.interactions").add("website.form", Form);
