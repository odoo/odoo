import { expect, test } from "@odoo/hoot";
import { animationFrame, queryOne } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
    toggleMobilePreview,
    styleConditionalInvisible,
    styleDeviceInvisible,
} from "@website/../tests/builder/website_helpers";
import { insertText, undo } from "@html_editor/../tests/_helpers/user_actions";
import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { unfoldAllOptionsGroups } from "@html_builder/../tests/helpers";

defineWebsiteModels();

const websiteContent = `
        <section>
            <div class="container">
                <div class="row">
                    <div class="col-lg-3">
                        <p>TEST</p>
                    </div>
                </div>
            </div>
        </section>
    `;

test("click on 'Show/hide on desktop'", async () => {
    await setupWebsiteBuilder(websiteContent, { styleContent: styleDeviceInvisible });
    await contains(":iframe .col-lg-3").click();

    expect(".o_hb_options_container").toHaveCount(2);
    await contains("button[data-action-id='toggleDeviceVisibility']").click();
    expect(".o_hb_options_container").toHaveCount(1);

    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    await contains("button[data-action-id='toggleDeviceVisibility']").click();
    expect(".o_we_invisible_el_panel").not.toHaveCount();
});

test("show/hide a section", async () => {
    await setupWebsiteBuilderWithSnippet("s_text_image", { styleContent: styleDeviceInvisible });
    await contains(":iframe section").click();
    await contains(
        "[data-action-id='toggleDeviceVisibility'][data-action-param='no_desktop']"
    ).click();
    expect(":iframe section").toHaveClass("d-lg-none o_snippet_desktop_invisible");
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
    expect(".o_we_invisible_entry i").toHaveAttribute("data-icon", "visibility_off");
    await contains(".o_we_invisible_entry").click();
    expect(":iframe section").toHaveClass(
        "d-lg-none o_snippet_desktop_invisible o_snippet_override_invisible"
    );
    expect(".o_we_invisible_entry i").toHaveAttribute("data-icon", "visibility");
});

test("click on 'Hide on Mobile' then on 'Hide on desktop'", async () => {
    await setupWebsiteBuilder(websiteContent, { styleContent: styleDeviceInvisible });
    await contains(":iframe .col-lg-3").click();
    await unfoldAllOptionsGroups();
    await contains(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:last"
    ).click();
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:first"
    ).not.toHaveClass("active");
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:last"
    ).toHaveClass("active");

    await contains(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']"
    ).click();
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    await animationFrame();
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:first"
    ).toHaveClass("active");
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:last"
    ).not.toHaveClass("active");
});

test("click on 'Hide on Desktop' then on 'Hide on Mobile'", async () => {
    await setupWebsiteBuilder(websiteContent, { styleContent: styleDeviceInvisible });
    await contains(":iframe .col-lg-3").click();
    await unfoldAllOptionsGroups();
    await contains(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:first"
    ).click();
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    await animationFrame();
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:first"
    ).toHaveClass("active");
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:last"
    ).not.toHaveClass("active");
    expect(":iframe section").toHaveClass("o_snippet_override_invisible");

    await contains(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:last"
    ).click();
    await animationFrame();
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:first"
    ).not.toHaveClass("active");
    expect(
        "[data-label=Visibility]:first button[data-action-id='toggleDeviceVisibility']:last"
    ).toHaveClass("active");
    expect(":iframe section").not.toHaveClass("o_snippet_override_invisible");
});

test("check invisible element after save", async () => {
    const resultSave = [];
    onRpc("ir.ui.view", "save", ({ args }) => {
        resultSave.push(args[1]);
        return true;
    });
    await setupWebsiteBuilder(websiteContent);
    await contains(":iframe .col-lg-3").click();

    await contains(
        "[data-container-title='Column'] button[data-action-id='toggleDeviceVisibility']"
    ).click();
    expect(":iframe .row").toHaveInnerHTML(`
        <div class="col-lg-3 o_colored_level o_draggable d-lg-none o_snippet_desktop_invisible">
            <p>TEST</p>
        </div>
    `);
    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    await contains(".o_hb_snippets_top_actions button:contains(Save)").click();
    expect(resultSave[0]).toBe(
        `<div id="wrap" class="oe_structure oe_empty" data-oe-model="ir.ui.view" data-oe-id="539" data-oe-field="arch" data-editor-message-default="true" data-editor-message="Drag blocks here">
        <section class="o_colored_level">
            <div class="container">
                <div class="row">
                    <div class="col-lg-3 o_colored_level d-lg-none o_snippet_desktop_invisible">
                        <p>TEST</p>
                    </div>
                </div>
            </div>
        </section>
    </div>`
    );
});

test("click on 'Show/hide on mobile' in mobile view", async () => {
    await setupWebsiteBuilder(websiteContent, { styleContent: styleDeviceInvisible });
    await contains(":iframe .col-lg-3").click();
    await toggleMobilePreview();

    await contains("[data-container-title='Column'] button[title='Hide on Mobile']").click();
    expect(":iframe .col-lg-3").toHaveClass("o_snippet_mobile_invisible");
    expect(".o_we_invisible_entry i").toHaveAttribute("data-icon", "visibility_off");

    await contains("[data-container-title='Block'] button[title='Hide on Mobile']").click();
    expect(".o_hb_snippets_tabs button:contains('Blocks')").toHaveClass("active");
});

