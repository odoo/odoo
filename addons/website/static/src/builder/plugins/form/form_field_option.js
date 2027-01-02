import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useDomState } from "@html_builder/core/utils";
import { computed, t, useProps } from "@odoo/owl";
import { currencies } from "@web/core/currency";
import { formatDate, formatDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useAsyncComputed } from "@web/core/utils/hooks";
import { FormActionFieldsOption } from "./form_action_fields_option";
import {
    getCurrentFieldInputEl,
    getDependencyEl,
    getFieldName,
    getModelName,
    getMultipleInputs,
    isFieldCustom,
} from "./utils";
import { session } from "@web/session";
import { registry } from "@web/core/registry";

const { DateTime } = luxon;

export const RANGE_COMPARATORS = ["between", "!between"];

export const formFieldOptionProps = {
    redrawSequence: t.number().optional(),
};

export class InputPlaceholderOption extends BaseOptionComponent {
    static id = "input_placeholder_option";
    static template = "website.s_website_form_placeholder_option";
    props = useProps({ level: t.number().optional() });
}

export class InputDefaultValueOption extends BaseOptionComponent {
    static id = "input_default_value_option";
    static template = "website.s_website_form_default_value_option";
    setup() {
        super.setup();
        this.format = {
            date: (value) => (value ? formatDate(DateTime.fromSeconds(parseInt(value))) : ""),
            datetime: (value) =>
                value ? formatDateTime(DateTime.fromSeconds(parseInt(value))) : "",
        };
    }
}

export class FormFieldOption extends BaseOptionComponent {
    static template = "website.s_website_form_field_option";
    static dependencies = ["websiteFormOption"];
    static components = { FormActionFieldsOption, InputPlaceholderOption, InputDefaultValueOption };

    props = useProps(formFieldOptionProps);

    loadedFieldOptionData = computed(() => {
        const error = this.fieldOptionData.error();
        if (error) {
            throw error;
        }
        return this.fieldOptionData.loading() ? null : this.fieldOptionData();
    });

