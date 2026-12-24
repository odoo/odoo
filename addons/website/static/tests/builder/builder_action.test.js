import { onMounted, onWillStart, xml } from "@odoo/owl";
import { beforeEach, describe, expect, test } from "@odoo/hoot";
import {
    advanceTime,
    animationFrame,
    click,
    hover,
    press,
    queryOne,
    waitFor,
} from "@odoo/hoot-dom";
import { Builder } from "@html_builder/builder";
import { Plugin } from "@html_editor/plugin";
import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { expandToolbar } from "@html_editor/../tests/_helpers/toolbar";
import {
    addBuilderAction,
    addBuilderOption,
    waitForEndOfOperation,
} from "@html_builder/../tests/helpers";
import { BuilderAction } from "@html_builder/core/builder_action";
import { BlockTab } from "@html_builder/sidebar/block_tab";
import {
    contains,
    defineModels,
    fields,
    getService,
    models,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { patch } from "@web/core/utils/patch";
import {
    addActionOption,
    addPlugin,
    defineWebsiteModels,
    setupWebsiteBuilder,
    toggleMobilePreview,
} from "./website_helpers";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { WebsiteBuilder } from "@website/builder/website_builder";
import { WebsiteBuilderClientAction } from "@website/client_actions/website_preview/website_builder_action";

beforeEach(defineWebsiteModels);

test("trigger mobile view", async () => {
    await setupWebsiteBuilder(`<h1> Homepage </h1>`);
    expect(".o_website_preview.o_is_mobile").toHaveCount(0);
    await toggleMobilePreview();
    expect(".o_website_preview.o_is_mobile").toHaveCount(1);
});

test("the editor is frozen while offline", async () => {
    await setupWebsiteBuilder(`<h1> Homepage </h1>`);
    expect(".o_blockUI:not(.o_blockUI_invisible)").toHaveCount(0);
    expect("iframe[data-src^='/website/force/1']").not.toHaveAttribute("inert");

    getService(OfflinePlugin).setOffline(true);
    await animationFrame();
    expect(".o_blockUI:not(.o_blockUI_invisible)").toHaveCount(1);
    expect("iframe[data-src^='/website/force/1']").toHaveAttribute("inert");

    getService(OfflinePlugin).setOffline(false);
    await animationFrame();
    expect(".o_blockUI:not(.o_blockUI_invisible)").toHaveCount(0);
    expect("iframe[data-src^='/website/force/1']").not.toHaveAttribute("inert");
});

test("the editor is not frozen while offline when it is closed", async () => {
    await setupWebsiteBuilder(`<h1> Homepage </h1>`, { openEditor: false });
    getService(OfflinePlugin).setOffline(true);
    await animationFrame();
    expect(".o_blockUI:not(.o_blockUI_invisible)").toHaveCount(0);
    expect("iframe[data-src^='/website/force/1']").not.toHaveAttribute("inert");
});

test("top window url in action context parameter", async () => {
    let websiteBuilder;
    patch(WebsiteBuilderClientAction.prototype, {
        setup() {
            websiteBuilder = this;
            this.props.action.context = {
                params: {
                    path: "/web/content/",
                },
            };
            super.setup();
        },
    });
    await setupWebsiteBuilder(`<h1> Homepage </h1>`);
    expect(websiteBuilder.initialUrl).toBe("/website/force/1?path=%2F");
});

test("getRecordInfo retrieves the info from the #wrap element", async () => {
    class TestPlugin extends Plugin {
        static id = "test";
        resources = {
            user_commands: [
                {
                    id: "test_cmd",
                    run: () => {
                        const recordInfo = this.config.getRecordInfo();
                        expect.step(`getRecordInfo ${JSON.stringify(recordInfo)}`);
                    },
                },
            ],
            toolbar_groups: { id: "test_group" },
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                },
            ],
        };
    }
    addPlugin(TestPlugin);

    const { getEditor } = await setupWebsiteBuilder(`<p>plop</p>`);
    const editor = getEditor();
    const p = editor.editable.querySelector("p");
    setSelection({
        anchorNode: p.firstChild,
        anchorOffset: 0,
        focusOffset: 4,
    });

    await waitFor(".o-we-toolbar");
    await expandToolbar();
    await click(".o-we-toolbar .btn[name=test_btn]");

    expect.verifySteps(['getRecordInfo {"resModel":"ir.ui.view","resId":"539","field":"arch"}']);
});

