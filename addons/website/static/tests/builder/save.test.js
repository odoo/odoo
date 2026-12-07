import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { insertText } from "@html_editor/../tests/_helpers/user_actions";
import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, click, queryFirst, queryOne, waitFor } from "@odoo/hoot-dom";
import {
    contains,
    defineActions,
    defineModels,
    getService,
    models,
    onRpc,
    patchWithCleanup,
    makeServerError,
} from "@web/../tests/web_test_helpers";
import { WebsiteBuilderClientAction } from "@website/client_actions/website_preview/website_builder_action";
import {
    addActionOption,
    addDropZoneSelector,
    addPlugin,
    defineWebsiteModels,
    setupWebsiteBuilder,
    waitForSnippetDialog,
} from "@website/../tests/builder/website_helpers";
import {
    addBuilderOption,
    exampleContent,
    getDragHelper,
    getDragMoveHelper,
    getSnippetStructure,
    modifyText,
    unfoldAllOptionsGroups,
    waitForEndOfOperation,
    wrapExample,
} from "@html_builder/../tests/helpers";
import { Component, xml } from "@odoo/owl";
import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { WebsiteBuilder } from "@website/builder/website_builder";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { withSequence } from "@html_editor/utils/resource";

defineWebsiteModels();

test("basic save", async () => {
    const resultSave = setupSaveAndReloadIframe();
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
    await modifyText(getEditor(), getEditableContent());

    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect(resultSave.length).toBe(1);
    expect(resultSave[0]).toBe(
        '<div id="wrap" class="oe_structure oe_empty" data-oe-model="ir.ui.view" data-oe-id="539" data-oe-field="arch" data-editor-message-default="true" data-editor-message="Drag blocks here"><h1 class="title">H1ello</h1></div>'
    );
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
    expect(":iframe #wrap").not.toHaveClass("o_savable");
    expect(":iframe #wrap .title:contains('H1ello')").toHaveCount(1);
});

test("save removes the class and attribute set by the offline mode", async () => {
    const resultSave = setupSaveAndReloadIframe();
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);
    await modifyText(getEditor(), getEditableContent());
    queryOne(":iframe .title").classList.add("o_disabled_offline");
    queryOne(":iframe .title").setAttribute("disabled", "");

    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect(resultSave.length).toBe(1);
    expect(resultSave[0]).not.toInclude("o_disabled_offline");
    expect(resultSave[0]).not.toInclude("disabled");
});

test("nothing to save", async () => {
    const resultSave = setupSaveAndReloadIframe();
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);
    await modifyText(getEditor(), getEditableContent());
    await animationFrame();
    await contains(".o-snippets-menu button[data-icon='undo']").click();
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect(resultSave.length).toBe(0);
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
    expect(":iframe #wrap").not.toHaveClass("o_savable");
    expect(":iframe #wrap .title:contains('Hello')").toHaveCount(1);
});

test("failure to save does not block the builder", async () => {
    expect.errors(1);
    let deferred = Promise.withResolvers();
    onRpc("ir.ui.view", "save", async () => await deferred.promise);
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);
    await modifyText(getEditor(), getEditableContent());

    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect(".o-snippets-top-actions button:contains(Save)").toHaveClass("o_btn_loading");
    expect(".o-snippets-top-actions button:contains(Discard)").toHaveAttribute("disabled");
    deferred.reject(new Error("Message"));
    await animationFrame();
    expect.verifyErrors(["Message"]);
    await animationFrame();
    expect(".o-snippets-top-actions button:contains(Save)").not.toHaveClass("o_btn_loading");
    expect(".o-snippets-top-actions button:contains(Discard)").not.toHaveAttribute("disabled");

    deferred = Promise.withResolvers();
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect(".o-snippets-top-actions button:contains(Save)").toHaveClass("o_btn_loading");
    expect(".o-snippets-top-actions button:contains(Discard)").toHaveAttribute("disabled");
    deferred.resolve(true);
    await animationFrame();
    expect(".o-snippets-top-actions").toHaveCount(0);
});

