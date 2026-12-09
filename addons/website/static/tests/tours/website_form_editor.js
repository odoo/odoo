import {
    clickOnEditAndWaitEditMode,
    clickOnSave,
    insertSnippet,
    registerWebsitePreviewTour,
    changeOptionInPopover,
    unfoldOptionsGroup,
} from "@website/js/tours/tour_utils";

// Replace all `"` character by `&quot;`.
const getQuotesEncodedName = function (name) {
    return name.replaceAll(/"/g, (character) => `&quot;`);
};

const selectOnlyFormNotField = () => [
    {
        content: "Select form",
        trigger: "[data-container-title=Form] [title='Select only this block']",
        run: "click",
    },
    {
        trigger: ".o_customize_tab:not(:has([data-container-title=Field]))",
    },
];

const addField = function (name, type, label, required, isCustom) {
    const data = isCustom
        ? `[data-action-id='customField'][data-action-value='${name}']`
        : `[data-action-id='existingField'][data-action-value='${name}']`;
    const ret = [
        {
            content: "Select form",
            trigger: ":iframe section.s_website_form",
            run: "click",
        },
        ...selectOnlyFormNotField(),
        {
            content: "Add field",
            trigger: "[data-container-title=Form] button:contains('+ Field')",
            run: "click",
        },
        {
            trigger: `:iframe section.s_website_form .s_website_form_field:last:contains(Custom Text)`,
        },
        {
            content: "Open field type selector",
            trigger: "[data-container-title='Field'] button:contains('Text')",
            run: "click",
        },
        {
            content: "Select field type",
            trigger: `.o_popover ${data}`,
            run: "click",
        },
        {
            content: "Wait for field to load",
            trigger: isCustom //custom or existing field
                ? `:iframe .s_website_form_field:last[data-type="${name}"]`
                : `:iframe .s_website_form_input:last[name="${name}"]`,
        },
    ];
    let testText = ":iframe .s_website_form_field:last";
    const addToggleRequiredStep = (required = true) =>
        ret.push({
            content: `Mark the field as ${required ? "" : "non-"}required`,
            trigger: ".o_customize_tab div[data-action-id='toggleRequired'] input[type='checkbox']",
            run: "click",
        });
    // Checkbox fields are "required" by default.
    const requiredByDefault = name === "boolean";
    if (required) {
        testText += ".s_website_form_required";
        if (!requiredByDefault) {
            addToggleRequiredStep();
        }
    } else if (requiredByDefault) {
        addToggleRequiredStep(false);
    }
    if (label) {
        testText += `:has(label:contains(${label}))`;
        ret.push({
            content: "Change the label text",
            trigger:
                ":iframe .s_website_form_field:nth-last-child(2) .s_website_form_label_content",
            run: `editor ${label}`,
        });
    }
    if (type !== "checkbox" && type !== "radio" && type !== "select") {
        const inputType = type === "textarea" ? type : `input[type="${type}"]`;
        const nameAttribute = isCustom && label ? getQuotesEncodedName(label) : name;
        testText += `:has(${inputType}[name="${CSS.escape(nameAttribute)}"]${
            required ? "[required]" : ""
        })`;
    }
    ret.push({
        content: "Check the resulting field",
        trigger: testText,
    });
    return ret;
};
const addCustomField = function (name, type, label, required) {
    return addField(name, type, label, required, true);
};
const addExistingField = function (name, type, label, required) {
    return addField(name, type, label, required, false);
};

// Most form editor behaviours are tested in Hoot (form_option.test.js and
// form.test.js). This tour keeps the end-to-end path (build, save, submit,
// mail created) and the checks still to be moved: cleaning the form after
// using it in edit mode, and the errors shown after submitting.
registerWebsitePreviewTour(
    "website_form_editor_tour",
    {
        edition: true,
    },
    () => [
        ...insertSnippet({
            id: "s_title_form",
            name: "Contact & Forms",
            groupName: "Contact & Forms",
        }),
        {
            content: "Select the form",
            trigger: ":iframe section.s_website_form",
            run: "click",
        },
        ...changeOptionInPopover("Form", "Action", "Send an E-mail"),
        {
            content: "Form has a model name",
            trigger: ':iframe section.s_website_form form[data-model_name="mail.mail"]',
        },
        // Fields used by the submit tour.
        ...addCustomField("one2many", "checkbox", "Products", true),
        ...addCustomField("selection", "radio", "Service", false),
        ...addCustomField("many2one", "select", "State", true),
        {
            // Removing the (selected) first option leaves the select without
            // a default value: the submit tour expects it to be in error.
            content: "Remove the first option",
            trigger: ".builder_list_remove_item:eq(0)",
            run: "click",
        },
        {
            content: "Check the resulting field",
            trigger:
                ":iframe .s_website_form_field.s_website_form_custom.s_website_form_required" +
                ":has(label:contains('State')):has(select[required])" +
                ":has(option[value='Option 2']):not(:has(option[value='Option 1']))",
        },
        ...addExistingField("attachment_ids", "file", "Invoice Scan"),
        ...clickOnSave(),

        // Using the select and the submit button in edit mode must not leave
        // anything behind on save (checked by the submit tour).
        ...clickOnEditAndWaitEditMode(),
        {
            content: "Click on the select field",
            trigger: ":iframe .s_website_form_field select",
            run: "click",
        },
        {
            content: "Click on the submit button",
            trigger: ":iframe .s_website_form_send",
            run: "click",
        },
        ...unfoldOptionsGroup("Form"),
        {
            content: "Change the Recipient Email",
            trigger: '[data-label="Recipient Emails"] input',
            run: "edit test@test.test",
        },
        ...clickOnSave(),
        {
            content: "Verify that the recipient email has been saved",
            // We have to this that way because the input type = hidden.
            trigger: ':iframe form:has(input[name="email_to"][value="test@test.test"])',
        },
    ]
);