test("elements within iframe can't be clicked while the builder is being set up", async () => {
    const def = Promise.withResolvers();
    patch(WebsiteBuilderClientAction.prototype, {
        async loadIframeAndBundles(isEditing) {
            super.loadIframeAndBundles(isEditing);
            await def.promise;
        },
    });
    await setupWebsiteBuilder(
        `<section class="test-section"><button onclick="window.step()">Click me</button></section>`,
        { openEditor: false }
    );
    const iframeEl = queryOne("iframe");
    iframeEl.contentWindow.step = () => expect.step("button clicked");
    await contains(":iframe .test-section button").click();
    expect.verifySteps(["button clicked"]);
    // Reimplementation of openBuilderSidebar().
    await click(".o_website_btn_custo_primary");
    // The button should not be clickable.
    await expect(click(":iframe .test-section button")).rejects.toThrow(
        `found 0 elements instead of 1: 1 matching ":iframe .test-section button" (1 iframe element), including 0 interactive elements`
    );
    expect.verifySteps([]);
    def.resolve();
    await advanceTime(200);
    await contains(":iframe .test-section button").click();
    await animationFrame();
    expect.verifySteps(["button clicked"]);
});

describe.tags("desktop");
describe("BuilderMany2One: exit editor when previewing", () => {
    beforeEach(async () => {
        class Test extends models.Model {
            _name = "test";
            _records = [
                { id: 1, name: "First" },
                { id: 2, name: "Second" },
                { id: 3, name: "Third" },
            ];
            name = fields.Char();
        }
        onRpc("test", "name_search", () => [
            [1, "First"],
            [2, "Second"],
            [3, "Third"],
        ]);

        defineModels([Test]);

        addBuilderAction({
            testAction: class extends BuilderAction {
                static id = "testAction";
                apply({ editingElement, value }) {
                    editingElement.textContent = JSON.parse(value).name;
                    editingElement.dataset.test = value;
                }
                getValue({ editingElement }) {
                    return editingElement.dataset.test;
                }
            },
        });
        addBuilderOption({
            selector: ".test-options-target",
            template: xml`<BuilderMany2One action="'testAction'" model="'test'" limit="10" preview="true"/>`,
        });

        await setupWebsiteBuilder(`<div class="test-options-target">Homepage</div>`);
        await contains(":iframe .test-options-target").click();
        await contains(".btn.o-dropdown").click();
        await waitFor(".o-dropdown-item:contains(First)");
        await animationFrame();
        expect(":iframe .test-options-target").toHaveText("First", {
            message: "It should preview the first element",
        });
    });

    test("save", async () => {
        await press(["alt", "s"]);
        await waitForEndOfOperation();
        expect(":iframe .test-options-target").toHaveText("Homepage", {
            message: "The preview should have been reverted",
        });
    });

    test("discard", async () => {
        await press(["alt", "j"]);
        await waitForEndOfOperation();
        expect(".o_dialog").toHaveCount(0, {
            message: "There should be no confirmation dialog since we didn't modify anything",
        });
        expect(":iframe .test-options-target").toHaveText("Homepage", {
            message: "The preview should have been reverted",
        });
    });
});

