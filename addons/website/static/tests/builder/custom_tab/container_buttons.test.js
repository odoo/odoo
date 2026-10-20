import { expect, test } from "@odoo/hoot";
import { xml } from "@odoo/owl";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    addPlugin,
    addActionOption,
    waitForSnippetDialog,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";
import {
    addBuilderOption,
    dummyBase64Img,
    getInnerContent,
    getSnippetStructure,
    getSnippetView,
} from "@html_builder/../tests/helpers";
import { undo } from "@html_editor/../tests/_helpers/user_actions";
import { Plugin } from "@html_editor/plugin";
import { BuilderAction } from "@html_builder/core/builder_action";
import { animationFrame, tick, click } from "@odoo/hoot-dom";
import { patch } from "@web/core/utils/patch";
import { contains, onRpc } from "@web/../tests/web_test_helpers";

defineWebsiteModels();

const dummySnippet = `
    <section data-test-builder-name="Dummy Section" data-snippet="s_dummy">
        <div class="container">
            <div class="row">
                <div class="col-lg-7">
                    <p>TEST</p>
                    <p><a class="btn">BUTTON</a></p>
                    <img src="${dummyBase64Img}"/>
                </div>
                <div class="col-lg-5">
                    <p>TEST</p>
                </div>
            </div>
        </div>
    </section>
`;

test("Use the sidebar 'remove' buttons", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(dummySnippet);

    const removeSectionSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Dummy Section') button.oe_snippet_remove";
    const removeColumnSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Column') button.oe_snippet_remove";
    const removeImageSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Image') button.oe_snippet_remove";

    await contains(":iframe .col-lg-7 img").click();
    await waitSidebarUpdated();
    expect(removeSectionSelector).toHaveCount(1);
    expect(removeColumnSelector).toHaveCount(1);
    expect(removeImageSelector).toHaveCount(1);

    await contains(removeImageSelector).click();
    expect(":iframe .col-lg-7 img").toHaveCount(0);
    await contains(removeColumnSelector).click();
    expect(":iframe .col-lg-7").toHaveCount(0);
    await contains(removeSectionSelector).click();
    expect(":iframe section").toHaveCount(0);
});

test("Use the sidebar 'clone' buttons", async () => {
    await setupWebsiteBuilder(dummySnippet);

    const cloneSectionSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Dummy Section') button.oe_snippet_clone";
    const cloneColumnSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Column') button.oe_snippet_clone";

    await contains(":iframe .col-lg-7").click();
    await animationFrame();
    expect(cloneSectionSelector).toHaveCount(1);
    expect(cloneColumnSelector).toHaveCount(1);

    await contains(cloneColumnSelector).click();
    expect(":iframe .col-lg-7").toHaveCount(2);
    await contains(cloneSectionSelector).click();
    expect(":iframe section").toHaveCount(2);
    expect(":iframe .col-lg-7").toHaveCount(4);
    expect(":iframe .col-lg-5").toHaveCount(2);
});