test("discard modified elements", async () => {
    setupSaveAndReloadIframe();
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);
    await modifyText(getEditor(), getEditableContent());
    await contains(".o-snippets-top-actions button[data-action='cancel']").click();
    await contains(".modal-content button.btn-primary").click();
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
    expect(":iframe #wrap").not.toHaveClass("o_savable");
    expect(":iframe #wrap .title:contains('Hello')").toHaveCount(1);
});

test("discard without any modifications", async () => {
    patchWithCleanup(WebsiteBuilderClientAction.prototype, {
        async closeEditor() {
            this.websiteContent().contentDocument.body.innerHTML = wrapExample;
        },
    });
    await setupWebsiteBuilder(exampleContent);
    await contains(".o-snippets-top-actions button[data-action='cancel']").click();
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
    expect(":iframe #wrap").not.toHaveClass("o_savable");
    expect(":iframe #wrap .title:contains('Hello')").toHaveCount(1);
});

test("disable discard button when clicking on save", async () => {
    await setupWebsiteBuilder();
    await click(".o-snippets-top-actions button[data-action='save']");
    expect(".o-snippets-top-actions button[data-action='cancel']").toHaveAttribute("disabled", "");
});

test("content is escaped twice", async () => {
    const { getEditor } = await setupWebsiteBuilder(`<div class="my_content">hey</div>`);
    const editor = getEditor();
    const div = queryOne(":iframe .my_content");
    setSelection({ anchorNode: div.firstChild, anchorOffset: 0 });
    await insertText(editor, "<div>html</div>");

    onRpc("ir.ui.view", "save", ({ args }) => {
        const savedView = args[1];
        // we expect the html sent to have doubly escaped text content
        expect(savedView).toInclude(
            `<div class="my_content">&amp;lt;div&amp;gt;html&amp;lt;/div&amp;gt;hey</div>`
        );
        return true;
    });
    await contains(".o-snippets-top-actions button:contains(Save)").click();
});

test("content is not escaped twice inside data-oe-model nodes which are not ir.ui.view", async () => {
    const { getEditor } = await setupWebsiteBuilder(
        `<div class="my_content" data-oe-model="other">hey</div>`
    );
    const editor = getEditor();
    const div = queryOne(":iframe .my_content");
    setSelection({ anchorNode: div.firstChild, anchorOffset: 0 });
    await insertText(editor, "<div>html</div>");

    onRpc("ir.ui.view", "save", ({ args }) => {
        const savedView = args[1];
        // we expect the html sent to have simply escaped text content
        expect(savedView).toInclude(
            `<div class="my_content" data-oe-model="other">&lt;div&gt;html&lt;/div&gt;hey</div>`
        );
        return true;
    });
    await contains(".o-snippets-top-actions button:contains(Save)").click();
});

test("content is not escaped twice inside root data-oe-model node which is not ir.ui.view", async () => {
    const { getEditor } = await setupWebsiteBuilder(
        `<div class="my_content" data-oe-model="other" data-oe-id="42" data-oe-field="thing">hey</div>`
    );
    const editor = getEditor();
    const div = queryOne(":iframe .my_content");
    setSelection({ anchorNode: div.firstChild, anchorOffset: 0 });
    await insertText(editor, "<div>html</div>");

    onRpc("ir.ui.view", "save", ({ args }) => {
        const savedView = args[1];
        // we expect the html sent to have simply escaped text content
        expect(savedView).toInclude(
            `<div class="my_content" data-oe-model="other" data-oe-id="42" data-oe-field="thing">&lt;div&gt;html&lt;/div&gt;hey</div>`
        );
        return true;
    });
    await contains(".o-snippets-top-actions button:contains(Save)").click();
});

