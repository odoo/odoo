import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { Component, xml } from "@odoo/owl";
import { setupEditor } from "./_helpers/editor";

class TestLocalOverlay extends Component {
    static template = xml`<div class="o_test_local_overlay"/>`;
}

test("renderInsideIframe renders the local overlay at the end of the iframe body", async () => {
    const { editor } = await setupEditor("<p>a[]</p>", { props: { iframe: true } });
    const testLocalOverlay = editor.shared.localOverlay.addLocalOverlay(
        "o-test-local-overlay",
        TestLocalOverlay,
        {},
        { renderInsideIframe: true }
    );
    await animationFrame();
    expect(
        ":iframe body > .o-wysiwyg-local-overlay [data-oe-local-overlay-id='o-test-local-overlay'] .o_test_local_overlay"
    ).toHaveCount(1);
    // The local overlay is not rendered in the host's container, outside the iframe.
    expect(".o_test_local_overlay").toHaveCount(0);

    testLocalOverlay.remove();
    await animationFrame();
    expect(":iframe .o_test_local_overlay").toHaveCount(0);

    editor.destroy();
    await animationFrame();
    expect(":iframe .o-wysiwyg-local-overlay").toHaveCount(0);
});
