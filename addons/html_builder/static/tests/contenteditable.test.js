import {
    addBuilderOption,
    addBuilderPlugin,
    setupHTMLBuilder,
    dummyBase64Img,
    addBuilderAction,
} from "@html_builder/../tests/helpers";
import { Plugin } from "@html_editor/plugin";
import { expect, test, describe, queryAll } from "@odoo/hoot";
import { xml } from "@odoo/owl";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { BuilderAction } from "@html_builder/core/builder_action";

describe.current.tags("desktop");

test("Do not set contenteditable to true on elements inside o_not_editable", async () => {
    class TestPlugin extends Plugin {
        static id = "testPlugin";
        resources = {
            content_editable_selectors: ".target",
        };
    }
    addBuilderPlugin(TestPlugin);
    await setupHTMLBuilder(`
        <section>
            <div class="o_not_editable">
                <div class="target">
                    Hello
                </div>
            </div>
        </section>
    `);
    expect(":iframe .target").not.toHaveAttribute("contenteditable", "true");
});

test("Do not set contenteditable to true on elements inside a non editable embedded field of an editable view", async () => {
    // The user can edit the view (`#wrap`) but not the record of the embedded
    // field: the field is rendered without branding (no `data-oe-model`), only
    // with `data-oe-expression` and `data-oe-render-type` so that the view can
    // still be saved.
    await setupHTMLBuilder(`
        <section class="view-section">
            <div class="container"><p>In view</p></div>
        </section>
        <div data-oe-expression="record.description" data-oe-render-type="field">
            <section class="field-section">
                <div class="container"><p>In field</p></div>
            </section>
        </div>
    `);
    expect(":iframe #wrap").toHaveClass("o_savable");
    expect(":iframe .view-section > .container").toHaveAttribute("contenteditable", "true");
    expect(":iframe [data-oe-render-type='field']").not.toHaveClass("o_savable");
    expect(":iframe .field-section > .container").toHaveCount(1);
    expect(":iframe [data-oe-render-type='field'] [contenteditable='true']").toHaveCount(0);
});

test("Media should not be replaceable if not inside a savable zone", async () => {
    await setupHTMLBuilder("", {
        headerContent: `
        <header id="top" data-anchor="true" data-name="Header">
            <i class="oi oi-stack target" data-oe-model="ir.ui.view" data-oe-id="786" data-icon="shopping_cart" data-oe-field="arch" data-oe-xpath="/data/xpath/li[1]/a[1]"/>
        </header>`,
        styleContent: `
            .oi {
                display: flex;
                justify-content: center;
                align-items: center;
                width: 0.75rem;
                height: 0.75rem;
            }
        `,
    });
    expect(":iframe .target").toHaveClass("o_editable_media");
    await contains(":iframe #wrapwrap .target").click();
    expect("span:contains('Double-click to edit')").toHaveCount(0);
    await contains(":iframe #wrapwrap .target").dblclick();
    expect(".modal-content:contains(Select a media)").toHaveCount(0);
});

test("non-html fields (except translations) should be limited to plain text", async () => {
    const { getEditor } = await setupHTMLBuilder("", {
        headerContent: `
        <div class="test-no-html-allowed">
            <p data-oe-model="foo" data-oe-type="text">abcd</p>
            <p data-oe-model="blog.post" data-oe-type="char">abcd</p>
            <p data-oe-model="website.logo" data-oe-type="image">abcd</p>
        </div>
        <div class="test-html-allowed">
            <p data-oe-model="blog.post" data-oe-type="html">abcd</p>

            <!-- arch and translation's branding has no data-oe-type -->
            <p data-oe-model="ir.ui.view" data-oe-field="arch">abcd</p>
            <p data-oe-model="ir.ui.view" data-oe-field="arch_db" data-oe-translation-source-sha="0ea54">abcd</p>
            <p data-oe-model="blog.post" data-oe-translation-source-sha="0ea54">abcd</p>
        </div>
        `,
    });

    for (const p of queryAll(":iframe .test-no-html-allowed p")) {
        expect(getEditor().shared.properties.get(p, "plaintext")).toBe(true);
    }
    for (const p of queryAll(":iframe .test-html-allowed p")) {
        expect(getEditor().shared.properties.get(p, "plaintext")).not.toBe(true);
    }
});

test("clone of editable media inside not editable area should be editable", async () => {
    onRpc("/html_editor/get_image_info", () => ({}));
    addBuilderOption({
        selector: "section",
        template: xml`<BuilderButton classAction="'test'">Test</BuilderButton>`,
    });
    addBuilderOption({
        selector: "img",
        template: xml`<BuilderButton classAction="'test'">Test Image</BuilderButton>`,
    });
    const { waitSidebarUpdated } = await setupHTMLBuilder(`
        <section>
            <div class="o_not_editable">
                <img class="o_editable_media" src="${dummyBase64Img}"/>
            </div>
        </section>
    `);
    await contains(":iframe img").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container[data-container-title='Image']").toBeDisplayed();
    await contains(".oe_snippet_clone").click();
    await contains(":iframe section:last-of-type img").click();
    expect(".o_hb_options_container[data-container-title='Image']").toBeDisplayed();
});

const setupEditable = async (contentEl) => {
    class TestPlugin extends Plugin {
        static id = "test";
        resources = {
            content_editable_selectors: ".target-extra",
        };
    }
    addBuilderPlugin(TestPlugin);
    addBuilderOption({
        selector: ".parent",
        template: xml`<BuilderButton action="'customAction'">Custom Action</BuilderButton>`,
    });
    addBuilderOption({
        selector: ".parent",
        template: xml`<BuilderButton classAction="'dummy'">Dummy action</BuilderButton>`,
    });
    addBuilderAction({
        customAction: class extends BuilderAction {
            static id = "customAction";
            apply({ editingElement }) {
                editingElement.querySelector(".target").classList.add("target-extra");
            }
        },
    });
    await setupHTMLBuilder(contentEl);
    await contains(":iframe .parent").click();
    // Dummy action to mark the editable as "dirty"
    await contains("[data-class-action='dummy']").click();
    await contains("[data-action-id='customAction']").click();
};

test("Set contenteditable attribute to true on element that is descendant of '.o_not_editable' that is itself descendant of a snippet", async () => {
    await setupEditable(`
        <div class="parent" data-snippet="test">
            <div class="o_not_editable">
                Not editable
                <div class="target">
                    Target
                </div>
            </div>
        </div>
    `);
    expect(":iframe .target-extra").toHaveAttribute("contenteditable", "true");
});

test("Don't set contenteditable attribute to true on element that is inside '.o_not_editable' that is not a descendant of a snippet", async () => {
    await setupEditable(`
        <div class="parent">
            <div class="o_not_editable">
                <div class="o_not_editable" data-snippet="test">
                    Not editable
                    <div class="target">
                        Target
                    </div>
                </div>
            </div>
        </div>
    `);
    expect(":iframe .target-extra").not.toHaveAttribute("contenteditable", "true");
});
