import { renderStaticFileBox } from "@html_editor/main/media/media_dialog/document_selector";
import { describe, expect, test, waitFor } from "@odoo/hoot";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";
import { MainComponentsContainer } from "@web/core/main_components_container";

setupInteractionWhiteList("website.file_box_preview");

describe.current.tags("interaction_dev");

test("clicking a file box previews or downloads a public or private file, unless it is missing", async () => {
    onRpc("/web/content/*", () => new Response());
    onRpc("/web/content/2", (request) => {
        const token = new URL(request.url).searchParams.get("access_token");
        return new Response(null, { status: token === "abc" ? 200 : 404 });
    });
    onRpc("/web/content/3", () => new Response(null, { status: 404 }));
    const fileBoxEls = [
        renderStaticFileBox("file.zip", "application/zip", "/web/content/1"),
        renderStaticFileBox("private.txt", "text/plain", "/web/content/2?access_token=abc"),
        renderStaticFileBox("missing.pdf", "application/pdf", "/web/content/3"),
    ];
    await startInteractions(fileBoxEls.map((el) => el.outerHTML).join(""));
    await mountWithCleanup(MainComponentsContainer);

    await contains("[title='file.zip']").click();
    expect(browser.location.pathname).toBe("/web/content/1");

    await contains("a:contains(private.txt)").click();
    expect(browser.location.pathname).toBe("/web/content/2");

    await contains("[role='button'][title='private.txt']").press("Enter");
    await contains(".o-FileViewer [aria-label='Close']").click();
    expect("[role='button'][title='private.txt']").toBeFocused();

    await contains("a:contains(missing.pdf)").click();
    await waitFor(".modal:contains(missing.pdf is no longer available)");
    expect(browser.location.pathname).not.toBe("/web/content/3");
});
