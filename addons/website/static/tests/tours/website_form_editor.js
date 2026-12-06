import {
    clickOnEditAndWaitEditMode,
    clickOnSave,
    insertSnippet,
    goBackToBlocks,
    registerWebsitePreviewTour,
    changeOptionInPopover,
    unfoldOptionsGroup,
} from "@website/js/tours/tour_utils";

// Visibility possible values:
const VISIBLE = "None";
const CONDITIONALVISIBILITY = "Visible only if";

const NB_NON_ESSENTIAL_REQUIRED_FIELDS_IN_DEFAULT_FORM = 2;
const ESSENTIAL_FIELDS_VALID_DATA_FOR_DEFAULT_FORM = [
    {
        name: "email_from",
        value: "admin@odoo.com",
    },
    {
        name: "subject",
        value: "Hello, world!",
    },
];
const essentialFieldsForDefaultFormFillInSteps = [];
for (const data of ESSENTIAL_FIELDS_VALID_DATA_FOR_DEFAULT_FORM) {
    essentialFieldsForDefaultFormFillInSteps.push({
        content: "Enter data in model-required field",
        trigger: `:iframe .s_website_form_model_required .s_website_form_input[name="${data.name}"]`,
        run: `edit ${data.value} && press Tab`,
    });
    essentialFieldsForDefaultFormFillInSteps.push({
        trigger: `:iframe .s_website_form_model_required .s_website_form_input[name="${data.name}"]:value(${data.value})`,
    });
}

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

const triggerFieldByLabel = (label) =>
    `.s_website_form_field.s_website_form_custom:has(label:contains("${label}"))`;
const selectFieldByLabel = (label) => [
    {
        content: `Select field "${label}"`,
        trigger: ":iframe " + triggerFieldByLabel(label),
        run: "click",
    },
];
const selectButtonByText = function (text, dropdownContent) {
    return [
        {
            content: "Open the select",
            trigger: `.o_customize_tab button:contains('${text}')`,
            run: "click",
        },
        {
            content: "Click on the option",
            trigger: `.o_popover div.dropdown-item:contains('${dropdownContent}')`,
            run: "click",
        },
    ];
};
const selectConditionField = function (data) {
    return [
        {
            trigger: ".o_customize_tab #hidden_condition_opt:not(:empty)",
        },
        {
            content: "Open condition field selector",
            trigger: ".o_customize_tab #hidden_condition_opt",
            run: "click",
        },
        {
            content: "Select condition field",
            trigger: `.o_popover ${data}`,
            run: "click",
        },
    ];
};

const checkFieldCount = (x) => ({
    trigger: `:iframe section.s_website_form:has(.s_website_form_field:count(${x}))`,
});

