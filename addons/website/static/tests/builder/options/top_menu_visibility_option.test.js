import { redo, undo } from "@html_editor/../tests/_helpers/user_actions";
import { describe, expect, test } from "@odoo/hoot";
import { queryOne, waitFor } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { Builder } from "@html_builder/builder";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("TopMenuVisibility option should appear without overTheContent", async () => {
    await setupWebsiteBuilder("", {
        openEditor: true,
        beforeWrapwrapContent: `<input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">`,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header">
                    Menu Content
            </header>`,
    });
    await contains(":iframe #wrapwrap > header").click();
    await waitFor("[data-label='Header Position']");
    expect("[data-label='Header Position']").toBeVisible();
    await contains("[data-label='Header Position'] .dropdown").click();
    expect(".o-overlay-container [data-action-value='overTheContent']").not.toHaveCount();
});

test("TopMenuVisibility option should appear with overTheContent", async () => {
    await setupWebsiteBuilder("", {
        openEditor: true,
        beforeWrapwrapContent: `
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_overlay">`,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header">
                    Menu Content
            </header>`,
    });
    await contains(":iframe #wrapwrap > header").click();
    await waitFor("[data-label='Header Position']");
    expect("[data-label='Header Position']").toBeVisible();
    await contains("[data-label='Header Position'] .dropdown").click();
    expect(".o-overlay-container [data-action-value='overTheContent']").toBeVisible();
});

test("page is not customisable, TopMenuVisibility option should not appear", async () => {
    await setupWebsiteBuilder("", {
        openEditor: true,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header">
                    Menu Content
            </header>`,
    });
    await contains(":iframe #wrapwrap > header").click();
    expect("[data-label='Header Position']").not.toHaveCount();
});

test("undo overTheContent visibility", async () => {
    const { getEditor } = await setupWebsiteBuilder("", {
        openEditor: true,
        beforeWrapwrapContent: `
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_overlay">`,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header" class="">
                    Menu Content
            </header>`,
    });
    const editor = getEditor();
    await contains(":iframe #wrapwrap > header").click();
    const precedentWrapwrap = queryOne(":iframe #wrapwrap").outerHTML;
    await contains("[data-label='Header Position'] .dropdown").click();
    await contains(".o-overlay-container [data-action-value='overTheContent']").click();
    undo(editor);
    redo(editor);
    undo(editor);
    const modifiedWrapwrap = queryOne(":iframe #wrapwrap");
    expect(modifiedWrapwrap).toHaveOuterHTML(precedentWrapwrap);
});

test("undo and comeback to a custom overTheContent color", async () => {
    const { getEditor } = await setupWebsiteBuilder("", {
        openEditor: true,
        beforeWrapwrapContent: `
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_overlay">
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_color">`,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header" class="">
                    Menu Content
            </header>`,
    });
    const editor = getEditor();
    await contains(":iframe #wrapwrap > header").click();
    await contains("[data-label='Header Position'] .dropdown").click();
    await contains(".o-overlay-container [data-action-value='overTheContent']").click();
    await contains(
        "[data-label='Header Position'] ~ [data-label='Background'].o_hb_row_sublevel_1 .o_we_color_preview"
    ).click();
    await contains("[data-color='600']").click();
    const precedentWrapwrap = queryOne(":iframe #wrapwrap").outerHTML;
    await contains("[data-label='Header Position'] .dropdown").click();
    await contains(".o-overlay-container [data-action-value='regular']").click();
    undo(editor);
    redo(editor);
    undo(editor);
    const modifiedWrapwrap = queryOne(":iframe #wrapwrap");
    expect(modifiedWrapwrap).toHaveOuterHTML(precedentWrapwrap);
});

test("undo hidden and come back to regular", async () => {
    const { getEditor } = await setupWebsiteBuilder("", {
        openEditor: true,
        beforeWrapwrapContent: `
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">`,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header">
                    Menu Content
            </header>`,
    });
    const editor = getEditor();
    await contains(":iframe #wrapwrap > header").click();
    const precedentWrapwrap = queryOne(":iframe #wrapwrap").outerHTML;
    await contains("[data-label='Header Position'] .dropdown").click();
    await contains(".o-overlay-container [data-action-value='hidden']").click();
    undo(editor);
    const modifiedWrapwrap = queryOne(":iframe #wrapwrap");
    expect(modifiedWrapwrap).toHaveOuterHTML(precedentWrapwrap);
});

test("regular -> hidden -> regular", async () => {
    await setupWebsiteBuilder("", {
        openEditor: true,
        beforeWrapwrapContent: `
            <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">`,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header" class="">
                    Menu Content
            </header>`,
    });
    await contains(":iframe #wrapwrap > header").click();
    const precedentWrapwrap = queryOne(":iframe #wrapwrap").outerHTML;
    await contains("[data-label='Header Position'] .dropdown").click();
    await contains(".o-overlay-container [data-action-value='hidden']").click();
    await contains(":iframe #wrapwrap > header").click();
    await contains("[data-label='Header Position'] .dropdown").click();
    await contains(".o-overlay-container [data-action-value='regular']").click();
    const modifiedWrapwrap = queryOne(":iframe #wrapwrap");
    expect(modifiedWrapwrap).toHaveOuterHTML(precedentWrapwrap);
});

test("'Show Disclaimer' option should toggle dislaimer template", async () => {
    await setupWebsiteBuilder("", {
        openEditor: true,
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header">
                Menu content
            </header>`,
    });
    onRpc("/website/theme_customize_data", async (request) => {
        const { params } = await request.json();
        expect.step("theme_customize_data");
        expect(params.enable).toEqual(["website.option_header_disclaimer"]);
        expect(params.disable).toEqual([]);
    });
    await contains(":iframe #wrapwrap > header").click();
    await waitFor("[data-label='Show Disclaimer']");
    expect("[data-label='Show Disclaimer']").toBeVisible();
    await contains("[data-label='Show Disclaimer'] input").click();
    expect.verifySteps(["theme_customize_data"]);
});

