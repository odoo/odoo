import { expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";

import {
    contains,
    defineModels,
    fields,
    mockService,
    models,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";

import { defineWebsiteModels } from "@website/../tests/builder/website_helpers";
import { VersionHistoryPanel } from "@website/client_actions/website_preview/version_history_panel";

class WebsiteVersion extends models.Model {
    _name = "website.version";

    name = fields.Char();

    _records = [{ id: 1 }, { id: 2, name: "Launch" }, { id: 3 }];
}

defineWebsiteModels();
defineModels([WebsiteVersion]);

const PAGE_KEY = "website.homepage";
const HOME_CHANGE = { key: PAGE_KEY, name: "Home", url: "/" };
const CONTACT_CHANGE = { key: "website.contactus", name: "Contact us", url: "/contactus" };

async function mountHistory(scope, { draftChanges = [] } = {}) {
    mockDate("2026-10-13 10:00:00", 0);
    mockService("website", {
        currentWebsiteId: 1,
        currentWebsite: { metadata: { viewXmlid: PAGE_KEY } },
        isDraftPreview: false,
        contentWindow: {
            location: {
                href: `${window.location.origin}/`,
                replace: (path) => expect.step(`show ${path}`),
            },
            frameElement: { addEventListener: (type, onLoad) => onLoad() },
        },
    });
    onRpc("website.version", "get_history", () => ({
        versions: [
            { id: 3, name: false, date: "2026-10-13 09:00:00", changes: [HOME_CHANGE] },
            { id: 2, name: "Launch", date: "2026-10-12 15:00:00", changes: [CONTACT_CHANGE] },
            { id: 1, name: false, date: "2026-10-01 08:00:00", changes: [] },
        ],
        draft_changes: draftChanges,
        limit: 50,
    }));
    await mountWithCleanup(VersionHistoryPanel, {
        props: { scope, close: () => expect.step("close") },
    });
}

test("the history of the website groups the versions by day", async () => {
    onRpc("website.version", "restore", ({ args, kwargs }) => {
        expect.step(`restore ${args[0]} ${kwargs.view_key ?? "website"}`);
        return true;
    });
    await mountHistory("website");

    expect(queryAllTexts("h6")).toEqual(["TODAY", "YESTERDAY", "OCTOBER 1, 2026"]);
    expect(".o_website_version").toHaveCount(3);
    expect(".o_website_version:first .badge:contains(Live)").toHaveCount(1);
    expect(".o_website_version.o_selected").toHaveCount(1);
    expect(".o_website_version:first").toHaveClass("o_selected");
    expect(".o_website_version_restore").toHaveCount(0);

    await contains(".o_website_version_select:contains(Launch)").click();
    expect.verifySteps(["show /?website_version=2"]);
    await contains(".o_website_version_restore").click();
    await contains(".modal .btn-primary:contains(Restore as draft)").click();
    expect.verifySteps(["restore 2 website", "show /?draft_preview=1", "close"]);
});

test("the history of a page only has the versions that changed it", async () => {
    onRpc("website.version", "restore", ({ args, kwargs }) => {
        expect.step(`restore ${args[0]} ${kwargs.view_key ?? "website"}`);
        return true;
    });
    await mountHistory("page", { draftChanges: [CONTACT_CHANGE] });

    expect("header h5").toHaveText("History of this page");
    // The draft has no change of this page, and neither has the "Launch" version.
    expect(queryAllTexts(".o_website_version_select")).toEqual(["9:00 AM", "8:00 AM"]);

    await contains(".o_website_version_select:contains(8:00 AM)").click();
    expect.verifySteps(["show /?website_version=1"]);
    await contains(".o_website_version_restore").click();
    await contains(".modal .btn-primary:contains(Restore as draft)").click();
    expect.verifySteps([`restore 1 ${PAGE_KEY}`, "show /?draft_preview=1", "close"]);
});

test("the draft of a page is listed when the page has draft changes", async () => {
    await mountHistory("page", { draftChanges: [HOME_CHANGE] });

    expect(queryAllTexts(".o_website_version_select")).toEqual(["Draft", "9:00 AM", "8:00 AM"]);
    await contains(".o_website_version_select:contains(Draft)").click();
    expect.verifySteps(["show /?draft_preview=1"]);
    expect(".o_website_version:first").toHaveClass("o_selected");
});

test("the draft of a page can be discarded", async () => {
    onRpc("website", "delete_draft", ({ kwargs }) => {
        expect.step(`discard ${kwargs.view_key ?? "website"}`);
        return [];
    });
    await mountHistory("page", { draftChanges: [HOME_CHANGE] });

    expect(".o_website_version_discard").toHaveCount(0);
    await contains(".o_website_version_select:contains(Draft)").click();
    expect.verifySteps(["show /?draft_preview=1"]);
    await contains(".o_website_version_discard").click();
    expect.verifySteps([]);
    await contains(".modal .btn-danger:contains(Discard draft)").click();
    expect.verifySteps([`discard ${PAGE_KEY}`, "show /", "close"]);
});

test("a version can be named", async () => {
    onRpc("website.version", "write", ({ args }) => {
        expect.step(`write ${args[0]} ${args[1].name}`);
    });
    await mountHistory("website");

    await contains("button[aria-label='Name this version']").click();
    await contains("input[aria-label='Version name']").edit("Autumn");
    expect.verifySteps(["write 3 Autumn"]);
    expect(".o_website_version:first .o_website_version_select").toHaveText("Autumn");
    expect("input[aria-label='Version name']").toHaveCount(0);
});