test("Builder is disabled when reloading", async () => {
    onRpc("ir.ui.view", "save", () => true);
    addBuilderAction({
        TestReloadAction: class extends BuilderAction {
            static id = "testReload";
            setup() {
                this.reload = {};
            }
            isApplied({ editingElement }) {
                return editingElement.dataset.applied === "true";
            }
            async apply({ editingElement }) {
                editingElement.dataset.applied = "true";
            }
            clean({ editingElement }) {
                editingElement.dataset.applied = "false";
            }
        },
    });

    addBuilderOption({
        selector: ".target",
        template: xml`<BuilderButton action="'testReload'">Reload editor</BuilderButton>`,
    });
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<section class="target">Section</section>`
    );
    const builderStart = Promise.withResolvers();
    patch(Builder.prototype, {
        setup() {
            super.setup();
            onWillStart(async () => {
                await builderStart.promise;
            });
        },
    });
    await contains(":iframe .target").click();
    await waitSidebarUpdated();
    await contains(".o_hb_options_container [data-action-id='testReload']").click();
    expect(".o_website_builder_sidebar .o_builder_disabled").toHaveCount(1);
    // when builder is disabled we can't go to another tab, or do anything else
    // in the builder
    await contains(".o_hb_snippets_tabs [data-name='blocks']").click();
    expect(".o_hb_snippets_tabs [data-name='customize']").toHaveClass("active");
    // new instance of the builder shouldn't be disabled
    builderStart.resolve();
    await waitSidebarUpdated();
    expect(".o_website_builder_sidebar .o_builder_disabled").toHaveCount(0);
    await contains(".o_hb_snippets_tabs [data-name='blocks']").click();
    expect(".o_hb_snippets_tabs [data-name='blocks']").toHaveClass("active");
});

test("the editor is destroyed when its page is unloaded", async () => {
    addBuilderOption({
        selector: ".target",
        template: xml`<BuilderButton classAction="'test'">Test</BuilderButton>`,
    });
    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(
        `<section class="target">Section</section>`
    );
    await contains(":iframe .target").click();
    await waitSidebarUpdated();
    const editor = getEditor();
    expect(editor.isDestroyed).toBe(false);
    // Simulates the iframe being reloaded, before the new builder replaces
    // the current one.
    editor.document.defaultView.dispatchEvent(new Event("pagehide"));
    expect(editor.isDestroyed).toBe(true);
    // The previous sidebar is still displayed and must not use the editor.
    await hover(".o_hb_options_container");
    expect(".o_hb_options_container").toHaveCount(1);
});

test.tags("desktop");
test("user actions are ignored once the editor is destroyed", async () => {
    let builder;
    patch(WebsiteBuilder.prototype, {
        setup() {
            super.setup();
            builder = this;
        },
    });
    const { getEditor } = await setupWebsiteBuilder(`<section>Section</section>`);
    getEditor().document.defaultView.dispatchEvent(new Event("pagehide"));
    // Undo, redo, discard, save and theme tab.
    for (const hotkey of ["ctrl+z", "ctrl+y", "alt+j", "alt+s", "alt+3"]) {
        await press(hotkey.split("+"));
        await animationFrame();
    }
    expect(".o_hb_snippets_tabs [data-name='blocks']").toHaveClass("active");
    // Leaving the page is not blocked.
    const event = new Event("beforeunload", { cancelable: true });
    builder.onBeforeUnload(event);
    expect(event.defaultPrevented).toBe(false);
    expect(await builder.onBeforeLeave()).toBe(true);
});

test.tags("desktop");
test("Installed module is only handled on the first builder mount", async () => {
    const newInstalledModule = encodeURIComponent(JSON.stringify({ snippetTitle: "Test" }));
    patch(WebsiteBuilderClientAction.prototype, {
        setup() {
            super.setup();
            this.newInstalledModule = newInstalledModule;
        },
        reloadIframeAndCloseEditor() {
            // Already cleared by reloadEditor: set it again before closing.
            this.newInstalledModule = newInstalledModule;
            return super.reloadIframeAndCloseEditor(...arguments);
        },
    });
    patch(BlockTab.prototype, {
        setup() {
            super.setup();
            onMounted(() => expect.step(`mounted ${this.props.newInstalledModule}`));
        },
    });
    addActionOption({
        testAction: class extends BuilderAction {
            static id = "testAction";
            reload = {};
            apply() {}
        },
    });
    addBuilderOption({
        selector: ".test-option",
        template: xml`<BuilderButton action="'testAction'"/>`,
    });
    await setupWebsiteBuilder(`<div class="test-option">b</div>`);
    await expect.waitForSteps([`mounted ${newInstalledModule}`]);

    await contains(":iframe .test-option").click();
    await contains("[data-action-id=testAction]").click();
    await contains(".o_website_builder_sidebar button[data-name=blocks]").click();
    await expect.waitForSteps(["mounted undefined"]);

    await contains(".o_hb_snippets_top_actions button[data-action='cancel']").click();
    await contains(".o_edit_website_container button").click();
    await expect.waitForSteps(["mounted undefined"]);
});

test("the traceback of an error dialog in the iframe can be toggled", async () => {
    expect.errors(1);
    let setupClickListener;
    patch(WebsiteBuilderClientAction.prototype, {
        setup() {
            setupClickListener = this.setupClickListener.bind(this);
            super.setup();
        },
    });
    await setupWebsiteBuilder(`
        <details class="content">
            <summary>Content</summary>
        </details>
    `);
    // The iframe of the tests does not setup click listeners, we need to do
    // it manually.
    setupClickListener();
    await contains(":iframe .content summary").click();
    expect(":iframe .content").not.toHaveAttribute("open");

    // The iframe of the tests does not load the JS of the page, which is
    // what mounts the container of its error dialogs.
    await mountWithCleanup(MainComponentsContainer, { target: queryOne(":iframe body") });
    Promise.reject(new Error("boom"));
    await animationFrame();
    await contains(":iframe .o_error_dialog summary").click();
    expect(":iframe .o_error_dialog details").toHaveAttribute("open");
    expect.verifyErrors(["boom"]);
});