test("Use the sidebar 'save snippet' buttons", async () => {
    addBuilderOption({
        selector: "a.btn",
        template: xml`<BuilderButton classAction="'dummy-class'"/>`,
    });
    const structureSnippetDesc = {
        name: "Dummy Section",
        groupName: "a",
        content: `
        <section data-snippet="s_dummy">
            <div class="container">
                <div class="row">
                    <div class="col-lg-7">
                        <p>TEST</p>
                    </div>
                </div>
            </div>
        </section>
        `,
        keywords: ["dummy"],
    };
    const innerContentDesc = {
        name: "Button",
        content: `<a data-snippet="s_button" class="btn o_snippet_drop_in_only" href="/contactus">Button</a></div>`,
    };
    const snippets = {
        snippet_groups: [
            '<div name="A" data-oe-snippet-id="123" data-o-snippet-group="a"><section data-snippet="s_snippet_group"></section></div>',
            '<div name="Custom" data-oe-snippet-id="123" data-o-snippet-group="custom"><section data-snippet="s_snippet_group"></section></div>',
        ],
        snippet_structure: [getSnippetStructure(structureSnippetDesc)],
        snippet_content: [getInnerContent(innerContentDesc)],
        snippet_custom: [],
    };
    await setupWebsiteBuilder(dummySnippet, { snippets });

    onRpc("ir.ui.view", "save_snippet", ({ kwargs }) => {
        let { name, arch, snippet_key, thumbnail_url } = kwargs;
        // Add `data-snippet` if it is missing.
        if (!arch.includes("data-snippet")) {
            const spaceIndex = arch.indexOf(" ") + 1;
            arch =
                arch.slice(0, spaceIndex) +
                `data-snippet="${snippet_key}" ` +
                arch.slice(spaceIndex);
        }
        const customSnippet = `<div name="${name}" data-oe-type="snippet" data-oe-snippet-id="789" data-o-image-preview="" data-oe-thumbnail="${thumbnail_url}" data-oe-keywords="">${arch}</div>`;
        snippets.snippet_custom.push(customSnippet);
        return name;
    });
    onRpc("ir.ui.view", "render_public_asset", (args) => getSnippetView(snippets));

    const saveSectionSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Dummy Section') button.oe_snippet_save";
    const saveColumnSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Column') button.oe_snippet_save";
    const saveButtonSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Button') button.oe_snippet_save";

    // Check that there is no custom section.
    const customGroupSelector =
        ".o_hb_snippets_menu #snippet_groups .o_snippet[data-snippet-group='custom'] .o_snippet_thumbnail_area";
    expect(".o_hb_snippets_menu div:contains('Custom Inner Content')").toHaveCount(0);
    expect(customGroupSelector).toHaveCount(0);

    await contains(":iframe .btn").click();
    await animationFrame();
    expect(saveSectionSelector).toHaveCount(1);
    expect(saveColumnSelector).toHaveCount(0);
    expect(saveButtonSelector).toHaveCount(1);

    // Save the snippets.
    await contains(saveButtonSelector).click();
    expect(".o_notification_manager .o_notification_content").toHaveCount(1);
    await contains(".o_notification_manager .o_notification_close").click();

    await contains(saveSectionSelector).click();
    expect(".o_notification_manager .o_notification_content").toHaveCount(1);

    // Check that the custom sections appeared.
    await contains(
        ".o_website_builder_sidebar .o_hb_snippets_tabs button:contains(Blocks)"
    ).click();
    expect(
        ".o_hb_snippets_menu div:contains('Custom Inner Content') div[name='Custom Button']"
    ).toHaveCount(1);
    expect(customGroupSelector).toHaveCount(1);
    await contains(customGroupSelector).click();
    await waitForSnippetDialog();
    expect(
        ".o_add_snippet_dialog .o_add_snippet_iframe:iframe span:not(.visually-hidden):contains('Custom Dummy Section')"
    ).toHaveCount(1);
});

test("Saved custom snippets drop root unremovable and unmovable classes", async () => {
    const snippets = {
        snippet_groups: [
            '<div name="Custom" data-o-snippet-group="custom"><section data-snippet="s_snippet_group"></section></div>',
        ],
        snippet_structure: [
            getSnippetStructure({
                name: "Dummy Section",
                groupName: "custom",
                content: `
                    <section data-snippet="s_dummy">
                        <div class="container">
                            <div>Content</div>
                        </div>
                    </section>
                `,
            }),
        ],
        snippet_custom: [],
    };
    await setupWebsiteBuilder(
        `
        <section
            class="oe_unremovable oe_unmovable"
            data-test-builder-name="Dummy Section"
            data-snippet="s_dummy"
        >
            <div class="container">
                <div>Content</div>
            </div>
        </section>
    `,
        { snippets }
    );

    onRpc("ir.ui.view", "save_snippet", ({ kwargs }) => {
        expect.step("save snippet");
        const snippetEl = new DOMParser().parseFromString(kwargs.arch, "text/html").body
            .firstElementChild;
        expect(snippetEl).not.toHaveClass("oe_unremovable");
        expect(snippetEl).not.toHaveClass("oe_unmovable");
        return kwargs.name;
    });

    await contains(":iframe section[data-snippet='s_dummy']").click();
    await animationFrame();
    await contains(".oe_snippet_save").click();
    expect.verifySteps(["save snippet"]);
});