test("reload save with target, then discard and edit again should not reselect the target", async () => {
    onRpc("ir.ui.view", "save", ({ args }) => {
        expect.step("save");
        return true;
    });
    addActionOption({
        testAction: class extends BuilderAction {
            static id = "testAction";
            reload = {};
            apply({ editingElement }) {
                editingElement.dataset.applied = "true";
            }
        },
    });
    addBuilderOption({
        selector: ".test-option",
        template: xml`<BuilderButton action="'testAction'"/>`,
        reloadTarget: true,
    });
    const deferred = Promise.withResolvers();
    await setupWebsiteBuilder(`<div class="test-option">b</div>`, {
        delayReload: async () => await deferred.promise,
    });
    await contains(":iframe .test-option").click();
    await contains("[data-action-id=testAction]").click();
    expect(":iframe .test-option").toHaveAttribute("data-applied");
    deferred.resolve();
    expect.verifySteps(["save"]);
    await animationFrame();
    // NOTE: the goal of the following assertion is to ensure that the reload is
    // completed. This relies on the "save" mocked for this test that does
    // nothing to save anything and the reload (mocked in `setupWebsiteBuilder`)
    // resets to initial content
    expect(":iframe .test-option").not.toHaveAttribute("data-applied");
    expect(".o-website-builder_sidebar button[data-name=customize]").toHaveClass("active");

    await contains(".o-snippets-top-actions button[data-action='cancel']").click();
    await contains(".o_edit_website_container button").click();
    expect(".o-website-builder_sidebar button[data-name=blocks]").toHaveClass("active");
});

test("reload should reopen the builder with the reloadable target, and the same unfolded groups", async () => {
    onRpc("ir.ui.view", "save", ({ args }) => {
        expect.step("save");
        return true;
    });
    addActionOption({
        testAction: class extends BuilderAction {
            static id = "testAction";
            reload = {};
            apply({ editingElement }) {
                editingElement.dataset.applied = "true";
            }
        },
    });
    addBuilderOption({
        selector: ".test-option",
        template: xml`<BuilderButton action="'testAction'"/>`,
        reloadTarget: true,
    });
    addBuilderOption({
        selector: ".parent-option",
        template: xml`<BuilderButton classAction="'parent-option-applied'"/>`,
    });
    const deferred = Promise.withResolvers();
    await setupWebsiteBuilder(`<div class="parent-option"><div class="test-option">b</div></div>`, {
        delayReload: async () => await deferred.promise,
    });
    await contains(":iframe .test-option").click();
    expect(".options-container-header:has(i[data-icon='arrow_right'])").toHaveCount(1);
    expect(".options-container-header:has(i[data-icon='arrow_drop_down'])").toHaveCount(1);
    await unfoldAllOptionsGroups();
    await contains("[data-action-id=testAction]").click();
    expect(":iframe .test-option").toHaveAttribute("data-applied");
    expect(".options-container-header:has(i[data-icon='arrow_right'])").toHaveCount(0);
    expect(".options-container-header:has(i[data-icon='arrow_drop_down'])").toHaveCount(2);
    deferred.resolve();
    expect.verifySteps(["save"]);
    await animationFrame();
    // NOTE: the goal of the following assertion is to ensure that the reload is
    // completed. This relies on the "save" mocked for this test that does
    // nothing to save anything and the reload (mocked in `setupWebsiteBuilder`)
    // resets to initial content
    expect(":iframe .test-option").not.toHaveAttribute("data-applied");

    expect(".options-container-header:has(i[data-icon='arrow_right'])").toHaveCount(0);
    expect(".options-container-header:has(i[data-icon='arrow_drop_down'])").toHaveCount(2);
});

test("preview shouldn't let o_dirty", async () => {
    addActionOption({
        testAction: class extends BuilderAction {
            static id = "testAction";
            apply({ editingElement }) {
                editingElement.dataset.applied = "true";
            }
        },
    });
    let editorIsStart = false;
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            normalize_processors: (root) => {
                const el = root.querySelector(".test-option");
                if (editorIsStart && el.dataset.applied !== "true") {
                    // apply a mutation when we remove the preview
                    el.classList.add("test");
                }
                return root;
            },
        };
    }
    addPlugin(TestPlugin);
    addBuilderOption({
        selector: ".test-option",
        template: xml`<BuilderButton action="'testAction'"/>`,
        reloadTarget: true,
    });
    await setupWebsiteBuilder(`<div class="test-option">b</div>`);
    editorIsStart = true;
    await contains(":iframe .test-option").click();
    await contains("[data-action-id=testAction]").hover(); // preview
    expect(":iframe .test-option").toHaveAttribute("data-applied");
    expect(":iframe .test-option").not.toHaveClass("test");

    await contains(":iframe body").hover(); // leave preview
    expect(":iframe .test-option").not.toHaveAttribute("data-applied");
    expect(":iframe .test-option").toHaveClass("test");
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
});