    setup() {
        super.setup();

        this.customFieldsData = [
            { name: _t("Text"), value: "char" },
            { name: _t("Long Text"), value: "text" },
            { name: _t("Email"), value: "email" },
            { name: _t("Telephone"), value: "tel" },
            { name: _t("Url"), value: "url" },
            { name: _t("Number"), value: "integer" },
            { name: _t("Decimal Number"), value: "float" },
            { name: _t("Checkbox"), value: "boolean", id: "custom_field_boolean_opt" },
            { name: _t("Multiple Checkboxes"), value: "one2many" },
            { name: _t("Radio Buttons"), value: "selection" },
            { name: _t("Selection"), value: "many2one" },
            { name: _t("Date"), value: "date" },
            { name: _t("Date & Time"), value: "datetime" },
            { name: _t("File Upload"), value: "binary" },
        ];
        this.currencies = currencies;
        this.domState = useDomState((el) => {
            const modelName = getModelName(el.closest("form"));
            const fieldName = getFieldName(el);
            return {
                elDataset: { ...el.dataset },
                elClassList: [...el.classList],
                fieldName,
                modelName,
            };
        });

        this.domStateDependency = useDomState((el) => {
            const dependencyEl = getDependencyEl(el);
            if (!dependencyEl) {
                return {
                    type: "",
                    nodeName: "",
                    isRecordField: false,
                    isFormDate: false,
                    isFormDateTime: false,
                    hasDateTimePicker: false,
                    isMultipleInputs: false,
                };
            }

            return {
                type: dependencyEl.type,
                nodeName: dependencyEl.nodeName,
                isRecordField:
                    dependencyEl.closest(".s_website_form_field")?.dataset.type === "record",
                isFormDate: !!dependencyEl.closest(".s_website_form_date"),
                isFormDateTime: !!dependencyEl.closest(".s_website_form_datetime"),
                hasDateTimePicker: dependencyEl.classList.contains("datetimepicker-input"),
                isMultipleInputs: !!dependencyEl.closest(".s_website_form_multiple"),
            };
        });

        this.domStateCurrentFieldInput = useDomState((el) => {
            const currentFieldInputEl = getCurrentFieldInputEl(el);
            if (!currentFieldInputEl) {
                return {
                    type: "",
                    nodeName: "",
                    isRecordField: false,
                    isFormDate: false,
                    isFormDateTime: false,
                    hasDateTimePicker: false,
                    isTextArea: false,
                };
            }
            return {
                type: currentFieldInputEl.type,
                nodeName: currentFieldInputEl.nodeName,
                isRecordField:
                    currentFieldInputEl.closest(".s_website_form_field")?.dataset.type === "record",
                isFormDate: !!currentFieldInputEl.closest(".s_website_form_date"),
                isFormDateTime: !!currentFieldInputEl.closest(".s_website_form_datetime"),
                hasDateTimePicker: currentFieldInputEl.classList.contains("datetimepicker-input"),
                isTextArea: currentFieldInputEl.nodeName === "TEXTAREA",
                minLength: currentFieldInputEl.minLength,
                maxLength: currentFieldInputEl.maxLength,
            };
        });

        this.canLinkStateToCountry = useDomState((el) => {
            const formEl = el.closest("form");
            const hasCountryField = !!formEl.querySelector(
                ".s_website_form_input[name='country_id']"
            );
            return { value: getFieldName(el) === "state_id" && hasCountryField };
        });

        // /!\ Server limit applies to the whole request: keep a margin for the other form fields.
        const otherFieldsMargin = 1_000_000;
        const limit = session.max_file_upload_size - otherFieldsMargin;
        this.maxFileSizeLimit = limit > 0 ? Math.floor(limit / 1_000_000) : undefined;

        this.fieldOptionData = useAsyncComputed(
            async () => {
                this.props.redrawSequence;
                const { loadFieldOptionData } = this.dependencies.websiteFormOption;
                const el = this.env.getEditingElement();
                const data = await loadFieldOptionData(el);
                const fieldKey = isFieldCustom(el) ? el.dataset.type : getFieldName(el);
                return {
                    ...data,
                    fieldKey,
                    fieldTypeItems: this.computeFieldTypeItems(data),
                };
            },
            {
                initial: {
                    fields: undefined,
                    availableFields: [],
                    conditionInputs: [],
                    valueList: null,
                    conditionValueList: [],
                    fieldKey: undefined,
                    fieldTypeItems: [],
                },
            }
        );
        // TODO select field's hack ?
    }
    get canHaveTextValidationCondition() {
        return ["text", "email", "tel", "url", "search", "password", "number"];
    }
    get isTextConditionValueVisible() {
        const el = this.env.getEditingElement();
        const dependencyEl = getDependencyEl(el);
        if (
            !el.classList.contains("s_website_form_field_hidden_if") ||
            (dependencyEl &&
                (["checkbox", "radio"].includes(dependencyEl.type) ||
                    dependencyEl.nodeName === "SELECT"))
        ) {
            return false;
        }
        if (!dependencyEl) {
            return true;
        }
        if (dependencyEl?.classList.contains("datetimepicker-input")) {
            return el.dataset.visibilityComparator === "lessyears";
        }
        return (
            (["text", "email", "tel", "url", "search", "password", "number"].includes(
                dependencyEl.type
            ) ||
                dependencyEl.nodeName === "TEXTAREA") &&
            !["set", "!set"].includes(el.dataset.visibilityComparator)
        );
    }
    /**
     * Computes the configuration for the builder list input field used
     * for validation based on the type of the current field input.
     *
     * @returns {Object} An object containing the title and default
     * value for the builder list.
     */
    get multiTextRequirementConfig() {
        const el = this.env.getEditingElement();
        const isDomainComparator = el.dataset.requirementComparator === "domain";
        const isEmail = el.dataset.type === "email";
        let title = _t("Enter words");
        if (isDomainComparator) {
            title = _t("Enter email domains (e.g., gmail.com)");
        } else if (isEmail) {
            title = _t("Enter words for local part of the email");
        }
        return {
            title,
            tooltip: _t("At least one of these words should match"),
            defaultValue: isDomainComparator ? "example.com" : _t("example"),
        };
    }
    /**
     * Determines the visibility of the builder list input field used for
     * validation.
     *
     * @returns {boolean} Whether the builder list input should be visible.
     */
    get isMultipleTextConditionForRequirementOptionVisible() {
        const el = this.env.getEditingElement();
        return el.dataset.requirementComparator && this.isTextField;
    }
    /**
     * Determines the visibility of the "today" toggle button and the end
     * date input.
     *
     * @returns {boolean}
     */
    get isRangeComparator() {
        return RANGE_COMPARATORS.includes(this.domState.elDataset.requirementComparator);
    }
    /**
     * Label of the date requirement condition (start) row, depending on the
     * selected comparator.
     *
     * @returns {string}
     */
    get dateRequirementConditionLabel() {
        return this.isRangeComparator ? _t("Start date") : _t("Date");
    }
    /**
     * Start date of a range requirement, used to restrict the end date picker
     * so it cannot be set before the start date.
     *
     * @returns {DateTime|undefined}
     */
    get requirementStartDate() {
        const value = parseInt(this.domState.elDataset.requirementCondition);
        return Number.isNaN(value) ? undefined : DateTime.fromSeconds(value);
    }
    /**
     * Determines the visibility of the character limit checkbox used for
     * validation.
     *
     * @returns {boolean} Whether the character limit option should be visible.
     */
    get isTextField() {
        return (
            !this.domStateCurrentFieldInput.hasDateTimePicker &&
            (this.domStateCurrentFieldInput.isTextArea ||
                ["text", "email", "tel", "url", "search", "password"].includes(
                    this.domStateCurrentFieldInput.type
                ))
        );
    }
    /**
     * Determines the visibility of the text condition input field used for
     * validation.
     *
     * @returns {boolean} Whether the text condition input should be visible.
     */
    get isTextConditionForRequirementOptionVisible() {
        const el = this.env.getEditingElement();
        return (
            el.dataset.requirementComparator &&
            !this.domStateCurrentFieldInput.hasDateTimePicker &&
            this.domStateCurrentFieldInput.type === "number"
        );
    }
    get isTextConditionOperatorVisible() {
        const el = this.env.getEditingElement();
        const dependencyEl = getDependencyEl(el);
        if (
            !el.classList.contains("s_website_form_field_hidden_if") ||
            dependencyEl?.classList.contains("datetimepicker-input")
        ) {
            return false;
        }
        return (
            !dependencyEl ||
            ["text", "email", "tel", "url", "search", "password"].includes(dependencyEl.type) ||
            dependencyEl.nodeName === "TEXTAREA"
        );
    }
    get isExistingFieldSelectType() {
        const el = this.env.getEditingElement();
        return (
            !isFieldCustom(el) &&
            ["selection", "many2one", "many2many"].includes(el.dataset.type) &&
            !el.querySelector("input[type='file']")
        );
    }
    get isExistingFieldSelectTypeMultiple() {
        const el = this.env.getEditingElement();
        return (
            !isFieldCustom(el) &&
            this.fieldOptionData().fields[getFieldName(el)].type === "many2many"
        );
    }
    get isOtherOptionSupported() {
        const el = this.env.getEditingElement();
        return isFieldCustom(el) && ["selection", "many2one"].includes(el.dataset.type);
    }
    get isMultipleInputs() {
        const el = this.env.getEditingElement();
        return !!getMultipleInputs(el);
    }
    get isMonetaryField() {
        const el = this.env.getEditingElement();
        const fieldEl = el.closest(".s_website_form_field");
        return fieldEl?.dataset.type === "monetary";
    }
    get hasReadonlyCurrencyField() {
        const fieldEl = this.env.getEditingElement();
        const field = this.fieldOptionData().fields?.[getFieldName(fieldEl)];
        return field?.currency_field_readonly;
    }
    get isMaxFilesVisible() {
        // Do not display the option if only one file is supposed to be
        // uploaded in the field.
        const el = this.env.getEditingElement();
        const fieldEl = el.closest(".s_website_form_field");
        return (
            fieldEl.classList.contains("s_website_form_custom") ||
            ["one2many", "many2many"].includes(fieldEl.dataset.type)
        );
    }
    get isMultiSelectVisible() {
        const el = this.env.getEditingElement();
        const dependencyEl = getDependencyEl(el);
        const containerEl = dependencyEl.closest(".s_website_form_field");
        return (
            (["checkbox", "radio"].includes(dependencyEl.type) ||
                dependencyEl.nodeName === "SELECT" ||
                containerEl?.dataset.type === "record") &&
            ["contains", "!contains"].includes(el.dataset.visibilityComparator)
        );
    }
    /**
     * Dynamic key to force BuilderList to re-render when field type changes.
     */
    get getFieldKey() {
        return this.fieldOptionData().fieldKey;
    }
    /**
     * Generate the entries for the field type selector.
     */
    computeFieldTypeItems(fieldOptionData) {
        const customFieldItems = this.customFieldsData.map((field) => ({
            label: field.name,
            props: {
                id: field.id,
                action: "customField",
                actionValue: field.value,
            },
            attrs: {
                "data-action-id": "customField",
                "data-action-value": field.value,
            },
        }));
        const existingFieldItems = fieldOptionData.availableFields.map((field) => ({
            label: field.string,
            props: {
                action: "existingField",
                actionValue: field.name,
            },
            attrs: {
                "data-action-id": "existingField",
                "data-action-value": field.name,
            },
        }));
        return [
            { label: _t("Custom Field"), choices: customFieldItems },
            { label: _t("Existing fields"), choices: existingFieldItems },
        ];
    }
}

registry.category("website-options").add(InputPlaceholderOption.id, InputPlaceholderOption);
registry.category("website-options").add(InputDefaultValueOption.id, InputDefaultValueOption);