test("Use the sidebar 'create anchor' buttons", async () => {
    const websiteContent = `
        <section class="first" data-test-builder-name="Dummy Section" data-snippet="s_dummy">
            <h1>Anchor test</h1>
        </section>
        <section class="second" data-test-builder-name="Dummy Section" data-snippet="s_dummy">
            <p>test<p>
        </section>
        <section class="third" data-test-builder-name="Dummy Section" data-snippet="s_dummy">
            <p>test<p>
        </section>
        <section class="fourth">
            <p>test<p>
            <div class="row">
                <div>column</div>
            </div>
        </section>
        <section class="fifth carousel">
            <p>test<p>
            <div class="row">
                <div>column</div>
            </div>
        </section>
        <section class="sixth">
            <p>test<p>
            <div class="s_card">card</div>
        </section>
    `;
    await setupWebsiteBuilder(websiteContent);
    // The toast only confirms the copy, so the created link is checked on the
    // clipboard itself.
    let copiedLinks;
    patch(navigator.clipboard, {
        async writeText(text) {
            copiedLinks = text;
        },
    });
    const anchorSelector =
        ".o_customize_tab .o_hb_options_container > div:contains('Dummy Section') button.oe_snippet_anchor";
    const notificationContentSelector = ".o_notification_manager .o_notification_content";
    const notificationCloseSelector = ".o_notification_manager .o_notification_close";
    const notificationEditSelector = ".o_notification_manager .o_notification_buttons button";

    // Section with title should have the title as anchor.
    await contains(":iframe section.first").click();
    await animationFrame();
    expect(anchorSelector).toHaveCount(1);
    await contains(anchorSelector).click();
    expect(notificationContentSelector).toHaveCount(1);
    expect(copiedLinks).toInclude("#Anchor-test");
    await contains(notificationCloseSelector).click();
    expect(":iframe section.first").toHaveAttribute("id", "Anchor-test");
    expect(":iframe section.first").toHaveAttribute("data-anchor", "true");

    // Section without title should have the `data-name` as anchor.
    await contains(":iframe section.second").click();
    await animationFrame();
    await contains(anchorSelector).click();
    await animationFrame();
    expect(copiedLinks).toInclude("#Dummy-Section");
    await contains(notificationCloseSelector).click();
    expect(":iframe section.second").toHaveAttribute("id", "Dummy-Section");

    // Same data-name should be suffixed by a number.
    await contains(":iframe section.third").click();
    await animationFrame();
    await contains(anchorSelector).click();
    expect(copiedLinks).toInclude("#Dummy-Section2");
    expect(":iframe section.third").toHaveAttribute("id", "Dummy-Section2");

    // Edit anchor.
    await contains(notificationEditSelector).click();
    expect(".o_dialog").toHaveCount(1);
    await contains(".o_dialog input").edit("Dummy-Section");
    await contains(".o_dialog button:contains('Save & Copy')").click();
    expect(".o_dialog input").toHaveClass("is-invalid");
    await contains(".o_dialog input").edit("new-anchor-name");
    await contains(".o_dialog button:contains('Save & Copy')").click();
    expect(".o_dialog").toHaveCount(0);
    expect(":iframe section.third").toHaveAttribute("id", "new-anchor-name");

    // Delete anchor
    await contains(anchorSelector).click();
    await contains(notificationEditSelector).click();
    await contains(".o_dialog button:contains('Remove')").click();
    expect(":iframe section.third").not.toHaveAttribute("id");
    expect(":iframe section.third").not.toHaveAttribute("data-anchor");

    // Column without title nor data-name should use the default name for column
    await contains(":iframe section.fourth div.row div").click();
    await animationFrame();
    await contains(
        ".o_customize_tab .o_hb_options_container > div:contains('Column') button.oe_snippet_anchor"
    ).click();
    await animationFrame();
    expect(copiedLinks).toInclude("#Column");
    await contains(notificationCloseSelector).click();
    expect(":iframe section.fourth div.row div").toHaveAttribute("id", "Column");

    // Column in carousel does not allow anchor
    await contains(":iframe section.fifth div.row div").click();
    await animationFrame();
    expect(
        ".o_customize_tab .o_hb_options_container > div:contains('Column') button.oe_snippet_anchor"
    ).toHaveCount(0);

    // Card outside a column also support anchor
    await contains(":iframe section.sixth div").click();
    await animationFrame();
    await contains(
        ".o_customize_tab .o_hb_options_container > div:contains('Card') button.oe_snippet_anchor"
    ).click();
    await animationFrame();
    expect(copiedLinks).toInclude("#Card");
    await contains(notificationCloseSelector).click();
    expect(":iframe section.sixth div").toHaveAttribute("id", "Card");
});

