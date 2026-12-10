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

test("s_reviews_wall: background on the table cell, blockquote bottom margins", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const snippet = renderToElement("mass_mailing.s_reviews_wall");
    const template = await converter.convertToEmailHtml(
        document.createRange().createContextualFragment(`
            <div class="o_layout">
                ${snippet.outerHTML}
                <blockquote class="mb-4">Block</blockquote>
                <blockquote class="d-inline-block mb-3">Inline</blockquote>
            </div>`)
    );
    const reviews = [...template.content.querySelectorAll("blockquote")];
    const [block, inline] = reviews.splice(-2);
    expect(reviews).toHaveLength(4);
    for (const review of reviews) {
        expect(review.style.backgroundColor).toBe("");
        expect(review.closest("td").style.backgroundColor).not.toBe("");
        // a null margin is forced, against the default one of mail clients
        expect(review.style.marginBottom).toBe("0px");
        expect(review.style.getPropertyPriority("margin-bottom")).toBe("important");
    }
    // a positive margin is only applied once, as padding of the wrapper cell
    expect(block.style.marginBottom).toBe("");
    expect(block.closest("td").style.paddingBottom).toBe("24px");
    expect(inline.style.marginBottom).toBe("16px");
});
