import { InvisibleElementsPanel } from "@html_builder/sidebar/invisible_elements_panel";
import {
    addBuilderOption,
    getSnippetStructure,
    waitForEndOfOperation,
} from "@html_builder/../tests/helpers";
import { unformat } from "@html_editor/../tests/_helpers/format";
import { describe, expect, test } from "@odoo/hoot";
import { click, queryAllTexts, queryFirst, queryOne, waitFor } from "@odoo/hoot-dom";
import { xml } from "@odoo/owl";
import { contains } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import {
    addDropZoneSelector,
    defineWebsiteModels,
    invisibleEl,
    setupWebsiteBuilder,
    toggleMobilePreview,
    waitForSnippetDialog,
} from "./website_helpers";

defineWebsiteModels();

test("click on invisible elements in the invisible elements tab (check eye icon)", async () => {
    await setupWebsiteBuilder(`${invisibleEl}`);
    expect(queryOne(".o_we_invisible_el_panel .o_we_invisible_entry")).toHaveText(
        "Invisible Element\n(Click to show)"
    );
    expect(queryOne(".o_we_invisible_el_panel .o_we_invisible_entry i")).toHaveAttribute(
        "data-icon",
        "visibility_off"
    );
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect(queryOne(".o_we_invisible_el_panel .o_we_invisible_entry i")).toHaveAttribute(
        "data-icon",
        "visibility"
    );
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect(queryOne(".o_we_invisible_el_panel .o_we_invisible_entry i")).toHaveAttribute(
        "data-icon",
        "visibility_off"
    );
});

test("click on invisible elements in the invisible elements tab (check sidebar tab)", async () => {
    addBuilderOption({
        selector: ".s_test",
        template: xml`<BuilderButton classAction="'my-custom-class'"/>`,
    });
    await setupWebsiteBuilder(
        '<div class="s_test d-lg-none o_snippet_desktop_invisible" data-invisible="1">a</div>'
    );
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect("button:contains('Style')").toHaveClass("active");
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect("button:contains('Blocks')").toHaveClass("active");
});

test("Add an element on the invisible elements tab", async () => {
    const snippetsDescription = [
        {
            name: "Test",
            groupName: "a",
            content: unformat(
                `<div class="s_popup_test o_snippet_invisible" data-snippet="s_popup_test">
                    <div class="test_a">Hello</div>
                </div>`
            ),
        },
    ];

    addDropZoneSelector({
        selector: "*",
        dropNear: "section",
    });
    await setupWebsiteBuilder(`${invisibleEl} <section><p>Text</p></section>`, {
        snippets: {
            snippet_groups: [
                '<div name="A" data-oe-snippet-id="123" data-o-snippet-group="a"><section data-snippet="s_snippet_group"></section></div>',
            ],
            snippet_structure: snippetsDescription.map((snippetDesc) =>
                getSnippetStructure(snippetDesc)
            ),
        },
    });
    await click(
        queryFirst(
            ".o_hb_snippets_menu #snippet_groups .o_snippet_thumbnail .o_snippet_thumbnail_area"
        )
    );
    await waitForSnippetDialog();
    await contains(
        ".o_add_snippet_dialog .o_add_snippet_iframe:iframe .o_snippet_preview_wrap"
    ).click();
    await waitForEndOfOperation();
    expect(
        ".o_we_invisible_el_panel .o_we_invisible_entry:contains('Test') [data-icon='visibility']"
    ).toHaveCount(1);
    expect(
        ".o_we_invisible_el_panel .o_we_invisible_entry:contains('Invisible Element') [data-icon='visibility_off']"
    ).toHaveCount(1);
});

test("mobile and desktop invisible elements panel", async () => {
    await setupWebsiteBuilder(`
        <div class="o_snippet_invisible" data-test-builder-name="Popup1"></div>
        <div class="o_snippet_mobile_invisible" data-test-builder-name="Popup2"></div>
        <div class="o_snippet_desktop_invisible" data-test-builder-name="Popup3"></div>
    `);
    expect(queryAllTexts(".o_we_invisible_el_panel .o_we_invisible_entry")).toEqual([
        "Popup1\n(Click to hide)",
        "Popup3\n(Click to show)",
    ]);
    await toggleMobilePreview();
    expect(queryAllTexts(".o_we_invisible_el_panel .o_we_invisible_entry")).toEqual([
        "Popup1\n(Click to hide)",
        "Popup2\n(Click to show)",
    ]);
});

test("mobile and desktop option container", async () => {
    await setupWebsiteBuilder(`
        <section class="o_snippet_desktop_invisible"></section>
    `);
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect(".o_hb_options_container").toBeVisible();
    await toggleMobilePreview();
    expect(".o_hb_options_container").toBeVisible();
    await toggleMobilePreview();
    expect(".o_hb_options_container").not.toHaveCount();
});

