import { SavePlugin } from "@html_builder/core/save_plugin";
import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { unmockedOrm } from "@web/../tests/_framework/module_set.hoot";
import { contains } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { defineWebsiteModels, setupWebsiteBuilder } from "@website/../tests/builder/website_helpers";
import { WebsiteBuilderClientAction } from "@website/client_actions/website_preview/website_builder_action";

defineWebsiteModels();

const unsubscribedPage = `
    <div class="o_mailing_portal_body">
        <div id="oe_structure_mailing_unsubscribed_top" class="oe_structure"></div>
        <h1>Hello</h1>
    </div>`;

test("page switcher is only displayed in edit mode", async () => {
    const { openBuilderSidebar } = await setupWebsiteBuilder(unsubscribedPage, {
        openEditor: false,
    });
    expect(":iframe .o_mailing_page_switcher").toHaveCount(0);

    await openBuilderSidebar();
    expect(":iframe .o_mailing_page_switcher a").toHaveCount(5);
});

test("page switcher is not displayed on other pages", async () => {
    await setupWebsiteBuilder("<h1>Hello</h1>");
    expect(":iframe .o_mailing_page_switcher").toHaveCount(0);
});

test("page switcher highlights the current page, and saves its contents on switch", async () => {
    const pages = {
        "mass_mailing.page_mailing_confirm_unsubscribe": "confirm",
        "mass_mailing.page_mailing_unsubscribed": "unsubscribed",
        "mass_mailing.page_mailing_resubscribed": "resubscribed",
        "mass_mailing.page_mailing_preferences": "preferences",
        "mass_mailing.page_mailing_blocklisted": "blocklisted",
    };
    /*
    @review: This test fetches the real templates matching the unsubscription pages.
    This fetch slightly adds to test time, but considerably increases reliability.
    We can alternatively use sample template pages, but this may cause the tested flow to silently fail.
    Is the use of unmockedORM okay with you?
    */
    const views = await unmockedOrm(
        "ir.ui.view",
        "search_read",
        [[["key", "in", Object.keys(pages)]], ["key", "arch"]],
        {}
    );
    const archs = Object.fromEntries(views.map(({ key, arch }) => [pages[key], arch]));
    patch(SavePlugin.prototype, {
        async save() {
            expect.step("save");
            return super.save(...arguments);
        },
    });
    await setupWebsiteBuilder(archs.blocklisted);
    // needs to be patched after builder setup
    patch(WebsiteBuilderClientAction.prototype, {
        async reloadIframe(isEditing, url) {
            await super.reloadIframe(...arguments);
            expect.step("reloadIframe");
            const wrapEl = this.websiteContent().contentDocument.querySelector("#wrap");
            wrapEl.innerHTML = archs[url.split("/").pop()];
        },
    });

    for (const name of Object.values(pages)) {
        await contains(`:iframe .o_mailing_page_switcher a[href$='/${name}']`).click();
        await waitFor(`:iframe .o_mailing_page_switcher .btn-dark[href$='/${name}']`);
        await expect.waitForSteps(["save", "reloadIframe"]);
        expect(":iframe .o_mailing_page_switcher .btn-dark").toHaveCount(1);
    }
});
