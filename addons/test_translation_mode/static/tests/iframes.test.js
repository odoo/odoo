/** Translate mode in the iframes of the page. */
import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { markup } from "@odoo/owl";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { startTranslateMode } from "./translate_mode_test_helpers";

describe.current.tags("desktop");

test("iframes are listened to without a trace on them, until translate mode stops", async () => {
    const service = await startTranslateMode(markup`<iframe class="o-test-frame"></iframe>`);
    const iframe = queryOne("iframe");
    const moves = [];
    patchWithCleanup(service.hoverCards, { pointerMove: (ev) => moves.push(ev) });
    const moveInIframe = () =>
        iframe.contentDocument.body.dispatchEvent(
            new PointerEvent("pointermove", { bubbles: true, pointerType: "mouse" })
        );

    moveInIframe();
    expect(moves).toHaveLength(1);
    // The iframe holds nothing that could be saved with the content holding it.
    expect(iframe.outerHTML).toBe(`<iframe class="o-test-frame"></iframe>`);

    service.stop();
    moveInIframe();
    expect(moves).toHaveLength(1);
});