const addField = function (
    name,
    type,
    label,
    required,
    isCustom,
    display = { visibility: VISIBLE, condition: "" }
) {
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
        ...changeOptionInPopover("Field", "Visibility Rule", display.visibility),
    ];
    let testText = ":iframe .s_website_form_field:last";
    if (display.condition) {
        ret.push({
            content: "Set the visibility condition",
            trigger: ".o_customize_tab [data-name='hidden_condition_additional_text'] input",
            run: `edit ${display.condition} && press Tab`,
        });
    }
    const addToggleRequiredStep = (required = true) =>
        ret.push({
            content: `Mark the field as ${required ? "" : "non-"}required`,
            trigger: ".o_customize_tab div[data-action-id='toggleRequired'] input[type='checkbox']",
            run: "click",
        });
    if (required) {
        testText += ".s_website_form_required";
        if (name !== "boolean") {
            addToggleRequiredStep();
        }
    } else {
        if (name === "boolean") {
            // Checkbox fields are "required" by default.
            addToggleRequiredStep(false);
        }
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
const addCustomField = function (name, type, label, required, display) {
    return addField(name, type, label, required, true, display);
};
const addExistingField = function (name, type, label, required, display) {
    return addField(name, type, label, required, false, display);
};
const compareIds = ({ content, firstElSelector, secondElSelector, errorMessage }) => ({
    content,
    trigger: `:iframe ${firstElSelector}`,
    async run({ anchor, waitUntil }) {
        await waitUntil(
            () => {
                const secondEl = anchor.ownerDocument.querySelector(secondElSelector);
                return secondEl && anchor.id !== secondEl.id;
            },
            { message: errorMessage }
        );
    },
});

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
        // Fields used by the submit and results tours.
        ...addExistingField("email_cc", "text", "Test conditional visibility", false, {
            visibility: CONDITIONALVISIBILITY,
            condition: "odoo",
        }),
        checkFieldCount(8),
        ...addExistingField("date", "text", "Test Date", true),
        checkFieldCount(9),
        ...addExistingField("body_html", "textarea", "Your Message", true),
        checkFieldCount(10),
        ...addExistingField("recipient_ids", "checkbox"),
        checkFieldCount(11),
        ...addCustomField("one2many", "checkbox", "Products", true),
        checkFieldCount(12),
        {
            content: "Change Option 1 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(0)",
            run: "edit Iphone && press Tab",
        },
        {
            content: "Change Option 2 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(1)",
            run: "edit Galaxy S && press Tab",
        },
        {
            content: "Change Option 3 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(2)",
            run: "edit Xperia && press Tab",
        },
        {
            content: "Click on Add new Checkbox",
            trigger: "button.builder_list_add_item",
            run: "click",
        },
        {
            content: "Change added Option label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(3)",
            run: "edit Wiko Stairway && press Tab",
        },
        {
            content: "Check the resulting field",
            trigger:
                ":iframe .s_website_form_field.s_website_form_custom.s_website_form_required" +
                ":has(.checkbox:has(label:contains('Iphone')):has(input[type='checkbox'][required]))" +
                ":has(.checkbox:has(label:contains('Galaxy S')):has(input[type='checkbox'][required]))" +
                ":has(.checkbox:has(label:contains('Xperia')):has(input[type='checkbox'][required]))" +
                ":has(.checkbox:has(label:contains('Wiko Stairway')):has(input[type='checkbox'][required]))",
        },
        // "Products" is only visible if "Mitchell Admin" is not a recipient.
        ...changeOptionInPopover("Field", "Visibility Rule", "Visible only if"),
        ...selectConditionField("[data-action-value='recipient_ids']"),
        ...selectButtonByText("Is equal to", "Is not equal to"),
        {
            content: "Open the partner selector of the visibility condition",
            trigger: "[data-name='hidden_condition_additional_text'] button",
            run: "click",
        },
        {
            content: "Select 'Mitchell Admin' as visibility condition",
            trigger: ".o_popover div[role='menuitem']:contains('Mitchell Admin')",
            run: "click",
        },
        ...addCustomField("selection", "radio", "Service", true),
        checkFieldCount(13),
        {
            content: "Change Option 1 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(0)",
            run: "edit After-sales Service && press Tab",
        },
        {
            content: "Change Option 2 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(1)",
            run: "edit Invoicing Service && press Tab",
        },
        {
            content: "Change Option 3 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(2)",
            run: "edit Development Service && press Tab",
        },
        {
            content: "Click on Add new Radio",
            trigger: "button.builder_list_add_item",
            run: "click",
        },
        {
            content: "Change last Option label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(3)",
            run: "edit Management Service && press Tab",
        },
        {
            content: "Mark the field as not required",
            trigger: "div[data-action-id='toggleRequired'] input[type='checkbox']",
            run: "click",
        },
        {
            content: "Check the resulting field",
            trigger:
                ":iframe .s_website_form_field.s_website_form_custom:not(.s_website_form_required)" +
                ":has(.radio:has(label:contains('After-sales Service')):has(input[type='radio']:not([required])))" +
                ":has(.radio:has(label:contains('Invoicing Service')):has(input[type='radio']:not([required])))" +
                ":has(.radio:has(label:contains('Development Service')):has(input[type='radio']:not([required])))" +
                ":has(.radio:has(label:contains('Management Service')):has(input[type='radio']:not([required])))",
        },
        ...addCustomField("many2one", "select", "State", true),
        checkFieldCount(14),
        {
            content: "Change Option 1 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(0)",
            run: "edit Germany && press Tab",
        },
        {
            content: "Change Option 2 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(1)",
            run: "edit Belgium && press Tab",
        },
        {
            content: "Change Option 3 label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(2)",
            run: "edit France && press Tab",
        },
        {
            content: "Click on Add new Option",
            trigger: "button.builder_list_add_item",
            run: "click",
        },
        {
            content: "Change last Option label",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(3)",
            run: "edit Canada && press Tab",
        },
        {
            // Removing the (selected) first option leaves the select without
            // a default value: the submit tour expects it to be in error.
            content: "Remove Germany Option",
            trigger: ".builder_list_remove_item:eq(0)",
            run: "click",
        },
        {
            content: "Click on Add new Option",
            trigger: "button.builder_list_add_item",
            run: "click",
        },
        {
            content: "Change last option label with a number",
            trigger: ".o_we_table_wrapper table input[name='display_name']:eq(3)",
            run: "edit 44 - UK && press Tab",
        },
        {
            content: "Check the resulting field",
            trigger:
                ":iframe .s_website_form_field.s_website_form_custom.s_website_form_required" +
                ":has(label:contains('State'))" +
                ":has(select[required])" +
                ":has(option[value='Belgium'])" +
                ":has(option[value='France'])" +
                ":has(option[value='Canada'])" +
                ":has(option[value='44 - UK'])" +
                ":not(:has(option[value='Germany']))",
        },
        ...addExistingField("attachment_ids", "file", "Invoice Scan"),
        checkFieldCount(15),
        // Default value of an auto-fillable field.
        ...selectFieldByLabel("Your Name"),
        {
            content: "Set a default value to the name field",
            trigger: "[data-label='Default Value'] input",
            run: "edit John Smith",
        },
        // Model-required ("Subject") and required ("Your Message") fields
        // that are conditionally hidden.
        ...addCustomField("char", "text", "Philippe of Belgium", false),
        checkFieldCount(16),
        {
            content: "Select the 'Subject' field",
            trigger:
                ':iframe .s_website_form_field.s_website_form_model_required:has(label:contains("Subject"))',
            run: "click",
        },
        ...changeOptionInPopover("Field", "Visibility Rule", "Visible only if"),
        ...selectConditionField("[data-action-value='Philippe of Belgium']"),
        ...selectButtonByText("Is equal to", "Is set"),
        {
            content: "Set a default value to the 'Subject' field",
            trigger: "[data-label='Default Value'] input",
            run: "edit Default Subject",
        },
        ...selectOnlyFormNotField(),
        {
            content: "Select the 'Your Message' field",
            trigger:
                ':iframe .s_website_form_field.s_website_form_required:has(label:contains("Your Message"))',
            run: "click",
        },
        ...changeOptionInPopover("Field", "Visibility Rule", "Visible only if"),
        ...selectConditionField("[data-action-value='Philippe of Belgium']"),
        ...selectButtonByText("Is equal to", "Is set"),
        ...clickOnSave(),

        // Check the saved form.
        {
            content: "Verify value attribute and property of the name field",
            trigger:
                ":iframe .s_website_form_field input[value='John Smith']:value('Mitchell Admin')",
        },
        {
            content: "Verify that phone field is still auto-fillable",
            trigger:
                ':iframe .s_website_form_field input[data-fill-with="phone"]:value("+1 555-555-5555")',
        },
        {
            // A field required for a model is not disabled when conditionally
            // hidden.
            content: "Check that the 'Subject' field is not disabled",
            trigger:
                `:iframe .s_website_form:has(.s_website_form_model_required ` +
                `.s_website_form_input[value="Default Subject"]:not([disabled]):not(:visible))`,
        },
        {
            // A required field (but not for a model) is disabled when
            // conditionally hidden.
            content: "Check that the 'Your Message' field is disabled",
            trigger:
                `:iframe .s_website_form:has(.s_website_form_required ` +
                `.s_website_form_input[name="body_html"][required][disabled]:not(:visible))`,
        },
        {
            content: "Check 'products' field is visible.",
            trigger: `:iframe .s_website_form:has(${triggerFieldByLabel("Products")}:visible)`,
        },
        {
            content: "choose the option 'Mitchell Admin' of partner.",
            trigger:
                ":iframe .checkbox:has(label:contains('Mitchell Admin')) input[type='checkbox']",
            run: "click",
        },
        {
            content: "Check 'products' field is not visible.",
            trigger:
                ":iframe .s_website_form" +
                `:has(${triggerFieldByLabel("Products")}:not(:visible))`,
        },

        ...clickOnEditAndWaitEditMode(),
        {
            content: "Select the 'Subject' field",
            trigger:
                ':iframe .s_website_form_field.s_website_form_model_required:has(label:contains("Subject"))',
            run: "click",
        },
        ...changeOptionInPopover("Field", "Visibility Rule", "None"),
        {
            content: "Empty the default value of the 'Subject' field",
            trigger: "[data-label='Default Value'] input",
            run: "clear",
        },
        ...selectOnlyFormNotField(),
        {
            content: "Select the 'Your Message' field",
            trigger:
                ':iframe .s_website_form_field.s_website_form_required:has(label:contains("Your Message"))',
            run: "click",
        },
        ...changeOptionInPopover("Field", "Visibility Rule", "None"),
        // This step is to ensure select fields are properly cleaned before
        // exiting edit mode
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
        // Test a field visibility when it's tied to another Date [Time] field
        // being set.
        ...addCustomField("char", "text", "field D", false, { visibility: CONDITIONALVISIBILITY }),
        checkFieldCount(17),
        ...addCustomField("date", "text", "field E", false),
        checkFieldCount(18),
        ...selectFieldByLabel("field D"),
        ...selectConditionField("[data-action-value='field E']"),
        {
            content: "Open the comparator select",
            trigger: "#hidden_condition_time_comparators_opt",
            run: "click",
        },
        {
            content: "Select the 'Is after' comparator",
            trigger: ".o_popover div[role='menuitem']:contains('Is after')",
            run: "click",
        },
        {
            content: "Enter a date in the date input",
            trigger: "[data-name='hidden_condition_additional_text'] input",
            run: "edit 03/28/2017",
        },
        ...clickOnSave(),
        {
            content: "Verify that the default value has not been deleted by the second save",
            trigger: ":iframe .s_website_form_field input[value='John Smith']",
        },
        {
            content: "Verify that the recipient email has been saved",
            // We have to this that way because the input type = hidden.
            trigger: ':iframe form:has(input[name="email_to"][value="test@test.test"])',
        },
        {
            content: "Enter an invalid date in field E",
            trigger: `:iframe ${triggerFieldByLabel("field E")} input`,
            run() {
                this.anchor.value = "25071981";
                this.anchor.dispatchEvent(new InputEvent("input", { bubbles: true }));
                // Adds a delay to let the input code run.
                setTimeout(() => {
                    this.anchor.classList.add("invalidDate");
                }, 500);
            },
        },
        {
            content: "Enter an valid date in field E",
            trigger: `:iframe ${triggerFieldByLabel("field E")} input.invalidDate`,
            run() {
                this.anchor.classList.remove("invalidDate");
                this.anchor.value = "07/25/1981";
                this.anchor.dispatchEvent(new InputEvent("input", { bubbles: true }));
                // Adds a delay to let the input code run.
                setTimeout(() => {
                    this.anchor.classList.add("validDate");
                }, 500);
            },
        },
        {
            content: "Click to open the date picker popover from field E",
            trigger: `:iframe ${triggerFieldByLabel("field E")} input.validDate`,
            run(actions) {
                this.anchor.classList.remove("validDate");
                actions.click();
            },
        },
        {
            content: "Select today's date from the date picker",
            trigger: ":iframe .o_datetime_picker .o_date_item_cell.o_today",
            run: "click",
        },
        {
            content: "Check that field D is visible",
            trigger: `:iframe .s_website_form:has(${triggerFieldByLabel("field D")}:visible)`,
        },
    ]
);

