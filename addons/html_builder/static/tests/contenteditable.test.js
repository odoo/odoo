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

test("media inside not editable area can be removed when allowed by removable_in_not_editable_selectors", async () => {
    onRpc("/html_editor/get_image_info", () => ({}));
    class TestPlugin extends Plugin {
        static id = "test";
        resources = {
            removable_in_not_editable_selectors: [
                "img.o_editable_media",
                ".o_not_editable > a:empty",
            ],
        };
    }
    addBuilderPlugin(TestPlugin);
    addBuilderOption({
        selector: "img",
        template: xml`<BuilderButton classAction="'test'">Test Image</BuilderButton>`,
    });
    const { waitSidebarUpdated } = await setupHTMLBuilder(`
        <section>
            <p>Text</p>
            <div class="o_not_editable">
                <a href="#"><img class="o_editable_media" src="${dummyBase64Img}"/></a>
            </div>
        </section>
    `);
    await contains(":iframe img").click();
    await waitSidebarUpdated();
    const imageContainer = ".o_hb_options_container[data-container-title='Image']";
    expect(`${imageContainer} .oe_snippet_remove`).toHaveCount(1);
    expect(`${imageContainer} .oe_snippet_clone`).toHaveCount(0);
    await contains(`${imageContainer} .oe_snippet_remove`).click();
    expect(":iframe img").toHaveCount(0);
    expect(":iframe .o_not_editable").toHaveCount(0);
    expect(":iframe section p").toHaveCount(1);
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