test("desktop option undo/redo after override", async () => {
    const builder = await setupWebsiteBuilder(`
        <section>test</section>
    `);
    await contains(":iframe section").click();

    // Toggle device visibility (apply no_desktop visibility):
    // 1. clean: remove `o_snippet_override_invisible`
    // 2. apply: add `o_snippet_desktop_invisible`
    // Result: add `o_snippet_desktop_invisible`.
    await contains(
        "[data-action-id='toggleDeviceVisibility'][data-action-param='no_desktop']"
    ).click();
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").toHaveClass("o_snippet_desktop_invisible");

    // Toggle target visibility (toggle website visibility) -> add `o_snippet_override_invisible`.
    await contains(".o_we_invisible_entry [data-icon='visibility_off']").click();
    expect(":iframe section").toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").toHaveClass("o_snippet_desktop_invisible");

    // Undo:
    // 2. revert committed mutations: remove `o_snippet_desktop_invisible`
    // 3. revert "apply toggle device visibility": remove `o_snippet_override_invisible`
    // 4. revert "clean toggle device visibility": do nothing
    // Result: remove `o_snippet_desktop_invisible` + remove `o_snippet_override_invisible`.
    builder.getEditor().shared.history.undo();
    await builder.waitSidebarUpdated();
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").not.toHaveClass("o_snippet_desktop_invisible");

    // Redo:
    // 1. re-apply committed mutations: add `o_snippet_desktop_invisible`
    // 2. re-apply "clean toggle device visibility": remove `o_snippet_override_invisible`
    // 3. re-apply "apply toggle device visibility": do nothing
    // Result: add `o_snippet_desktop_invisible`
    builder.getEditor().shared.history.redo();
    await builder.waitSidebarUpdated();
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").toHaveClass("o_snippet_desktop_invisible");

    // Toggle target visibility (toggle website visibility) -> remove `o_snippet_override_invisible`.
    await contains(".o_we_invisible_entry [data-icon='visibility']").click();
    // Toggle target visibility (toggle website visibility) -> add `o_snippet_override_invisible`.
    await contains(".o_we_invisible_entry [data-icon='visibility_off']").click();
    expect(":iframe section").toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").toHaveClass("o_snippet_desktop_invisible");

    // Toggle device visibility (apply no_desktop visibility)
    // -> clean: remove `o_snippet_desktop_invisible` + remove `o_snippet_override_invisible`.
    await contains(
        "[data-action-id='toggleDeviceVisibility'][data-action-param='no_desktop']"
    ).click();
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").not.toHaveClass("o_snippet_desktop_invisible");

    // Undo:
    // 1. revert committed mutations -> add `o_snippet_desktop_invisible`
    // 2. revert "clean toggle device visibility": do nothing
    // Result: add `o_snippet_desktop_invisible`.
    builder.getEditor().shared.history.undo();
    await builder.waitSidebarUpdated();
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
    expect(":iframe section").toHaveClass("o_snippet_desktop_invisible");

    // Redo:
    // 1. re-apply committed mutations -> remove `o_snippet_desktop_invisible`
    // 2. re-apply "clean toggle device visibility": remove `o_snippet_override_invisible`
    // Result: remove `o_snippet_desktop_invisible` + remove `o_snippet_override_invisible`.
    builder.getEditor().shared.history.redo();
    await builder.waitSidebarUpdated();
    expect(":iframe section").not.toHaveClass("o_snippet_desktop_invisible");
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
});

test("keep the option container of a visible snippet even if there are hidden snippet on the page", async () => {
    await setupWebsiteBuilder(`
        <section id="my_el">
            <p>TEST</p>
        </section>
        <section class="o_snippet_mobile_invisible"></section>
    `);
    await contains(":iframe #my_el").click();
    expect(".o_hb_options_container").toBeVisible();
    await toggleMobilePreview();
    expect(".o_hb_options_container").toBeVisible();
});

test("invisible elements efficiency", async () => {
    patch(InvisibleElementsPanel.prototype, {
        updateInvisibleElementsPanel(invisibleEls) {
            if (invisibleEls.length) {
                expect.step("update invisible panel");
            }
            return super.updateInvisibleElementsPanel(...arguments);
        },
    });
    await setupWebsiteBuilder(`
        <div class="o_snippet_invisible" data-test-builder-name="Popup1"></div>
        <div class="o_snippet_mobile_invisible" data-test-builder-name="Popup2"></div>
        <div class="o_snippet_desktop_invisible" data-test-builder-name="Popup3"></div>
    `);
    expect.verifySteps(["update invisible panel"]);
    await toggleMobilePreview();
    expect.verifySteps(["update invisible panel"]);
});