test("Drag and drop from sidebar should only mark the concerned elements as dirty", async () => {
    await setupWebsiteBuilder(`
        <section class="s_dummy_snippet_1" style="height: 100px;">
            <div><p>Test</p></div>
        </section>
        <div class="view" data-oe-model="view" data-oe-id="42" data-oe-field="view">
            <section class="s_dummy_snippet_2" style="height: 100px;">
                <div><p>Hello</p></div>
            </section>
        </div>
    `);

    // Dragging in outer view then in inner view should only apply dirty on the
    // inner one.
    let dragUtils = await contains(".o-snippets-menu #snippet_content .o_snippet_thumbnail").drag();
    expect(":iframe .oe_drop_zone").toHaveCount(4);
    await dragUtils.moveTo(":iframe .s_dummy_snippet_1 .oe_drop_zone");
    await dragUtils.moveTo(":iframe .s_dummy_snippet_2 .oe_drop_zone");
    await dragUtils.drop(getDragHelper());
    await waitForEndOfOperation();
    expect(":iframe .s_dummy_snippet_2 p").toHaveCount(2);
    expect(":iframe .view.o_savable").toHaveClass("o_dirty");
    expect(":iframe #wrap").not.toHaveClass("o_dirty");
    expect(":iframe .o_dirty").toHaveCount(1);
    // Undo
    await contains(".o-website-builder_sidebar [data-icon='undo']").click();
    expect(":iframe .o_dirty").toHaveCount(0);

    // Dragging in inner view then in outer view should only apply dirty on the
    // outer one.
    dragUtils = await contains(".o-snippets-menu #snippet_content .o_snippet_thumbnail").drag();
    expect(":iframe .oe_drop_zone").toHaveCount(4);
    await dragUtils.moveTo(":iframe .s_dummy_snippet_2 .oe_drop_zone");
    await dragUtils.moveTo(":iframe .s_dummy_snippet_1 .oe_drop_zone");
    await dragUtils.drop(getDragHelper());
    await waitForEndOfOperation();
    expect(":iframe .s_dummy_snippet_1 p").toHaveCount(2);
    expect(":iframe .view.o_savable").not.toHaveClass("o_dirty");
    expect(":iframe #wrap").toHaveClass("o_dirty");
    expect(":iframe .o_dirty").toHaveCount(1);
    // Undo
    await contains(".o-website-builder_sidebar [data-icon='undo']").click();
    expect(":iframe .o_dirty").toHaveCount(0);

    // Dragging over the views then dropping in the sidebar to cancel should not
    // apply dirty at all.
    dragUtils = await contains(".o-snippets-menu #snippet_content .o_snippet_thumbnail").drag();
    expect(":iframe .oe_drop_zone").toHaveCount(4);
    await dragUtils.moveTo(":iframe .s_dummy_snippet_1 .oe_drop_zone");
    await dragUtils.moveTo(":iframe .s_dummy_snippet_2 .oe_drop_zone");
    await dragUtils.moveTo(".o_block_tab");
    await dragUtils.drop(getDragHelper());
    expect(":iframe p").toHaveCount(2);
    expect(":iframe .o_dirty").toHaveCount(0);
});

