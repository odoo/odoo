import { expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { Component, xml } from "@odoo/owl";
import {
    mockVisualViewport,
    mountWithCleanup,
    resizeVisualViewport,
} from "@web/../tests/web_test_helpers";
import { BottomSheet } from "@web/core/bottom_sheet/bottom_sheet";
import { browser } from "@web/core/browser/browser";

class Content extends Component {
    static template = xml`<div class="o_test_content" style="height: 200px"/>`;
}

test.tags("mobile");
test("bottom sheet keeps its height when a virtual keyboard is shown", async () => {
    const visualViewport = mockVisualViewport();
    await mountWithCleanup(BottomSheet, { props: { component: Content, close: () => {} } });
    await animationFrame();
    const sheetHeight = queryOne(".o_bottom_sheet_sheet").offsetHeight;

    // The keyboard only shrinks the visual viewport: the container keeps its
    // height (100dvh), so the sheet must keep the height of its content.
    await resizeVisualViewport(visualViewport, browser.innerHeight - 300);
    expect(".o_bottom_sheet_sheet").toHaveProperty("offsetHeight", sheetHeight);
});

test.tags("mobile");
test("bottom sheet shrinks when its content does", async () => {
    const visualViewport = mockVisualViewport();
    await mountWithCleanup(BottomSheet, { props: { component: Content, close: () => {} } });
    await animationFrame();
    const sheetHeight = queryOne(".o_bottom_sheet_sheet").offsetHeight;

    // The sheet is measured again when the viewport changes.
    queryOne(".o_test_content").style.height = "100px";
    await resizeVisualViewport(visualViewport, browser.innerHeight - 1);
    expect(".o_bottom_sheet_sheet").toHaveProperty("offsetHeight", sheetHeight - 100);
});