function editContactUs(steps) {
    return [
        {
            trigger: ".o_website_builder_sidebar .o_snippet_thumbnail",
        },
        {
            content: "Select the contact us form by clicking on an input field",
            trigger: ":iframe .s_website_form input",
            run: "click",
        },
        ...steps,
        ...clickOnSave(),
    ];
}

registerWebsitePreviewTour(
    "website_form_contactus_edition_with_email",
    {
        edition: true,
    },
    () =>
        editContactUs([
            ...unfoldOptionsGroup("Form"),
            {
                content: "Change the Recipient Email",
                trigger: "div[data-label='Recipient Emails'] input",
                run: "edit test@test.test",
            },
        ])
);
registerWebsitePreviewTour(
    "website_form_contactus_edition_no_email",
    {
        edition: true,
    },
    () =>
        editContactUs([
            ...unfoldOptionsGroup("Form"),
            {
                content: "Change a random option",
                trigger: "[data-action-id='setMark'] input",
                run: "edit **",
            },
            {
                content: "Check that the recipient email is correct",
                trigger:
                    "div[data-label='Recipient Emails'] input:value('website_form_contactus_edition_no_email@mail.com')",
            },
        ])
);

registerWebsitePreviewTour(
    "website_form_conditional_required_checkboxes",
    {
        edition: true,
    },
    () => [
        // Create a form with two checkboxes: the second one required but
        // invisible when the first one is checked. Basically this should allow
        // to have: both checkboxes are visible by default but the form can
        // only be sent if one of the checkbox is checked.
        ...insertSnippet({
            id: "s_title_form",
            name: "Title - Form",
            groupName: "Contact & Forms",
        }),
        {
            trigger: ":iframe .s_website_form_field",
        },
        {
            content: "Select the form by clicking on an input field",
            trigger: ":iframe section.s_website_form input",
            async run(actions) {
                await actions.click();

                // The next steps will be about removing non essential required
                // fields. For the robustness of the test, check that amount
                // of field stays the same.
                const requiredFields = this.anchor
                    .closest("[data-snippet]")
                    .querySelectorAll(".s_website_form_required");
                if (requiredFields.length !== NB_NON_ESSENTIAL_REQUIRED_FIELDS_IN_DEFAULT_FORM) {
                    console.error("The amount of required fields seems to have changed");
                }
            },
        },
        ...(function () {
            const steps = [];
            for (let i = 0; i < NB_NON_ESSENTIAL_REQUIRED_FIELDS_IN_DEFAULT_FORM; i++) {
                steps.push({
                    content: "Select required field to remove",
                    trigger: ":iframe .s_website_form_required .s_website_form_input",
                    run: "click",
                });
                steps.push({
                    content: "Remove required field",
                    trigger: ".o_overlay_options .oe_snippet_remove",
                    run: "click",
                });
            }
            return steps;
        })(),
        ...addCustomField("boolean", "checkbox", "Checkbox 1", false),
        ...addCustomField("boolean", "checkbox", "Checkbox 2", true, {
            visibility: CONDITIONALVISIBILITY,
        }),
        {
            content: "Open condition item select",
            trigger: "[data-container-title='Field'] #hidden_condition_opt",
            run: "click",
        },
        {
            content: "Choose first checkbox as condition item",
            trigger: ".o_popover div[role='menuitem'][data-action-value='Checkbox 1']",
            run: "click",
        },
        {
            content: "Open condition comparator select",
            trigger: "[data-container-title='Field'] #hidden_condition_record_opt",
            run: "click",
        },
        {
            content: "Choose 'not equal to' comparator",
            trigger: ".o_popover div[role='menuitem']:contains('not equal to')",
            run: "click",
        },
        ...clickOnSave(),

        // Check that the resulting form behavior is correct
        {
            content: "Wait for page reload",
            trigger: 'body:not(.editor_enable) :iframe [data-snippet="s_website_form"]',
            run: function (actions) {
                // The next steps will be about removing non essential required
                // fields. For the robustness of the test, check that amount
                // of field stays the same.
                const essentialFields = this.anchor.querySelectorAll(
                    ".s_website_form_model_required"
                );
                if (
                    essentialFields.length !== ESSENTIAL_FIELDS_VALID_DATA_FOR_DEFAULT_FORM.length
                ) {
                    console.error("The amount of model-required fields seems to have changed");
                }
            },
        },
        {
            content: "Wait the form is loaded before fill it",
            trigger: ":iframe form:contains(checkbox 2)",
        },
        ...essentialFieldsForDefaultFormFillInSteps,
        {
            content: "Try sending empty form",
            trigger: ":iframe .s_website_form_send",
            run: "click",
        },
        {
            content: "Check the form could not be sent",
            trigger: ":iframe #s_website_form_result.text-danger",
        },
        {
            content: "Check the first checkbox",
            trigger: ":iframe input[type='checkbox'][name='Checkbox 1']",
            run: "click",
        },
        {
            content: "Check the second checkbox is now hidden",
            trigger:
                ":iframe .s_website_form:has(input[type='checkbox'][name='Checkbox 2']:not(:visible))",
        },
        {
            content: "Try sending the form",
            trigger: ":iframe .s_website_form_send",
            run: "click",
        },
        {
            content: "Check the form was sent (success page without form)",
            trigger: ':iframe body:not(:has([data-snippet="s_website_form"])) [data-icon="send"]',
        },
        {
            content: "Go back to the form",
            trigger: ":iframe a.navbar-brand.logo",
            run: "click",
        },
        {
            content: "Wait the form is loaded before fill it",
            trigger: ":iframe form:contains(checkbox 2)",
        },
        ...essentialFieldsForDefaultFormFillInSteps,
        {
            content: "Check the second checkbox",
            trigger: ':iframe input[type="checkbox"][name="Checkbox 2"]',
            run: "click",
        },
        {
            content: "Try sending the form again",
            trigger: ":iframe .s_website_form_send",
            run: "click",
        },
        {
            content: "Check the form was again sent (success page without form)",
            trigger: ':iframe body:not(:has([data-snippet="s_website_form"])) [data-icon="send"]',
        },
    ]
);