test("click on 'Show/hide on mobile' in desktop view", async () => {
    await setupWebsiteBuilder(websiteContent);
    await contains(":iframe .col-lg-3").click();

    await contains("button[data-action-id='toggleDeviceVisibility']:last").click();
    expect("button[data-action-id='toggleDeviceVisibility']:last").toHaveClass("active");
    expect(":iframe .col-lg-3").toHaveClass("o_snippet_mobile_invisible");
});

test("click on 'Show/hide on desktop' in mobile view", async () => {
    await setupWebsiteBuilder(websiteContent);
    await contains(":iframe .col-lg-3").click();
    await toggleMobilePreview();

    await contains(
        "[data-container-title='Column']  button[data-action-id='toggleDeviceVisibility']"
    ).click();
    expect(
        "[data-container-title='Column']  button[data-action-id='toggleDeviceVisibility']:first"
    ).toHaveClass("active");
    expect(":iframe .col-lg-3").toHaveClass("o_snippet_desktop_invisible");
});

test("hide on mobile and toggle mobile view", async () => {
    await setupWebsiteBuilder(websiteContent, { styleContent: styleDeviceInvisible });
    await contains(":iframe .col-lg-3").click();
    await unfoldAllOptionsGroups();

    await contains("button[data-action-id='toggleDeviceVisibility']:last").click();
    await toggleMobilePreview();
    expect(":iframe .col-lg-3").not.toHaveClass("o_snippet_override_invisible");
    await animationFrame();
    expect(queryOne(".o_we_invisible_el_panel .o_we_invisible_entry i")).toHaveAttribute(
        "data-icon",
        "visibility_off"
    );

    await toggleMobilePreview();
    expect(".o_we_invisible_el_panel").not.toHaveCount();
});

test("Hide element conditionally", async () => {
    await setupWebsiteBuilder(websiteContent, { styleContent: styleConditionalInvisible });

    await contains(":iframe section").click();
    await contains("[data-label='Visibility'] button.dropdown").click();
    await contains("div.dropdown-item:contains(Conditionally)").click();
    expect(":iframe section").toHaveClass("o_snippet_invisible");
    expect(".o_we_invisible_el_panel .o_we_invisible_entry").toHaveCount(1);
    expect(".o_we_invisible_el_panel .o_we_invisible_entry i").toHaveAttribute(
        "data-icon",
        "visibility"
    );

    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect(":iframe section.o_snippet_invisible").toHaveClass("o_conditional_hidden");
    expect(".o_we_invisible_el_panel .o_we_invisible_entry i").toHaveAttribute(
        "data-icon",
        "visibility_off"
    );

    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect(":iframe section.o_snippet_invisible").not.toHaveClass("o_conditional_hidden");
    expect(".o_we_invisible_el_panel .o_we_invisible_entry i").toHaveAttribute(
        "data-icon",
        "visibility"
    );

    await contains("[data-label='Visibility'] button.dropdown").click();
    await contains("div.dropdown-item:contains('No Condition')").click();
    expect(":iframe section").not.toHaveClass("o_snippet_invisible");
});

test("Show conditionally hidden elements should not be tracked in history", async () => {
    const { getEditor } = await setupWebsiteBuilder(websiteContent, {
        styleContent: styleConditionalInvisible,
    });

    await contains(":iframe section").click();
    await contains("[data-label='Visibility'] button.dropdown").click();
    await contains("div.dropdown-item:contains(Conditionally)").click();
    expect(":iframe section").toHaveClass("o_snippet_invisible");
    expect(".o_we_invisible_el_panel .o_we_invisible_entry").toHaveCount(1);
    expect(".o_we_invisible_el_panel .o_we_invisible_entry i").toHaveAttribute(
        "data-icon",
        "visibility"
    );

    await contains(".o_we_invisible_el_panel .o_we_invisible_entry").click();
    expect(":iframe section.o_snippet_invisible").toHaveClass("o_conditional_hidden");
    expect(".o_we_invisible_el_panel .o_we_invisible_entry i").toHaveAttribute(
        "data-icon",
        "visibility_off"
    );

    setSelection({
        anchorNode: queryOne(":iframe p:not([data-selection-placeholder])"),
        anchorOffset: 1,
    });
    await insertText(getEditor(), "x"); // something to undo
    undo(getEditor());
    expect(":iframe section.o_snippet_invisible").toHaveClass("o_conditional_hidden");
    expect(".o_we_invisible_el_panel .o_we_invisible_entry i").toHaveAttribute(
        "data-icon",
        "visibility_off"
    );
});

test("Removing the visibility condition removes the visibility datetime range", async () => {
    await setupWebsiteBuilder(websiteContent);

    await contains(":iframe section").click();
    await contains("[data-label='Visibility'] button:contains(No condition)").click();
    await contains("div.dropdown-item:contains(Conditionally)").click();
    await contains("[data-label='Visible From'] input").edit("10/10/2026 10:00");
    await contains("[data-label='Visible Until'] input").edit("11/11/2026 10:00");
    expect(":iframe section").toHaveAttribute("data-visibility-from");
    expect(":iframe section").toHaveAttribute("data-visibility-until");

    await contains("[data-label='Visibility'] button:contains(Conditionally)").click();
    await contains("div.dropdown-item:contains(No condition)").click();
    expect(":iframe section").not.toHaveAttribute("data-visibility-from");
    expect(":iframe section").not.toHaveAttribute("data-visibility-until");
    expect("[data-label='Visible From']").toHaveCount(0);
    expect("[data-label='Visible Until']").toHaveCount(0);
});
