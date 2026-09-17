import { expect, getFixture, mockLocation, test, waitFor } from "@odoo/hoot";
import {
    contains,
    getService,
    mockService,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { patch } from "@web/core/utils/patch";

import { defineWebsiteModels } from "@website/../tests/builder/website_helpers";
import { lcpMeasurement } from "@website/components/dialog/lcp_measurement_utils";
import { OptimizeSEODialog } from "@website/components/dialog/seo";

defineWebsiteModels();

test("broken links are checked with their URL but fixed with their stored href", async () => {
    // The links of the page are resolved against the test document.
    mockLocation.href = document.baseURI;
    const { origin } = window.location;
    // The `href` property of these links (normalized by the browser) differs
    // from their `href` attribute (stored in the record).
    const wrapwrapEl = document.createElement("div");
    wrapwrapEl.id = "wrapwrap";
    const recordEl = document.createElement("div");
    Object.assign(recordEl.dataset, { oeModel: "ir.ui.view", oeId: "1", oeField: "arch" });
    for (const [href, label] of [
        [`${origin}/broken/absolute`, "Absolute"],
        ["broken/relative", "Relative"],
        ["/broken/café", "Encoded"],
    ]) {
        const linkEl = document.createElement("a");
        linkEl.setAttribute("href", href);
        linkEl.textContent = label;
        recordEl.append(linkEl);
    }
    const mainEl = document.createElement("main");
    mainEl.append(recordEl);
    wrapwrapEl.append(mainEl);
    getFixture().append(wrapwrapEl);
    mockService("website", {
        currentWebsite: {
            id: 1,
            metadata: {
                mainObject: { id: 1, model: "ir.ui.view" },
                path: `${origin}/page`,
                lang: "en_US",
            },
        },
        pageDocument: document,
        goToWebsite: () => {},
    });
    onRpc("/website/get_seo_data", () => ({
        lang: { code: "en_US", name: "English (US)" },
        default_lang_code: "en_US",
        can_edit_seo: true,
        has_social_default_image: false,
    }));
    onRpc("/website/get_languages", () => []);
    onRpc("/website/get_media_elements", () => "[]");
    onRpc("/*broken/*", (request) => {
        expect.step(`check ${new URL(request.url).pathname}`);
        return new Response("", { status: 404 });
    });
    onRpc("ir.ui.view", "write", () => true);
    // Skip the LCP measurement on save: it waits for real iframes to load and
    // paint, so the save would not be done when the test checks its result.
    // The measurement is tested in seo_lcp.test.js.
    patch(lcpMeasurement, { measureLcpImages: async () => ({}) });
    onRpc("/website/update_broken_links", async (request) => {
        const { params } = await request.json();
        expect.step(`fix ${params.links.map((link) => link.oldLink).join(", ")}`);
        return true;
    });

    await mountWithCleanup(MainComponentsContainer);
    getService("dialog").add(OptimizeSEODialog);
    await waitFor("input[aria-label='Encoded']");
    expect.verifySteps([
        "check /broken/absolute",
        `check ${new URL("broken/relative", document.baseURI).pathname}`,
        "check /broken/caf%C3%A9",
    ]);

    for (const label of ["Absolute", "Relative", "Encoded"]) {
        await contains(`input[aria-label='${label}'] ~ button[title^='Remove the link']`).click();
    }
    await contains(".modal-footer .btn-primary").click();
    expect.verifySteps([`fix ${origin}/broken/absolute, broken/relative, /broken/café`]);
});
