import { currencies } from "@web/core/currency";
import { _t } from "@web/core/l10n/translation";
import { localeCompare } from "@web/core/l10n/utils";
import { generateHTMLId } from "@web/core/utils/strings";
import { isSmallInteger } from "@html_builder/utils/utils";

const DESCRIPTION_POSITION_PREFIX = "s_website_form_description_";
const AUTOCOMPLETE_BY_FILL_WITH = {
    name: "name",
    email: "email",
    phone: "tel",
    parent_name: "organization",
    commercial_company_name: "organization",
    street: "address-line1",
    street2: "address-line2",
    city: "address-level2",
    zip: "postal-code",
    state_id: "address-level1",
    country_id: "country-name",
};
export const VISIBILITY_DATASET = [
    "visibilityDependency",
    "visibilityCondition",
    "visibilityComparator",
    "visibilityBetween",
];

/**
 * Returns a field object
 *
 * @param {string} type the type of the field
 * @param {string} [name] The name of the field.
 * @returns {Object}
 */
export function getCustomField(type, name) {
    return {
        name: name,
        custom: true,
        type: type,
        // Default values for x2many fields and selection
        records: [
            {
                id: _t("Option 1"),
                display_name: _t("Option 1"),
            },
            {
                id: _t("Option 2"),
                display_name: _t("Option 2"),
            },
            {
                id: _t("Option 3"),
                display_name: _t("Option 3"),
            },
        ],
    };
}

export const getMark = (el) => el.dataset.mark;
export const isOptionalMark = (el) => el.classList.contains("o_mark_optional");
export const isRequiredMark = (el) => el.classList.contains("o_mark_required");
/**
 * Returns the default formatInfos of a field.
 *
 * @param {HTMLElement} el
 * @returns {Object}
 */
export function getDefaultFormat(el) {
    const fieldEl = el.querySelector(".s_website_form_field:not(.s_website_form_dnone)");
    return {
        labelWidth: el.querySelector(".s_website_form_label")?.style.width,
        labelPosition: fieldEl ? getLabelPosition(fieldEl) : "left",
        multiPosition: "horizontal",
        requiredMark: isRequiredMark(el),
        optionalMark: isOptionalMark(el),
        mark: getMark(el),
        textPosition: getFieldType(el) === "boolean" ? "top" : "stacked",
        labelInvisible: false,
    };
}

/**
 * Replace all `"` character by `&quot;`.
 *
 * @param {string} name
 * @returns {string}
 */
