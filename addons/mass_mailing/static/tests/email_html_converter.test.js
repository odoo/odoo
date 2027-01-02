import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { useEmailHtmlConverter } from "@mail/convert_inline/hooks";
import { expect, test } from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";

defineMailModels();

class Converter extends Component {
    static template = xml`<div/>`;

    setup() {
        this.converter = useEmailHtmlConverter({
            Plugins: [
                ...registry.category("mail-html-conversion-core-plugins").getAll(),
                ...registry.category("mail-html-conversion-main-plugins").getAll(),
                ...registry.category("mass-mailing-html-conversion-plugins").getAll(),
            ],
        });
    }
}

test("header social links keep their mobile centering through a class", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const fragment = document.createRange().createContextualFragment(`
        <style>
            .text-end { text-align: right !important; }
            .o_mail_header_social { padding: 0 12px; }
        </style>
        <div class="o_mail_header_social text-end"><p>Social links</p></div>
        <div class="text-end" style="padding: 0 12px;"><p>Other</p></div>
    `);
    const template = await converter.convertToEmailHtml(fragment);
    const centered = [...template.content.querySelectorAll(".o-ci-m-text-align-center")];
    expect(centered).toHaveLength(1);
    expect(centered[0]).toHaveText("Social links");
    // an inline !important would override the mobile class
    for (const el of [centered[0], ...centered[0].querySelectorAll("*")]) {
        expect(el.style.getPropertyPriority("text-align")).toBe("");
    }
});

test("header social links without padding still get the mobile centering class", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const fragment = document.createRange().createContextualFragment(`
        <style>.text-end { text-align: right !important; }</style>
        <div class="o_mail_header_social text-end"><p>Social links</p></div>
    `);
    const template = await converter.convertToEmailHtml(fragment);
    const centered = [...template.content.querySelectorAll(".o-ci-m-text-align-center")];
    expect(centered).toHaveLength(1);
    expect(centered[0]).toHaveText("Social links");
});
