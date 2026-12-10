import { useEmailHtmlConverter } from "@mail/convert_inline/hooks";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { renderToElement } from "@web/core/utils/render";

defineMailModels();

class Converter extends Component {
    static template = xml`<div/>`;

    setup() {
        this.converter = useEmailHtmlConverter({ bundles: ["mass_mailing.assets_iframe_style"] });
    }
}

test("s_reviews_wall: the review background color is applied on the table cell", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const snippet = renderToElement("mass_mailing.s_reviews_wall");
    const template = await converter.convertToEmailHtml(
        document
            .createRange()
            .createContextualFragment(`<div class="o_layout">${snippet.outerHTML}</div>`)
    );
    const reviews = template.content.querySelectorAll("blockquote");
    expect(reviews).toHaveLength(4);
    for (const review of reviews) {
        expect(review.style.backgroundColor).toBe("");
        expect(review.closest("td").style.backgroundColor).not.toBe("");
    }
});
