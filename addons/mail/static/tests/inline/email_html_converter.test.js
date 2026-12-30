import { useEmailHtmlConverter } from "@mail/convert_inline/hooks";
import { expect, test } from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

defineMailModels();

class Converter extends Component {
    static template = xml`<div/>`;

    setup() {
        this.converter = useEmailHtmlConverter({});
    }
}

test("reference iframe does not make the page scrollable", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const fragment = document.createRange().createContextualFragment("<p>Hello</p>");
    const template = await converter.convertToEmailHtml(fragment);
    expect(template.innerHTML).toInclude("Hello");
    const pageHeight = document.documentElement.scrollHeight;
    // Taller than any test viewport, so it would overflow the page if it took part in its layout.
    converter.updateLayoutDimensions({ width: 1320, height: 20000 });
    expect(document.documentElement.scrollHeight).toBe(pageHeight);
});

test("full width image with margin auto keeps a full width spacing table", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const src =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==";
    const fragment = document
        .createRange()
        .createContextualFragment(
            `<p><img src="${src}" style="display: block; margin: 0 auto; width: 100%;"></p>`
        );
    const template = await converter.convertToEmailHtml(fragment);
    const img = template.content.querySelector("img");
    expect(img.closest("table").style.width).toBe("100%");
});

test("translucent colors are blended with their backgrounds", async () => {
    const { converter } = await mountWithCleanup(Converter);
    const fragment = document.createRange().createContextualFragment(
        `<div style="background-color: rgb(0, 0, 0); border: 4px solid rgba(255, 0, 0, 0.5);">
            <p><font style="background-color: rgba(255, 255, 0, 0.6);">Hello <span class="oi" style="display: inline-block; width: 14px; height: 14px;">\u200b</span></font></p>
            <p><a class="btn" href="#" style="display: inline-block; background-color: rgba(255, 255, 255, 0.2); border: 4px solid transparent;">Go</a></p>
            <p style="color: rgba(255, 255, 255, 0.78);"><font style="background-color: rgb(0, 255, 0);">World</font></p>
        </div>`
    );
    const template = await converter.convertToEmailHtml(fragment);
    expect(template.innerHTML).not.toInclude("rgba(");
    expect(template.innerHTML).toInclude("rgb(128, 0, 0)");
    expect(template.innerHTML).toInclude("rgb(153, 153, 0)");
    expect(template.innerHTML).toInclude(`fillcolor="#333333"`);
    // A transparent border is not drawn by a client ignoring rgba()
    expect(template.innerHTML).toInclude(`strokecolor="#333333"`);
    // The background of the icon image is the one of the highlight
    expect(template.innerHTML).toInclude("/999900ff/");
    // The inherited text color is blended over the highlight
    expect(template.innerHTML).toInclude("color: rgb(199, 255, 199)");
});
