import { expect, test } from "@odoo/hoot";
import {
    defineWebsiteModels,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    getDragHelper,
    unfoldAllOptionsGroups,
    waitForEndOfOperation,
} from "@html_builder/../tests/helpers";
import { click, queryOne, animationFrame, edit, waitFor, press } from "@odoo/hoot-dom";

defineWebsiteModels();

async function setupSocialMediaSnippet(socialValues = {}, options = {}) {
    const defaults = {
        social_facebook: false,
        social_twitter: false,
        ...socialValues,
    };
    // Mock RPC to fetch the current company's social media links.
    onRpc("res.company", "read", () => [{ id: 1, ...defaults }]);
    const builder = await setupWebsiteBuilderWithSnippet("s_social_media", options);
    const snippetEl = builder.getEditableContent().querySelector(".s_social_media");
    await builder.getEditor().shared.socialMediaOptionPlugin.prefillSocialMediaLinks(snippetEl);
    builder.getEditor().shared.history.commit();
    return builder;
}
async function setDropdownOption(
    containerTitle,
    optionLabel,
    menuText,
    snippetSelector,
    verifySelector
) {
    await click(`[data-container-title='${containerTitle}'] [data-label='${optionLabel}'] button`);
    await animationFrame();
    await click(`.o_popover .o-dropdown-item:contains(${menuText})`);
    await waitFor(`${snippetSelector}${verifySelector}`);
}

async function testSocialSnippetOptions(snippetName, containerTitle, iconName) {
    const snippetSelector = `:iframe .${snippetName}`;
    // Mock RPC to fetch the current company's social media links.
    onRpc("res.company", "read", () => [
        { id: 1, [`social_${iconName}`]: `https://${iconName}.com/odoo` },
    ]);
    onRpc("/website/social/facebook", () => ({}));
    onRpc("/html_editor/link_preview_internal", () => ({}));

    onRpc(`${location.origin}/website/social/facebook`, () => ({
        title: "title",
        description: "description",
    }));

    onRpc(`/html_editor/link_preview_internal`, () => ({
        title: "title",
        description: "description",
    }));

    const core = await setupWebsiteBuilderWithSnippet(snippetName, {
        styleContent: `.${snippetName}.no_icon_color a {
            color: inherit !important;
        }`,
    });
    const snippetEl = core.getEditableContent().querySelector(`.${snippetName}`);
    await core.getEditor().shared.socialMediaOptionPlugin.prefillSocialMediaLinks(snippetEl);

    expect(snippetSelector).toHaveCount(1);
    await click(`${snippetSelector} i:first-child`);
    await core.waitSidebarUpdated();
    await unfoldAllOptionsGroups();
    await click(
        `[data-container-title='${containerTitle}'] [data-label='Color'] input[type='checkbox']`
    );
    await animationFrame();
    expect(":iframe .no_icon_color").toHaveCount(1);
    const textColor = "rgb(255, 0, 0)";
    core.getEditableContent().style.color = textColor;
    const icon = await queryOne(`${snippetSelector} a [data-icon="oi_${iconName}"]`);
    if (icon) {
        const iconColor = getComputedStyle(icon).color;
        expect(iconColor).toBe(textColor);
    }
    const forbidden = ["Size", "Style", "Border", "Alignment", "Padding", "Animation"];
    for (const label of forbidden) {
        expect(`[data-container-title='Icon'] [data-label='${label}']`).toHaveCount(0);
    }
    const required = ["Animation", "Background Color"];
    for (const label of required) {
        expect(`[data-container-title='${containerTitle}'] [data-label='${label}']`).toHaveCount(1);
    }
    await setDropdownOption(
        containerTitle,
        "Link Style",
        "Underline On Hover",
        snippetSelector,
        "[data-icon-underline='hover']"
    );
    await setDropdownOption(
        containerTitle,
        "Link Style",
        "Always Underline",
        snippetSelector,
        "[data-icon-underline='always']"
    );

    await click(
        `[data-container-title='${containerTitle}'] [data-label='Size'] input[type='range']`
    );
    await edit("70");
    await animationFrame();
    expect(`${snippetSelector} > a > i`).toHaveStyle("--oi-icon-size: 4.375rem");

    await click(
        `[data-container-title='${containerTitle}'] [data-label='Size'] input[type='number']`
    );
    await edit("100");
    await animationFrame();
    expect(`${snippetSelector} > a > i`).toHaveStyle("--oi-icon-size: 6.25rem");
}