test("Clicking on the select element button in container's header selects the corresponding element", async () => {
    await setupWebsiteBuilder(dummySnippet);

    await contains(":iframe .col-lg-7").click();
    await animationFrame();
    expect(".o_customize_tab .o_hb_options_container").toHaveCount(2);
    expect(".oe_overlay.oe_active").toHaveRect(":iframe .col-lg-7");

    await contains(
        ".o_customize_tab .o_hb_options_container_header:has(span:contains('Dummy Section')) button[title='Select only this block']"
    ).click();
    expect(".o_customize_tab .o_hb_options_container").toHaveCount(1);
    expect(".oe_overlay.oe_active").toHaveRect(":iframe section");
});

test("Show the overlay preview when hovering an options container", async () => {
    await setupWebsiteBuilder(dummySnippet);

    await contains(":iframe .col-lg-7").click();
    expect(".overlay .o_overlay_options:not(.d-none)").toHaveCount(1);
    expect(".oe_overlay").toHaveCount(2);
    expect(".oe_overlay.oe_active").toHaveRect(":iframe .col-lg-7");

    await contains(
        ".o_customize_tab .o_hb_options_container span:contains('Dummy Section')"
    ).hover();
    expect(".overlay .o_overlay_options.d-none").toHaveCount(1);
    expect(".oe_overlay.oe_active.o_overlay_hidden").toHaveCount(1);
    expect(".oe_overlay.o_we_overlay_preview").toHaveRect(":iframe section");

    await contains(".o_customize_tab .o_hb_options_container span:contains('Column')").hover();
    expect(".overlay .o_overlay_options.d-none").toHaveCount(1);
    expect(".oe_overlay.oe_active.o_we_overlay_preview").toHaveCount(1);
    expect(".oe_overlay.o_we_overlay_preview").toHaveRect(":iframe .col-lg-7");

    await contains(":iframe .col-lg-7").hover();
    expect(".overlay .o_overlay_options:not(.d-none)").toHaveCount(1);
    expect(".oe_overlay.o_we_overlay_preview").toHaveCount(0);
    expect(".oe_overlay.oe_active:not(.o_overlay_hidden)").toHaveRect(":iframe .col-lg-7");
});

