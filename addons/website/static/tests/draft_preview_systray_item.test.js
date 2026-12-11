import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";

import { contains, mockService, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";

import { defineWebsiteModels } from "@website/../tests/builder/website_helpers";
import { DraftPreviewSystrayItem } from "@website/client_actions/website_preview/draft_preview_systray_item";

defineWebsiteModels();

const PAGE_KEY = "website.homepage";

async function mountDraftPreview({ isDraftPreview = true, changes = { [PAGE_KEY]: "Home" } } = {}) {
    mockService("website", {
        currentWebsiteId: 1,
        currentWebsite: { metadata: { viewXmlid: PAGE_KEY } },
        isDraftPreview,
        hasDraft: true,
    });
    onRpc("website", "get_draft_changes", () =>
        Object.entries(changes).map(([key, name]) => ({ key, name }))
    );
    await mountWithCleanup(DraftPreviewSystrayItem);
}

test("Go live is only offered when the draft is shown", async () => {
    await mountDraftPreview({ isDraftPreview: false });
    expect("[data-action='show_live']").toHaveClass("active");
    expect("[data-action='show_draft'] .o_website_draft_dot").toHaveCount(1);
    expect("[data-action='go_live_website']").toHaveCount(0);

    await contains("[data-action='show_draft']").click();
    expect("[data-action='show_draft']").toHaveClass("active");
    expect("[data-action='show_live']").not.toHaveClass("active");
    expect("[data-action='go_live_website']").toHaveCount(1);
});

test("publishing the page keeps the draft shown while it has other changes", async () => {
    let changesLeft = [{ key: "website.footer" }];
    onRpc("website", "publish_draft", ({ kwargs }) => {
        expect.step(`publish ${kwargs.view_key ?? "website"}`);
        return changesLeft;
    });
    await mountDraftPreview();

    await contains("[data-action='go_live']").click();
    await contains("[data-action='go_live_page']").click();
    expect.verifySteps([`publish ${PAGE_KEY}`]);
    await waitFor(".o_notification:contains(This page is live. The rest of your draft is not.)");
    expect("[data-action='go_live_website']").toHaveCount(1);

    changesLeft = [];
    await contains("[data-action='go_live_website']").click();
    expect.verifySteps(["publish website"]);
    await waitFor(".o_notification:contains(Your draft is live. Your visitors see it now.)");
    expect("[data-action='show_live']").toHaveClass("active");
    expect(".o_website_draft_dot").toHaveCount(0);
    expect("[data-action='go_live_website']").toHaveCount(0);
});

test("a page without draft changes only goes live with the whole website", async () => {
    await mountDraftPreview({ changes: { "website.footer": "Footer" } });

    await waitFor("[data-action='go_live_website'][title='Footer']");
    expect("[data-action='go_live']").toHaveCount(0);
});