test("Drag and drop from the page should only mark the concerned elements as dirty", async () => {
    await setupWebsiteBuilder(`
        <section class="s_dummy_snippet_1" style="height: 100px;">
            <div>
                <p>Test</p>
                <div class="s_alert" data-vcss="001" data-snippet="s_alert" data-name="Alert">
                    <div class="s_alert_content">
                        <p>Dummy</p>
                    </div>
                </div>
            </div>
        </section>
        <div class="view_1" data-oe-model="view_1" data-oe-id="42" data-oe-field="view_1">
            <section class="s_dummy_snippet_2" style="height: 100px;">
                <div><p>Hello</p></div>
            </section>
        </div>
        <div class="view_2" data-oe-model="view_2" data-oe-id="43" data-oe-field="view_2">
            <section class="s_dummy_snippet_3" style="height: 100px;">
                <div><p>Hello</p></div>
            </section>
        </div>
    `);

    // Drag and dropping at the same place should cancel everything and not mark
    // anything dirty.
    await contains(":iframe .s_alert").click();
    expect(".overlay .o_overlay_options .o_move_handle").toHaveCount(1);
    let dragUtils = await contains(".o_overlay_options .o_move_handle").drag();
    expect(":iframe .oe_drop_zone").toHaveCount(6);
    await dragUtils.moveTo(":iframe .s_dummy_snippet_1 .oe_drop_zone:nth-child(3)");
    await dragUtils.drop(getDragMoveHelper());
    await waitForEndOfOperation();
    expect(".o-website-builder_sidebar [data-icon='undo']").toHaveAttribute("disabled");
    expect(":iframe .o_dirty").toHaveCount(0);

    // Dragging across views and dropping in the original one should only apply
    // dirty on that one.
    dragUtils = await contains(".o_overlay_options .o_move_handle").drag();
    expect(":iframe .oe_drop_zone").toHaveCount(6);
    await dragUtils.moveTo(":iframe .s_dummy_snippet_2 .oe_drop_zone");
    await dragUtils.moveTo(":iframe .s_dummy_snippet_3 .oe_drop_zone");
    await dragUtils.moveTo(":iframe .s_dummy_snippet_1 .oe_drop_zone");
    await dragUtils.drop(getDragMoveHelper());
    await waitForEndOfOperation();
    expect(":iframe .s_dummy_snippet_1 .s_alert:nth-child(1)").toHaveCount(1);
    expect(":iframe #wrap").toHaveClass("o_dirty");
    expect(":iframe .view_1.o_savable").not.toHaveClass("o_dirty");
    expect(":iframe .view_2.o_savable").not.toHaveClass("o_dirty");
    expect(":iframe .o_dirty").toHaveCount(1);
    // Undo
    await contains(".o-website-builder_sidebar [data-icon='undo']").click();
    expect(":iframe .o_dirty").toHaveCount(0);

    // Dragging across views and dropping in another one should only apply dirty
    // on the original and the one where we dropped.
    dragUtils = await contains(".o_overlay_options .o_move_handle").drag();
    expect(":iframe .oe_drop_zone").toHaveCount(6);
    await dragUtils.moveTo(":iframe .s_dummy_snippet_2 .oe_drop_zone");
    await dragUtils.moveTo(":iframe .s_dummy_snippet_3 .oe_drop_zone");
    await dragUtils.drop(getDragMoveHelper());
    await waitForEndOfOperation();
    expect(":iframe .s_dummy_snippet_3 .s_alert:nth-child(1)").toHaveCount(1);
    expect(":iframe #wrap").toHaveClass("o_dirty");
    expect(":iframe .view_1.o_savable").not.toHaveClass("o_dirty");
    expect(":iframe .view_2.o_savable").toHaveClass("o_dirty");
    expect(":iframe .o_dirty").toHaveCount(2);
    // Undo
    await contains(".o-website-builder_sidebar [data-icon='undo']").click();
    expect(":iframe .o_dirty").toHaveCount(0);
});

test("empty links with o_translate_inline are removed on save", async () => {
    setupSaveAndReloadIframe();
    await setupWebsiteBuilder(
        `<section><a href="http://test.test" class="o_translate_inline">x</a></section>`
    );
    const link = queryOne(":iframe a");
    link.replaceChildren("");
    expect(":iframe a").toHaveCount(1);
    expect(":iframe a").toHaveText("");
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    await animationFrame();
    expect(":iframe a").toHaveCount(0);
});

