import { renderStaticFileBox } from "@html_editor/main/media/media_dialog/document_selector";
import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { MainComponentsContainer } from "@web/core/main_components_container";

setupInteractionWhiteList("website.file_box_preview");

describe.current.tags("interaction_dev", "desktop");

test("clicking a file icon downloads or previews the file", async () => {
    const url = "/web/content/1?access_token=abc";
    const zipBoxEl = renderStaticFileBox("file.zip", "application/zip", url, 1);
    const imageBoxEl = renderStaticFileBox("image.png", "image/png", url, 1);
    await startInteractions(zipBoxEl.outerHTML + imageBoxEl.outerHTML);
    await mountWithCleanup(MainComponentsContainer);

    queryOne("a:contains(file.zip)").addEventListener("click", (ev) => {
        // Don't let the test page follow the link.
        ev.preventDefault();
        expect.step("link clicked");
    });
    await contains(".o_file_image[title='file.zip']").click();
    expect.verifySteps(["link clicked"]);

    await contains(".o_file_image[title='image.png']").click();
    expect(".o-FileViewer-viewImage").toHaveAttribute("data-src", /access_token=abc/);
});
