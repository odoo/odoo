import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    makeServerError,
    models,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { confirmAddSnippet, waitForEndOfOperation } from "@html_builder/../tests/helpers";
import {
    defineWebsiteModels,
    insertCategorySnippet,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

class WebsiteInstagramAccount extends models.Model {
    _name = "website.instagram.account";
    _records = [{ id: 1, name: "odoo" }];
    name = fields.Char();

    // Meta only accepts the access token of the "acme" account.
    connect(accessToken) {
        if (accessToken !== "acme_token") {
            throw makeServerError({ message: "Meta did not accept this access token." });
        }
        return this.create({ name: "acme" });
    }
}

defineWebsiteModels();
defineModels([WebsiteInstagramAccount]);

const snippetSelector = ":iframe .s_dynamic_snippet_instagram";

async function connectAccount(accessToken) {
    await contains(".modal #instagram_access_token").edit(accessToken);
    await contains(".modal-footer button:contains(Connect)").click();
}

async function selectOption(label, itemSelector) {
    await contains(`[data-label='${label}'] .dropdown-toggle`).click();
    await contains(`.o_popover ${itemSelector}`).click();
}

test("Drop Instagram Carousel snippet and verify snippet options", async () => {
    // No snippet filter targets Instagram accounts.
    onRpc("/website/snippet/options_filters", () => []);
    await setupWebsiteBuilder("");
    await insertCategorySnippet({ group: "social", snippet: "s_dynamic_snippet_instagram" });
    // Default values: the only connected account is displayed.
    expect(snippetSelector).toHaveAttribute("data-instagram-account-id", "1");
    expect(snippetSelector).toHaveAttribute("data-number-of-records", "8");
    expect(snippetSelector).toHaveAttribute("data-number-of-elements", "4");
    expect(snippetSelector).toHaveAttribute("data-carousel-interval", "5000");
    await contains(snippetSelector).click();

    // Section Title: the number of posts per slide is chosen by the user, so
    // it is not adapted to the title position.
    await contains(
        "[data-label='Section Title'] button[data-action-param*='s_dynamic_snippet_title_aside']"
    ).click();
    expect(snippetSelector).toHaveAttribute("data-number-of-elements", "4");

    // Account
    await contains("button[title='Connect an Instagram account']").click();
    await connectAccount("acme_token");
    await waitFor(`${snippetSelector}[data-instagram-account-id='2']`);
    await selectOption("Account", ".o-dropdown-item:contains(odoo)");
    expect(snippetSelector).toHaveAttribute("data-instagram-account-id", "1");

    // Post Style: tiles only display the pictures.
    await contains("[data-class-action='o_instagram_tile']").click();
    expect("[data-label='Profile']").toHaveCount(0);
});

test("Drop Instagram Carousel snippet with several connected accounts", async () => {
    onRpc("website.instagram.account", "search", () => [1, 2]);
    await setupWebsiteBuilder("");
    await insertCategorySnippet({ group: "social", snippet: "s_dynamic_snippet_instagram" });
    // The first account may not be the one of this website: the user selects it.
    expect(snippetSelector).not.toHaveAttribute("data-instagram-account-id");
    expect(".modal").toHaveCount(0);
    expect(`${snippetSelector} .missing_option_warning`).toBeVisible();
});

test("Drop Instagram Carousel snippet without connected account", async () => {
    onRpc("website.instagram.account", "search", () => []);
    await setupWebsiteBuilder("");
    await contains(
        "#snippet_groups .o_snippet[data-snippet-group=social] .o_snippet_thumbnail_area"
    ).click();
    await confirmAddSnippet("s_dynamic_snippet_instagram");
    // The drop waits for an account to be connected.
    await waitFor(".modal #instagram_access_token");
    // Nothing to connect without an access token.
    expect(".modal-footer button:contains(Connect)").not.toBeEnabled();
    await connectAccount("wrong_token");
    expect(".modal .text-danger").toHaveText("Meta did not accept this access token.");
    await connectAccount("acme_token");
    await waitForEndOfOperation();
    expect(snippetSelector).toHaveAttribute("data-instagram-account-id", "2");
});

test("Connect an account by logging in with Instagram", async () => {
    onRpc("website.instagram.account", "search", () => []);
    patch(window, {
        open: (url) => {
            expect.step(url);
            // The login window tells which account it connected.
            new BroadcastChannel("website.instagram_login").postMessage(1);
        },
    });
    await setupWebsiteBuilder("");
    await contains(
        "#snippet_groups .o_snippet[data-snippet-group=social] .o_snippet_thumbnail_area"
    ).click();
    await confirmAddSnippet("s_dynamic_snippet_instagram");
    await contains(".modal button:contains(Log in with Instagram)").click();
    await waitForEndOfOperation();
    expect.verifySteps(["/website/instagram/login"]);
    expect(".modal").toHaveCount(0);
    expect(snippetSelector).toHaveAttribute("data-instagram-account-id", "1");
});