registerWebsitePreviewTour(
    "website_form_contactus_change_random_option",
    {
        edition: true,
    },
    () =>
        editContactUs([
            ...unfoldOptionsGroup("Form"),
            {
                content: "Change a random option",
                trigger: "[data-action-id='setMark'] input",
                run: "edit **",
            },
        ])
);

registerWebsitePreviewTour(
    "website_form_nested_forms",
    {
        edition: true,
    },
    () => [
        {
            trigger: ".o_website_builder_sidebar .o_snippets_container .o_snippet",
        },
        {
            trigger:
                ".o_block_tab:not(.o_we_ongoing_insertion) .o_snippet[name='Form'].o_draggable .o_snippet_thumbnail",
            content: "Try to drag the form into another form",
            run: "drag_and_drop :iframe .o_customer_address_fill a",
        },
        {
            content: "Check the form was not dropped into another form",
            trigger:
                ":iframe form[action='/my/address/submit']:not(:has([data-snippet='s_website_form']))",
            run: () => null,
        },
    ]
);

// Check that the editable form content is actually editable.
registerWebsitePreviewTour(
    "website_form_editable_content",
    {
        edition: true,
    },
    () => [
        {
            trigger: ".o_hb_snippets_menu div.o_snippet",
        },
        {
            trigger: `.o_hb_snippets_menu .o_block_tab:not(.o_we_ongoing_insertion) .o_snippet[name="Form"].o_draggable .o_snippet_thumbnail`,
            run: "drag_and_drop :iframe #wrap",
        },
        {
            trigger: ":iframe .s_website_form_field",
        },
        {
            content: "Check that a form field is not editable",
            trigger: ":iframe section.s_website_form input",
            run: function () {
                if (this.anchor.isContentEditable) {
                    console.error("A form field should not be editable.");
                }
            },
        },
        goBackToBlocks(),
        ...insertSnippet({ id: "s_three_columns", name: "Columns", groupName: "Columns" }),
        {
            content: "Select the first column",
            trigger: ":iframe .s_three_columns .row > :nth-child(1)",
            run: "click",
        },
        {
            content: "Drag and drop the selected column inside the form",
            trigger: ".o_overlay_options .o_move_handle",
            run: "drag_and_drop :iframe section.s_website_form",
        },
        {
            trigger: ":iframe section.s_website_form .col-lg-4[contenteditable=true]",
        },
        {
            content: "Click on the text inside the dropped form column",
            trigger: ":iframe section.s_website_form h2.card-title",
            run: "dblclick",
        },
        {
            // Simulate a user interaction with the editable content.
            content: "Update the text inside the form column",
            trigger: ":iframe section.s_website_form h2.card-title",
            run: "editor ABC",
        },
        {
            content: "Check that the new text value was correctly set",
            trigger: ":iframe section.s_website_form h2:text(ABC)",
            run() {
                this.anchor.scrollIntoView();
            },
        },
        {
            content: "Remove the dropped column",
            trigger: ".o_overlay_options .oe_snippet_remove",
            run: "click",
        },
        ...clickOnSave(),
    ]
);