test("dropped links with a role or a type are not translated inline", async () => {
    addDropZoneSelector({ selector: "*", dropNear: "section" });
    await setupWebsiteBuilder(`<section><p>Text</p></section>`, {
        snippets: {
            snippet_groups: [
                '<div name="A" data-oe-snippet-id="123" data-o-snippet-group="a"><section data-snippet="s_snippet_group"></section></div>',
            ],
            snippet_structure: [
                getSnippetStructure({
                    name: "Test",
                    groupName: "a",
                    content: `<section class="s_test" data-snippet="s_test" data-name="Test"><a class="nav-link" href="#tab" role="tab">Tab</a><a class="btn" href="#" type="button">Button</a><a href="/contactus">Link</a></section>`,
                }),
            ],
        },
    });
    await click(
        queryFirst(
            ".o-snippets-menu #snippet_groups .o_snippet_thumbnail .o_snippet_thumbnail_area"
        )
    );
    await waitForSnippetDialog();
    await contains(
        ".o_add_snippet_dialog .o_add_snippet_iframe:iframe .o_snippet_preview_wrap"
    ).click();
    await waitForEndOfOperation();
    expect(":iframe .s_test a[role=tab]").not.toHaveClass("o_translate_inline");
    expect(":iframe .s_test a[type=button]").not.toHaveClass("o_translate_inline");
    expect(":iframe .s_test a[href='/contactus']").toHaveClass("o_translate_inline");
});

test("Embed Code comments are kept in its template", async () => {
    const resultSave = setupSaveAndReloadIframe();
    await setupWebsiteBuilder(`
        <section class="s_embed_code" data-snippet="s_embed_code" data-name="Embed Code">
            <template class="s_embed_code_saved"><!--saved--><div>x</div></template>
            <div class="s_embed_code_embedded container o_not_editable"><div>x</div></div>
        </section>
    `);
    patchWithCleanup(getService("dialog"), {
        add(_, { confirm }, { onClose }) {
            confirm("<!--saved--><div>x<!--new--></div>");
            onClose();
        },
    });
    await contains(":iframe .s_embed_code").click();
    await contains("[data-action-id='editCode']").click();

    await contains(".o-snippets-top-actions button:contains(Save)").click();
    const savedEl = document.createElement("div");
    savedEl.innerHTML = resultSave[0];
    expect(savedEl.querySelector("template").innerHTML).toBe(
        `<o-comment data-comment="saved"></o-comment>` +
            `<div>x<o-comment data-comment="new"></o-comment></div>`
    );
    expect(savedEl.querySelector(".s_embed_code_embedded").innerHTML).toBe(
        "<div>x<!--new--></div>"
    );
});

function setupSaveAndReloadIframe() {
    const resultSave = [];
    onRpc("ir.ui.view", "save", ({ args }) => {
        resultSave.push(args[1]);
        return true;
    });
    patchWithCleanup(WebsiteBuilderClientAction.prototype, {
        async closeEditor() {
            this.websiteContent().contentDocument.body.innerHTML = resultSave.at(-1) || wrapExample;
        },
    });
    return resultSave;
}

test("'Switch Theme' after a mutation should only ask one confirmation", async () => {
    class MockSwitchThemeAction extends Component {
        static template = xml`<div class="mock-switch-theme"></div>`;
    }
    defineActions([
        {
            tag: "__test__switch_theme__action__",
            xml_id: "website.theme_install_kanban_action",
            type: "ir.actions.client",
        },
    ]);
    registry.category("actions").add("__test__switch_theme__action__", MockSwitchThemeAction);

    setupSaveAndReloadIframe();
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);
    await modifyText(getEditor(), getEditableContent());
    await contains(`.o-snippets-tabs button[data-name="theme"]`).click();
    await contains(`.o_theme_tab button[data-action-id="switchTheme"]`).click();
    expect(".modal main").toHaveText(/Changing the theme/);
    await contains(`.modal button:contains(Ok)`).click();
    expect(".modal").toHaveCount(0, {
        message: "There should not be the modal telling changes will be lost",
    });
    expect(".mock-switch-theme").toHaveCount(1);
});