test("add social medias", async () => {
    await setupSocialMediaSnippet({
        social_facebook: "https://fb.com/odoo",
        social_twitter: false,
    });

    await click(":iframe h4");

    await animationFrame();
    expect("tr:nth-child(1) input[type=text]").toHaveValue("https://fb.com/odoo");
    const exampleLinkSelector = ":iframe a[href='https://www.example.com']";
    expect(exampleLinkSelector).toHaveCount(0);
    await contains("button[data-action-id='addSocialMediaLink']").click();
    expect(exampleLinkSelector).toHaveCount(1);
    await contains(
        "tr:last-child td:last-child button[data-action-id='deleteSocialMediaLink']"
    ).click();
    expect(exampleLinkSelector).toHaveCount(0);
});

test("reorder social medias", async () => {
    await setupSocialMediaSnippet({
        social_facebook: "https://fb.com/odoo",
        social_twitter: "https://x.com/odoo",
    });

    await click(":iframe h4");

    await contains("button[data-action-id='addSocialMediaLink']").click();
    await contains("tr:nth-child(9) input").edit("https://www.example.com/first");
    await contains("button[data-action-id='addSocialMediaLink']").click();

    expect("tr:nth-child(1) input").toHaveValue("https://fb.com/odoo");
    expect("tr:nth-child(2) input").toHaveValue("https://x.com/odoo");
    expect("tr:nth-child(9) input[type=text]").toHaveValue("https://www.example.com/first");
    expect("tr:nth-child(10) input[type=text]").toHaveValue("https://www.example.com");

    expect(":iframe .s_social_media a").toHaveCount(10);
    expect(":iframe a:nth-of-type(1)").toHaveAttribute("href", "https://fb.com/odoo");
    expect(":iframe a:nth-of-type(9)").toHaveAttribute("href", "https://www.example.com/first");
    expect(":iframe a:nth-of-type(10)").toHaveAttribute("href", "https://www.example.com");

    await contains("tr:nth-child(1) button.o_drag_handle").dragAndDrop("tr:last-child");

    expect("tr:nth-child(1) input[type=text]").toHaveValue("https://x.com/odoo");
    expect("tr:nth-child(8) input[type=text]").toHaveValue("https://www.example.com/first");
    expect("tr:nth-child(9) input[type=text]").toHaveValue("https://www.example.com");
    expect("tr:nth-child(10) input[type=text]").toHaveValue("https://fb.com/odoo");

    expect(":iframe a:nth-of-type(8)").toHaveAttribute("href", "https://www.example.com/first");
    expect(":iframe a:nth-of-type(9)").toHaveAttribute("href", "https://www.example.com");
    expect(":iframe a:nth-of-type(10)").toHaveAttribute("href", "https://fb.com/odoo");

    await contains("tr:nth-child(1) button.o_drag_handle").dragAndDrop("tr:nth-child(2)");

    expect("tr:nth-child(1) input[type=text]").toHaveValue("https://www.linkedin.com/your-page");
    expect("tr:nth-child(2) input[type=text]").toHaveValue("https://x.com/odoo");

    expect(":iframe a:nth-of-type(8)").toHaveAttribute("href", "https://www.example.com/first");
    expect(":iframe a:nth-of-type(9)").toHaveAttribute("href", "https://www.example.com");
    expect(":iframe a:nth-of-type(10)").toHaveAttribute("href", "https://fb.com/odoo");

    expect(":iframe h4").toHaveCount(1);

    await contains("tr:nth-child(4) button.o_drag_handle").dragAndDrop("tr:nth-child(1)");

    expect("tr:nth-child(1) input[type=text]").toHaveValue("https://www.instagram.com/your-page");
    expect("tr:nth-child(2) input[type=text]").toHaveValue("https://www.linkedin.com/your-page");
    expect("tr:nth-child(3) input[type=text]").toHaveValue("https://x.com/odoo");
    expect("tr:nth-child(4) input[type=text]").toHaveValue("https://www.youtube.com/your-page");
    expect("tr:nth-child(5) input[type=text]").toHaveValue("https://www.github.com/your-page");
    expect("tr:nth-child(6) input[type=text]").toHaveValue("https://www.tiktok.com/your-page");
    expect("tr:nth-child(7) input[type=text]").toHaveValue("https://www.discord.com/your-page");
    expect("tr:nth-child(8) input[type=text]").toHaveValue("https://www.example.com/first");

    expect(":iframe a:nth-of-type(1)").toHaveAttribute(
        "href",
        "https://www.instagram.com/your-page"
    );
    expect(":iframe a:nth-of-type(2)").toHaveAttribute(
        "href",
        "https://www.linkedin.com/your-page"
    );
    expect(":iframe a:nth-of-type(3)").toHaveAttribute("href", "https://x.com/odoo");
    expect(":iframe a:nth-of-type(4)").toHaveAttribute("href", "https://www.youtube.com/your-page");
    expect(":iframe a:nth-of-type(5)").toHaveAttribute("href", "https://www.github.com/your-page");
    expect(":iframe a:nth-of-type(6)").toHaveAttribute("href", "https://www.tiktok.com/your-page");
    expect(":iframe a:nth-of-type(7)").toHaveAttribute("href", "https://www.discord.com/your-page");
    expect(":iframe a:nth-of-type(8)").toHaveAttribute("href", "https://www.example.com/first");

    await contains(".o_hb_snippets_top_actions button[data-icon='undo']").click();

    expect("tr:nth-child(1) input[type=text]").toHaveValue("https://www.linkedin.com/your-page");
    expect("tr:nth-child(2) input[type=text]").toHaveValue("https://x.com/odoo");
    expect("tr:nth-child(3) input[type=text]").toHaveValue("https://www.youtube.com/your-page");
    expect("tr:nth-child(4) input[type=text]").toHaveValue("https://www.instagram.com/your-page");
    expect("tr:nth-child(5) input[type=text]").toHaveValue("https://www.github.com/your-page");
    expect("tr:nth-child(6) input[type=text]").toHaveValue("https://www.tiktok.com/your-page");
    expect("tr:nth-child(7) input[type=text]").toHaveValue("https://www.discord.com/your-page");
    expect("tr:nth-child(8) input[type=text]").toHaveValue("https://www.example.com/first");

    expect(":iframe a:nth-of-type(1)").toHaveAttribute(
        "href",
        "https://www.linkedin.com/your-page"
    );
    expect(":iframe a:nth-of-type(2)").toHaveAttribute("href", "https://x.com/odoo");
    expect(":iframe a:nth-of-type(3)").toHaveAttribute("href", "https://www.youtube.com/your-page");
    expect(":iframe a:nth-of-type(4)").toHaveAttribute(
        "href",
        "https://www.instagram.com/your-page"
    );
    expect(":iframe a:nth-of-type(5)").toHaveAttribute("href", "https://www.github.com/your-page");
    expect(":iframe a:nth-of-type(6)").toHaveAttribute("href", "https://www.tiktok.com/your-page");
    expect(":iframe a:nth-of-type(7)").toHaveAttribute("href", "https://www.discord.com/your-page");
    expect(":iframe a:nth-of-type(8)").toHaveAttribute("href", "https://www.example.com/first");
});