registerWebsitePreviewTour(
    "website_form_special_characters",
    {
        edition: true,
    },
    () => [
        ...insertSnippet({
            id: "s_title_form",
            name: "Title - Form",
            groupName: "Contact & Forms",
        }),
        {
            content: "Select form by clicking on an input field",
            trigger: ":iframe section.s_website_form input",
            run: "click",
        },
        ...addCustomField("char", "text", `Test1"'`, false),
        ...clickOnSave(),
        ...essentialFieldsForDefaultFormFillInSteps,
        {
            content: "Complete 'Your Question' field",
            trigger: ":iframe textarea[name='Your Question']",
            run: "edit test",
        },
        {
            content: "Complete the first added field",
            trigger: `:iframe input[name="${CSS.escape("Test1&quot;'")}"]`,
            run: "edit test1",
        },
        {
            content: "Click on 'Submit'",
            trigger: ":iframe a.s_website_form_send",
            run: "click",
        },
        {
            content: "Check the form was again sent (success page without form)",
            trigger: ":iframe body:not(:has([data-snippet='s_website_form'])) [data-icon='send']",
        },
    ]
);

registerWebsitePreviewTour(
    "website_form_duplicate_field_ids",
    {
        edition: true,
    },
    () => [
        // Fields in two form snippet should have unique IDs
        {
            content: "Drop a form snippet",
            trigger:
                ".o_block_tab:not(.o_we_ongoing_insertion) .o_snippet[name='Form'].o_draggable .o_snippet_thumbnail",
            run: "drag_and_drop :iframe #wrap",
        },
        {
            content: "Check if form snippet is dropped",
            trigger: ":iframe .s_website_form_field",
        },
        ...insertSnippet({
            id: "s_title_form",
            name: "Title - Form",
            groupName: "Contact & Forms",
        }),
        compareIds({
            content: "Check that the first field of both the form snippets have different IDs",
            firstElSelector: ".s_website_form input[name='Your Name']",
            secondElSelector: ".s_title_form .s_website_form input[name='Your Name']",
            errorMessage: "The first fields of two different form snippet have the same ID",
        }),
        {
            content: "Click on the form snippet",
            trigger: ":iframe .s_website_form",
            run: "click",
        },
        {
            content: "Delete the form snippet",
            trigger: "[data-container-title='Form'] .o_hb_options_container_header .oe_snippet_remove",
            run: "click",
        },
        // Cloning a snippet with form in it should generate new IDs for the
        // cloned form fields.
        {
            content: "Click on 'Title - Form' snippet",
            trigger: ":iframe .s_title_form",
            run: "click",
        },
        {
            content: "Clone the 'Title - Form' snippet",
            trigger:
                "[data-container-title='Title - Form'] .o_hb_options_container_header .oe_snippet_clone",
            run: "click",
        },
        {
            content: "Check if the form is cloned",
            trigger: ":iframe .s_title_form:nth-of-type(2)",
        },
        compareIds({
            content:
                "Check if the first field of forms in original and cloned snippets have different IDs",
            firstElSelector: ".s_title_form .s_website_form input[name='Your Name']",
            secondElSelector:
                ".s_title_form:nth-of-type(2) .s_website_form input[name='Your Name']",
            errorMessage: "The first fields of original and cloned form snippet have the same ID",
        }),
        // Cloning a form itself should should generate new IDs for the cloned
        // form fields.
        {
            content: "Click on the form in 'Title - Form' snippet",
            trigger: ":iframe .s_title_form .s_website_form",
            run: "click",
        },
        {
            content: "Clone the form",
            trigger: "[data-container-title='Form'] .o_hb_options_container_header .oe_snippet_clone",
            run: "click",
        },
        {
            content: "Check if the form is cloned",
            trigger: ":iframe .s_title_form .s_website_form:nth-of-type(2)",
        },
        compareIds({
            content:
                "Check if the first field of original and cloned form snippets have different IDs",
            firstElSelector: ".s_title_form .s_website_form input[name='Your Name']",
            secondElSelector:
                ".s_title_form .s_website_form:nth-of-type(2) input[name='Your Name']",
            errorMessage: "The first fields of original and cloned form snippet have the same ID",
        }),
        // Cloning a field should generate new ID for the cloned field
        {
            content: "Click on the name field",
            trigger: ":iframe .s_title_form .s_website_form input[name='Your Name']",
            run: "click",
        },
        {
            content: "Clone the name field",
            trigger: "[data-container-title='Field'] .o_hb_options_container_header .oe_snippet_clone",
            run: "click",
        },
        compareIds({
            content: "Check if both, original and cloned name fields have unique IDs",
            firstElSelector: ".s_title_form .s_website_form input[name='Your Name']",
            secondElSelector:
                ".s_title_form [data-name='Field']:nth-of-type(3) input[name='Your Name']",
            errorMessage: "Original and cloned fields have the same ID",
        }),
    ]
);
