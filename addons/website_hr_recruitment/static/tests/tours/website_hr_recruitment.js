import {
    clickOnEditAndWaitEditMode,
    clickOnSave,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";

registerWebsitePreviewTour('website_hr_recruitment_tour_edit_form', {}, () => [
{
    content: 'Go to the Guru job page',
    trigger: ':iframe a[href*="guru"]',
    run: "click",
}, {
    content: 'Go to the Guru job form',
    trigger: ':iframe a[href*="apply"]',
    run: "click",
}, {
    content: 'Check if the Guru form is present',
    trigger: ':iframe #wrap form',
    run: "click",
},
...clickOnEditAndWaitEditMode(),
{
    content: 'Edit the form',
    trigger: ':iframe input[type="file"]',
    run: "click",
}, {
    content: 'Add a new field',
    trigger: 'div[data-container-title="Field"] button.btn-success',
    run: "click",
}, {
    content: "Open the field type selector of the new field",
    trigger: "[data-container-title=Field] [data-label=Type] button:contains('Text')",
    run: "click",
}, {
    content: "Select the Skills field",
    trigger: ".o_popover [data-action-id=existingField][data-action-value=applicant_skill_ids]",
    run: "click",
}, {
    content: "Wait for the skills field to render",
    trigger: ":iframe .s_website_form_field[data-type=one2many_skill]",
}, {
    content: "Check that the placeholder is displayed while no skill type is selected",
    trigger: ":iframe .s_website_form_field[data-type=one2many_skill] .o_website_form_skills_empty input:visible",
}, {
    content: "Enable the Tour Coding skill type",
    trigger: "[data-container-title=Field] .o_we_table_wrapper tr:has(.o_hb_list_readonly_item:contains('Tour Coding')) input[type=checkbox]",
    run: "click",
}, {
    content: "Check that the skills of the Tour Coding skill type are displayed",
    trigger: ":iframe .s_website_form_skills input[name=skill_ids] + label:contains('Tour Owl')",
},
{
    content: 'Add a fake default value for the job_id hidden field',
    trigger: ":iframe form input[name=job_id]:not(:visible)",
    run() {
        // It must be done in this way because the editor does not allow to
        // put a default value on a field with type="hidden".
        this.anchor.value = "FAKE_JOB_ID_DEFAULT_VAL";
    },
}, {
    content: 'Make the department_id field visible',
    trigger: ':iframe #wrap form',
    run() {
        const departmentEl = this.anchor.querySelector('input[name="department_id"]');
        departmentEl.value = 'FAKE_DEPARTMENT_ID_DEFAULT_VAL';
        departmentEl.type = 'text';
        departmentEl.closest('.s_website_form_field').classList.remove('s_website_form_dnone');
    },
},
...clickOnSave(),
{
    content: "wait for the form values are patched",
    trigger: ":iframe form input[name=partner_name]:value(admin)",
},
{
    content: 'Go back to /jobs page after save',
    trigger: ":iframe nav a[href='/jobs']",
    run: "click",
}, {
    content: 'Go to the Internship job page',
    trigger: ':iframe a[href*="internship"]',
    run: "click",
}, {
    content: 'Go to the Internship job form',
    trigger: ':iframe a[href*="apply"]',
    run: "click",
}, {
    content: 'Check that a job_id has been loaded',
    trigger: ":iframe form input[name=job_id]:not(:visible):not([value='']):not([value=FAKE_JOB_ID_DEFAULT_VAL])",
}, {
    content: 'Check that a department_id has been loaded',
    trigger: ':iframe input[name="department_id"][value="FAKE_DEPARTMENT_ID_DEFAULT_VAL"]',
    run: function () {
        if (this.anchor.value === "FAKE_DEPARTMENT_ID_DEFAULT_VAL") {
            console.error('The department_id data-for should have been applied');
        }
    }
},
...clickOnEditAndWaitEditMode(),
{
    content: 'Verify that the job_id hidden field has lost its default value',
    trigger: ":iframe form input[name=job_id]:not(:visible):not([value='']):not([value=FAKE_JOB_ID_DEFAULT_VAL])",
}, {
    content: 'Verify that the department_id shown field has kept its default value',
    trigger: ':iframe form input[name="department_id"][value="FAKE_DEPARTMENT_ID_DEFAULT_VAL"]',
    run: function () {
        if (this.anchor.value !== "FAKE_DEPARTMENT_ID_DEFAULT_VAL") {
            console.error('The department_id field has lost its default value');
        }
    },
}, {
    content: "Select the saved skills field",
    trigger: ":iframe .s_website_form_field[data-type=one2many_skill] label:contains('Tour Owl')",
    run: "click",
}, {
    content: "Verify that the saved skills field has kept its skill type",
    trigger: "[data-container-title=Field] .o_we_table_wrapper tr:has(.o_hb_list_readonly_item:contains('Tour Coding')) input[type=checkbox]:checked",
},
]);