test("social media snippet should not be user-selectable", async () => {
    await setupSocialMediaSnippet({}, { loadIframeBundles: true });
    expect(":iframe .s_social_media").toHaveStyle({ "user-select": "none" });
});

test("share snippet should not be editable (except title) nor user-selectable", async () => {
    await setupWebsiteBuilderWithSnippet("s_share", { loadIframeBundles: true });
    expect(queryOne(":iframe .s_share").isContentEditable).toBe(false);
    expect(queryOne(":iframe .s_share_title").isContentEditable).toBe(true);
    expect(":iframe .s_share").toHaveStyle({ "user-select": "none" });
});

test("Edit share icon", async () => {
    const dragAndDropSnippet = async (dataSnippet) => {
        const dragUtils = await contains(
            `.o_hb_snippets_menu #snippet_content .o_snippet_thumbnail[data-snippet='${dataSnippet}']`
        ).drag();
        await dragUtils.moveTo(":iframe .s_text_image .oe_drop_zone");
        await dragUtils.drop(getDragHelper());
        await waitForEndOfOperation();
    };
    await setupWebsiteBuilderWithSnippet("s_text_image", { loadIframeBundles: true });
    // Add a dummy snippet so that the page is dirty
    await dragAndDropSnippet("s_inline_text");
    await dragAndDropSnippet("s_share");
    await contains(":iframe .s_share a i").dblclick();
    expect(".modal-content").toBeDisplayed();
    await press("Escape");
    await contains(":iframe .s_share a").dblclick();
    await animationFrame();
    expect(".o-we-linkpopover").toHaveCount(0);
});

