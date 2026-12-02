import { registry } from "@web/core/registry";

// Skip the toolbar of the chatter composer, as it can stay open behind the dialog.
const fullComposerToolbar = ".o-overlay-item:has(.modal) ~ .o-overlay-item .o-we-toolbar";

/**
 * This tour depends on data created by python test in charge of launching it.
 * It is not intended to work when launched from interface. It is needed to test
 * an action (action manager) which is not possible to test with QUnit.
 * @see mail/tests/test_mail_composer.py
 */
registry.category("web_tour.tours").add("mail/static/tests/tours/mail_html_composer_test_tour.js", {
    steps: () => [
        {
            content: "Wait for the chatter to be fully loaded",
            trigger: ".o-mail-Chatter",
        },
        {
            trigger: ".o-mail-Message:count(1)",
        },
        {
            content: "Click on Send Message",
            trigger: "button:contains(Send message)",
            run: "click",
        },
        {
            content: "Switch to the advanced composer",
            trigger: ".o-mail-Composer button[name='advanced-composer']",
            run: "click",
        },
        {
            content: "Wait for the advanced composer",
            trigger: ".o-mail-Composer button[name='advanced-composer'].active",
        },
        {
            content: "Write something in composer",
            trigger: ".o-mail-Composer-html.odoo-editor-editable",
            run: "editor Hello",
        },
        {
            content: "Select the text",
            trigger: ".o-mail-Composer-html.odoo-editor-editable",
            run: "dblclick",
        },
        {
            trigger: ".o-we-toolbar",
        },
        {
            content: "Bold the text",
            trigger: ".o-we-toolbar button[title='Bold (Ctrl + B)']",
            run: "click",
        },
        {
            content: "The bolded text is in the composer",
            trigger: ".o-mail-Composer-html.odoo-editor-editable strong:contains(Hello)",
        },
        {
            content: "Open full composer",
            trigger: "button[title='Open Full Composer']",
            run: "click",
        },
        {
            content: "Check composer keeps the formatted content",
            trigger: ".o_mail_composer_message strong:contains(Hello)",
        },
        {
            content: "Focus the text in full composer",
            trigger: ".o_mail_composer_message .odoo-editor-editable",
            run: "click",
        },
        {
            content: "Select the text in full composer",
            trigger: ".o_mail_composer_message .odoo-editor-editable",
            run: "dblclick",
        },
        {
            trigger: fullComposerToolbar,
        },
        {
            content: "Remove the Bold",
            trigger: `${fullComposerToolbar} button[title='Bold (Ctrl + B)']`,
            run: "click",
        },
        {
            content: "Italicize the text",
            trigger: `${fullComposerToolbar} button[title='Italic (Ctrl + I)']`,
            run: "click",
        },
        {
            content: "The italicized text is in the full composer",
            trigger: ".o_mail_composer_message em:contains(Hello)",
        },
        {
            content: "Close full composer",
            trigger: ".btn-close",
            run: "click",
        },
        {
            content: "Click on Send Message",
            trigger: "button:not(.active):contains(Send message)",
            run: "click",
        },
        {
            content: "The italicized text is in the composer",
            trigger: ".o-mail-Composer-html.odoo-editor-editable em:contains(Hello)",
        },
    ],
});