describe("Add Language", () => {
    class BaseLanguageInstall extends models.Model {
        _name = "base.language.install";
    }
    defineModels([BaseLanguageInstall]);

    defineActions([
        {
            tag: "__test__add_language__action__",
            xml_id: "base.action_view_base_language_install",
            type: "ir.actions.act_window",
            views: [[false, "form"]],
            res_model: "base.language.install",
            target: "new",
        },
    ]);

    test("should hide the sidebar, and should return to editor if cancelled", async () => {
        await setupWebsiteBuilder();
        await contains(`.o-snippets-tabs button[data-name="theme"]`).click();
        await contains(`.o_theme_tab button[data-action-id="addLanguage"]`).click();
        expect(".modal main").toHaveText(/Adding a language/);
        await contains(`.modal button:contains(Ok)`).click();
        expect(".modal").not.toHaveText(/Adding a language/); // The modal mocking the add lang action
        expect(".o-website-builder_sidebar").not.toBeVisible();
        expect("button[data-action=save]").not.toBeEnabled();
        await contains(".o_form_button_cancel").click();
        expect(".o-website-builder_sidebar").toBeVisible();
        expect("button[data-action=save]").toBeEnabled();
    });

    test("should hide the sidebar, and should return to editor if save failed", async () => {
        expect.errors(1);
        const deferSave = Promise.withResolvers();
        addPlugin(
            class extends Plugin {
                static id = "test";
                resources = {
                    on_ready_to_save_document_handlers: async () => {
                        await deferSave.promise;
                        throw "save fails for the test";
                    },
                };
            }
        );
        await setupWebsiteBuilder();
        await contains(`.o-snippets-tabs button[data-name="theme"]`).click();
        await contains(`.o_theme_tab button[data-action-id="addLanguage"]`).click();
        expect(".modal main").toHaveText(/Adding a language/);
        await contains(`.modal button:contains(Ok)`).click();
        expect(".o-website-builder_sidebar").not.toBeVisible();
        expect("button[data-action=save]").not.toBeEnabled();
        deferSave.resolve();
        await expect.waitForErrors(["save fails for the test"]);
        await waitFor(".o_builder_sidebar_open");
        expect(".o-website-builder_sidebar").toBeVisible();
        expect("button[data-action=save]").toBeEnabled();
    });
});

test("attempt to prevent closing window with unsaved changes", async () => {
    patchWithCleanup(WebsiteBuilder.prototype, {
        setup() {
            expect.step("setup WebsiteBuilder - start");
            super.setup();
            expect.step("setup WebsiteBuilder - end");
        },
        onBeforeUnload(event) {
            expect.step("onBeforeUnload - start");
            super.onBeforeUnload(event);
            expect.step("onBeforeUnload - end");
        },
        async save() {
            expect.step("save - start");
            await super.save(...arguments);
            expect.step("save - end");
        },
    });
    function dispatchBeforeUnloadEvent(tag) {
        const event = new Event("beforeunload", { cancelable: true });
        patchWithCleanup(event, {
            preventDefault() {
                expect.step(`preventDefault ${tag}`);
                super.preventDefault();
            },
        });
        if (!window.dispatchEvent(event)) {
            expect.step(`cancelled ${tag}`);
        }
        if (event.defaultPrevented) {
            expect.step(`defaultPrevented ${tag}`);
        }
    }
    const deferSave = Promise.withResolvers();
    addPlugin(
        class extends Plugin {
            static id = "test";
            resources = { on_ready_to_save_document_handlers: () => deferSave.promise };
        }
    );
    setupSaveAndReloadIframe();
    const { getEditor, getEditableContent } = await setupWebsiteBuilder(exampleContent);

    dispatchBeforeUnloadEvent("when nothing to save");
    expect.verifySteps([
        "setup WebsiteBuilder - start",
        "setup WebsiteBuilder - end",
        "onBeforeUnload - start",
        "onBeforeUnload - end",
    ]);

    await modifyText(getEditor(), getEditableContent());

    dispatchBeforeUnloadEvent("when there is an unsaved modification");
    expect.verifySteps([
        "onBeforeUnload - start",
        "preventDefault when there is an unsaved modification",
        "onBeforeUnload - end",
        "cancelled when there is an unsaved modification",
        "defaultPrevented when there is an unsaved modification",
    ]);

    await contains("button[data-action=save]").click();

    dispatchBeforeUnloadEvent("during saving");
    expect.verifySteps([
        "save - start",
        "onBeforeUnload - start",
        "preventDefault during saving",
        "onBeforeUnload - end",
        "cancelled during saving",
        "defaultPrevented during saving",
    ]);

    deferSave.resolve();
    await expect.waitForSteps(["save - end"]);
});