test("Social Media snippet options are correct", async () => {
    await testSocialSnippetOptions("s_social_media", "Social Media", "github");
});

test("Share snippet options are correct", async () => {
    const rowSelector = (id) => `.o_hb_bg_options_container .o_row_draggable[data-id="${id}"]`;
    await testSocialSnippetOptions("s_share", "Share", "facebook");
    expect(":iframe .s_share.o_not_editable").toHaveCount(1);
    await contains(`${rowSelector(0)} .o_handle_cell`).dragAndDrop(rowSelector(1));
    expect(":iframe .s_share a:first-of-type").toHaveClass("s_share_twitter");
    await contains(".o_we_table_wrapper tr:nth-of-type(1) .o-checkbox input").click();
    expect(":iframe .s_share .s_share_twitter.d-none").toHaveCount(1);
});

test("Social Media snippets have title attribute", async () => {
    onRpc("/website/get_suggested_links", () => ({ matching_pages: [], others: [] }));
    await setupSocialMediaSnippet();

    await click(":iframe h4");

    await animationFrame();
    expect(":iframe a[href='https://www.facebook.com/your-page']").toHaveAttribute(
        "title",
        "facebook.com/your-page"
    );

    await contains("button[data-action-id='addSocialMediaLink']").click();
    await contains("tr:last-child input[type=text]").edit("ftp://localhost/test");
    await contains("button[data-action-id='addSocialMediaLink']").click();
    expect(":iframe a[href='ftp://localhost/test']").toHaveAttribute(
        "title",
        "ftp://localhost/test"
    );

    await contains("tr:last-child input[type=text]").edit("http://unsecuresite.com");
    await contains("button[data-action-id='addSocialMediaLink']").click();
    expect(":iframe a[href='http://unsecuresite.com']").toHaveAttribute(
        "title",
        "http://unsecuresite.com"
    );
});

const newLinkInput = "tr:nth-child(9) input[type=text]";