describe("save header page options", () => {
    const headerPageOptions = `
        <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_visible">
        <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_overlay">
        <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_color">
        <input type="hidden" class="o_page_option_data" autocomplete="off" name="header_text_color">`;

    function setupSavedHeader({ headerAttributes = "", expectedValues }) {
        patch(Builder.prototype, {
            setup() {
                super.setup();
                const metadata = useService("website").currentWebsite.metadata;
                metadata.mainObject = { model: "fake.test-model", id: 4 };
            },
        });
        onRpc("fake.test-model", "write", ({ args: [, values] }) => {
            for (const value of expectedValues) {
                expect(values).toInclude(value);
            }
            expect.step("write");
            return true;
        });
        return setupWebsiteBuilder("", {
            openEditor: true,
            beforeWrapwrapContent: headerPageOptions,
            headerContent: `
                <header id="top" data-anchor="true" data-name="Header" ${headerAttributes}>
                    Menu Content
                </header>`,
        });
    }

    async function save() {
        await contains(".o_hb_snippets_top_actions button:contains(Save)").click();
        expect.verifySteps(["write"]);
    }

    test("background color of a header over the content is saved", async () => {
        await setupSavedHeader({ expectedValues: [["header_color", "bg-600"]] });
        await contains(":iframe #wrapwrap > header").click();
        await contains("[data-label='Header Position'] .dropdown").click();
        await contains(".o-overlay-container [data-action-value='overTheContent']").click();
        await contains(
            "[data-label='Header Position'] ~ [data-label='Background'].o_hb_row_sublevel_1 .o_we_color_preview"
        ).click();
        await contains(".popover [data-color='600']").click();
        await save();
    });

    test("hidden header is saved", async () => {
        await setupSavedHeader({
            expectedValues: [
                ["header_visible", false],
                ["header_overlay", false],
            ],
        });
        await contains(":iframe #wrapwrap > header").click();
        await contains("[data-label='Header Position'] .dropdown").click();
        await contains(".o-overlay-container [data-action-value='hidden']").click();
        await save();
    });

    test("header shown from the invisible elements panel is saved as visible", async () => {
        await setupSavedHeader({
            headerAttributes: `class="d-none o_snippet_invisible" data-invisible="1"`,
            expectedValues: [["header_visible", true]],
        });
        await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
        await save();
    });
});