test("applying option container button should wait for actions in progress", async () => {
    class TestPlugin extends Plugin {
        static id = "test";
        resources = {
            options_container_top_buttons_providers: this.getButtons.bind(this),
        };

        getButtons(target) {
            return [
                {
                    class: "test_button oi",
                    icon: "security",
                    title: "Test",
                    handler: () => {
                        target.classList.add("overlayButton");
                    },
                },
            ];
        }
    }
    addPlugin(TestPlugin);
    const customActionDef = Promise.withResolvers();
    addActionOption({
        customAction: class extends BuilderAction {
            static id = "customAction";
            load() {
                return customActionDef.promise;
            }
            apply({ editingElement }) {
                editingElement.classList.add("customAction");
            }
        },
    });
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderButton action="'customAction'"/>`,
    });

    const { getEditableContent, getEditor } = await setupWebsiteBuilder(`
        <p class="test-options-target">plop</p>
    `);
    const editor = getEditor();
    const editable = getEditableContent();

    await contains(":iframe .test-options-target").click();
    await contains("[data-action-id='customAction']").click();
    expect(editable).toHaveInnerHTML(`<p class="test-options-target">plop</p>`);

    await contains(".test_button").click();
    expect(editable).toHaveInnerHTML(`<p class="test-options-target">plop</p>`);

    customActionDef.resolve();
    await tick();
    expect(editable).toHaveInnerHTML(
        `<p class="test-options-target customAction overlayButton">plop</p>`
    );

    undo(editor);
    expect(editable).toHaveInnerHTML(`<p class="test-options-target customAction">plop</p>`);

    undo(editor);
    expect(editable).toHaveInnerHTML(`<p class="test-options-target">plop</p>`);
});

test("Use the sidebar 'target' button", async () => {
    await setupWebsiteBuilderWithSnippet("s_banner");
    await contains(":iframe h1").click();
    expect(".o_hb_options_container").toHaveCount(2);
    await contains(
        ".o_customize_tab .o_hb_options_container[data-container-title='Banner'] button[title='Select only this block']"
    ).click();
    expect(".o_hb_options_container").toHaveCount(1);
});

test("Custom snippet appears in block and inner content on save and is removed on delete", async () => {
    const mapSnippetDesc = {
        name: "Map",
        groupName: "geo",
        structureContent: `
            <section data-snippet="s_map">
                <div class="o_map">Map</div>
            </section>
        `,
        innerContent: `<div data-snippet="s_map" class="o_snippet_drop_in_only">Map</div>`,
    };

    const snippets = {
        snippet_groups: [
            "<div name='Custom' data-o-snippet-group='custom'><section data-snippet='s_snippet_group'></section></div>",
            "<div name='Geo' data-o-snippet-group='geo'><section data-snippet='s_snippet_group'></section></div>",
        ],
        snippet_structure: [
            getSnippetStructure({
                name: mapSnippetDesc.name,
                groupName: mapSnippetDesc.groupName,
                content: mapSnippetDesc.structureContent,
            }),
        ],
        snippet_content: [
            getInnerContent({
                name: mapSnippetDesc.name,
                content: mapSnippetDesc.innerContent,
            }),
        ],
        snippet_custom: [],
    };

    const snippetWithMap = `
        <section data-snippet="s_map">
            <div class="o_map">Map content</div>
        </section>
    `;

    await setupWebsiteBuilder(snippetWithMap, { snippets });

    onRpc("ir.ui.view", "save_snippet", ({ kwargs }) => {
        expect.step("save snippet");
        const { name, arch } = kwargs;
        const customSnippet = `<div name="${name}">${arch}</div>`;
        snippets.snippet_custom.push(customSnippet);
        return name;
    });
    onRpc("ir.ui.view", "delete_snippet", () => {
        expect.step("delete snippet");
        snippets.snippet_custom.length = 0;
        return true;
    });
    onRpc("ir.ui.view", "render_public_asset", () => getSnippetView(snippets));

    // Save the snippet and check that it appears in the sidebar.
    await contains(":iframe section[data-snippet='s_map']").click();
    await contains(".oe_snippet_save").click();
    expect.verifySteps(["save snippet"]);
    await contains(".o_hb_snippets_tabs button:contains(Blocks)").click();
    expect(
        ".o_hb_snippets_menu div:contains('Custom Inner Content') div[name='Custom Map']"
    ).toHaveCount(1);
    expect(".o_hb_snippets_menu .o_snippet[data-snippet-group='custom']").toHaveCount(1);

    // Delete the custom snippet and check that it is removed from the sidebar.
    await click(
        ".o_hb_snippets_menu #snippet_groups .o_snippet_thumbnail .o_snippet_thumbnail_area"
    );
    await waitForSnippetDialog();
    await contains(
        ".o_add_snippet_dialog .o_add_snippet_iframe:iframe button:has([data-icon='delete'])"
    ).click();
    await contains(".o_dialog .btn:contains('Delete Block')").click();
    expect.verifySteps(["delete snippet"]);
    expect(
        ".o_hb_snippets_menu div:contains('Custom Inner Content') div[name='Custom Map']"
    ).toHaveCount(0);
    expect(".o_hb_snippets_menu .o_snippet[data-snippet-group='custom']").toHaveCount(0);
});
