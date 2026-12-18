import {
    clickOnEditAndWaitEditMode,
    clickOnSave,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";

<<<<<<< 614fd47e350140eee542bccf2c78d69989c8d472
function applyForAJob(jobName, application) {
    return [{
        content: "Select Job",
        trigger: `.oe_website_jobs h3:contains(${jobName})`,
        run: "click",
        expectUnloadPage: true,
    }, {
        content: "Apply",
        trigger: ".js_hr_recruitment a:contains('Apply')",
        run: "click",
        expectUnloadPage: true,
    }, {
        content: "Complete name",
        trigger: "input[name=partner_name]",
        run: `edit ${application.name}`,
    }, {
        content: "Complete Email",
        trigger: "input[name=email_from]",
        run: `edit ${application.email}`,
    }, {
        content: "Complete phone number",
        trigger: "input[name=partner_phone]",
        run: `edit ${application.phone}`,
    }, {
        content: "Complete LinkedIn profile",
        trigger: "input[name=linkedin_profile]",
        run: `edit linkedin.com/in/${application.name.toLowerCase().replace(' ', '-')}`,
    }, {
        content: "Complete Subject",
        trigger: "textarea[name='Short Introduction']",
        run: `edit ${application.subject}`,
    },
    ...(application.skills || []).map((skill) => ({
        content: `Select the ${skill} skill`,
        trigger: `.s_website_form_skills .form-check:has(label:contains('${skill}')) input[name=skill_ids]`,
        run: "click",
    })),
    { // TODO: Upload a file ?
        content: "Send the form",
        trigger: ".s_website_form_send",
        run: "click",
        expectUnloadPage: true,
    }, {
        content: "Check the form is submitted without errors",
        trigger: "#jobs_thankyou h1:contains('Congratulations')",
    }];
}

registry.category("web_tour.tours").add('website_hr_recruitment_tour', {
    steps: () => [
    ...applyForAJob('Guru', {
        name: 'John Smith',
        email: 'john@smith.com',
        phone: '118.218',
        subject: '### [GURU] HR RECRUITMENT TEST DATA ###',
        skills: ['Tour Python', 'Tour Owl'],
    }),
    {
        content: "Go back to the jobs page",
        trigger: "body",
        run: () => {
            window.location.href = '/jobs';
        },
        expectUnloadPage: true,
    },
    ...applyForAJob('Internship', {
        name: 'Jack Doe',
        email: 'jack@doe.com',
        phone: '118.712',
        subject: '### HR [INTERN] RECRUITMENT TEST DATA ###',
    }),
]});

||||||| 6062f40f26a2b7071c8b42b9d22dfd7169ebde97
function applyForAJob(jobName, application) {
    return [{
        content: "Select Job",
        trigger: `.oe_website_jobs h3:contains(${jobName})`,
        run: "click",
        expectUnloadPage: true,
    }, {
        content: "Apply",
        trigger: ".js_hr_recruitment a:contains('Apply')",
        run: "click",
        expectUnloadPage: true,
    }, {
        content: "Complete name",
        trigger: "input[name=partner_name]",
        run: `edit ${application.name}`,
    }, {
        content: "Complete Email",
        trigger: "input[name=email_from]",
        run: `edit ${application.email}`,
    }, {
        content: "Complete phone number",
        trigger: "input[name=partner_phone]",
        run: `edit ${application.phone}`,
    }, {
        content: "Complete LinkedIn profile",
        trigger: "input[name=linkedin_profile]",
        run: `edit linkedin.com/in/${application.name.toLowerCase().replace(' ', '-')}`,
    }, {
        content: "Complete Subject",
        trigger: "textarea[name='Short Introduction']",
        run: `edit ${application.subject}`,
    }, { // TODO: Upload a file ?
        content: "Send the form",
        trigger: ".s_website_form_send",
        run: "click",
        expectUnloadPage: true,
    }, {
        content: "Check the form is submitted without errors",
        trigger: "#jobs_thankyou h1:contains('Congratulations')",
    }];
}

registry.category("web_tour.tours").add('website_hr_recruitment_tour', {
    steps: () => [
    ...applyForAJob('Guru', {
        name: 'John Smith',
        email: 'john@smith.com',
        phone: '118.218',
        subject: '### [GURU] HR RECRUITMENT TEST DATA ###',
    }),
    {
        content: "Go back to the jobs page",
        trigger: "body",
        run: () => {
            window.location.href = '/jobs';
        },
        expectUnloadPage: true,
    },
    ...applyForAJob('Internship', {
        name: 'Jack Doe',
        email: 'jack@doe.com',
        phone: '118.712',
        subject: '### HR [INTERN] RECRUITMENT TEST DATA ###',
    }),
]});

=======
>>>>>>> 16e4a1ba4d7eb3b47a3536511e70cba1581ba36e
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