export function getQuotesEncodedName(name) {
    // Browsers seem to be encoding the double quotation mark character as
    // `%22` (URI encoded version) when used inside an input's name. It is
    // actually quite weird as a sent `<input name='Hello "world" %22'/>`
    // will actually be received as `Hello %22world%22 %22` on the server,
    // making it impossible to know which is actually a real double
    // quotation mark and not the "%22" string. Values do not have this
    // problem: `Hello "world" %22` would be received as-is on the server.
    // In the future, we should consider not using label values as input
    // names anyway; the idea was bad in the first place. We should probably
    // assign random field names (as we do for IDs) and send a mapping
    // with the labels, as values (TODO ?).
    return name.replaceAll(/"/g, (character) => `&quot;`);
}

/**
 * Renders a field of the form based on its description
 *
 * @param {Object} field
 * @returns {HTMLElement}
 */
export function renderField(field, renderToElement) {
    if (!field.id) {
        field.id = generateHTMLId();
    }
    const params = { field: { ...field } };
    params.field.autocomplete = AUTOCOMPLETE_BY_FILL_WITH[field.fillWith];
    if (["url", "email", "tel"].includes(field.type)) {
        params.field.inputType = field.type;
    }
    if (["boolean", "selection"].includes(field.type)) {
        params.field.isCheck = true;
    }
    if (field.type === "one2many" && field.relation !== "ir.attachment") {
        params.field.isCheck = true;
    }
    if (field.description) {
        params.default_description = "website.form_field_default_description";
        if (field.type === "boolean") {
            params.default_description = "website.form_field_default_description_boolean";
        } else if (["email_cc", "email_to"].includes(field.name)) {
            params.default_description = "website.form_field_default_description_email_to";
        }
    }
    const template = document.createElement("template");
    const renderType = field.type === "tags" ? "many2many" : field.type;
    template.content.append(renderToElement("website.form_field_" + renderType, params));
    if (field.description && field.description !== true) {
        const descriptionEl = template.content.querySelector(".s_website_form_field_description");
        descriptionEl.replaceWith(field.description);
    }
    const labelContentEl = template.content.querySelector(".s_website_form_label_content");
    if (field.label) {
        labelContentEl.replaceChildren(...field.label.childNodes);
    } else {
        labelContentEl.textContent = field.string_in_website_lang ?? field.string ?? field.name;
    }
    template.content
        .querySelectorAll("input.datetimepicker-input")
        .forEach((el) => (el.value = field.propertyValue || ""));
    template.content.querySelectorAll("[name]").forEach((el) => {
        el.name = getQuotesEncodedName(el.name);
    });
    template.content.querySelectorAll("[data-name]").forEach((el) => {
        el.dataset.name = getQuotesEncodedName(el.dataset.name);
    });
    return template.content.firstElementChild;
}

/**
 * Returns true if the field is required by the model or by the user.
 *
 * @param {HTMLElement} fieldEl
 * @returns {boolean}
 */
export function isFieldRequired(fieldEl) {
    const classList = fieldEl.classList;
    return (
        classList.contains("s_website_form_required") ||
        classList.contains("s_website_form_model_required")
    );
}

/**
 * Returns the multiple checkbox/radio element if it exist else null
 *
 * @param {HTMLElement} fieldEl
 * @returns {HTMLElement}
 */
export function getMultipleInputs(fieldEl) {
    return fieldEl.querySelector(".s_website_form_multiple");
}

export function getLabelPosition(fieldEl) {
    const label = fieldEl.querySelector(".s_website_form_label");
    if (fieldEl.querySelector(".row:not(.s_website_form_multiple)")) {
        return label.classList.contains("text-end") ? "right" : "left";
    }
    if (fieldEl.querySelector(".form-floating") || label.classList.contains("d-none")) {
        return "none";
    }
    return "top";
}

/**
 * Returns the format object of a field containing
 * the position, labelWidth and bootstrap col class
 *
 * @param {HTMLElement} fieldEl
 * @returns {Object}
 */
export function getFieldFormat(fieldEl) {
    let requiredMark, optionalMark;
    const mark = fieldEl.querySelector(".s_website_form_mark");
    if (mark) {
        requiredMark = isFieldRequired(fieldEl);
        optionalMark = !requiredMark;
    }
    const multipleInputEl = getMultipleInputs(fieldEl);
    const format = {
        labelPosition: getLabelPosition(fieldEl),
        labelWidth: fieldEl.querySelector(".s_website_form_label").style.width,
        multiPosition: (multipleInputEl && multipleInputEl.dataset.display) || "horizontal",
        col: [...fieldEl.classList].filter((el) => el.match(/^col-/g)).join(" "),
        offset: [...fieldEl.classList].filter((el) => el.match(/^offset-/g)).join(" "),
        requiredMark: requiredMark,
        optionalMark: optionalMark,
        mark: mark && mark.textContent,
        textPosition:
            getFieldType(fieldEl) == "boolean" ? getDescriptionPosition(fieldEl) : "stacked",
        labelInvisible:
            !!fieldEl.querySelector(".s_website_form_label")?.classList.contains("invisible") ||
            getLabelPosition(fieldEl) === "none",
    };
    return format;
}

/**
 * Returns true if the field is a custom field, false if it is an existing field
 *
 * @param {HTMLElement} fieldEl
 * @returns {boolean}
 */
export function isFieldCustom(fieldEl) {
    return !!fieldEl.classList.contains("s_website_form_custom");
}

/**
 * Returns the name of the field
 *
 * @param {HTMLElement} fieldEl
 * @returns {string}
 */
export function getFieldName(fieldEl) {
    const multipleName = fieldEl.querySelector(".s_website_form_multiple");
    return multipleName
        ? multipleName.dataset.name
        : fieldEl.querySelector(".s_website_form_input").name;
}
/**
 * Returns the type of the  field, can be used for both custom and existing fields
 *
 * @param {HTMLElement} fieldEl
 * @returns {string}
 */
export function getFieldType(fieldEl) {
    return fieldEl.dataset.type;
}

/**
 * Sets the currency displayed next to a monetary field. A readonly currency
 * is imposed by the server; otherwise, keep the one selected in the form.
 *
 * @param {HTMLElement} fieldEl
 * @param {Object} field
 */
export function setFieldCurrency(fieldEl, field) {
    field.currencyId = field.currency_field_readonly
        ? field.default_currency_id
        : fieldEl.querySelector(".hidden-currency-input")?.value || Object.keys(currencies)[0];
    field.currency = currencies[field.currencyId];
}

/**
 * Set the active field properties on the field Object
 *
 * @param {HTMLElement} fieldEl
 * @param {Object} field Field to complete with the active field info
 */
export function setActiveProperties(fieldEl, field) {
    const classList = fieldEl.classList;
    const textarea = fieldEl.querySelector("textarea");
    const input = fieldEl.querySelector(
        'input[type="text"], input[type="email"], input[type="number"], input[type="tel"], input[type="url"], textarea'
    );
    const fileInputEl = fieldEl.querySelector("input[type=file]");
    const selectInputEl = fieldEl.querySelector("select");
    const description = fieldEl.querySelector(".s_website_form_field_description");
    const label = fieldEl.querySelector(".s_website_form_label_content");
    field.placeholder = input?.placeholder || "";
    if (input) {
        // textarea value has no attribute,  date/datetime timestamp property is formated
        field.value = input.getAttribute("value") || input.value;
        if (input.hasAttribute("minLength")) {
            field.minLength = parseInt(input.getAttribute("minLength"));
        }
        if (input.hasAttribute("maxLength")) {
            field.maxLength = parseInt(input.getAttribute("maxLength"));
        }
    } else if (field.type === "boolean") {
        field.value = !!fieldEl.querySelector('input[type="checkbox"][checked]');
    } else if (fileInputEl) {
        field.maxFilesNumber = fileInputEl.dataset.maxFilesNumber;
        field.maxFileSize = fileInputEl.dataset.maxFileSize;
        if (fileInputEl.hasAttribute("accept")) {
            field.accept = fileInputEl.getAttribute("accept");
        }
    } else if (selectInputEl) {
        const emptyOptionEl = selectInputEl.querySelector(".s_website_form_empty_option");
        field.allowEmpty = !!emptyOptionEl;
        field.placeholder = emptyOptionEl?.textContent || _t("Please choose any one option");
    }
    // property value is needed for date/datetime (formated date).
    field.propertyValue = input && input.value;
    field.description = description;
    field.label = label;
    field.rows = textarea && textarea.rows;
    field.required = classList.contains("s_website_form_required");
    field.modelRequired = classList.contains("s_website_form_model_required");
    field.hidden = classList.contains("s_website_form_field_hidden");
    field.formatInfo = getFieldFormat(fieldEl);
    field.showCurrency = !!fieldEl.querySelector(".o_currency_display");
    if (field.showCurrency) {
        setFieldCurrency(fieldEl, field);
    }
    // this is needed to link states to the country
    if (field.name === "state_id") {
        field.linkStateToCountry =
            fieldEl.querySelector(".s_website_form_input").dataset.linkStateToCountry !== "false";
    }
}

/**
 * Replaces the target with provided field.
 *
 * @param {HTMLElement} oldFieldEl
 * @param {HTMLElement} fieldEl
 */
export function replaceFieldElement(oldFieldEl, fieldEl) {
    const inputEl = oldFieldEl.querySelector("input");
    const dataFillWith = inputEl ? inputEl.dataset.fillWith : undefined;
    const autocomplete = inputEl?.getAttribute("autocomplete");
    const hasConditionalVisibility = oldFieldEl.classList.contains(
        "s_website_form_field_hidden_if"
    );
    const previousInputEl = oldFieldEl.querySelector(".s_website_form_input");
    const previousName = previousInputEl.name;
    const previousType = previousInputEl.type;
    [...oldFieldEl.childNodes].forEach((node) => node.remove());
    [...fieldEl.childNodes].forEach((node) => oldFieldEl.appendChild(node));
    [...fieldEl.attributes].forEach((el) => oldFieldEl.removeAttribute(el.nodeName));
    [...fieldEl.attributes].forEach((el) => oldFieldEl.setAttribute(el.nodeName, el.nodeValue));
    if (!["selection", "many2one"].includes(oldFieldEl.dataset.type)) {
        const dataAttributesToRemove = [
            "otherOptionAllowed",
            "otherOptionLabel",
            "otherOptionPlaceholder",
        ];
        for (const dataAttribute of dataAttributesToRemove) {
            delete oldFieldEl.dataset[dataAttribute];
        }
    }
    if (hasConditionalVisibility) {
        oldFieldEl.classList.add("s_website_form_field_hidden_if", "d-none");
    }
    const dependentFieldEls = oldFieldEl
        .closest("form")
        .querySelectorAll(
            `.s_website_form_field[data-visibility-dependency="${CSS.escape(previousName)}"]`
        );
    const newFormInputEl = oldFieldEl.querySelector(".s_website_form_input");
    const newName = newFormInputEl.name;
    const newType = newFormInputEl.type;
    if ((previousName !== newName || previousType !== newType) && dependentFieldEls) {
        // In order to keep the visibility conditions consistent,
        // when the name has changed, it means that the type has changed so
        // all fields whose visibility depends on this field must be updated so that
        // they no longer have conditional visibility
        for (const fieldEl of dependentFieldEls) {
            deleteConditionalVisibility(fieldEl);
        }
    }
    const newInputEl = oldFieldEl.querySelector("input");
    if (newInputEl && previousName === newName && previousType === newType) {
        newInputEl.dataset.fillWith = dataFillWith;
        if (autocomplete) {
            newInputEl.setAttribute("autocomplete", autocomplete);
        }
    }
}

/**
 * Returns the target as a field Object
 *
 * @param {HTMLElement} fieldEl
 * @param {boolean} noRecords
 * @returns {Object}
 */
export function getActiveField(fieldEl, { noRecords, fields } = {}) {
    let field;
    if (isFieldCustom(fieldEl)) {
        const inputName = fieldEl.querySelector(".s_website_form_input").getAttribute("name");
        field = getCustomField(fieldEl.dataset.type, inputName);
    } else {
        field = Object.assign({}, fields[getFieldName(fieldEl)]);
        field.type = getFieldType(fieldEl);
    }
    if (!noRecords) {
        field.records = getListItems(fieldEl);
    }
    setActiveProperties(fieldEl, field);
    return field;
}

/**
 * Deletes all attributes related to conditional visibility.
 *
 * @param {HTMLElement} fieldEl
 */
export function deleteConditionalVisibility(fieldEl) {
    for (const name of VISIBILITY_DATASET) {
        delete fieldEl.dataset[name];
    }
    fieldEl.classList.remove("s_website_form_field_hidden_if", "d-none");
}

/**
 * Returns the select element if it exist else null
 *
 * @param {HTMLElement} fieldEl
 * @returns {HTMLElement}
 */
export function getSelect(fieldEl) {
    return fieldEl.querySelector("select");
}

/**
 * Returns the next new record id.
 *
 * @param {HTMLElement} fieldEl
 */
export function getNewRecordId(fieldEl) {
    const selectEl = getSelect(fieldEl);
    const multipleInputsEl = getMultipleInputs(fieldEl);
    let options = [];
    if (selectEl) {
        options = [...selectEl.querySelectorAll("option")];
    } else if (multipleInputsEl) {
        options = [...multipleInputsEl.querySelectorAll(".checkbox input, .radio input")];
    }
    // TODO: @owl-option factorize code above
    const targetEl = fieldEl.querySelector(".s_website_form_input");
    let id;
    if (["checkbox", "radio"].includes(targetEl.getAttribute("type"))) {
        // Remove first checkbox/radio's id's final '0'.
        id = targetEl.id.slice(0, -1);
    } else {
        id = targetEl.id;
    }
    return id + options.length;
}

/**
 * @param {HTMLElement} fieldEl
 * @returns {HTMLElement} The visibility dependency of the field
 */
export function getDependencyEl(fieldEl) {
    const dependencyName = fieldEl.dataset.visibilityDependency;
    return fieldEl
        .closest("form")
        ?.querySelector(`.s_website_form_input[name="${CSS.escape(dependencyName)}"]`);
}

/**
 * @param {HTMLElement} fieldEl
 * @returns {HTMLElement} The current field input
 */
export function getCurrentFieldInputEl(fieldEl) {
    return fieldEl.querySelector(".s_website_form_input");
}

/**
 * @param {HTMLElement} dependentFieldEl
 * @param {HTMLElement} targetFieldEl
 * @returns {boolean} "true" if adding "dependentFieldEl" or any other field
 * with the same label in the conditional visibility of "targetFieldEl"
 * would create a circular dependency involving "targetFieldEl".
 */
export function findCircular(dependentFieldEl, targetFieldEl) {
    const formEl = targetFieldEl.closest("form");
    // Keep a register of the already visited fields to not enter an
    // infinite check loop.
    const visitedFields = new Set();
    const recursiveFindCircular = (dependentFieldEl, targetFieldEl) => {
        const dependentFieldName = getFieldName(dependentFieldEl);
        // Get all the fields that have the same label as the dependent
        // field.
        let dependentFieldEls = Array.from(
            formEl.querySelectorAll(
                `.s_website_form_input[name="${CSS.escape(dependentFieldName)}"]`
            )
        ).map((el) => el.closest(".s_website_form_field"));
        // Remove the duplicated fields. This could happen if the field has
        // multiple inputs ("Multiple Checkboxes" for example.)
        dependentFieldEls = new Set(dependentFieldEls);
        const fieldName = getFieldName(targetFieldEl);
        for (const dependentFieldEl of dependentFieldEls) {
            // Only check for circular dependencies on fields that do not
            // already have been checked.
            if (!visitedFields.has(dependentFieldEl)) {
                // Add the dependentFieldEl in the set of checked field.
                visitedFields.add(dependentFieldEl);
                if (dependentFieldEl.dataset.visibilityDependency === fieldName) {
                    return true;
                }
                const dependencyInputEl = getDependencyEl(dependentFieldEl);
                if (
                    dependencyInputEl &&
                    recursiveFindCircular(
                        dependencyInputEl.closest(".s_website_form_field"),
                        targetFieldEl
                    )
                ) {
                    return true;
                }
            }
        }
        return false;
    };
    return recursiveFindCircular(dependentFieldEl, targetFieldEl);
}

/**
 * Returns the domain of a field.
 *
 * @param {HTMLElement} formEl
 * @param {String} name
 * @param {String} type
 * @param {String} relation
 * @returns {Object|false}
 */
// TODO Solve this variable differently
const allFormsInfo = new Map();
export function getDomain(formEl, name, type, relation) {
    // We need this because the field domain is in formInfo in the
    // WebsiteFormEditor but we need it in the WebsiteFieldEditor.
    if (!allFormsInfo.get(formEl) || !name || !type || !relation) {
        return false;
    }
    const field = allFormsInfo
        .get(formEl)
        .fields.find((el) => el.name === name && el.type === type && el.relation === relation);
    return field && field.domain;
}

export function getModelName(formEl) {
    return formEl.dataset.model_name || "mail.mail";
}

export function getFormCacheKey(formEl) {
    // Combine model and fields into cache key.
    const model = getModelName(formEl);
    const propertyOrigins = {};
    const parts = [model];
    for (const hiddenInputEl of [...formEl.querySelectorAll("input[type=hidden]")].sort(
        (firstEl, secondEl) => localeCompare(firstEl.name, secondEl.name)
    )) {
        // Pushing using the name order to avoid being impacted by the
        // order of hidden fields within the DOM.
        parts.push(hiddenInputEl.name);
        parts.push(hiddenInputEl.value);
        propertyOrigins[hiddenInputEl.name] = hiddenInputEl.value;
    }
    const cacheKey = parts.join("/");
    return { cacheKey, model, propertyOrigins };
}

export function getListItems(fieldEl) {
    const selectEl = getSelect(fieldEl);
    const multipleInputsEl = getMultipleInputs(fieldEl);
    let options = [];
    if (selectEl) {
        options = [
            ...selectEl.querySelectorAll(
                "option:not([value='_other'], .s_website_form_empty_option)"
            ),
        ];
    } else if (multipleInputsEl) {
        options = [
            ...multipleInputsEl.querySelectorAll(
                ".checkbox input, .radio input:not([value='_other'])"
            ),
        ];
    }
    return options.map((opt) => {
        const name = selectEl ? opt : opt.nextElementSibling;
        const res = {
            id: isSmallInteger(opt.value) ? parseInt(opt.value) : opt.value,
            display_name: name.textContent.trim(),
            selected: selectEl ? opt.selected : opt.checked,
        };
        if (opt.dataset.countryId) {
            res.country_id = [parseInt(opt.dataset.countryId), ""];
        }
        return res;
    });
}

/**
 * Sets the visibility dependency of the field.
 *
 * @param {HTMLElement} fieldEl
 * @param {string} value name of the dependency input
 */
export function setVisibilityDependency(fieldEl, value) {
    delete fieldEl.dataset.visibilityCondition;
    delete fieldEl.dataset.visibilityComparator;
    fieldEl.dataset.visibilityDependency = value;
}

/**
 * Re-renders a form field in the DOM.
 *
 * @param {HTMLElement} fieldEl - The original field element to be re-rendered.
 * @param {Object<string, Object>} fields - A map of all fields in the form.
 */
export function rerenderField(fieldEl, renderToElement, fields) {
    const field = getActiveField(fieldEl, { fields });
    delete field.id;
    const newFieldEl = renderField(field, renderToElement);
    replaceFieldElement(fieldEl, newFieldEl);
}

/**
 * Returns the field description layout (currently used for checkbox fields).
 *
 * @param {HTMLElement} fieldEl
 */
export function getDescriptionPosition(fieldEl) {
    const descriptionEl = fieldEl.querySelector(".s_website_form_field_description");
    if (!descriptionEl || descriptionEl.classList.contains("d-none")) {
        return "none";
    } else {
        const descriptionPositionClass = [...fieldEl.classList].find((cls) =>
            cls.startsWith(DESCRIPTION_POSITION_PREFIX)
        );
        return descriptionPositionClass
            ? descriptionPositionClass.replace(DESCRIPTION_POSITION_PREFIX, "")
            : "stacked";
    }
}

/**
 * Returns the type to use by default to display the given model field. A
 * single-choice field is shown as a dropdown ("many2one") when it has more
 * than five options. Any other field keeps its type.
 *
 * @param {Object} field a model field
 * @returns {string}
 */
export function getDefaultFieldType(field) {
    const isSingleChoice =
        field.type === "selection" ||
        (field.type === "many2one" && field.relation !== "ir.attachment");
    if (isSingleChoice && field.records?.length > 5) {
        return "many2one";
    }
    return field.type;
}
