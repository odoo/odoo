import {
    changeOptionInPopover,
    clickOnEditAndWaitEditMode,
    clickOnSave,
    insertSnippet,
    registerWebsitePreviewTour,
} from '@website/js/tours/tour_utils';

registerWebsitePreviewTour('snippet_newsletter_block_with_edit', {
    url: '/',
    edition: true,
}, () => [
    // Put a Newsletter block.
    ...insertSnippet({
        id: 's_newsletter_block',
        name: 'Newsletter Block',
        groupName: "Contact & Forms",
    }),
    {
        content: 'Wait for the list id to be set.',
        trigger: ':iframe .s_newsletter_block[data-list-id]:not([data-list-id="0"]) .s_newsletter_subscribe_form',
    },
    {
        content: "Click on the Subscribe button to open its options.",
        trigger: ":iframe .s_newsletter_block .js_subscribe_btn",
        run: "click",
    },
    {
        content: "Verify that the button options do not have clone/remove/save buttons.",
        trigger: "div[data-container-title='Button'] .options-container-header:not(:has(.oe_snippet_remove, .oe_snippet_clone, .oe_snippet_save))",
    },
    ...clickOnSave(),
    // Subscribe to the newsletter.
    {
        trigger: ':iframe .s_newsletter_block input:value("admin@yourcompany.example.com")',
    },
    {
        content: 'Wait for the email to be loaded in the newsletter input',
        trigger: ':iframe .s_newsletter_block .js_subscribe_btn',
        run: "click",
    },
    // Change the link style.
    ...clickOnEditAndWaitEditMode(),
    {
        content: 'Click on the Subscribe form',
        trigger: ':iframe .s_newsletter_block .s_newsletter_subscribe_form',
        run: "click",
    },
    {
        content: 'Toggle the option to display the Thanks message',
        trigger: "div[data-action-id='toggleThanksMessage'] input[type='checkbox']",
        run: "click",
    },
    {
        content: 'Click on the Thanks message',
        trigger: ':iframe .s_newsletter_block .js_subscribed_wrap',
        run: "click",
    },
    ...clickOnSave(),
]);

registerWebsitePreviewTour('snippet_newsletter_block_template_switch', {
    url: '/',
    edition: true,
}, () => [
    ...insertSnippet({
        id: 's_newsletter_block',
        name: 'Newsletter Block',
        groupName: "Contact & Forms",
    }),
    {
        content: "Edit the title of the Email template",
        trigger: ":iframe .s_newsletter_block h2",
        run: "editor Edited title",
    },
    ...changeOptionInPopover("Newsletter Block", "Template", "Form Subscription"),
    {
        content: "Check that the Form template is displayed",
        trigger: ":iframe .s_newsletter_block .s_website_form",
    },
    ...changeOptionInPopover("Newsletter Block", "Template", "Email Subscription"),
    {
        content: "Check that the edited title is restored",
        trigger: ":iframe .s_newsletter_block h2:contains('Edited title')",
    },
    ...changeOptionInPopover("Newsletter Block", "Template", "Form Subscription"),
    {
        content: "Edit the label of the Form template",
        trigger: ":iframe .s_newsletter_block .s_website_form_label_content",
        run: "editor Edited label",
    },
    {
        content: "Check that the label is edited",
        trigger: ":iframe .s_newsletter_block .s_website_form_label_content:contains('Edited label')",
    },
    ...changeOptionInPopover("Newsletter Block", "Template", "Email Subscription"),
    {
        content: "Wait for the Email template",
        trigger: ":iframe .s_newsletter_block h2:contains('Edited title')",
    },
    {
        content: "Undo the switch to Email",
        trigger: ".o-snippets-top-actions button.fa-undo",
        run: "click",
    },
    {
        content: "Check that the Form template is back with the edited label",
        trigger: ":iframe .s_newsletter_block .s_website_form_label_content:contains('Edited label')",
    },
    {
        content: "Undo the label edit",
        trigger: ".o-snippets-top-actions button.fa-undo",
        run: "click",
    },
    {
        content: "Check that the label edit is undone",
        trigger: ":iframe .s_newsletter_block .s_website_form:not(:has(.s_website_form_label_content:contains('Edited label')))",
    },
    {
        content: "Undo the switch to Form",
        trigger: ".o-snippets-top-actions button.fa-undo",
        run: "click",
    },
    {
        content: "Check that the Email template is back",
        trigger: ":iframe .s_newsletter_block h2:contains('Edited title')",
    },
    ...changeOptionInPopover("Newsletter Block", "Template", "Form Subscription"),
    {
        content: "Check that the undone label edit is not restored",
        trigger: ":iframe .s_newsletter_block .s_website_form:not(:has(.s_website_form_label_content:contains('Edited label')))",
    },
]);