test("editing a link URL sets its icon, class and label", async () => {
    onRpc("/website/get_suggested_links", () => ({ matching_pages: [], others: [] }));
    await setupSocialMediaSnippet();
    await click(":iframe h4");
    await animationFrame();
    await contains("button[data-action-id='addSocialMediaLink']").click();
    await waitFor(newLinkInput);

    const lastLink = ":iframe .s_social_media > a:last-of-type";
    const editLastLink = async (url, { name, label, icon }) => {
        await contains(newLinkInput).edit(url, { confirm: "blur" });
        await waitFor(`${lastLink}[href='${url}']`, {
            message: `The link URL should be set to ${url}.`,
        });
        expect(lastLink).toHaveAttribute("aria-label", label);
        expect(`${lastLink} i`).toHaveAttribute("data-icon", icon);
        if (name) {
            expect(lastLink).toHaveClass(`s_social_media_${name}`);
        }
        expect(`${lastLink}[class*='s_social_media_']`).toHaveCount(name ? 1 : 0);
    };

    await editLastLink("https://youtu.be/y7TlnAv6cto", {
        name: "youtube",
        label: "YouTube",
        icon: "oi_youtube-play",
    });
    await editLastLink("https://instagr.am/odoo.official/", {
        name: "instagram",
        label: "Instagram",
        icon: "oi_instagram",
    });
    await editLastLink("https://www.paypal.com/abc", {
        name: "paypal",
        label: "PayPal",
        icon: "oi_paypal",
    });
    await editLastLink("https://whatever.it/1EdSw9X", { label: "whatever", icon: "edit" });
});

function mockMediaDialogImages() {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 10,
            name: "img1.jpeg",
            mimetype: "image/jpeg",
            description: false,
            checksum: "fed1943c3afc3fc06513cb0bd47efe33ee093fb5",
            url: false,
            type: "binary",
            res_id: 0,
            res_model: "ir.ui.view",
            public: true,
            access_token: false,
            image_src: "/web/image/10-fed1943c/img1.jpeg",
            image_width: 1920,
            image_height: 1280,
            original_id: false,
        },
    ]);
    onRpc("/html_editor/get_image_info", () => ({}));
    onRpc("/website/get_suggested_links", () => ({ matching_pages: [], others: [] }));
}

const firstLink = ":iframe .s_social_media > a:first-of-type";
const mediaDialogTab = (name) =>
    `.o_select_media_dialog .o_notebook_headers .nav-item button:contains('${name}')`;

test("replacing a link icon by an image", async () => {
    mockMediaDialogImages();
    await setupSocialMediaSnippet({}, { loadIframeBundles: true });

    await contains(`${firstLink} i`).dblclick();
    await contains(mediaDialogTab("Images")).click();
    await contains(".o_select_media_dialog .o_existing_attachment_cell .o_button_area").click();
    await waitFor(`${firstLink} img`);
    expect(`${firstLink} i`).toHaveCount(0);

    await click(":iframe #wrap");
    await animationFrame();
    await click(`${firstLink} img`);
    await contains(
        "[data-container-title='Social Media'] button[data-action-id='addSocialMediaLink']"
    ).click();
    await waitFor(newLinkInput);
    const lastLink = ":iframe .s_social_media > a:last-of-type";
    expect(`${lastLink}[href='https://www.example.com'] img`).toHaveCount(1);

    await contains(newLinkInput).edit("https://google.com", { confirm: "blur" });
    await waitFor(`${lastLink}.s_social_media_google[href='https://google.com']`);
    expect(`${lastLink} img`).toHaveCount(1);
    expect(`${lastLink} i`).toHaveCount(0);
});

test("the media dialog of a link icon only proposes images and icons", async () => {
    mockMediaDialogImages();
    await setupSocialMediaSnippet({}, { loadIframeBundles: true });

    await contains(`${firstLink} i`).dblclick();
    expect(".o_select_media_dialog .o_notebook_headers .nav-item").toHaveCount(2);
    expect(mediaDialogTab("Images")).toHaveCount(1);
    expect(mediaDialogTab("Icons")).toHaveCount(1);
});