test("Modifying an element inside '.o_not_editable' should not mark this element as 'dirty'", async () => {
    // An example of such a situation is a change of the blog author that makes
    // a change of the author avatar accordingly.
    addBuilderOption({
        selector: ".test",
        editableOnly: false,
        template: xml`<BuilderButton classAction="'x'"/>`,
    });
    await setupWebsiteBuilder(`
        <div class="o_not_editable" data-oe-model="model" data-oe-id="1" data-oe-field="field">
            <p class="test">Test</p>
        </div>
    `);
    await contains(`:iframe .test`).click();
    await contains("[data-class-action='x']").click();
    expect(":iframe [data-oe-model='model']").not.toHaveClass("o_dirty");
});

test("Validation errors are caught on save", async () => {
    onRpc("ir.ui.view", "save", () => {
        throw makeServerError({
            message: "A Validation Error",
            type: "ValidationError",
        });
    });
    const { getEditor } = await setupWebsiteBuilder(`
        <h2 class="test-target">
            <span>Text</span>
        </h2>
    `);
    // Change the span text content and save
    const el = queryOne(":iframe .test-target");
    setSelection({ anchorNode: el.childNodes[0], anchorOffset: 1 });
    await insertText(getEditor(), "x");
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect(
        ".o_notification_manager .o_notification_content:contains('One or more fields were not valid.')"
    ).toHaveCount(1);
});

test("Errors different than validation errors are not caught on save", async () => {
    expect.errors(1);
    onRpc("ir.ui.view", "save", () => {
        throw makeServerError({
            message: "Not A Validation Error",
        });
    });
    const { getEditor } = await setupWebsiteBuilder(`
        <h2 class="test-target">
            <span>Text</span>
        </h2>
    `);
    // Change the span text content and save
    const el = queryOne(":iframe .test-target");
    setSelection({ anchorNode: el.childNodes[0], anchorOffset: 1 });
    await insertText(getEditor(), "x");
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect.verifyErrors(["RPC_ERROR: Not A Validation Error"]);
});

test("should not add o_dirty for mutations done by normalize called by commit", async () => {
    addPlugin(
        class extends Plugin {
            static id = "test_plugin_mutation";
            static dependencies = ["domObserver"];
            // static dependencies = ["history"];
            /** @type {import("plugins").WebsiteResources} */
            resources = {
                normalize_processors: [
                    withSequence(1, (root) => {
                        for (const el of selectElements(root, ".test-content")) {
                            el.dataset.counter = parseInt(el.dataset.counter) + 1;
                        }
                        return root;
                    }),
                    withSequence(2, (root) => {
                        this.dependencies.domObserver.ignore(() => {
                            // this.dependencies.history.ignoreDOMMutations(() => {
                            for (const el of selectElements(root, ".test-sibling")) {
                                el.dataset.counter = parseInt(el.dataset.counter) + 1;
                            }
                        });
                        return root;
                    }),
                ],
            };
        }
    );
    const { getEditor } = await setupWebsiteBuilder("", {
        headerContent: `
            <div class="test-parent">
                <div class="test-target" data-oe-model="stuff">
                    <div class="test-content" data-counter="0">Hello</div>
                <div>
                <div class="test-sibling" data-oe-model="stuff" data-counter="0">
                    Hello
                <div>
            </div>
        `,
    });
    const editor = getEditor();

    expect(":iframe .test-target").toHaveClass("o_savable");
    expect(":iframe .test-target").not.toHaveClass("o_dirty");
    expect(":iframe .test-content").toHaveAttribute("data-counter", "1");
    expect(":iframe .test-sibling").toHaveAttribute("data-counter", "1");

    queryOne(":iframe .test-parent").dataset.changed = true;
    setSelection({ anchorNode: queryOne(":iframe .test-sibling") });
    await insertText(editor, "X");

    expect(":iframe .test-sibling").toHaveClass("o_dirty");
    expect(":iframe .test-target").not.toHaveClass("o_dirty");
    expect(":iframe .test-content").toHaveAttribute("data-counter", "2");
    expect(":iframe .test-sibling").toHaveAttribute("data-counter", "2");
});
