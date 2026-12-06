import { expect, test } from "@odoo/hoot";
import { click, queryOne, waitFor, waitForNone } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { getService, onRpc } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels, setupWebsiteBuilder } from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

const message = ".o_action_manager .alert:contains(This page is not published)";
const publishButton = `${message} button.btn-primary:contains(Publish)`;

async function setupUnpublishedPage() {
    const builder = await setupWebsiteBuilder("", {
        openEditor: false,
        onIframeLoaded(iframe) {
            Object.assign(iframe.contentDocument.documentElement.dataset, {
                websiteId: "1",
                canPublish: "True",
            });
        },
    });
    // The page metadata are read from the document of the iframe.
    getService("website").pageDocument = queryOne(
        "iframe[data-src^='/website/force/1']"
    ).contentDocument;
    await animationFrame();
    return builder;
}

test("the message is displayed on an unpublished page, but not in edit mode", async () => {
    const { openBuilderSidebar } = await setupUnpublishedPage();
    await waitFor(publishButton);

    await openBuilderSidebar();
    await waitForNone(message);
});

test("publish the page from the message, then unpublish it from the navbar", async () => {
    onRpc("website.page", "write", ({ args }) => {
        expect.step(`write ${JSON.stringify(args[1])}`);
        return true;
    });
    onRpc("website.page", "website_publish_button", () => {
        expect.step("website_publish_button");
        return false;
    });
    await setupUnpublishedPage();

    await click(publishButton);
    await waitForNone(message);
    await waitFor(".o_website_publish_container input:checked");
    expect.verifySteps(['write {"website_published":true}']);

    await click(".o_website_publish_container a");
    await waitFor(".o_website_publish_container input:not(:checked)");
    await waitFor(message);
    expect.verifySteps(["website_publish_button"]);
});
