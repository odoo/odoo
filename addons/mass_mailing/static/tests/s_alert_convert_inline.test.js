import { useEmailHtmlConverter } from "@mail/convert_inline/hooks";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";
import { renderToElement } from "@web/core/utils/render";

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
            bundles: ["mass_mailing.assets_iframe_style"],
        });
    }
}

test("s_alert: the text takes the rest of the row in the email", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const { outerHTML } = renderToElement("mass_mailing.s_alert");
    const template = await converter.convertToEmailHtml(
        document.createRange().createContextualFragment(`<div class="o_layout">${outerHTML}</div>`)
    );
    const contentCell = template.content.querySelector("p").closest(".o-ci-cell-layout");
    // The whole row but the icon, no spacing cell after it (only the one of the
    // alert border).
    expect(parseFloat(contentCell.style.width)).toBeCloseTo(95.5, { margin: 0.5 });
    expect(parseFloat(contentCell.nextElementSibling.style.width)).toBeCloseTo(0, { margin: 0.1 });
});