describe("drop invisible elements", () => {
    addDropZoneSelector({ selector: "*", dropNear: "section" });
    const snippetMobileInvisible = `
        <section class="s_mobile_test o_snippet_mobile_invisible d-none d-lg-block" data-snippet="s_mobile_test" data-test-builder-name="Test mobile">
            <p>Hello Desktop</p>
        </section>`;
    const snippetDesktopInvisible = `
        <section class="s_desktop_test o_snippet_desktop_invisible d-lg-none" data-snippet="s_desktop_test" data-test-builder-name="Test desktop">
            <p>Hello Mobile</p>
        </section>`;
    const snippetInnerDesktopInvisible = `
        <section class="s_desktop_test" data-snippet="s_desktop_test" data-test-builder-name="Test desktop">
            <p>Hello All</p>
            <section class="o_snippet_desktop_invisible d-lg-none">
                <p>Hello Mobile</p>
            </section>
        </section>`;
    const snippetConditionalInvisible = `
        <section class="s_conditional_test o_conditional_hidden" data-visibility="conditional" data-snippet="s_conditional_test" data-test-builder-name="Test conditional">
            <p>Hello All</p>
            <section class="o_conditional_hidden" data-visibility="conditional" data-snippet="s_inner_conditional_test">
                <p>Hello Sometimes</p>
            </section>
        </section>`;
    const snippetDesktopAndConditionalInvisible = `
        <section class="s_desktop_and_conditional_test o_snippet_desktop_invisible d-lg-none o_conditional_hidden" data-visibility="conditional" data-snippet="s_desktop_and_conditional_test" data-test-builder-name="Test desktop and conditional">
            <p>Hello Mobile Sometimes</p>
        </section>`;

    function getSnippetInfos(snippet) {
        return {
            snippet_groups: [
                '<div name="A" data-oe-snippet-id="123" data-o-snippet-group="a"><section data-snippet="s_snippet_group"></section></div>',
                '<div name="Custom" data-oe-snippet-id="123" data-o-snippet-group="custom"><section data-snippet="s_snippet_group"></section></div>',
            ],
            snippet_structure: [
                getSnippetStructure({
                    name: "Test",
                    groupName: "a",
                    content: unformat(snippet),
                }),
            ],
            snippet_custom: [
                getSnippetStructure({
                    name: "Custom Test",
                    groupName: "custom",
                    content: unformat(snippet),
                }),
            ],
        };
    }

    describe("snippets shown with invisible elements in snippet dialog", () => {
        test("elements with o_conditional_hidden are visible", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetConditionalInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=a] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            expect(
                ".o_add_snippet_dialog :iframe .s_conditional_test p:contains(Sometimes)"
            ).toBeVisible();
        });

        test("snippets which are desktop invisible are visible", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetDesktopInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=a] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            expect(
                ".o_add_snippet_dialog :iframe .s_desktop_test p:contains(Hello Mobile)"
            ).toBeVisible();
        });

        test("elements which are desktop invisible inside a snippet are invisible", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetInnerDesktopInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=a] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            expect(
                ".o_add_snippet_dialog :iframe .s_desktop_test p:contains(Mobile)"
            ).not.toBeVisible();
        });
    });

    describe("invisible snippets have an indicator in snippet dialog telling they are invisible", () => {
        test("mobile invisible snippet", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetMobileInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=custom] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            await waitFor(".o_add_snippet_dialog :iframe .o_custom_snippet_edit");
            expect(
                ".o_add_snippet_dialog :iframe .o_custom_snippet_edit .o_prefix_mobile_invisible"
            ).toHaveCount(1);
        });

        test("desktop invisible snippet", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetDesktopInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=custom] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            await waitFor(".o_add_snippet_dialog :iframe .o_custom_snippet_edit");
            expect(
                ".o_add_snippet_dialog :iframe .o_custom_snippet_edit .o_prefix_desktop_invisible"
            ).toHaveCount(1);
        });

        test("conditionally visible snippet", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetConditionalInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=custom] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            await waitFor(".o_add_snippet_dialog :iframe .o_custom_snippet_edit");
            expect(
                ".o_add_snippet_dialog :iframe .o_custom_snippet_edit .o_prefix_conditional"
            ).toHaveCount(1);
        });

        test("both desktop invisible and conditionally visible snippet", async () => {
            await setupWebsiteBuilder(`<section>test</section>`, {
                snippets: getSnippetInfos(snippetDesktopAndConditionalInvisible),
            });
            await contains(
                ".o_hb_snippets_menu #snippet_groups div[data-snippet-group=custom] .o_snippet_thumbnail .o_snippet_thumbnail_area"
            ).click();
            await waitForSnippetDialog();
            await waitFor(".o_add_snippet_dialog :iframe .o_custom_snippet_edit");
            expect(
                ".o_add_snippet_dialog :iframe .o_custom_snippet_edit .o_prefix_conditional"
            ).toHaveCount(1);
            expect(
                ".o_add_snippet_dialog :iframe .o_custom_snippet_edit .o_prefix_desktop_invisible"
            ).toHaveCount(1);
        });
    });
});
