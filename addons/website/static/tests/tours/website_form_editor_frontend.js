import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("website_form_editor_tour_submit", {
    steps: () => [
        {
            trigger:
                "form[data-model_name='mail.mail']" +
                "[data-success-page='/contactus-thank-you']" +
                ":has(.s_website_form_field:has(label:contains('Products')):has(input[type='checkbox'][name='Products'][value='Option 1'][required]))" +
                ":has(.s_website_form_field:has(label:contains('Service')):has(input[type='radio'][name='Service'][value='Option 1']:not([required])))" +
                ":has(.s_website_form_field:has(label:contains('State')):has(select[name='State'][required]:has(option[value='Option 2'])))" +
                ":has(.s_website_form_field:has(label:contains('Invoice Scan')))" +
                ":has(.s_website_form_field:has(input[name='email_to'][value='test@test.test']))" +
                ":has(.s_website_form_field:has(input[name='website_form_signature']))",
        },
        {
            content: "Try to send the form with the required fields not filled in",
            trigger: ".s_website_form_send",
            run: "click",
        },
        {
            trigger:
                "form:has(#s_website_form_result.text-danger)" +
                ":has(.s_website_form_field:has(label:contains('Products')).o_has_error)" +
                ":has(.s_website_form_field:has(label:contains('Service')):not(.o_has_error))" +
                ":has(.s_website_form_field:has(label:contains('State')).o_has_error)" +
                ":has(.s_website_form_field:has(label:contains('Invoice Scan')):not(.o_has_error))",
        },
        {
            content:
                "Check a product. If this fails, you probably broke the cleanForSave.",
            trigger: "input[name=Products][value='Option 3']",
            run: "click",
        },
        {
            content: "Check a service",
            trigger: "input[name='Service'][value='Option 2']",
            run: "click",
        },
        {
            content: "Select a State",
            trigger: "select[name='State']",
            run: "select Option 3",
        },
        {
            content: "Complete Your Name field",
            trigger: "input[name='Your Name']",
            run: "edit chhagan",
        },
        {
            content: "Complete Email field",
            trigger: "input[name=email_from]",
            run: "edit test@mail.com",
        },
        {
            content: "Complete Subject field",
            trigger: 'input[name="subject"]',
            run: "edit subject",
        },
        {
            content: "Complete Your Question field",
            trigger: "textarea[name='Your Question']",
            run: "edit magan",
        },
        {
            content: "Send the form",
            trigger: ".s_website_form_send",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Check form is submitted without errors",
            trigger: "#wrap:has(h1:contains('Thank You!'))",
        },
    ],
});
